"""占卜编排：抽牌 → 两段 AI → 渲染 → 交给 Presenter。

这一层只做阶段顺序与降级裁决，不碰框架对象：
- 入口给 ReadingRequest 与 ReadingContext（uid / umo / Messenger）；
- 服务返回一个 Reading，怎么发由 adapters/presenter.py 决定。

两条出口纪律原样保留：
- 装饰性产出失败不陪葬整卦（牌灵的话坏了退池内句，解读坏了退本地牌义）；
- 图片问题绝不带走消息（渲染失败/发送前核验失败都降级为无图）。

日期为什么只取一次见 docs/design-notes/date-context.md。
"""
import asyncio
import random
from dataclasses import dataclass

from ..ai.persona import resolve_persona
from ..ai.prompts import MEMORY_CONTEXT_MAX_CHARS
from ..core.draw import draw, render_detail
from ..core.log import log
from ..core.models import (
    KIND_DAILY,
    Interpretation,
    Pick,
    Reading,
    ReadingRequest,
)
from ..core.ports import (
    DailyPort,
    InterpreterPort,
    MemoryContextReader,
    Messenger,
    Rng,
)
from ..core.settings import Settings
from ..core.texts import RESULT_EPILOGUE, SHUFFLE_LINES


@dataclass(frozen=True)
class ReadingContext:
    """一次占卜的入口上下文：谁在问、从哪个会话来、结果往哪发。"""

    uid: str
    umo: str | None
    messenger: Messenger
    scope: str = "group"
    group_id: str = ""


@dataclass(frozen=True)
class PreparedReading:
    """抽牌结果：确定性抽牌已完成，后续 AI/渲染/发送只读它。

    today / date_text 是本次占卜的日期上下文，由 prepare 取一次后全程沿用：
    抽牌、两个缓存与海报都用同一个日期，请求跨过午夜也不会各算各的。
    """

    request: ReadingRequest
    uid: str
    formation: str
    positions: list[str]
    picks: list[Pick]
    is_daily: bool
    today: str
    date_text: str


class ReadingService:
    """三入口共用的占卜流水线。"""

    def __init__(self, *, settings: Settings, clock, daily: DailyPort,
                 interpreter: InterpreterPort, renderer,
                 rng: Rng | None = None,
                 memory_reader: MemoryContextReader | None = None,
                 soul_reader=None):
        self.settings = settings
        self.clock = clock
        self.daily = daily
        self.interpreter = interpreter
        self.renderer = renderer
        self.rng = rng
        self.memory_reader = memory_reader
        self.soul_reader = soul_reader

    async def prepare(self, request: ReadingRequest, uid: str) -> PreparedReading:
        """按意图抽牌：今日固定走缓存，其余自由随机。

        日期在这里取一次并随 PreparedReading 传下去：抽牌、牌灵缓存、解读缓存与
        海报共用同一个日期，避免请求恰好跨过午夜时牌面与日期各算各的。
        """
        today, date_text = self.clock.snapshot()
        if request.kind == KIND_DAILY and request.fixed_for_day:
            picked = await self.daily.pick_cached(uid, today)
            if picked:
                formation, positions, picks = picked
                return PreparedReading(request, uid, formation, list(positions),
                                       list(picks), True, today, date_text)
            log.warning("每日牌运不可用（无用户标识），回退自由随机")
        positions, picks = draw(request.spread, self.rng)
        return PreparedReading(request, uid, request.spread, positions, picks, False,
                               today, date_text)

    async def run(self, prepared: PreparedReading, ctx: ReadingContext, *,
                  question: str, fail_note: str = "",
                  empty_fallback: str = "（未提具体问题，请作一般运势解读）",
                  epilogue: bool = False) -> Reading:
        """执行一次占卜：洗牌提示 → 两段 AI → 海报/牌面图 → 发送前核验。"""
        positions, picks = prepared.positions, prepared.picks
        hint = self._shuffle_hint() if len(positions) > 1 else None
        preface = ""
        if hint and not await ctx.messenger.send_text(hint):
            preface = hint

        clean = (question or "").strip()
        persona_eff = resolve_persona(
            self.settings.ai.persona, seed=self._persona_seed(prepared.uid, prepared.today))
        budget = self.interpreter.new_budget()

        # ai.spirit_line=false：整段不生成、不发送，连池内签文也不取（省一次 AI 调用与一条前置行）。
        if prepared.is_daily and prepared.uid:
            interp_call = self.daily.interp_cached(
                ctx.umo, prepared.uid, prepared.formation, positions, picks, clean,
                persona_eff, budget, today=prepared.today)
        else:
            memory_text = None
            if (prepared.request.kind != KIND_DAILY
                    and self.settings.memory.context_enabled
                    and self.memory_reader is not None
                    and (ctx.scope == "private"
                         or (ctx.scope == "group"
                             and self.settings.memory.group_enabled))):
                memory_text = await self.memory_reader.load_context(
                    prepared.uid, ctx.scope, ctx.group_id)
            if (self.soul_reader is not None and ctx.scope == "private"
                    and self.settings.ai.enable_ai):
                try:
                    soul_hint = await self.soul_reader.load_hint(prepared.uid)
                except Exception:  # noqa: BLE001 - soul hint is optional
                    soul_hint = None
                if soul_hint:
                    soul_hint = str(soul_hint).strip()[:MEMORY_CONTEXT_MAX_CHARS]
                    if memory_text:
                        allowed = max(0, MEMORY_CONTEXT_MAX_CHARS - len(soul_hint) - 1)
                        memory_text = memory_text[:allowed].rstrip() or None
                    memory_text = f"{memory_text}\n{soul_hint}" if memory_text else soul_hint
            interp_call = self.interpret(
                ctx.umo, prepared.formation, positions, picks,
                clean or empty_fallback, persona_eff, budget,
                memory_context=memory_text)

        # 上下文读取之后再创建牌灵协程：读取期间取消/异常不会留下未 await 的协程。
        spirit_call = (self.daily.spirit_cached(ctx.umo, prepared.uid, picks, clean,
                                                persona_eff, budget,
                                                today=prepared.today)
                       if picks and self.settings.ai.spirit_line else None)

        # 单张抽牌没有前置洗牌提示，仅在 AI 耗时超过 4 秒时补一条轻提示；快速返回则自动取消。
        slow_hint_task: asyncio.Task | None = None
        if (len(positions) == 1 and self.settings.ai.enable_ai
                and self.settings.output.shuffle_lines):
            slow_hint_task = asyncio.create_task(self._send_slow_hint(ctx))

        try:
            if spirit_call is None:
                spirit, interpretation = "", await interp_call
            elif self.settings.ai.parallel_stages:
                # TaskGroup：任一段抛异常时兄弟任务会被取消，不会在后台继续烧 AI 预算
                async with asyncio.TaskGroup() as tg:
                    spirit_task = tg.create_task(spirit_call)
                    interp_task = tg.create_task(interp_call)
                spirit, interpretation = spirit_task.result(), interp_task.result()
            else:
                # 顺序执行：同一 Provider 上不会同时压两个请求（单槽本地模型/限流严格）
                try:
                    spirit = await spirit_call
                except BaseException:
                    interp_call.close()  # 未 await 的协程要关掉，别在日志里留 never awaited
                    raise
                interpretation = await interp_call
        finally:
            if slow_hint_task is not None and not slow_hint_task.done():
                slow_hint_task.cancel()
                try:
                    await slow_hint_task
                except asyncio.CancelledError:
                    pass

        if spirit:
            preface = f"{preface}\n{spirit}" if preface else spirit

        image = None
        if (prepared.is_daily and prepared.uid and picks
                and self.settings.output.daily_card
                and self.settings.output.send_mode != "text_only"):
            image = await self.renderer.daily_card(
                picks, prepared.uid, prepared.today, prepared.date_text,
                with_spirit=self.settings.ai.spirit_line)
        if not image:
            image = await self.renderer.card(prepared.formation, positions, picks)
        image = await self.renderer.ensure_image(
            image, prepared.formation, positions, picks)

        return Reading(
            request=prepared.request,
            uid=prepared.uid,
            formation=prepared.formation,
            positions=tuple(positions),
            picks=tuple(picks),
            spirit=preface,
            interpretation=interpretation,
            image=image,
            fail_note=fail_note,
            epilogue=random.choice(RESULT_EPILOGUE) if epilogue else "",
            spirit_line_present=bool(spirit),
            day_key=prepared.today,
            persona_eff=persona_eff,
        )

    async def interpret(self, umo: str | None, formation: str, positions: list[str],
                        picks: list[Pick], user_input: str,
                        persona_eff: str | None = None, budget=None,
                        memory_context: str | None = None) -> Interpretation | None:
        """AI 结构化解读：牌面详情在这里格式化，解释器保持对塔罗结构零依赖。"""
        detail = render_detail(formation, positions, picks, question=user_input)
        result = await self.interpreter.interpret(
            umo, formation, positions, picks, user_input, detail,
            persona_eff=persona_eff, budget=budget,
            memory_context=memory_context)
        return result if result is None or result.is_usable() else None

    async def _send_slow_hint(self, ctx: ReadingContext, delay: float = 4.0) -> None:
        """单抽 AI 解读超过 delay 秒仍未返回时，发一条轻量等待提示。"""
        await asyncio.sleep(delay)
        try:
            await ctx.messenger.send_text("本羽正在细看这张牌的纹路，稍等片刻……")
        except Exception:
            pass

    def _shuffle_hint(self) -> str | None:
        if not self.settings.output.shuffle_lines:
            return None
        return random.choice(SHUFFLE_LINES)

    def _persona_seed(self, uid: str, today: str) -> str | None:
        """random 人设按（用户, 日期）固定：同一天换主题也是同一副腔调。"""
        return f"{uid}|{today}" if uid else None
