"""宿主适配层单测：Provider 网关把空响应当成空文本，不抛 AttributeError。"""
import asyncio
import types

from data.plugins.astrbot_plugin_star_feather.adapters import (
    star_feather_service as service_mod,
)
from data.plugins.astrbot_plugin_star_feather.adapters.llm import AstrBotProviderGateway
from data.plugins.astrbot_plugin_star_feather.adapters.soul_service import (
    ACQUIRE_TIMEOUT_SECONDS,
    CALL_TIMEOUT_SECONDS,
    SOUL_PLUGIN_ID,
    SOUL_SERVICE_ID,
    SoulServiceClient,
)
from data.plugins.astrbot_plugin_star_feather.adapters.star_feather_service import (
    StarFeatherServiceAdapter,
    provide_service,
)
from data.plugins.astrbot_plugin_star_feather.core.settings import parse
from data.plugins.astrbot_plugin_star_feather.core.tarot_data import TAROT_CARDS


class _Handle:
    def __init__(self, resp):
        self._resp = resp

    async def text_chat(self, **_kwargs):
        return self._resp


def _gateway():
    return AstrBotProviderGateway(types.SimpleNamespace())


def test_chat_treats_missing_response_as_empty_text():
    assert asyncio.run(_gateway().chat(_Handle(None), "prompt", "system")) == ""


def test_chat_treats_non_string_completion_as_empty_text():
    resp = types.SimpleNamespace(completion_text=None)
    assert asyncio.run(_gateway().chat(_Handle(resp), "prompt", "system")) == ""


# ---------- star-feather 插件服务（只读结构化抽牌） ----------

class _FakeReading:
    def __init__(self, formed=None, error=None):
        self.calls = []
        self.formed = formed
        self.error = error

    async def prepare(self, request, uid):
        self.calls.append((request, uid))
        if self.error:
            raise self.error
        if self.formed is not None:
            return self.formed(request, uid)
        from data.plugins.astrbot_plugin_star_feather.core.spreads import FORMATIONS
        positions = list(FORMATIONS[request.spread])
        picks = [
            {"card": TAROT_CARDS[i % len(TAROT_CARDS)], "upright": i != 1}
            for i in range(len(positions))
        ]
        return types.SimpleNamespace(
            request=request, uid=uid, formation=request.spread, positions=positions,
            picks=picks, is_daily=request.kind == "daily" and request.fixed_for_day,
            today="20261217", date_text="12月17日",
        )


class _HangingReading:
    async def prepare(self, request, uid):
        await asyncio.Event().wait()


class _FakeGate:
    def __init__(self, block=""):
        self.block = block
        self.checked = []

    async def check_daily(self, uid):
        self.checked.append(uid)
        return self.block or None


class _FakeRenderer:
    def __init__(self, card_img=None, daily_img=None):
        self.card_img, self.daily_img = card_img, daily_img
        self.cards, self.daily_cards = [], []
        self.with_spirit = None

    async def card(self, formation, positions, picks):
        self.cards.append((formation, positions, picks))
        return self.card_img

    async def daily_card(self, picks, uid, today, date_text, *, with_spirit=True):
        self.daily_cards.append((picks, uid, today, date_text))
        self.with_spirit = with_spirit
        return self.daily_img


def _adapter(settings=None, reading=None, renderer=None, gate=None):
    container = types.SimpleNamespace(
        settings=settings or parse({"output": {"send_mode": "plain", "daily_fixed": True,
                                               "daily_card": True}}),
        reading=reading or _FakeReading(),
        renderer=renderer or _FakeRenderer(),
        gate=gate or _FakeGate(),
    )
    return StarFeatherServiceAdapter(container, "0.14.0"), container


def test_star_feather_service_protocol_falls_back_on_legacy_hosts():
    import importlib
    import sys

    from data.plugins.astrbot_plugin_star_feather import (
        service_protocol as protocol_mod,
    )

    class Sample:
        pass

    original = sys.modules["astrbot.api.star"]
    missing = types.ModuleType("astrbot.api.star")
    falsy = types.ModuleType("astrbot.api.star")
    falsy.service_contract = None
    try:
        for fake in (missing, falsy):
            sys.modules["astrbot.api.star"] = fake
            reloaded = importlib.reload(protocol_mod)
            assert reloaded.service_contract is reloaded._fallback_service_contract
            assert reloaded.service_contract("star-feather")(Sample) is Sample
    finally:
        sys.modules["astrbot.api.star"] = original
        importlib.reload(protocol_mod)


def test_star_feather_service_state():
    adapter, _container = _adapter()
    state = asyncio.run(adapter.get_service_state())
    assert state["version"] == "0.14.0" and state["send_mode"] == "plain"
    assert state["daily_fixed"] is True and state["daily_card"] is True


def test_star_feather_service_prepare_reading_returns_structured_cards():
    renderer = _FakeRenderer(card_img="C:/tmp/cards.png")
    adapter, _container = _adapter(renderer=renderer)
    payload = asyncio.run(adapter.prepare_reading("aiocqhttp:1", "帮我算一卦 感情"))
    assert payload["ok"] is True and payload["kind"] == "spread"
    assert payload["formation"] == "恋羽十字"
    assert [c["position"] for c in payload["picks"]] == ["你", "对方", "关系现状", "未来走向"]
    first = payload["picks"][0]
    assert first["name"] == "愚者" and first["orientation"] == "正位"
    assert first["keywords"] and first["meaning"] and first["position_hint"]
    assert payload["picks"][1]["upright"] is False and payload["picks"][1]["orientation"] == "逆位"
    assert payload["image_path"] == "C:/tmp/cards.png"
    assert len(renderer.cards) == 1 and not renderer.daily_cards
    # with_image=False 不触碰渲染器
    renderer2 = _FakeRenderer(card_img="x")
    adapter2, _ = _adapter(renderer=renderer2)
    no_img = asyncio.run(adapter2.prepare_reading("aiocqhttp:1", "单抽", "single", with_image=False))
    assert no_img["image_path"] == "" and not renderer2.cards and not renderer2.daily_cards


def test_star_feather_service_daily_and_errors():
    daily_img = "C:/tmp/daily.png"
    renderer = _FakeRenderer(daily_img=daily_img)
    adapter, _container = _adapter(renderer=renderer)
    daily = asyncio.run(adapter.get_daily_fortune("aiocqhttp:1"))
    assert daily["ok"] is True and daily["is_daily"] is True and daily["fixed_for_day"] is True
    assert daily["image_path"] == daily_img
    assert renderer.with_spirit is False and len(renderer.daily_cards) == 1
    # daily_fixed 关闭：显式 daily 仍按 daily 意图出牌，但不再按日固定
    off_cfg = parse({"output": {"send_mode": "plain", "daily_fixed": False, "daily_card": True}})
    off_adapter, _ = _adapter(settings=off_cfg)
    daily_off = asyncio.run(off_adapter.get_daily_fortune("aiocqhttp:1"))
    assert daily_off["kind"] == "daily" and daily_off["fixed_for_day"] is False
    assert daily_off["is_daily"] is False
    # 每日卡渲染失败时回退普通牌面图
    renderer2 = _FakeRenderer(daily_img=None, card_img="C:/tmp/fallback.png")
    adapter2, _ = _adapter(renderer=renderer2)
    daily2 = asyncio.run(adapter2.get_daily_fortune("aiocqhttp:1"))
    assert daily2["image_path"] == "C:/tmp/fallback.png" and len(renderer2.cards) == 1
    # text_only 不渲染
    text_only_cfg = parse({"output": {"send_mode": "text_only", "daily_card": True}})
    adapter3, _ = _adapter(settings=text_only_cfg)
    assert asyncio.run(adapter3.get_daily_fortune("aiocqhttp:1"))["image_path"] == ""
    # 参数错误 / kind 非法 / help / 内部异常都返回 ok=False，不抛异常
    assert asyncio.run(adapter.prepare_reading("")) == {"ok": False, "error": "missing_user_key"}
    assert asyncio.run(adapter.prepare_reading("aiocqhttp:1", "算一卦", "bogus")) == {
        "ok": False, "error": "invalid_kind"}
    assert asyncio.run(adapter.prepare_reading("aiocqhttp:1", "帮助"))["error"] == "help_requested"
    bad_adapter, _ = _adapter(reading=_FakeReading(error=RuntimeError("boom")))
    assert asyncio.run(bad_adapter.prepare_reading("aiocqhttp:1", "算一卦"))["error"] == "internal_error"


def test_star_feather_service_daily_quota_and_timeout(monkeypatch):
    # 每日配额：被拦截时不触碰抽牌，配额判定键与命令/工具入口共用 user_key
    gate = _FakeGate(block="今天已经问过牌灵 1 次啦~")
    reading = _FakeReading()
    adapter, _ = _adapter(reading=reading, gate=gate)
    blocked = asyncio.run(adapter.prepare_reading("aiocqhttp:1", "算一卦"))
    assert blocked == {"ok": False, "error": "daily_limit_reached"}
    assert gate.checked == ["aiocqhttp:1"] and not reading.calls
    # 存储挂起：准备阶段有界超时，返回明确错误而不是无限等待
    monkeypatch.setattr(service_mod, "SERVICE_PREPARE_TIMEOUT_SECONDS", 0.01)
    timeout_adapter, _ = _adapter(reading=_HangingReading())
    timed = asyncio.run(timeout_adapter.prepare_reading("aiocqhttp:1", "算一卦"))
    assert timed == {"ok": False, "error": "timeout"}


def test_star_feather_service_provide_registers_contract():
    adapter, container = _adapter()

    class Registry:
        def __init__(self):
            self.registrations = []

        def provide(self, *items):
            self.registrations.extend(items)

    registry = Registry()
    context = types.SimpleNamespace(service=registry)
    assert provide_service(context, container, "0.14.0") is True
    assert len(registry.registrations) == 1
    contract, impl = registry.registrations[0]
    assert contract.__name__ == "StarFeatherService"
    assert isinstance(impl, StarFeatherServiceAdapter)
    # 旧宿主没有 service 注册表：静默返回 False
    assert provide_service(types.SimpleNamespace(), container, "0.14.0") is False


def test_star_feather_service_provide_logs_registry_failure(caplog):
    class BrokenRegistry:
        def provide(self, *items):
            raise RuntimeError("registry down")

    adapter, container = _adapter()
    context = types.SimpleNamespace(service=BrokenRegistry())
    with caplog.at_level("WARNING"):
        assert provide_service(context, container, "0.14.0") is False
    assert "star-feather 插件服务注册失败" in caplog.text


# ---------- 羽之魂只读状态快照客户端 ----------

class _SoulHandle:
    def __init__(self, payload=None, *, error=None, delay=0.0):
        self.payload = payload
        self.error = error
        self.delay = delay
        self.calls = []

    async def get_snapshot(self, key, allow_sensitive=True):
        self.calls.append((key, allow_sensitive))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.payload


class _SoulRegistry:
    def __init__(self, handle=None, *, probe=True, probe_error=None, require_error=None):
        self.handle = handle
        self.probe_result = probe
        self.probe_error = probe_error
        self.require_error = require_error
        self.probe_calls = []
        self.require_calls = []

    def probe(self, plugin_id, service_id):
        self.probe_calls.append((plugin_id, service_id))
        if self.probe_error:
            raise self.probe_error
        return self.probe_result

    async def require(self, plugin_id, service_id, timeout=None):
        self.require_calls.append((plugin_id, service_id, timeout))
        if self.require_error:
            raise self.require_error
        return self.handle


def test_soul_client_formats_snapshot_without_sensitive_fields():
    handle = _SoulHandle({"ok": True, "snapshot": {
        "mood": "平静", "slot": "夜晚", "relationship_stage": "熟悉"}})
    registry = _SoulRegistry(handle)
    client = SoulServiceClient(types.SimpleNamespace(service=registry))
    assert client.probe() is True
    hint = asyncio.run(client.load_hint("aiocqhttp:1"))
    assert hint == "牌灵状态参考（仅润色口吻）：当前心情：平静；当前时段：夜晚；关系阶段：熟悉"
    assert registry.probe_calls == [(SOUL_PLUGIN_ID, SOUL_SERVICE_ID)] * 2
    assert registry.require_calls == [(SOUL_PLUGIN_ID, SOUL_SERVICE_ID, ACQUIRE_TIMEOUT_SECONDS)]
    assert handle.calls == [("aiocqhttp:1", False)]
    assert ACQUIRE_TIMEOUT_SECONDS == 0.0 and CALL_TIMEOUT_SECONDS == 1.5


def test_soul_client_alt_keys_and_empty_payloads():
    handle = _SoulHandle({"ok": True, "snapshot": {"time_slot": "清晨", "stage": "初识"}})
    client = SoulServiceClient(types.SimpleNamespace(service=_SoulRegistry(handle)))
    assert asyncio.run(client.load_hint("u1")) == (
        "牌灵状态参考（仅润色口吻）：当前时段：清晨；关系阶段：初识")
    for payload in ({"ok": False, "snapshot": {"mood": "平静"}},
                    {"ok": True, "snapshot": {}},
                    {"ok": True, "snapshot": "bad"},
                    None,
                    {"ok": True, "snapshot": {"mood": "  ", "slot": ""}}):
        client2 = SoulServiceClient(types.SimpleNamespace(
            service=_SoulRegistry(_SoulHandle(payload))))
        assert asyncio.run(client2.load_hint("u1")) is None


def test_soul_client_folds_errors_and_skips_empty_key():
    # 老宿主没有 service 注册表 / probe 不可用
    assert asyncio.run(SoulServiceClient(types.SimpleNamespace()).load_hint("u1")) is None
    # 空用户键：不探测
    registry = _SoulRegistry(_SoulHandle({"ok": True, "snapshot": {"mood": "平静"}}))
    client = SoulServiceClient(types.SimpleNamespace(service=registry))
    assert asyncio.run(client.load_hint("")) is None
    assert registry.probe_calls == []
    # probe 抛异常 / require 抛异常 / get_snapshot 抛异常 / 超时：全部静默 None
    for registry in (
        _SoulRegistry(probe_error=RuntimeError("probe")),
        _SoulRegistry(_SoulHandle({"ok": True}), require_error=RuntimeError("require")),
        _SoulRegistry(_SoulHandle(error=RuntimeError("snapshot"))),
    ):
        assert asyncio.run(SoulServiceClient(
            types.SimpleNamespace(service=registry)).load_hint("u1")) is None
    slow = SoulServiceClient(
        types.SimpleNamespace(service=_SoulRegistry(_SoulHandle(
            {"ok": True, "snapshot": {"mood": "平静"}}, delay=0.2))),
        call_timeout=0.01)
    assert asyncio.run(slow.load_hint("u1")) is None
    # probe 返回 False：不调用 require
    off = _SoulRegistry(_SoulHandle({"ok": True}), probe=False)
    assert asyncio.run(SoulServiceClient(types.SimpleNamespace(service=off)).load_hint("u1")) is None
    assert off.require_calls == []


def test_soul_client_warns_once_on_invalid_contract_response(caplog):
    for payload, expected in (
        ({"ok": False}, "未就绪"),
        ({"ok": True, "snapshot": "bad"}, "格式不符"),
        ("not-a-dict", "非对象"),
    ):
        client = SoulServiceClient(types.SimpleNamespace(
            service=_SoulRegistry(_SoulHandle(payload))))
        with caplog.at_level("WARNING"):
            assert asyncio.run(client.load_hint("u1")) is None
            assert asyncio.run(client.load_hint("u1")) is None
        messages = [record.getMessage() for record in caplog.records
                    if "羽之魂" in record.getMessage()]
        assert messages and expected in messages[0], messages
        assert "bad" not in "".join(messages)
        caplog.clear()
