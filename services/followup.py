"""占卜追问业务：会话快照、TTL、轮次上限、补抽指示牌与建议追问。

设计要点：
- 隔离键按 ``scope + group_id + uid`` 划分，防止私聊/群聊之间或不同用户间串台；
- 快照使用 ``BoundedLRU``（默认最多 2048 条），默认 TTL 30 分钟、单局最多 3 轮；
- 不保存整段聊天历史，只存牌面、原问题、解读摘要与最近 2 轮简短问答；
- 每局最多允许补抽 1 张「指示牌」（Clarifier），且必须从原牌局未抽到的剩余牌堆抽取；
- AI 失败/超时不扣减轮次，并返回结合原牌面关键词的轻量兜底提示。
"""
from __future__ import annotations

import random
import re
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from ..core.log import log
from ..core.runtime import BoundedLRU
from ..core.tarot_data import TAROT_CARDS

DEFAULT_FOLLOWUP_TTL = 1800.0        # 30 分钟
DEFAULT_FOLLOWUP_MAX_TURNS = 3       # 每局最多追问 3 轮
DEFAULT_FOLLOWUP_COOLDOWN = 5.0      # 单用户追问冷却 5 秒
DEFAULT_FOLLOWUP_MAX_ENTRIES = 2048  # 内存快照上限
DEFAULT_FOLLOWUP_BUDGET = 20.0       # 追问独立 AI 预算（秒）

_CLARIFIER_PREFIX_RE = re.compile(
    r"^(?:补抽(?:一张)?(?:指示牌)?|补牌|指示牌|clarify)\s*[,，:：]?\s*",
    re.IGNORECASE,
)

_CARDS_BY_ID = {c["id"]: c for c in TAROT_CARDS}


def scope_key(uid: str, scope: str = "group", group_id: str = "") -> str:
    """生成追问会话隔离键；群聊缺群标识时返回空串（fail closed，不跨群共用用户键）。"""
    clean_uid = str(uid or "").strip()
    if not clean_uid:
        return ""
    clean_scope = str(scope or "group").strip().lower()
    if clean_scope == "private":
        return f"p:{clean_uid}"
    clean_gid = str(group_id or "").strip()
    if not clean_gid:
        return ""
    return f"g:{clean_gid}:{clean_uid}"


def parse_followup_input(text: str) -> tuple[str, bool]:
    """解析追问输入，返回 ``(cleaned_question, wants_clarifier)``。"""
    raw = str(text or "").strip()
    if not raw:
        return "", False
    match = _CLARIFIER_PREFIX_RE.match(raw)
    if match:
        return raw[match.end():].strip(), True
    return raw, False


def _pick_summary(reading) -> str:
    interp = getattr(reading, "interpretation", None)
    if interp is not None:
        summary = str(getattr(interp, "summary", "") or "").strip()
        if summary:
            return summary[:260]
        text = str(getattr(interp, "text", "") or "").strip()
        if text:
            return text[:260]
    return ""


def _pick_items(reading) -> list[dict]:
    positions = list(getattr(reading, "positions", ()) or ())
    picks = list(getattr(reading, "picks", ()) or ())
    items: list[dict] = []
    for idx, p in enumerate(picks):
        card = p["card"] if isinstance(p, dict) else getattr(p, "card", {})
        upright = bool(p["upright"] if isinstance(p, dict) else getattr(p, "upright", True))
        pos = str(positions[idx]) if idx < len(positions) else f"第{idx + 1}张"
        items.append({
            "id": str(card.get("id", "")),
            "cn": str(card.get("cn", card.get("id", ""))),
            "upright": upright,
            "position": pos,
        })
    return items


@dataclass(frozen=True)
class FollowupConfigView:
    """统一的追问配置视图，避免聊天端与 WebUI 各自重复 getattr 读取。"""

    enabled: bool = True
    webui_enabled: bool = True
    allow_clarifier: bool = True
    ttl_minutes: int = int(DEFAULT_FOLLOWUP_TTL // 60)
    max_turns: int = DEFAULT_FOLLOWUP_MAX_TURNS
    cooldown_seconds: int = int(DEFAULT_FOLLOWUP_COOLDOWN)
    budget_seconds: float = DEFAULT_FOLLOWUP_BUDGET


def followup_config_from(settings) -> FollowupConfigView:
    fu = getattr(settings, "followup", None)
    if fu is None:
        return FollowupConfigView()
    return FollowupConfigView(
        enabled=bool(getattr(fu, "enabled", True)),
        webui_enabled=bool(getattr(fu, "webui_enabled", True)),
        allow_clarifier=bool(getattr(fu, "allow_clarifier", True)),
        ttl_minutes=int(getattr(fu, "ttl_minutes", int(DEFAULT_FOLLOWUP_TTL // 60))),
        max_turns=int(getattr(fu, "max_turns", DEFAULT_FOLLOWUP_MAX_TURNS)),
        cooldown_seconds=int(getattr(fu, "cooldown_seconds", int(DEFAULT_FOLLOWUP_COOLDOWN))),
        budget_seconds=float(getattr(fu, "budget_seconds", DEFAULT_FOLLOWUP_BUDGET)),
    )


def card_to_preview(card: dict, upright: bool) -> dict:
    """把牌库条目转成前端/追问通用的轻量结构。"""
    side = card.get("up" if upright else "down", {})
    return {
        "id": card["id"],
        "cn": card["cn"],
        "en": card.get("en", ""),
        "suit": card.get("suit", ""),
        "num": str(card.get("num", "")),
        "upright": bool(upright),
        "keywords": list(side.get("keywords", [])),
        "what": str(side.get("what", "")),
        "advice": str(side.get("how", "") or side.get("turn", "")),
        "energy": str(side.get("energy", "")),
    }


def format_cards_text(picks: list[dict]) -> str:
    """把已抽牌列表格式化为追问提示词里的紧凑摘要。"""
    lines = []
    for idx, item in enumerate(picks, 1):
        orient = "正位" if item.get("upright", True) else "逆位"
        pos = item.get("position") or f"第{idx}张"
        cn = item.get("cn") or item.get("id", "")
        lines.append(f"{idx}. {pos}：{cn}（{orient}）")
    return "\n".join(lines)


def format_history_brief(turns, limit: int = 2) -> str:
    """把最近 limit 轮问答压缩成精简上下文（每轮问 ≤60 字、答 ≤90 字）。"""
    if not turns or limit <= 0:
        return ""
    recent = turns[-limit:]
    chunks = []
    start = max(1, len(turns) - len(recent) + 1)
    for idx, item in enumerate(recent, start):
        if isinstance(item, dict):
            q = str(item.get("question", "") or "").strip()[:60]
            a = str(item.get("answer", "") or "").strip().replace("\n", " ")[:90]
        else:
            q = str(getattr(item, "question", "") or "").strip()[:60]
            a = str(getattr(item, "answer", "") or "").strip().replace("\n", " ")[:90]
        if q and a:
            chunks.append(f"第{idx}轮问：{q}\n第{idx}轮答：{a}")
    return "\n".join(chunks)


def draw_clarifier_card(existing_ids: set[str], rng=None) -> dict:
    """从原牌局未抽到的剩余牌堆中抽取 1 张指示牌。"""
    pool = [c for c in TAROT_CARDS if c["id"] not in existing_ids]
    if not pool:
        pool = list(TAROT_CARDS)
    chooser = rng if rng is not None else random.Random()
    if hasattr(chooser, "sample"):
        card = chooser.sample(pool, 1)[0]
    else:
        card = random.choice(pool)
    upright = (chooser.random() if hasattr(chooser, "random") else random.random()) < 0.5
    side = card.get("up" if upright else "down", {})
    return {
        "id": card["id"],
        "cn": card["cn"],
        "en": card.get("en", ""),
        "suit": card.get("suit", ""),
        "num": str(card.get("num", "")),
        "upright": bool(upright),
        "keywords": list(side.get("keywords", [])),
        "what": str(side.get("what", "")),
        "advice": str(side.get("how", "") or side.get("turn", "")),
        "energy": str(side.get("energy", "")),
    }


def build_suggested_prompts(formation: str, picks: list[dict],
                            clarifier_available: bool = True) -> list[str]:
    """根据当前牌阵生成 3 条轻量追问引导。"""
    prompts: list[str] = []
    if picks:
        first_cn = str(picks[0].get("cn", "") or "")
        if len(picks) >= 2:
            rev = next((p for p in picks if not p.get("upright", True)), None)
            target = rev or picks[-1]
            t_cn = str(target.get("cn", "") or first_cn)
            prompts.append(f"这张「{t_cn}」具体在提醒我什么？")
        elif first_cn:
            prompts.append(f"「{first_cn}」对我现在最关键的提示是什么？")
    prompts.append("接下来一周，我最值得优先做哪一步？")
    if clarifier_available:
        prompts.append("如果补抽一张指示牌，局势的转机在哪里？")
    elif formation:
        prompts.append(f"这组「{formation}」里我最容易忽略的风险是什么？")
    return prompts[:3]


def _fallback_hint(picks: list[dict]) -> str:
    """AI 追问失败/超时时，结合原牌面关键词给出温和兜底。"""
    if not picks:
        return "星光暂时有点模糊，没能接上这次追问。本轮没有计次，过会儿再试一次吧。"
    ref = picks[-1]
    card = _CARDS_BY_ID.get(str(ref.get("id", "")))
    upright = bool(ref.get("upright", True))
    name = str(ref.get("cn", ref.get("id", "这张牌")))
    orient = "正位" if upright else "逆位"
    if card:
        side = card.get("up" if upright else "down", {})
        kws = "、".join(str(k) for k in side.get("keywords", ())[:3])
        advice = str(side.get("how", "") or side.get("turn", "")).strip()
        parts = ["本羽刚刚走神了，没能展开细说。本轮追问没有计次，你可以稍后再问。"]
        if kws or advice:
            tip = f"先回看「{name}·{orient}」"
            if kws:
                tip += f"（关键词：{kws}）"
            if advice:
                tip += f"：{advice}"
            parts.append(tip)
        return "\n".join(parts)
    return "星光暂时有点模糊，没能接上这次追问。本轮没有计次，过会儿再试一次吧。"


@dataclass(frozen=True)
class FollowupTurn:
    question: str
    answer: str
    clarifier: dict | None = None
    ts: float = 0.0


@dataclass
class ReadingSnapshot:
    key: str
    uid: str
    scope: str
    group_id: str
    formation: str
    picks: list[dict]
    question: str
    summary: str
    persona_eff: str | None
    day_key: str
    source: str = "reading"
    created_at: float = 0.0
    turn_count: int = 0
    last_turn_at: float = 0.0
    clarifier: dict | None = None
    turns: list[FollowupTurn] = field(default_factory=list)

    def is_expired(self, now: float, ttl: float) -> bool:
        return (now - self.created_at) >= ttl

    def remaining_turns(self, max_turns: int) -> int:
        return max(0, max_turns - self.turn_count)

    def used_card_ids(self) -> set[str]:
        ids = {str(p.get("id", "")) for p in self.picks if p.get("id")}
        if self.clarifier and self.clarifier.get("id"):
            ids.add(str(self.clarifier["id"]))
        return ids

    def cards_summary_text(self) -> str:
        return format_cards_text(self.picks)

    def history_brief_text(self, limit: int = 2) -> str:
        return format_history_brief(self.turns, limit=limit)


@dataclass(frozen=True)
class FollowupOutcome:
    ok: bool
    status: str  # "ok" | "empty" | "expired" | "stale" | "limit" | "cooldown" | "busy" | "disabled" | "ai_failed"
    text: str
    turn: int = 0
    max_turns: int = DEFAULT_FOLLOWUP_MAX_TURNS
    remaining_turns: int = 0
    formation: str = ""
    clarifier: dict | None = None
    clarifier_just_drawn: bool = False
    suggested: tuple[str, ...] = ()
    _turn: FollowupTurn | None = field(default=None, repr=False, compare=False)
    _snapshot: ReadingSnapshot | None = field(default=None, repr=False, compare=False)


class FollowupStore:
    """线程安全的追问会话快照存储（基于 BoundedLRU + TTL）。"""

    def __init__(self, *, maxsize: int = DEFAULT_FOLLOWUP_MAX_ENTRIES,
                 ttl: float = DEFAULT_FOLLOWUP_TTL,
                 max_turns: int = DEFAULT_FOLLOWUP_MAX_TURNS,
                 cooldown: float = DEFAULT_FOLLOWUP_COOLDOWN,
                 clock=time.monotonic):
        self.ttl = max(60.0, float(ttl))
        self.max_turns = max(1, int(max_turns))
        self.cooldown = max(0.0, float(cooldown))
        self._clock = clock
        self._items: BoundedLRU[str, ReadingSnapshot] = BoundedLRU(maxsize)
        self._lock = threading.Lock()

    def record(self, snapshot: ReadingSnapshot) -> None:
        if not snapshot.key:
            return
        now = self._clock()
        snapshot.created_at = now
        snapshot.last_turn_at = 0.0
        snapshot.turn_count = 0
        snapshot.turns = []
        with self._lock:
            self._items.set(snapshot.key, snapshot)

    def get_active(self, key: str) -> ReadingSnapshot | None:
        if not key:
            return None
        now = self._clock()
        with self._lock:
            snap = self._items.get(key)
            if snap is None:
                return None
            if snap.is_expired(now, self.ttl):
                return None
            return snap

    def cooldown_remaining(self, key: str) -> int:
        if not key or self.cooldown <= 0:
            return 0
        now = self._clock()
        with self._lock:
            snap = self._items.get(key)
            if snap is None or snap.last_turn_at <= 0:
                return 0
            remain = self.cooldown - (now - snap.last_turn_at)
            return int(remain) + 1 if remain > 0 else 0

    def commit_turn(self, key: str, turn: FollowupTurn,
                    clarifier: dict | None = None, *,
                    snapshot: ReadingSnapshot | None = None) -> ReadingSnapshot | None:
        """把一轮追问计入快照；给了 snapshot 时只认同一份快照，防止旧回答写到新牌局上。"""
        now = self._clock()
        with self._lock:
            snap = self._items.get(key)
            if snap is None or snap.is_expired(now, self.ttl):
                return None
            if snapshot is not None and snap is not snapshot:
                return None
            if clarifier is not None and snap.clarifier is None:
                snap.clarifier = clarifier
            snap.turns.append(turn)
            if len(snap.turns) > self.max_turns:
                snap.turns = snap.turns[-self.max_turns:]
            snap.turn_count += 1
            snap.last_turn_at = now
            self._items.set(key, snap)
            return snap

    def rollback_turn(self, key: str, turn: FollowupTurn, *,
                      snapshot: ReadingSnapshot | None = None) -> ReadingSnapshot | None:
        """回滚刚提交的一轮（发送失败时用）：只撤销同一快照上最后一轮同一条记录。"""
        with self._lock:
            snap = self._items.get(key)
            if snap is None or (snapshot is not None and snap is not snapshot):
                return None
            if not snap.turns or snap.turns[-1] is not turn:
                return None
            snap.turns.pop()
            snap.turn_count = max(0, snap.turn_count - 1)
            snap.last_turn_at = snap.turns[-1].ts if snap.turns else 0.0
            if turn.clarifier is not None and snap.clarifier is turn.clarifier:
                snap.clarifier = None
            self._items.set(key, snap)
            return snap


class FollowupService:
    """追问业务编排：校验快照/冷却/轮次 → 可选补抽指示牌 → AI 追问 → 提交记录。"""

    def __init__(self, *, store: FollowupStore, interpreter, settings,
                 rng=None):
        self.store = store
        self.interpreter = interpreter
        self.settings = settings
        self.rng = rng
        self._inflight: set[str] = set()

    def remember_reading(self, reading, incoming, *, question: str,
                         persona_eff: str | None = None,
                         source: str = "reading") -> None:
        """在主占卜送达后登记追问快照（失败静默降级，不影响主占卜）。"""
        try:
            uid = str(getattr(incoming, "user_id", "") or getattr(reading, "uid", "") or "")
            scope = str(getattr(incoming, "conversation_scope", "group") or "group")
            group_id = str(getattr(incoming, "group_id", "") or "")
            key = scope_key(uid, scope, group_id)
            if not key:
                return
            picks = _pick_items(reading)
            if not picks:
                return
            snap = ReadingSnapshot(
                key=key,
                uid=uid,
                scope=scope,
                group_id=group_id,
                formation=str(getattr(reading, "formation", "") or ""),
                picks=picks,
                question=str(question or "").strip()[:200],
                summary=_pick_summary(reading),
                persona_eff=persona_eff,
                day_key=str(getattr(reading, "day_key", "") or ""),
                source=source,
            )
            self.store.record(snap)
        except Exception as e:
            log.warning(f"登记追问快照失败（不影响主占卜）: {type(e).__name__}: {e}")

    async def execute(self, key: str, raw_text: str, *,
                      umo: str | None = None,
                      deliver: Callable[[FollowupOutcome], Awaitable[bool]] | None = None
                      ) -> FollowupOutcome:
        fu_cfg = followup_config_from(self.settings)
        if not fu_cfg.enabled:
            return FollowupOutcome(
                ok=False,
                status="disabled",
                text="追问功能当前已在配置中关闭。如有新疑问，可以直接用「/占卜」或「/单抽」。",
                max_turns=self.store.max_turns,
            )
        allow_clarifier = fu_cfg.allow_clarifier
        budget_sec = fu_cfg.budget_seconds
        ttl_min = max(1, int(round(self.store.ttl / 60.0)))

        snap = self.store.get_active(key)
        if snap is None:
            return FollowupOutcome(
                ok=False,
                status="expired",
                text=f"上一局的星光已经散了（还没有占卜记录，或已超过 {ttl_min} 分钟）。\n先用「/占卜 问题」或「/单抽」开一局，再来追问吧。",
                max_turns=self.store.max_turns,
            )

        question, wants_clarifier = parse_followup_input(raw_text)
        suggested = tuple(build_suggested_prompts(
            snap.formation, snap.picks,
            clarifier_available=(allow_clarifier and snap.clarifier is None)))

        if not question:
            tips = "\n".join(f"• {s}" for s in suggested)
            return FollowupOutcome(
                ok=False,
                status="empty",
                text=(
                    f"你想接着「{snap.formation}」这组牌问什么呢？\n"
                    f"直接发送：/追问 你的问题（剩 {snap.remaining_turns(self.store.max_turns)}/{self.store.max_turns} 轮）\n"
                    + ("想补抽一张指示牌：/追问 补抽 你的问题\n" if (allow_clarifier and snap.clarifier is None) else "")
                    + f"\n可以试试这样问：\n{tips}"
                ),
                turn=snap.turn_count,
                max_turns=self.store.max_turns,
                remaining_turns=snap.remaining_turns(self.store.max_turns),
                formation=snap.formation,
                suggested=suggested,
            )

        if snap.turn_count >= self.store.max_turns:
            return FollowupOutcome(
                ok=False,
                status="limit",
                text=f"这组「{snap.formation}」的余韵已经讲透了（{self.store.max_turns}/{self.store.max_turns} 轮）。\n如果有新的疑问，用「/占卜 问题」重新洗一副牌吧。",
                turn=snap.turn_count,
                max_turns=self.store.max_turns,
                remaining_turns=0,
                formation=snap.formation,
            )

        remain_cd = self.store.cooldown_remaining(key)
        if remain_cd > 0:
            return FollowupOutcome(
                ok=False,
                status="cooldown",
                text=f"牌灵还在回味上一句呢，等 {remain_cd} 秒再继续追问吧~",
                turn=snap.turn_count,
                max_turns=self.store.max_turns,
                remaining_turns=snap.remaining_turns(self.store.max_turns),
                formation=snap.formation,
            )

        clarifier_new: dict | None = None
        clarifier_eff = snap.clarifier
        if wants_clarifier and allow_clarifier and snap.clarifier is None:
            clarifier_new = draw_clarifier_card(snap.used_card_ids(), self.rng)
            clarifier_eff = clarifier_new

        if not self.settings.ai.enable_ai or self.interpreter is None:
            return FollowupOutcome(
                ok=False,
                status="ai_failed",
                text="AI 深度解读目前未开启，暂时无法展开追问。",
                turn=snap.turn_count,
                max_turns=self.store.max_turns,
                remaining_turns=snap.remaining_turns(self.store.max_turns),
                formation=snap.formation,
            )

        if key in self._inflight:
            return FollowupOutcome(
                ok=False,
                status="busy",
                text="本羽还在细看你的上一句追问呢，稍等片刻再发吧~",
                turn=snap.turn_count,
                max_turns=self.store.max_turns,
                remaining_turns=snap.remaining_turns(self.store.max_turns),
                formation=snap.formation,
            )

        self._inflight.add(key)
        try:
            budget = self.interpreter.new_budget()
            budget.open_stage("追问解读", budget_sec)
            answer = await self.interpreter.followup(
                umo=umo,
                formation=snap.formation,
                cards_text=snap.cards_summary_text(),
                original_question=snap.question,
                summary=snap.summary,
                history_text=snap.history_brief_text(limit=2),
                followup_question=question,
                clarifier=clarifier_eff,
                persona_eff=snap.persona_eff,
                budget=budget,
            )
            if not answer:
                return FollowupOutcome(
                    ok=False,
                    status="ai_failed",
                    text=_fallback_hint(snap.picks),
                    turn=snap.turn_count,
                    max_turns=self.store.max_turns,
                    remaining_turns=snap.remaining_turns(self.store.max_turns),
                    formation=snap.formation,
                )

            turn_obj = FollowupTurn(
                question=question[:160],
                answer=answer,
                clarifier=clarifier_new,
                ts=time.monotonic(),
            )
            updated = self.store.commit_turn(
                key, turn_obj, clarifier=clarifier_new, snapshot=snap)
            if updated is None:
                return FollowupOutcome(
                    ok=False,
                    status="stale",
                    text="这局牌已经翻篇啦（新的占卜已经开始或追问已超过有效期），本轮不计次，请对着当前牌面重新追问吧。",
                    max_turns=self.store.max_turns,
                    formation=snap.formation,
                )
            turn_no = updated.turn_count
            rem = updated.remaining_turns(self.store.max_turns)
            next_suggested = tuple(build_suggested_prompts(
                snap.formation, snap.picks,
                clarifier_available=(allow_clarifier and clarifier_eff is None)))
            outcome = FollowupOutcome(
                ok=True,
                status="ok",
                text=answer,
                turn=turn_no,
                max_turns=self.store.max_turns,
                remaining_turns=rem,
                formation=snap.formation,
                clarifier=clarifier_eff,
                clarifier_just_drawn=clarifier_new is not None,
                suggested=next_suggested,
                _turn=turn_obj,
                _snapshot=updated,
            )
            # in-flight 一直持有到交付回调结束：并发请求无法在发送期间插入下一轮，
            # 发送失败时回滚的必然是最后一轮。
            if deliver is not None:
                try:
                    sent = await deliver(outcome)
                except Exception:
                    self.rollback_outcome(key, outcome)
                    raise
                if not sent:
                    self.rollback_outcome(key, outcome)
                    log.warning("追问回答发送失败，已回滚本轮追问记录")
            return outcome
        finally:
            self._inflight.discard(key)

    def rollback_outcome(self, key: str, outcome: FollowupOutcome) -> bool:
        """把本轮提交回滚（交付失败时由入口调用）；不可回滚时返回 False。"""
        if outcome._turn is None or outcome._snapshot is None:
            return False
        return self.store.rollback_turn(
            key, outcome._turn, snapshot=outcome._snapshot) is not None


def format_followup_reply(outcome: FollowupOutcome) -> str:
    """把追问结果格式化为适合聊天窗口发送的清晰文本。"""
    if not outcome.ok:
        return outcome.text
    parts = [f"✦ 追问 {outcome.turn}/{outcome.max_turns} · {outcome.formation}"]
    if outcome.clarifier_just_drawn and outcome.clarifier:
        c = outcome.clarifier
        orient = "正位" if c.get("upright", True) else "逆位"
        kws = "、".join(str(k) for k in c.get("keywords", [])[:3])
        line = f"🃏 补抽指示牌：{c.get('cn', '')}（{orient}）"
        if kws:
            line += f" · {kws}"
        parts.append(line)
    parts.append(outcome.text)
    if outcome.remaining_turns > 0:
        parts.append(f"（本次牌局还可追问 {outcome.remaining_turns} 轮）")
    else:
        parts.append("（这组牌的追问已圆满收尾，有新问题随时 /占卜 再起一局）")
    return "\n\n".join(parts)
