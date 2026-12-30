"""插件可视化视图（``views/star-feather``）的只读后端。

视图跑在 Dashboard 的受限 iframe 里，只能通过 bridge 调这里注册的接口。
第一版只读：不改 KV、不改配置，也不删除任何记录。

宿主 KV 不支持枚举，今日用户名单来自 ``DailyFortune`` 维护的日索引；
牌面缩略图以 base64 JSON 返回——iframe 不能直接访问插件素材目录。
"""
from __future__ import annotations

import asyncio
import base64
import copy
import io
import random
import threading
import time

from PIL import Image

from ..adapters.web import json_body, query_params
from ..ai.parse import interpretation_from_record, validate_interpret_structure_strict
from ..ai.persona import resolve_persona
from ..core.draw import draw, render_detail
from ..core.log import log
from ..core.runtime import BoundedLRU
from ..core.settings import STRUCTURE_CHECK_STRICT
from ..core.spreads import FORMATIONS, POSITION_BASE, SPREAD_CONTEXT, SPREAD_SCENARIOS
from ..core.tarot_data import SUIT_CN, TAROT_CARDS
from ..core.tarot_knowledge import (
    CARD_KNOWLEDGE,
    COURT_INFO,
    NUMBER_INFO,
    SUIT_INFO,
)
from ..render.assets import asset_path_by_id, card_back_path
from ..services.followup import (
    DEFAULT_FOLLOWUP_BUDGET,
    DEFAULT_FOLLOWUP_MAX_TURNS,
    build_suggested_prompts,
    draw_clarifier_card,
    parse_followup_input,
)
from ..services.singleflight import SingleFlight

PLUGIN_NAME = "astrbot_plugin_star_feather"
_CARDS_BY_ID = {c["id"]: c for c in TAROT_CARDS}
_CARD_BACK_ID = "__back__"
_MAX_LIST = 200
_MAX_WIDTH = 640
_THUMB_CACHE_MAX = 96
# 概览要覆盖整个索引（最多 500），串行读会让一次刷新叠满读延迟；
# 固定并发而非无上限 gather，避免把宿主 KV 打个措手不及。
_OVERVIEW_READ_CONCURRENCY = 8
_OVERVIEW_CACHE_TTL = 5.0


class WebUI:
    """今日牌运浏览 + 牌面预览的只读数据面。"""

    def __init__(self, daily, settings, clock, version: str = "",
                 interpreter=None):
        self.daily = daily
        self.settings = settings
        self.clock = clock
        self.version = version
        self.interpreter = interpreter if interpreter is not None else getattr(daily, "interpreter", None)
        self._thumbs: BoundedLRU[tuple, dict] = BoundedLRU(_THUMB_CACHE_MAX)
        self._thumbs_lock = threading.Lock()
        self._thumb_flight = SingleFlight()
        self._overview_flight = SingleFlight()
        self._overview_cache: tuple[str, float, dict] | None = None
        self._cards_cache: list[dict] | None = None
        self._spreads_cache: list[dict] | None = None

    def register(self, context) -> bool:
        """把接口挂到宿主；老版本 AstrBot 没有这个能力时静默跳过。"""
        register = getattr(context, "register_web_api", None)
        if not callable(register):
            return False
        prefix = f"/{PLUGIN_NAME}"
        register(f"{prefix}/overview", self.h_overview, ["GET"], "Star Feather overview")
        register(f"{prefix}/daily/list", self.h_daily_list, ["GET"], "Daily fortune list")
        register(f"{prefix}/daily/detail", self.h_daily_detail, ["GET"], "Daily fortune detail")
        register(f"{prefix}/cards", self.h_cards, ["GET"], "Tarot card list")
        register(f"{prefix}/card-detail", self.h_card_detail, ["GET"], "Tarot card meanings")
        register(f"{prefix}/spreads", self.h_spreads, ["GET"], "Tarot spread list")
        register(f"{prefix}/preview/draw", self.h_preview_draw, ["POST"], "Preview draw")
        register(f"{prefix}/preview/interpret", self.h_preview_interpret, ["POST"],
                 "Preview AI reading")
        register(f"{prefix}/preview/followup", self.h_preview_followup, ["POST"],
                 "Preview AI follow-up reading")
        register(f"{prefix}/card-image", self.h_card_image, ["GET"], "Tarot card thumbnail")
        return True

    # ---- 数据面 ----

    def _settings_summary(self) -> dict:
        s = self.settings
        fu = getattr(s, "followup", None)
        return {
            "enable_ai": bool(s.ai.enable_ai),
            "spirit_line": bool(s.ai.spirit_line),
            "structure_check": s.ai.structure_check,
            "persona": s.ai.persona,
            "send_mode": s.output.send_mode,
            "daily_card": bool(s.output.daily_card),
            "followup_enabled": bool(getattr(fu, "webui_enabled", True)),
            "followup_allow_clarifier": bool(getattr(fu, "allow_clarifier", True)),
            "followup_max_turns": int(getattr(fu, "max_turns", DEFAULT_FOLLOWUP_MAX_TURNS)),
        }

    async def overview(self) -> dict:
        today = self.clock.today()
        now = time.monotonic()
        cached = self._overview_cache
        if cached is not None and cached[0] == today and now - cached[1] < _OVERVIEW_CACHE_TTL:
            return cached[2]

        async def _compute() -> dict:
            # 统计覆盖整个索引（最多 500），列表才截到 _MAX_LIST
            users = await self.daily.users_for(today)
            records = await self._read_records_bounded(users)
            active = 0
            with_spirit = 0
            stale = 0
            topics = 0
            elements = {"major": 0, "wands": 0, "cups": 0, "swords": 0, "pentacles": 0}
            for record in records:
                if record is None or record.date != today:
                    continue
                active += 1
                if record.spirit_line:
                    with_spirit += 1
                if self._record_stale(record):
                    stale += 1
                topics += len(record.interps)
                suit = str(_CARDS_BY_ID.get(record.card_id, {}).get("suit", "") or "")
                if suit in elements:
                    elements[suit] += 1
            payload = {
                "version": self.version,
                "date": today,
                "users": active,
                "with_spirit": with_spirit,
                "stale": stale,
                "topics": topics,
                "elements": elements,
                "settings": self._settings_summary(),
            }
            self._overview_cache = (today, time.monotonic(), payload)
            return payload

        return await self._overview_flight.run(today, _compute)

    async def _read_records_bounded(self, uids: list[str]) -> list:
        """按固定并发上限读记录；返回顺序与 uids 一致。

        概览一次传入全量 uids；列表按批传入（每批不超过剩余名额），
        以保留「凑满 _MAX_LIST 即停」的语义，也不在满额后多读记录。
        """
        results: list = [None] * len(uids)
        workers = min(_OVERVIEW_READ_CONCURRENCY, len(uids))
        if not workers:
            return results

        async def worker(start: int) -> None:
            for index in range(start, len(uids), workers):
                results[index] = await self.daily.read_record(uids[index])

        await asyncio.gather(*(worker(start) for start in range(workers)))
        return results

    async def daily_list(self) -> dict:
        today = self.clock.today()
        # 索引最多 500 位、按登记顺序排列：从最近往前扫，凑满 _MAX_LIST 条有效记录
        # 为止。先截断再过滤会让无效条目占掉名额，把更早的有效记录挤出去。
        users = await self.daily.users_for(today)
        items: list[dict] = []
        scanned = 0
        rev_users = list(reversed(users))
        offset = 0
        while offset < len(rev_users) and len(items) < _MAX_LIST:
            batch_size = min(_OVERVIEW_READ_CONCURRENCY, _MAX_LIST - len(items))
            chunk = rev_users[offset:offset + batch_size]
            offset += len(chunk)
            records = await self._read_records_bounded(chunk)
            for uid, record in zip(chunk, records):
                scanned += 1
                if record is None or record.date != today:
                    continue
                card = _CARDS_BY_ID.get(record.card_id, {})
                items.append({
                    "uid": uid,
                    "card_id": record.card_id,
                    "card_cn": card.get("cn", record.card_id),
                    "upright": record.upright,
                    "spirit": record.spirit_line,
                    "topics": len(record.interps),
                    "stale": self._record_stale(record),
                })
                if len(items) >= _MAX_LIST:
                    break
        return {
            "date": today,
            "items": items,
            "indexed_total": len(users),
            "shown": len(items),
            "truncated": scanned < len(users),
        }

    async def daily_detail(self, uid: str) -> dict | None:
        today = self.clock.today()
        record = await self.daily.read_record(uid)
        if record is None or record.date != today:
            return None
        card = _CARDS_BY_ID.get(record.card_id, {})
        topics = []
        for topic, value in record.interps.items():
            interp = interpretation_from_record(value)
            topics.append({
                "topic": topic,
                "text": interp.text,
                "sections": list(interp.sections),
                "summary": interp.summary,
            })
        return {
            "uid": uid,
            "date": record.date,
            "today": today,
            "card": {
                "id": record.card_id,
                "cn": card.get("cn", record.card_id),
                "suit": card.get("suit", ""),
                "num": card.get("num", ""),
            },
            "upright": record.upright,
            "spirit": record.spirit_line,
            "sign": record.sign,
            "persona": record.persona,
            "stale": self._record_stale(record),
            "topics": topics,
        }

    def _record_stale(self, record) -> bool:
        """复用 DailyFortune 的过期判定口径，避免与缓存层逻辑分叉。"""
        checker = getattr(self.daily, "is_record_stale", None)
        if callable(checker):
            return checker(record)
        if (record.prompt_v != self.daily.prompt_version
                or record.persona != self.daily.persona):
            return True
        if self.daily.structure_check != STRUCTURE_CHECK_STRICT:
            return False
        for value in record.interps.values():
            interp = interpretation_from_record(value)
            if not validate_interpret_structure_strict(interp.text, 1)[0]:
                return True
        return False

    def cards(self) -> list[dict]:
        """牌典索引：列表摘要也直接取自 AI 共用的知识层（静态只读数据只构建一次）。"""
        if self._cards_cache is not None:
            return copy.deepcopy(self._cards_cache)
        result = []
        for card in TAROT_CARDS:
            knowledge = CARD_KNOWLEDGE.get(card["id"], {})
            up = card.get("up", {})
            down = card.get("down", {})
            result.append({
                "id": card["id"], "cn": card["cn"], "en": card.get("en", ""),
                "suit": card.get("suit", ""), "num": str(card.get("num", "")),
                "theme": knowledge.get("theme", ""),
                "up_core": knowledge.get("up", {}).get("core", ""),
                "down_core": knowledge.get("down", {}).get("core", ""),
                "up_keywords": list(up.get("keywords", ())),
                "down_keywords": list(down.get("keywords", ())),
            })
        self._cards_cache = result
        return copy.deepcopy(result)

    def card_detail(self, card_id: str) -> dict:
        """单张牌详情：旧字段保留兼容，牌典主释义来自 AI 共用知识层。"""
        card = _CARDS_BY_ID.get(card_id)
        if card is None:
            raise FileNotFoundError(f"没有这张牌: {card_id!r}")
        knowledge = CARD_KNOWLEDGE.get(card_id)
        if knowledge is None:
            raise FileNotFoundError(f"这张牌尚无知识条目: {card_id!r}")
        suit = card.get("suit", "")
        number = str(card.get("num", ""))
        suit_info = SUIT_INFO.get(suit, {})
        is_minor = knowledge.get("arcana_type") == "minor"
        court = COURT_INFO.get(number) if is_minor else None
        return {
            "id": card["id"],
            "cn": card["cn"],
            "en": card.get("en", ""),
            "suit": suit,
            "num": number,
            "up": card.get("up", {}),
            "down": card.get("down", {}),
            "knowledge": {
                **knowledge,
                "theme": knowledge.get("theme", ""),
                "suit_name": SUIT_CN.get(suit, suit),
                "element": suit_info.get("element", ""),
                "suit_domain": suit_info.get("domain", ""),
                "number_stage": NUMBER_INFO.get(number, "") if is_minor else "",
                "court": court or {},
            },
        }

    def spreads(self) -> list[dict]:
        """牌阵清单：场景与牌位说明与 AI 共用 core/spreads.py 的定义（静态只读数据只构建一次）。"""
        if self._spreads_cache is not None:
            return copy.deepcopy(self._spreads_cache)
        result = []
        for name, positions in FORMATIONS.items():
            result.append({
                "name": name,
                "scenario": SPREAD_SCENARIOS.get(name, ""),
                "positions": [{"name": p,
                               "meaning": SPREAD_CONTEXT.get(name, {}).get(p)
                               or POSITION_BASE.get(p, "")}
                              for p in positions],
            })
        self._spreads_cache = result
        return copy.deepcopy(result)

    # ---- 占卜预览：独立 RNG，不写缓存、不计次数、不走消息投递 ----

    def draw_preview(self, spread: str, question: str = "") -> dict:
        if spread not in FORMATIONS:
            raise ValueError(f"未知牌阵: {spread!r}")
        positions, picks = draw(spread, random.Random())
        return {
            "spread": spread,
            "question": str(question or "").strip(),
            "positions": positions,
            "picks": [self._preview_pick(p) for p in picks],
        }

    @staticmethod
    def _preview_pick(pick) -> dict:
        card = pick["card"]
        upright = bool(pick["upright"])
        side = card.get("up" if upright else "down", {})
        return {
            "id": card["id"],
            "cn": card["cn"],
            "en": card.get("en", ""),
            "suit": card.get("suit", ""),
            "num": str(card.get("num", "")),
            "upright": upright,
            "keywords": list(side.get("keywords", [])),
            "what": side.get("what", ""),
            "advice": side.get("how", "") or side.get("turn", ""),
            "energy": side.get("energy", ""),
        }

    @staticmethod
    def _picks_from_payload(spread: str, raw_picks) -> tuple[list[str], list[dict]]:
        positions = FORMATIONS[spread]
        if not isinstance(raw_picks, list) or len(raw_picks) != len(positions):
            raise ValueError("抽牌结果与牌阵不一致")
        picks = []
        seen: set[str] = set()
        for item in raw_picks:
            card = _CARDS_BY_ID.get(str(item.get("id", ""))) if isinstance(item, dict) else None
            if card is None:
                raise ValueError("牌库里没有这张牌")
            if card["id"] in seen:
                raise ValueError("同一张牌不能重复出现")
            seen.add(card["id"])
            upright = item.get("upright", True)
            if not isinstance(upright, bool):
                raise ValueError("正逆位必须是布尔值")
            picks.append({"card": card, "upright": upright})
        return list(positions), picks

    async def interpret_preview(self, spread: str, question, raw_picks) -> dict | None:
        """预览解读：只在用户点击后调用；不读写任何缓存、不发送消息。"""
        if spread not in FORMATIONS:
            raise ValueError(f"未知牌阵: {spread!r}")
        if not self.settings.ai.enable_ai or self.interpreter is None:
            raise RuntimeError("AI 深度解读已关闭，预览可先看本地牌义")
        positions, picks = self._picks_from_payload(spread, raw_picks)
        user_input = str(question or "").strip() or "（预览）"
        interp = await self.interpreter.interpret(
            None, spread, positions, picks, user_input,
            render_detail(spread, positions, picks),
            persona_eff=resolve_persona(self.settings.ai.persona),
            budget=self.interpreter.new_budget())
        if interp is None:
            return None
        pick_items = [
            {"id": p["card"]["id"], "cn": p["card"]["cn"],
             "upright": bool(p["upright"]), "position": positions[i]}
            for i, p in enumerate(picks)
        ]
        fu = getattr(self.settings, "followup", None)
        fu_max = int(getattr(fu, "max_turns", DEFAULT_FOLLOWUP_MAX_TURNS))
        fu_clar = bool(getattr(fu, "allow_clarifier", True))
        return {
            "text": interp.text,
            "sections": list(interp.sections),
            "summary": interp.summary,
            "max_turns": fu_max,
            "suggested": build_suggested_prompts(spread, pick_items, clarifier_available=fu_clar),
        }

    async def followup_preview(self, spread: str, question, raw_picks, *,
                               summary: str = "", followup_question: str = "",
                               history=None, clarifier=None,
                               draw_clarifier: bool = False) -> dict | None:
        """WebUI 预览追问：独立无状态接口，不写聊天快照、不扣聊天次数。"""
        if spread not in FORMATIONS:
            raise ValueError(f"未知牌阵: {spread!r}")
        fu = getattr(self.settings, "followup", None)
        if fu is not None and not fu.webui_enabled:
            raise RuntimeError("WebUI 追问功能已在配置中关闭")
        fu_max = int(getattr(fu, "max_turns", DEFAULT_FOLLOWUP_MAX_TURNS))
        fu_clar = bool(getattr(fu, "allow_clarifier", True))
        fu_budget = float(getattr(fu, "budget_seconds", DEFAULT_FOLLOWUP_BUDGET))
        if not self.settings.ai.enable_ai or self.interpreter is None:
            raise RuntimeError("AI 深度解读已关闭，无法发起追问")
        positions, picks = self._picks_from_payload(spread, raw_picks)
        fq, wants_clarifier = parse_followup_input(followup_question)
        if not fq:
            raise ValueError("请输入你想追问的问题")
        history_list = history if isinstance(history, list) else []
        if len(history_list) >= fu_max:
            raise RuntimeError(f"本次预览追问已达上限（{fu_max}/{fu_max} 轮）")

        clarifier_eff = None
        clarifier_just_drawn = False
        if isinstance(clarifier, dict) and clarifier.get("id") in _CARDS_BY_ID:
            c_card = _CARDS_BY_ID[clarifier["id"]]
            c_up = bool(clarifier.get("upright", True))
            c_side = c_card.get("up" if c_up else "down", {})
            clarifier_eff = {
                "id": c_card["id"],
                "cn": c_card["cn"],
                "en": c_card.get("en", ""),
                "suit": c_card.get("suit", ""),
                "num": str(c_card.get("num", "")),
                "upright": c_up,
                "keywords": list(c_side.get("keywords", [])),
                "what": str(c_side.get("what", "")),
                "advice": str(c_side.get("how", "") or c_side.get("turn", "")),
                "energy": str(c_side.get("energy", "")),
            }
        elif fu_clar and (draw_clarifier or wants_clarifier):
            used_ids = {p["card"]["id"] for p in picks}
            clarifier_eff = draw_clarifier_card(used_ids, random.Random())
            clarifier_just_drawn = True

        cards_lines = [
            f"{idx}. {positions[idx - 1]}：{p['card']['cn']}（{'正位' if p['upright'] else '逆位'}）"
            for idx, p in enumerate(picks, 1)
        ]
        hist_chunks = []
        for idx, item in enumerate(history_list[-2:], max(1, len(history_list) - 1)):
            if not isinstance(item, dict):
                continue
            q = str(item.get("question", "") or "").strip()[:60]
            a = str(item.get("answer", "") or "").strip().replace("\n", " ")[:90]
            if q and a:
                hist_chunks.append(f"第{idx}轮问：{q}\n第{idx}轮答：{a}")

        budget = self.interpreter.new_budget()
        budget.open_stage("追问解读", fu_budget)
        answer = await self.interpreter.followup(
            umo=None,
            formation=spread,
            cards_text="\n".join(cards_lines),
            original_question=str(question or "").strip()[:200],
            summary=str(summary or "").strip()[:260],
            history_text="\n".join(hist_chunks),
            followup_question=fq,
            clarifier=clarifier_eff,
            persona_eff=resolve_persona(self.settings.ai.persona),
            budget=budget,
        )
        if not answer:
            return None
        turn = len(history_list) + 1
        pick_items = [
            {"id": p["card"]["id"], "cn": p["card"]["cn"],
             "upright": bool(p["upright"]), "position": positions[i]}
            for i, p in enumerate(picks)
        ]
        return {
            "text": answer,
            "turn": turn,
            "max_turns": fu_max,
            "remaining_turns": max(0, fu_max - turn),
            "clarifier": clarifier_eff,
            "clarifier_just_drawn": clarifier_just_drawn,
            "suggested": build_suggested_prompts(
                spread, pick_items, clarifier_available=(fu_clar and clarifier_eff is None)),
        }

    def _thumb_key(self, card_id: str, upright: bool, width: int) -> tuple:
        is_back = card_id == _CARD_BACK_ID
        if not is_back and card_id not in _CARDS_BY_ID:
            raise FileNotFoundError(f"没有这张牌: {card_id!r}")
        if is_back:
            upright = True  # 牌背不随正逆位旋转
        width = max(60, min(int(width or 180), _MAX_WIDTH))
        return card_id, bool(upright), width

    def _thumb_cached(self, key: tuple) -> dict | None:
        with self._thumbs_lock:
            return self._thumbs.get(key)

    def card_image(self, card_id: str, upright: bool = True, width: int = 180) -> dict:
        """牌面缩略图（WebP base64）；同一尺寸只编码一次。`__back__` 返回牌背。

        同步实现供直接调用与测试；HTTP 入口走 card_image_async（线程池 + 同键去重）。
        """
        key = self._thumb_key(card_id, upright, width)
        cached = self._thumb_cached(key)
        if cached is not None:
            return cached
        path = card_back_path() if key[0] == _CARD_BACK_ID else asset_path_by_id(key[0])
        with Image.open(path) as src:
            has_alpha = src.mode in ("RGBA", "LA") or (
                src.mode == "P" and "transparency" in src.info
            )
            img = src.convert("RGBA" if has_alpha else "RGB")
        if not key[1]:
            img = img.rotate(180)
        width = key[2]
        height = max(1, round(img.height * width / img.width))
        img = img.resize((width, height), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "WEBP", quality=82, method=4)
        payload = {
            "mime": "image/webp",
            "width": img.width,
            "height": img.height,
            # 别叫 data：bridge 会把响应里顶层的 data 当成 {status, data} 包装拆掉
            "base64": base64.b64encode(buf.getvalue()).decode("ascii"),
        }
        with self._thumbs_lock:
            existing = self._thumbs.get(key)
            if existing is not None:
                return existing
            self._thumbs.set(key, payload)
        return payload

    async def card_image_async(self, card_id: str, upright: bool = True,
                               width: int = 180) -> dict:
        """HTTP 路径：解码/编码放线程池，同键并发只生成一次，不阻塞事件循环。"""
        key = self._thumb_key(card_id, upright, width)
        cached = self._thumb_cached(key)
        if cached is not None:
            return cached
        norm_upright, norm_width = key[1], key[2]
        return await self._thumb_flight.run(
            key,
            lambda: asyncio.to_thread(
                self.card_image, card_id, norm_upright, norm_width),
        )

    # ---- HTTP 入口（薄壳，参数解析只在这里） ----

    async def h_overview(self):
        return await self.overview()

    async def h_daily_list(self):
        return await self.daily_list()

    async def h_daily_detail(self):
        uid = str(query_params().get("uid", "") or "").strip()
        if not uid:
            return {"status": "error", "message": "缺少 uid"}, 400
        data = await self.daily_detail(uid)
        if data is None:
            return {"status": "error", "message": "没有这条记录"}, 404
        return data

    async def h_cards(self):
        return {"items": self.cards()}

    async def h_card_detail(self):
        card_id = str(query_params().get("id", "") or "").strip()
        try:
            return self.card_detail(card_id)
        except FileNotFoundError as e:
            return {"status": "error", "message": str(e)}, 404

    async def h_spreads(self):
        return {"items": self.spreads()}

    async def h_preview_draw(self):
        payload = await json_body(default={})
        payload = payload if isinstance(payload, dict) else {}
        spread = str(payload.get("spread", "") or "")
        try:
            return self.draw_preview(spread, payload.get("question", ""))
        except ValueError as e:
            return {"status": "error", "message": str(e)}, 400

    async def h_preview_interpret(self):
        payload = await json_body(default={})
        payload = payload if isinstance(payload, dict) else {}
        spread = str(payload.get("spread", "") or "")
        try:
            result = await self.interpret_preview(
                spread, payload.get("question", ""), payload.get("picks"))
        except RuntimeError as e:
            return {"status": "error", "message": str(e)}, 409
        except ValueError as e:
            return {"status": "error", "message": str(e)}, 400
        if result is None:
            return {"status": "error", "message": "AI 本次没有产出解读，可先看本地牌义"}, 502
        return result

    async def h_preview_followup(self):
        payload = await json_body(default={})
        payload = payload if isinstance(payload, dict) else {}
        spread = str(payload.get("spread", "") or "")
        try:
            result = await self.followup_preview(
                spread,
                payload.get("question", ""),
                payload.get("picks"),
                summary=str(payload.get("summary", "") or ""),
                followup_question=str(payload.get("followup_question", "") or ""),
                history=payload.get("history"),
                clarifier=payload.get("clarifier"),
                draw_clarifier=bool(payload.get("draw_clarifier", False)),
            )
        except RuntimeError as e:
            return {"status": "error", "message": str(e)}, 409
        except ValueError as e:
            return {"status": "error", "message": str(e)}, 400
        if result is None:
            return {"status": "error", "message": "本羽暂时没接上这次追问，本轮未计次，可稍后重试"}, 502
        return result

    async def h_card_image(self):
        params = query_params()
        card_id = str(params.get("id", "") or "").strip()
        upright = str(params.get("upright", "1")).strip().lower() not in ("0", "false")
        try:
            width = int(params.get("w", 180))
        except (TypeError, ValueError):
            width = 180
        try:
            return await self.card_image_async(card_id, upright, width)
        except FileNotFoundError as e:
            return {"status": "error", "message": str(e)}, 404
        except (OSError, ValueError) as e:
            log.warning(f"牌面图片读取失败（{card_id}）: {type(e).__name__}: {e}")
            return {"status": "error", "message": "牌面图片暂时无法读取"}, 500


def register_web_apis(context, container, version: str = "") -> bool:
    """装配处调用：把只读视图接口挂到宿主（宿主不支持时返回 False）。"""
    ui = WebUI(
        container.daily,
        container.settings,
        container.clock,
        version,
        interpreter=getattr(container, "interpreter", None),
    )
    return ui.register(context)
