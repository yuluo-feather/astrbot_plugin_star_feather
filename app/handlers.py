"""三个入口的编排：意图 → 限流 → 占卜服务 → 呈现。

命令入口与工具入口的差别只在收尾句出口：
- 命令入口由 Presenter 直发；
- 工具入口 Presenter 直发结果后，入口返回一个字符串给 Agent Loop 生成收尾。
"""

from ..ai.persona import error_text_for, fail_note_for
from ..core.dto import DeliveryCapabilities, IncomingEvent
from ..core.intent import build_request
from ..core.log import log
from ..core.models import KIND_HELP
from ..core.ports import ResultMessenger
from ..core.texts import (
    FAIL_NOTE_TOOL,
    HELP_TEXT,
    TOOL_EPILOGUE,
    TOOL_FAILED_SENT,
    TOOL_SEND_FAILED,
)
from ..services.followup import format_followup_reply, scope_key
from ..services.reading import ReadingContext

EMPTY_FALLBACK = "（未提具体问题，请作一般运势解读）"
def _exc_detail(exc: BaseException) -> str:
    """TaskGroup 的 ExceptionGroup 只给一句壳，日志里要展开到具体子异常。"""
    if isinstance(exc, BaseExceptionGroup):
        return " | ".join(f"{type(x).__name__}: {x}" for x in exc.exceptions)
    return f"{type(exc).__name__}: {exc}"


async def _publish_memory(container, reading, incoming, version: str,
                          messenger=None) -> None:
    """委托给 container.memory_feed（若测试替身未提供则静默跳过）。"""
    feed = getattr(container, "memory_feed", None)
    if feed is None:
        return
    await feed.publish_after_reading(reading, incoming, version, messenger)


def _remember_followup(container, reading, incoming, *, question: str,
                       source: str = "reading") -> None:
    """把成功送达的占卜登记进追问快照（测试替身无该服务时静默跳过）。"""
    svc = getattr(container, "followup", None)
    if svc is None:
        return
    persona_eff = getattr(reading, "persona_eff", None)
    if persona_eff is None:
        persona_cfg = getattr(getattr(container, "settings", None), "ai", None)
        persona_val = getattr(persona_cfg, "persona", None) if persona_cfg else None
        persona_eff = persona_val if persona_val and persona_val not in ("random", "off") else None
    svc.remember_reading(reading, incoming, question=question,
                         persona_eff=persona_eff, source=source)

def help_text(version: str) -> str:
    return f"🔮 星羽塔罗 {version}\n{HELP_TEXT}"


def _entry_persona(container) -> str | None:
    persona_cfg = getattr(getattr(container, "settings", None), "ai", None)
    val = getattr(persona_cfg, "persona", None) if persona_cfg else None
    return val if val in ("tsundere", "gentle", "mystic") else None


async def command_entry(container, incoming: IncomingEvent,
                        caps: DeliveryCapabilities, messenger: ResultMessenger,
                        text: str, *, version: str, err_tpl: str = "",
                        intent_kind: str = "auto", fail_note: str = "",
                        empty_fallback: str = EMPTY_FALLBACK) -> None:
    """命令入口公共流程（/占卜、/单抽、/今日牌运 共用）。"""
    persona_eff = _entry_persona(container)
    err_kind = intent_kind if intent_kind in ("single", "daily") else "divine"
    eff_err = err_tpl or error_text_for(persona_eff, err_kind)
    eff_fail_note = fail_note or (fail_note_for(persona_eff) if err_kind == "divine" else "")
    try:
        request = build_request(
            intent_kind, text, daily_enabled=container.settings.output.daily_fixed)
        if request.kind == KIND_HELP:
            await messenger.send_text(help_text(version))
            return
        block = await container.gate.check(incoming, for_command=True)
        if block:
            # 拦截文案发不出去不阻塞返回，但至少留一条线索；tool_entry 那边会返回失败标记
            if not await messenger.send_text(block):
                log.warning(f"限流拦截文案发送失败: {block}")
            return
        uid = incoming.user_id
        prepared = await container.reading.prepare(request, uid)
        reading = await container.reading.run(
            prepared, ReadingContext(uid, incoming.conversation_id, messenger,
                                     getattr(incoming, "conversation_scope", "group"),
                                     getattr(incoming, "group_id", "")),
            question=request.question, fail_note=eff_fail_note,
            empty_fallback=empty_fallback, epilogue=True)
        delivered = await container.presenter.present(reading, messenger, caps)
        if delivered:
            _remember_followup(container, reading, incoming,
                               question=request.question, source=request.kind)
            await _publish_memory(container, reading, incoming, version, messenger)
    except Exception as e:
        log.error(f"命令占卜失败: {_exc_detail(e)}", exc_info=True)
        # 异常细节只进日志：err_tpl 是纯友好文案
        await messenger.send_text(eff_err)


async def tool_entry(container, incoming: IncomingEvent,
                     caps: DeliveryCapabilities, messenger: ResultMessenger,
                     formation: str = "", *, version: str) -> str:
    """自然语言入口：返回给 Agent Loop 的一句收尾引导。"""
    if not container.settings.tool.llm_enabled:
        if not await messenger.send_text(
                "星羽塔罗的自然语言占卜未开启～ 试试 /占卜 感情 这样的命令。"):
            return TOOL_SEND_FAILED
        return "已告知用户自然语言占卜未开启。请自然回应一句，不必再调用工具。"
    text = (incoming.message_text or "").strip()
    if not text:
        return ("工具收到空文本：用户没说占卜什么。请回一句，引导用户说出想占卜的内容"
                "（如感情、事业、学业、今日运势）。")
    # 整条业务流程一个异常出口：意图解析、限流与每日计数同样可能抛出未预期异常，
    # 漏到 Agent Loop 里用户就一句解释都收不到（命令入口从第一行就包在 try 里）。
    # 只 catch Exception：取消语义属于 BaseException，必须原样传出去。
    try:
        request = build_request(
            "auto", text, daily_enabled=container.settings.output.daily_fixed,
            source="tool", formation_hint=formation)
        if request.kind == KIND_HELP:
            # 帮助页有自己的失败语义：发送异常也只回 TOOL_SEND_FAILED，
            # 不能落进下面「占卜失败」的出口（用户问的是帮助，不是占卜）。
            try:
                sent = await messenger.send_text(help_text(version))
            except Exception as e:
                log.error(f"帮助页发送失败: {_exc_detail(e)}")
                sent = False
            if not sent:
                return TOOL_SEND_FAILED
            return "帮助页已发送。请自然回应一句，不必再调用工具。"
        remain = await container.gate.session_throttle(
            f"sf_tool_cd_{incoming.conversation_key}", container.settings.tool.llm_cooldown)
        if remain > 0:
            if not await messenger.send_text(
                    f"牌灵刚忙完一卦，让它歇 {remain} 秒，或者用 /占卜 再来一卦~"):
                return TOOL_SEND_FAILED
            return f"已提示用户节流中（剩 {remain} 秒）。请自然回应一句，不必再调用工具。"
        block = await container.gate.check(incoming, for_command=False)
        if block:
            if not await messenger.send_text(block):
                return TOOL_SEND_FAILED
            return "已提示用户今日次数限制。请自然回应一句，不必再调用工具。"
        # 收尾引导是固定字符串；固定收尾句由 Presenter 直发，模型只决定是否补充。
        note = TOOL_EPILOGUE
        uid = incoming.user_id
        prepared = await container.reading.prepare(request, uid)
        reading = await container.reading.run(
            prepared, ReadingContext(uid, incoming.conversation_id, messenger,
                                     getattr(incoming, "conversation_scope", "group"),
                                     getattr(incoming, "group_id", "")),
            question=request.question, fail_note=FAIL_NOTE_TOOL, epilogue=True)
        delivered = await container.presenter.present(reading, messenger, caps)
        if delivered:
            _remember_followup(container, reading, incoming,
                               question=request.question, source="tool")
            await _publish_memory(container, reading, incoming, version, messenger)
        return note if delivered else TOOL_SEND_FAILED
    except Exception as e:
        log.error(f"自然语言占卜失败: {_exc_detail(e)}")
        # 通知本身失败不能再往外抛：入口只返回字符串，抛出去又是漏给 Agent Loop
        try:
            sent = await messenger.send_text("这卦起得有点乱……牌灵需要缓缓，换个时候再来问。")
        except Exception as send_exc:
            log.error(f"占卜失败提示发送失败: {_exc_detail(send_exc)}")
            sent = False
        return TOOL_FAILED_SENT if sent else TOOL_SEND_FAILED


async def followup_entry(container, incoming: IncomingEvent,
                         messenger: ResultMessenger, text: str, *,
                         version: str = "") -> None:
    """/追问 入口：承接最近一次占卜快照（支持可选 补抽 指示牌）。"""
    svc = getattr(container, "followup", None)
    if svc is None:
        await messenger.send_text("追问功能暂时未就绪，请先用「/占卜」或「/单抽」。")
        return
    try:
        key = scope_key(
            incoming.user_id,
            getattr(incoming, "conversation_scope", "group"),
            getattr(incoming, "group_id", ""),
        )
        if not key:
            await messenger.send_text("当前群聊缺少可用的群标识，暂时无法使用追问；请私聊或在能识别群号的会话里再试。")
            return
        outcome = await svc.execute(key, text, umo=incoming.conversation_id)
        reply = format_followup_reply(outcome)
        try:
            sent = await messenger.send_text(reply)
        except Exception:
            if outcome.ok:
                svc.rollback_outcome(key, outcome)
            raise
        if outcome.ok and not sent:
            svc.rollback_outcome(key, outcome)
            log.warning("追问回答发送失败，已回滚本轮追问记录")
    except Exception as e:
        log.error(f"追问处理失败: {_exc_detail(e)}", exc_info=True)
        await messenger.send_text("这次追问断线了……本羽稍后再为你续上。")
