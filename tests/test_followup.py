"""追问服务单测：输入解析、快照 TTL/轮次、配置门控、补抽指示牌与建议追问。"""
import asyncio

from data.plugins.astrbot_plugin_star_feather.core.settings import parse
from data.plugins.astrbot_plugin_star_feather.core.tarot_data import TAROT_CARDS
from data.plugins.astrbot_plugin_star_feather.services.followup import (
    FollowupConfigView,
    FollowupService,
    FollowupStore,
    FollowupTurn,
    ReadingSnapshot,
    build_suggested_prompts,
    card_to_preview,
    draw_clarifier_card,
    followup_config_from,
    format_cards_text,
    format_followup_reply,
    format_history_brief,
    parse_followup_input,
    scope_key,
)

ALL_IDS = {card["id"] for card in TAROT_CARDS}
KEY = "g:1:u1"


class _Budget:
    def __init__(self):
        self.stages = []

    def open_stage(self, name, cap):
        self.stages.append((name, cap))


class _Interp:
    def __init__(self, answer="追问回答"):
        self.answer = answer
        self.calls = []

    def new_budget(self):
        return _Budget()

    async def followup(self, **kwargs):
        self.calls.append(kwargs)
        return self.answer


def _snapshot(key=KEY, formation="羽签"):
    return ReadingSnapshot(
        key=key, uid="u1", scope="group", group_id="1", formation=formation,
        picks=[{"id": "major_00", "cn": "愚者", "upright": True, "position": "你的当下"}],
        question="最近怎么样", summary="原解读摘要", persona_eff=None, day_key="",
    )


def _service(cfg=None, *, answer="追问回答", ttl=1800.0, max_turns=3, cooldown=0.0):
    now = [1000.0]
    store = FollowupStore(ttl=ttl, max_turns=max_turns, cooldown=cooldown,
                          clock=lambda: now[0])
    interp = _Interp(answer)
    svc = FollowupService(store=store, interpreter=interp, settings=parse(cfg))
    return svc, store, interp, now


def test_parse_followup_input_detects_clarifier_prefix():
    assert parse_followup_input("  补抽 我该先做什么？ ") == ("我该先做什么？", True)
    assert parse_followup_input("补抽一张指示牌：接下来呢") == ("接下来呢", True)
    assert parse_followup_input("clarify what next") == ("what next", True)
    assert parse_followup_input("补抽") == ("", True)
    assert parse_followup_input("普通追问") == ("普通追问", False)
    assert parse_followup_input("") == ("", False)


def test_scope_key_isolates_private_group_and_user():
    assert scope_key("u1", "private") == "p:u1"
    assert scope_key("u1", "group", "g1") == "g:g1:u1"
    assert scope_key("u1", "group", "") == ""
    assert scope_key("", "private") == ""
    assert scope_key("u1", "private") != scope_key("u1", "group", "g1")


def test_draw_clarifier_card_excludes_used_cards_and_returns_fields():
    used = {"major_00", "wands_01"}
    for _ in range(20):
        card = draw_clarifier_card(used)
        assert card["id"] in ALL_IDS and card["id"] not in used
        assert isinstance(card["upright"], bool)
        for field in ("cn", "suit", "num", "keywords", "what", "advice", "energy"):
            assert field in card


def test_build_suggested_prompts_respects_clarifier_availability():
    picks = [{"cn": "愚者", "upright": True}, {"cn": "星星", "upright": False}]
    with_clarifier = build_suggested_prompts("羽时三刻", picks, clarifier_available=True)
    without = build_suggested_prompts("羽时三刻", picks, clarifier_available=False)
    assert 0 < len(with_clarifier) <= 3
    assert 0 < len(without) <= 3
    assert any("补抽" in item for item in with_clarifier)
    assert all("补抽" not in item for item in without)
    assert any("羽时三刻" in item for item in without)
    assert any("星星" in item for item in with_clarifier)


def test_store_ttl_cooldown_and_turn_commit():
    now = [1000.0]
    store = FollowupStore(ttl=100.0, max_turns=2, cooldown=5.0, clock=lambda: now[0])
    # ttl 下限 60s：过小的值被抬到 60
    assert FollowupStore(ttl=10.0).ttl == 60.0
    store.record(_snapshot())
    snap = store.get_active(KEY)
    assert snap is not None and snap.turn_count == 0
    assert store.cooldown_remaining(KEY) == 0
    store.commit_turn(KEY, FollowupTurn(question="q1", answer="a1"))
    assert store.get_active(KEY).turn_count == 1
    assert store.cooldown_remaining(KEY) > 0
    now[0] += 6.0
    assert store.cooldown_remaining(KEY) == 0
    now[0] += 100.0
    assert store.get_active(KEY) is None
    assert store.commit_turn(KEY, FollowupTurn(question="q2", answer="a2")) is None


def test_store_re_record_resets_turns():
    store = FollowupStore(max_turns=3, cooldown=0)
    store.record(_snapshot())
    store.commit_turn(KEY, FollowupTurn(question="q1", answer="a1"))
    assert store.get_active(KEY).turn_count == 1
    store.record(_snapshot())
    fresh = store.get_active(KEY)
    assert fresh.turn_count == 0 and fresh.turns == []


def test_service_disabled_by_config_returns_disabled_without_ai_call():
    svc, store, interp, _ = _service({"followup": {"enabled": False}})
    store.record(_snapshot())
    out = asyncio.run(svc.execute(KEY, "继续问"))
    assert out.ok is False and out.status == "disabled"
    assert "关闭" in out.text
    assert interp.calls == []


def test_service_expired_message_uses_store_ttl():
    svc, store, _, now = _service(ttl=600.0)
    store.record(_snapshot())
    now[0] += 601.0
    out = asyncio.run(svc.execute(KEY, "继续问"))
    assert out.ok is False and out.status == "expired"
    assert "10 分钟" in out.text


def test_service_full_flow_clarifier_once_and_round_limit():
    svc, store, interp, _ = _service(max_turns=2)
    store.record(_snapshot())
    first = asyncio.run(svc.execute(KEY, "补抽 我该先做什么？"))
    assert first.ok is True and first.status == "ok" and first.turn == 1
    assert first.remaining_turns == 1
    assert first.clarifier_just_drawn is True
    clarifier = first.clarifier
    assert clarifier is not None and clarifier["id"] != "major_00"
    assert interp.calls[0]["followup_question"] == "我该先做什么？"
    assert interp.calls[0]["clarifier"]["id"] == clarifier["id"]
    assert format_followup_reply(first).count("补抽指示牌") >= 1

    second = asyncio.run(svc.execute(KEY, "补抽 再补一张"))
    assert second.ok is True and second.turn == 2
    assert second.clarifier_just_drawn is False
    assert second.clarifier["id"] == clarifier["id"]
    assert second.remaining_turns == 0
    assert "圆满收尾" in format_followup_reply(second)
    assert store.get_active(KEY).turn_count == 2

    third = asyncio.run(svc.execute(KEY, "还能再问吗"))
    assert third.ok is False and third.status == "limit"
    assert len(interp.calls) == 2


def test_service_allow_clarifier_off_skips_draw():
    svc, store, interp, _ = _service({"followup": {"allow_clarifier": False}})
    store.record(_snapshot())
    out = asyncio.run(svc.execute(KEY, "补抽 我该怎么做"))
    assert out.ok is True
    assert out.clarifier is None and out.clarifier_just_drawn is False
    assert interp.calls[0]["clarifier"] is None
    empty = asyncio.run(svc.execute(KEY, ""))
    assert empty.status == "empty" and "补抽" not in empty.text


def test_service_empty_question_and_ai_failure_do_not_consume_turns():
    svc, store, interp, _ = _service(answer="")
    store.record(_snapshot())
    empty = asyncio.run(svc.execute(KEY, ""))
    assert empty.ok is False and empty.status == "empty"
    assert "剩 3/3 轮" in empty.text
    failed = asyncio.run(svc.execute(KEY, "这个问题"))
    assert failed.ok is False and failed.status == "ai_failed"
    assert failed.text
    assert store.get_active(KEY).turn_count == 0


def test_service_cooldown_rejects_immediate_followup():
    svc, store, interp, now = _service(cooldown=5.0)
    store.record(_snapshot())
    assert asyncio.run(svc.execute(KEY, "第一问")).ok is True
    cooled = asyncio.run(svc.execute(KEY, "第二问"))
    assert cooled.ok is False and cooled.status == "cooldown"
    assert len(interp.calls) == 1
    now[0] += 6.0
    assert asyncio.run(svc.execute(KEY, "第二问")).ok is True


def test_format_helpers_share_chat_and_webui_shapes():
    picks = [{"cn": "愚者", "upright": True, "position": "你的当下"},
             {"id": "wands_01", "upright": False}]
    text = format_cards_text(picks)
    assert text == "1. 你的当下：愚者（正位）\n2. 第2张：wands_01（逆位）"
    turns = [
        FollowupTurn(question="q1", answer="a1"),
        {"question": "q2", "answer": "a2\nline"},
        FollowupTurn(question="q3", answer="a3"),
    ]
    brief = format_history_brief(turns, limit=2)
    assert "q1" not in brief
    assert "第2轮问：q2" in brief and "a2 line" in brief
    assert "第3轮问：q3" in brief
    assert format_history_brief(turns, limit=0) == ""
    card = {"id": "major_00", "cn": "愚者", "en": "The Fool", "suit": "major",
            "num": 0, "up": {"keywords": ["开始"], "what": "w", "how": "h"},
            "down": {"keywords": ["冲动"], "turn": "t", "energy": "e"}}
    preview = card_to_preview(card, False)
    assert preview["id"] == "major_00" and preview["upright"] is False
    assert preview["keywords"] == ["冲动"] and preview["advice"] == "t"


def test_followup_config_view_defaults_and_overrides():
    from types import SimpleNamespace
    view = followup_config_from(None)
    assert isinstance(view, FollowupConfigView)
    assert (view.enabled, view.webui_enabled, view.allow_clarifier) == (True, True, True)
    assert (view.ttl_minutes, view.max_turns, view.cooldown_seconds) == (30, 3, 5)
    assert view.budget_seconds == 20.0
    custom = followup_config_from(SimpleNamespace(followup=SimpleNamespace(
        enabled=False, webui_enabled=False, allow_clarifier=False,
        ttl_minutes=10, max_turns=2, cooldown_seconds=0, budget_seconds=15)))
    assert (custom.enabled, custom.webui_enabled, custom.allow_clarifier) == (False, False, False)
    assert (custom.ttl_minutes, custom.max_turns, custom.cooldown_seconds, custom.budget_seconds) == (10, 2, 0, 15.0)


def test_service_rejects_concurrent_followup_for_same_key():
    async def go():
        gate = asyncio.Event()

        class _SlowInterp(_Interp):
            async def followup(self, **kwargs):
                self.calls.append(kwargs)
                await gate.wait()
                return "第一轮回答"

        store = FollowupStore(ttl=1800, max_turns=3, cooldown=0.0, clock=lambda: 1000.0)
        interp = _SlowInterp()
        svc = FollowupService(store=store, interpreter=interp, settings=parse(None))
        store.record(_snapshot())
        first = asyncio.create_task(svc.execute(KEY, "第一问"))
        while not interp.calls:
            await asyncio.sleep(0)
        busy = await svc.execute(KEY, "第二问")
        assert busy.ok is False and busy.status == "busy"
        gate.set()
        done = await first
        assert done.ok is True and done.turn == 1
        assert store.get_active(KEY).turn_count == 1
        assert len(interp.calls) == 1

    asyncio.run(go())


def test_service_stale_snapshot_does_not_contaminate_new_reading():
    async def go():
        gate = asyncio.Event()

        class _SlowInterp(_Interp):
            async def followup(self, **kwargs):
                self.calls.append(kwargs)
                await gate.wait()
                return "旧牌局的回答"

        store = FollowupStore(ttl=1800, max_turns=3, cooldown=0.0, clock=lambda: 1000.0)
        interp = _SlowInterp()
        svc = FollowupService(store=store, interpreter=interp, settings=parse(None))
        store.record(_snapshot())
        pending = asyncio.create_task(svc.execute(KEY, "补抽 旧牌局的问题"))
        while not interp.calls:
            await asyncio.sleep(0)
        fresh = _snapshot(formation="羽时三刻")
        store.record(fresh)
        gate.set()
        out = await pending
        assert out.ok is False and out.status == "stale"
        current = store.get_active(KEY)
        assert current is fresh
        assert current.turn_count == 0 and current.turns == []
        assert current.clarifier is None
        assert current.question == "最近怎么样"

    asyncio.run(go())


def test_followup_entry_fails_closed_without_group_key():
    from types import SimpleNamespace

    from data.plugins.astrbot_plugin_star_feather.app import handlers

    class _Svc:
        async def execute(self, *args, **kwargs):
            raise AssertionError("缺少群键时不应调用追问服务")

    class _Messenger:
        def __init__(self):
            self.sent = []

        async def send_text(self, text):
            self.sent.append(text)
            return True

    container = SimpleNamespace(followup=_Svc())
    incoming = SimpleNamespace(user_id="u1", conversation_scope="group",
                               group_id="", conversation_id="umo")
    messenger = _Messenger()
    asyncio.run(handlers.followup_entry(container, incoming, messenger, "问题"))
    assert messenger.sent and "群标识" in messenger.sent[0]


def test_followup_send_failure_rolls_back_turn():
    from types import SimpleNamespace

    from data.plugins.astrbot_plugin_star_feather.app import handlers

    class _Messenger:
        def __init__(self, ok):
            self.ok = ok
            self.sent = []

        async def send_text(self, text):
            self.sent.append(text)
            return self.ok

    svc, store, interp, _ = _service()
    store.record(_snapshot(key="p:u1"))
    container = SimpleNamespace(followup=svc)
    incoming = SimpleNamespace(user_id="u1", conversation_scope="private",
                               group_id="", conversation_id="umo")

    failing = _Messenger(ok=False)
    asyncio.run(handlers.followup_entry(container, incoming, failing, "第一问"))
    assert failing.sent
    snap = store.get_active("p:u1")
    assert snap.turn_count == 0 and snap.turns == []
    assert snap.last_turn_at == 0.0
    assert snap.clarifier is None

    ok_messenger = _Messenger(ok=True)
    asyncio.run(handlers.followup_entry(container, incoming, ok_messenger, "第一问"))
    snap = store.get_active("p:u1")
    assert snap.turn_count == 1 and len(snap.turns) == 1
    assert len(interp.calls) == 2


def test_followup_send_exception_rolls_back_turn():
    from types import SimpleNamespace

    from data.plugins.astrbot_plugin_star_feather.app import handlers

    class _Messenger:
        def __init__(self):
            self.sent = []

        async def send_text(self, text):
            self.sent.append(text)
            if len(self.sent) == 1:
                raise RuntimeError("send failed")
            return True

    svc, store, _, _ = _service()
    store.record(_snapshot(key="p:u1"))
    container = SimpleNamespace(followup=svc)
    incoming = SimpleNamespace(user_id="u1", conversation_scope="private",
                               group_id="", conversation_id="umo")
    messenger = _Messenger()
    asyncio.run(handlers.followup_entry(container, incoming, messenger, "补抽 第一问"))
    snap = store.get_active("p:u1")
    assert snap.turn_count == 0 and snap.turns == []
    assert snap.clarifier is None
    assert len(messenger.sent) == 2


def test_followup_inflight_held_through_delivery():
    from types import SimpleNamespace

    from data.plugins.astrbot_plugin_star_feather.app import handlers

    async def go():
        gate = asyncio.Event()

        class _SlowMessenger:
            def __init__(self):
                self.sent = []

            async def send_text(self, text):
                self.sent.append(text)
                await gate.wait()
                return True

        class _QuickMessenger:
            def __init__(self):
                self.sent = []

            async def send_text(self, text):
                self.sent.append(text)
                return True

        svc, store, interp, _ = _service()
        store.record(_snapshot(key="p:u1"))
        container = SimpleNamespace(followup=svc)
        incoming = SimpleNamespace(user_id="u1", conversation_scope="private",
                                   group_id="", conversation_id="umo")
        slow = _SlowMessenger()
        first = asyncio.create_task(
            handlers.followup_entry(container, incoming, slow, "第一问"))
        while not slow.sent:
            await asyncio.sleep(0)
        quick = _QuickMessenger()
        await handlers.followup_entry(container, incoming, quick, "第二问")
        assert quick.sent and "上一句追问" in quick.sent[0]
        assert store.get_active("p:u1").turn_count == 1
        gate.set()
        await first
        snap = store.get_active("p:u1")
        assert snap.turn_count == 1 and len(snap.turns) == 1
        assert snap.turns[0].question == "第一问"
        assert len(interp.calls) == 1
        assert len(slow.sent) == 1

    asyncio.run(go())
