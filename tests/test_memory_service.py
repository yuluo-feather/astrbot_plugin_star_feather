"""羽忆插件间服务与双通道：探测、四方法、异常降级、transport 三态、群聊/每日门控。

只碰内存里的假服务与临时目录；不启动 AstrBot，也不 import 羽忆模块。
"""
import asyncio
import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from data.plugins.astrbot_plugin_star_feather.adapters.clock import Clock
from data.plugins.astrbot_plugin_star_feather.adapters.event import (
    incoming_from_event,
    resolve_group_key,
)
from data.plugins.astrbot_plugin_star_feather.adapters.memory_feed import (
    MemoryFeed,
    PublishOutcome,
)
from data.plugins.astrbot_plugin_star_feather.adapters.memory_service import (
    FEATHER_PLUGIN_ID,
    FEATHER_SERVICE_ID,
    MemoryChannels,
    MemoryServiceClient,
)
from data.plugins.astrbot_plugin_star_feather.app import handlers
from data.plugins.astrbot_plugin_star_feather.app.handlers import _publish_memory
from data.plugins.astrbot_plugin_star_feather.core.intent import build_request
from data.plugins.astrbot_plugin_star_feather.core.memory_contracts import (
    parse_service_context,
)
from data.plugins.astrbot_plugin_star_feather.core.settings import (
    DEFAULT_MEMORY_TRANSPORT,
    MEMORY_TRANSPORTS,
    parse,
)
from data.plugins.astrbot_plugin_star_feather.core.texts import MEMORY_ENROLL_NOTICE
from data.plugins.astrbot_plugin_star_feather.services.reading import (
    ReadingContext,
    ReadingService,
)


def _iso(delta_days: float) -> str:
    return (datetime.datetime.now(datetime.timezone.utc)
            + datetime.timedelta(days=delta_days)).isoformat().replace("+00:00", "Z")


@pytest.fixture(autouse=True)
def _reset_notice_state():
    handlers._notice_sent.clear()
    handlers._notice_locks.clear()
    yield
    handlers._notice_sent.clear()
    handlers._notice_locks.clear()


class _Service:
    """假 feather-memory 提供方：四方法可逐项替换返回/异常并记录调用。"""

    def __init__(self):
        self.calls = []
        self.service_state = {
            "version": "0.2.0", "auto_enroll": True,
            "group_enabled": True, "daily_tag_enabled": True,
        }
        self.user_state = {
            "registered": True, "enabled": True, "auto_history": True,
            "store_topic": True, "context_valid_after": None, "scope": "private",
        }
        self.submit_result = {"published": True, "notice_needed": False, "reason": "ok"}
        self.context = {
            "text": "最近关注工作", "generated_at": _iso(0), "expires_at": _iso(1),
            "revision": 1, "scope": "private",
            "tags": [{
                "tag_key": "daily_fortune", "label": "今日牌运",
                "value": "羽签·星星 正位", "day_key": "20261217",
                "expires_at": _iso(1),
            }],
        }
        self.error = None

    def _maybe_raise(self, name, *args):
        self.calls.append((name, args))
        if self.error is not None:
            raise self.error if isinstance(self.error, BaseException) else RuntimeError(self.error)

    async def get_service_state(self):
        self._maybe_raise("get_service_state")
        return self.service_state

    async def get_user_state(self, user_key, conversation_scope="private", group_id=None):
        self._maybe_raise("get_user_state", user_key, conversation_scope, group_id)
        return self.user_state

    async def submit_reading(self, user_key, event, enrollment_notified):
        self._maybe_raise("submit_reading", user_key, event, enrollment_notified)
        return self.submit_result

    async def read_context(self, user_key, conversation_scope="private", group_id=None):
        self._maybe_raise("read_context", user_key, conversation_scope, group_id)
        return self.context


class _Registry:
    def __init__(self, handle=None, available=True):
        self.handle = handle
        self.available = available
        self.probed = []
        self.required = []

    def probe(self, plugin_id, service_id):
        self.probed.append((plugin_id, service_id))
        if isinstance(self.available, BaseException):
            raise self.available
        return self.available

    async def require(self, plugin_id, service_id, *, timeout=5):
        self.required.append((plugin_id, service_id, timeout))
        if not self.available:
            raise RuntimeError("Plugin service is unavailable")
        return self.handle


def _client(service=None, *, available=True):
    service = service or _Service()
    registry = _Registry(service, available=available)
    context = SimpleNamespace(service=registry)
    return MemoryServiceClient(context, "0.12.0"), service, registry


def _event(**over):
    data = {
        "event_id": "evt-1",
        "created_at": _iso(0),
        "source_version": "0.12.0",
        "platform_id": "aiocqhttp",
        "user_key": "aiocqhttp:1",
        "conversation_scope": "private",
        "kind": "spread",
        "spread": "羽签",
        "cards": [{"id": "swords_03", "upright": True}],
        "topic_key": "工作",
    }
    data.update(over)
    return data


# ---------- 探测与异常折叠 ----------
class TestDiscoveryAndFolding:
    def test_old_host_without_service_falls_back_silently(self):
        client = MemoryServiceClient(SimpleNamespace(), "0.12.0")
        assert client.probe() is False
        assert asyncio.run(client.get_service_state()) is None
        assert asyncio.run(client.read_context("aiocqhttp:1")) is None

    def test_probe_and_require_use_agreed_service_id(self):
        client, service, registry = _client()
        # 独立于生产常量写死宿主契约值，防止两边一起写错还通过
        assert FEATHER_PLUGIN_ID == "羽落/feather_memory"
        assert FEATHER_SERVICE_ID == "feather-memory"
        expected_id = ("羽落/feather_memory", "feather-memory")
        assert client.probe() is True
        assert registry.probed == [expected_id]

        async def run():
            assert await client.get_service_state() == service.service_state
            result = await client.read_context("aiocqhttp:1", "private")
            assert result is not None and result.text == "最近关注工作"

        asyncio.run(run())
        assert registry.required == [
            (expected_id[0], expected_id[1], 0.0),
            (expected_id[0], expected_id[1], 0.0),
            (expected_id[0], expected_id[1], 0.0),
        ]

    def test_probe_exception_is_folded(self):
        registry = _Registry(available=RuntimeError("probe boom"))
        client = MemoryServiceClient(SimpleNamespace(service=registry), "0.12.0")
        assert client.probe() is False

    def test_service_exception_folds_and_next_call_reprobes(self):
        client, service, registry = _client()
        service.error = RuntimeError("boom")
        assert asyncio.run(client.get_service_state()) is None
        assert asyncio.run(client.submit_reading("aiocqhttp:1", _event(), False)) is None
        assert len([c for c in service.calls if c[0] == "submit_reading"]) == 1
        service.error = None
        assert asyncio.run(client.submit_reading("aiocqhttp:1", _event(), False)) == {
            "published": True, "notice_needed": False, "reason": "ok"}
        assert len(registry.probed) >= 2

    def test_call_timeout_folds_to_none(self):
        client, service, _registry = _client()

        async def slow():
            await asyncio.sleep(0.05)
            return service.service_state

        service.get_service_state = slow
        client.call_timeout = 0.005
        assert asyncio.run(client.get_service_state()) is None


# ---------- 四方法字段校验 ----------
class TestMethodValidation:
    def test_get_service_state_validates_fields(self):
        client, service, _registry = _client()
        assert asyncio.run(client.get_service_state())["version"] == "0.2.0"
        service.service_state = {"version": "0.2.0", "auto_enroll": "yes",
                                 "group_enabled": True, "daily_tag_enabled": True}
        assert asyncio.run(client.get_service_state()) is None
        service.service_state = ["not", "a", "dict"]
        assert asyncio.run(client.get_service_state()) is None

    def test_get_user_state_private_and_group(self):
        client, service, _registry = _client()
        assert asyncio.run(client.get_user_state("aiocqhttp:1"))["scope"] == "private"
        service.user_state = dict(service.user_state, scope="group")
        result = asyncio.run(client.get_user_state(
            "aiocqhttp:1", "group", "aiocqhttp:123"))
        assert result["scope"] == "group"
        # 群聊必须有非空 group_key
        assert asyncio.run(client.get_user_state(
            "aiocqhttp:1", "group", None)) is None
        # scope 不匹配视为非法返回
        assert asyncio.run(client.get_user_state(
            "aiocqhttp:1", "private", None)) is None

    def test_submit_reading_validates_input_and_output(self):
        client, service, _registry = _client()
        assert asyncio.run(client.submit_reading("aiocqhttp:1", _event(), False))[
            "published"] is True
        # 群聊缺 group_id / daily 缺过期时间：星羽侧先拦下，不发起调用
        before = len(service.calls)
        assert asyncio.run(client.submit_reading(
            "aiocqhttp:1", _event(conversation_scope="group"), False)) is None
        assert asyncio.run(client.submit_reading(
            "aiocqhttp:1", _event(kind="daily"), False)) is None
        assert len(service.calls) == before
        # daily 带齐字段可提交
        daily = _event(kind="daily", day_key="20261217",
                       expires_at="2026-12-17T16:00:00Z", topic_key="")
        assert asyncio.run(client.submit_reading("aiocqhttp:1", daily, False))[
            "published"] is True
        service.submit_result = {"published": "yes", "notice_needed": False, "reason": ""}
        assert asyncio.run(client.submit_reading("aiocqhttp:1", _event(), False)) is None

    def test_read_context_validates_scope_payload_and_expiry(self):
        client, service, _registry = _client()
        context = asyncio.run(client.read_context("aiocqhttp:1", "private"))
        assert context is not None and context.text == "最近关注工作"
        assert context.tags and context.tags[0]["tag_key"] == "daily_fortune"
        assert ("read_context", ("aiocqhttp:1", "private", None)) in service.calls
        assert ("get_user_state", ("aiocqhttp:1", "private", None)) in service.calls

        # scope 与请求不一致返回 None
        assert asyncio.run(client.read_context("aiocqhttp:1", "group", "aiocqhttp:9")) is None

        service.user_state = dict(service.user_state, scope="group")
        service.context = dict(service.context, scope="group",
                               text="群里的共同主题")
        context = asyncio.run(client.read_context(
            "aiocqhttp:1", "group", "aiocqhttp:9"))
        assert context is not None and context.text == "群里的共同主题"
        assert context.is_usable(datetime.datetime.now(datetime.timezone.utc), "group")
        assert ("read_context", ("aiocqhttp:1", "group", "aiocqhttp:9")) in service.calls
        assert ("get_user_state", ("aiocqhttp:1", "group", "aiocqhttp:9")) in service.calls

        # 过期 / 非法 tags / 缺字段都按无记忆处理
        service.user_state = dict(service.user_state, scope="private")
        service.context = dict(service.context, scope="private", expires_at=_iso(-1))
        assert asyncio.run(client.read_context("aiocqhttp:1", "private")) is None
        service.context = dict(service.context, expires_at=_iso(1), tags="bad")
        assert asyncio.run(client.read_context("aiocqhttp:1", "private")) is None
        service.context = dict(service.context, tags=[1], text="x")
        assert asyncio.run(client.read_context("aiocqhttp:1", "private")) is None

    def test_read_context_rejects_stale_context_after_clear_cutoff(self):
        client, service, _registry = _client()
        context = asyncio.run(client.read_context("aiocqhttp:1", "private"))
        assert context is not None
        # generated_at <= context_valid_after 一律拒绝（关闭/清空后旧 context 不复活）
        service.user_state = dict(
            service.user_state, context_valid_after=context.generated_at)
        assert asyncio.run(client.read_context("aiocqhttp:1", "private")) is None
        service.user_state = dict(service.user_state, context_valid_after=_iso(-1))
        assert asyncio.run(client.read_context("aiocqhttp:1", "private")) is not None
        service.user_state = dict(
            service.user_state, context_valid_after="not-a-time")
        assert asyncio.run(client.read_context("aiocqhttp:1", "private")) is None

    def test_read_context_none_is_not_an_error(self):
        client, service, _registry = _client()
        service.context = None
        assert asyncio.run(client.read_context("aiocqhttp:1", "private")) is None


# ---------- 双通道选择 ----------
class _FeedSpy:
    def __init__(self, context_text="file-ctx"):
        self.publish_calls = []
        self.context_calls = []
        self.context_text = context_text

    async def publish_event(self, event, *, enrollment_notified=False):
        self.publish_calls.append((event, enrollment_notified))
        return PublishOutcome(published=True)

    async def load_context(self, user_key, conversation_scope, group_id=None):
        self.context_calls.append((user_key, conversation_scope, group_id))
        return self.context_text if conversation_scope == "private" else None

    def sweep(self):
        pass


def _channels(transport="auto", *, available=True, service=None):
    service = service or _Service()
    registry = _Registry(service, available=available)
    client = MemoryServiceClient(SimpleNamespace(service=registry), "0.12.0")
    feed = _FeedSpy()
    channels = MemoryChannels(feed, client, transport)
    return channels, feed, service


class TestTransportSelection:
    def test_auto_prefers_service_and_never_touches_file(self):
        channels, feed, service = _channels("auto", available=True)
        event = _event()
        assert asyncio.run(channels.publish_event(event)).published is True
        assert asyncio.run(channels.load_context("aiocqhttp:1", "private")) == "最近关注工作"
        assert feed.publish_calls == [] and feed.context_calls == []
        assert [c[0] for c in service.calls] == [
            "submit_reading", "read_context", "get_user_state"]

    def test_auto_falls_back_to_file_for_private_spread_and_single(self):
        channels, feed, _service = _channels("auto", available=False)
        for kind in ("spread", "single"):
            assert asyncio.run(channels.publish_event(_event(kind=kind))).published is True
        assert asyncio.run(channels.load_context("aiocqhttp:1", "private")) == "file-ctx"
        assert len(feed.publish_calls) == 2
        assert feed.context_calls == [("aiocqhttp:1", "private", None)]

    def test_file_fallback_converts_dict_event_before_feed(self):
        channels, feed, _service = _channels("auto", available=False)
        assert asyncio.run(channels.publish_event(_event())).published is True
        assert len(feed.publish_calls) == 1
        event_obj, _notified = feed.publish_calls[0]
        assert hasattr(event_obj, "to_dict")
        assert event_obj.event_id == "evt-1"
        assert event_obj.user_key == "aiocqhttp:1"
        assert event_obj.topic_key == "工作"

    def test_auto_unavailable_never_writes_group_or_daily_to_file(self):
        channels, feed, _service = _channels("auto", available=False)
        group_event = _event(conversation_scope="group", group_id="aiocqhttp:9")
        daily_event = _event(kind="daily", day_key="20261217",
                             expires_at="2026-12-17T16:00:00Z", topic_key="")
        assert asyncio.run(channels.publish_event(group_event)).published is False
        assert asyncio.run(channels.publish_event(daily_event)).published is False
        assert asyncio.run(channels.load_context(
            "aiocqhttp:1", "group", "aiocqhttp:9")) is None
        assert feed.publish_calls == [] and feed.context_calls == []

    def test_service_mode_never_falls_back_when_unavailable(self):
        channels, feed, _service = _channels("service", available=False)
        assert asyncio.run(channels.publish_event(_event())).published is False
        assert asyncio.run(channels.load_context("aiocqhttp:1", "private")) is None
        assert feed.publish_calls == [] and feed.context_calls == []

    def test_service_failure_during_call_does_not_duplicate_to_file(self):
        service = _Service()
        channels, feed, _ = _channels("auto", available=True, service=service)

        async def fail(*args, **kwargs):
            raise RuntimeError("unloaded mid-call")

        service.submit_reading = fail
        assert asyncio.run(channels.publish_event(_event())).published is False
        assert feed.publish_calls == []

    def test_file_mode_forces_file_even_when_service_available(self):
        channels, feed, service = _channels("file", available=True)
        assert asyncio.run(channels.publish_event(_event())).published is True
        assert asyncio.run(channels.load_context("aiocqhttp:1", "private")) == "file-ctx"
        assert service.calls == []
        assert len(feed.publish_calls) == 1 and len(feed.context_calls) == 1
        # 文件通道对群聊/每日同样不生效
        assert asyncio.run(channels.publish_event(
            _event(conversation_scope="group", group_id="aiocqhttp:9"))).published is False
        assert asyncio.run(channels.publish_event(
            _event(kind="daily", day_key="20261217",
                   expires_at="2026-12-17T16:00:00Z"))).published is False
        assert len(feed.publish_calls) == 1


# ---------- 处理器门控、事件字段与首次提示 ----------
class _RecordingMemory:
    def __init__(self, outcome=None):
        self.events = []
        self.notified = []
        self.outcome = outcome or PublishOutcome(published=True)

    async def publish_event(self, event, *, enrollment_notified=False):
        self.events.append(event)
        self.notified.append(enrollment_notified)
        return self.outcome

    async def publish(self, event):
        self.events.append(event)
        return True


class _KV:
    def __init__(self):
        self.data = {}

    async def get_kv_data(self, key, default=None):
        return self.data.get(key, default)

    async def put_kv_data(self, key, value):
        self.data[key] = value


class _Messenger:
    def __init__(self, ok=True):
        self.ok = ok
        self.sent = []

    async def send_text(self, text):
        self.sent.append(text)
        return self.ok


def _settings(**over):
    defaults = dict(feed_enabled=True, context_enabled=True, group_enabled=True,
                    daily_tag_enabled=True, transport="auto")
    defaults.update(over)
    return SimpleNamespace(**defaults)


def _container(memory, *, clock=None, kv=None, **over):
    return SimpleNamespace(settings=SimpleNamespace(memory=_settings(**over)),
                           memory=memory, clock=clock, kv=kv)


def _reading(kind="spread", day_key="", question="工作压力"):
    return SimpleNamespace(
        request=SimpleNamespace(kind=kind, question=question),
        formation="羽签",
        picks=({"card": {"id": "swords_03"}, "upright": True},),
        spirit="",
        spirit_line_present=False,
        day_key=day_key,
    )


def _incoming(scope="private", group_id=""):
    return SimpleNamespace(platform_id="aiocqhttp", user_id="aiocqhttp:1",
                           conversation_scope=scope, group_id=group_id)


def _clock_sh():
    tz = ZoneInfo("Asia/Shanghai")
    return Clock(tz, now_fn=lambda: datetime.datetime(2026, 12, 17, 23, 30, tzinfo=tz))


class TestPublishGates:
    def test_private_and_group_and_daily_events_carry_required_fields(self):
        memory = _RecordingMemory()
        clock = _clock_sh()
        container = _container(memory, clock=clock)

        asyncio.run(_publish_memory(
            container, _reading(), _incoming(), "0.12.0"))
        private = memory.events[0]
        assert private.conversation_scope == "private"
        assert "group_id" not in private.to_dict()
        assert private.topic_key == "工作"

        asyncio.run(_publish_memory(
            container, _reading(), _incoming("group", "aiocqhttp:98765"), "0.12.0"))
        group = memory.events[1]
        assert group.conversation_scope == "group"
        assert group.to_dict()["group_id"] == "aiocqhttp:98765"
        assert group.topic_key == "工作"
        assert memory.notified == [False, True]

        asyncio.run(_publish_memory(
            container, _reading(kind="daily", day_key="20261217"), _incoming(), "0.12.0"))
        daily = memory.events[2]
        assert daily.kind == "daily"
        assert daily.topic_key == ""
        assert daily.day_key == "20261217"
        assert daily.expires_at == "2026-12-17T16:00:00Z"
        payload = daily.to_dict()
        assert payload["day_key"] == "20261217"
        assert payload["expires_at"] == "2026-12-17T16:00:00Z"
        assert "group_id" not in payload

    def test_group_and_daily_gates(self):
        memory = _RecordingMemory()
        clock = _clock_sh()
        asyncio.run(_publish_memory(
            _container(memory, clock=clock, group_enabled=False),
            _reading(), _incoming("group", "aiocqhttp:9"), "0.12.0"))
        # 缺 group_id 的群事件不投递（无法归属群作用域）
        asyncio.run(_publish_memory(
            _container(memory, clock=clock),
            _reading(), _incoming("group", ""), "0.12.0"))
        asyncio.run(_publish_memory(
            _container(memory, clock=clock, daily_tag_enabled=False),
            _reading(kind="daily", day_key="20261217"), _incoming(), "0.12.0"))
        asyncio.run(_publish_memory(
            _container(memory, clock=clock, feed_enabled=False),
            _reading(), _incoming(), "0.12.0"))
        asyncio.run(_publish_memory(
            _container(memory, clock=clock),
            _reading(kind="help"), _incoming(), "0.12.0"))
        assert memory.events == []

    def test_group_and_daily_never_send_enroll_notice(self):
        memory = _RecordingMemory(PublishOutcome(published=False, notice_needed=True))
        clock = _clock_sh()
        container = _container(memory, clock=clock, kv=_KV())
        messenger = _Messenger()

        asyncio.run(_publish_memory(
            container, _reading(), _incoming("group", "aiocqhttp:9"), "0.12.0", messenger))
        asyncio.run(_publish_memory(
            container, _reading(kind="daily", day_key="20261217"),
            _incoming(), "0.12.0", messenger))
        assert messenger.sent == []
        assert memory.notified == [True, False]

    def test_private_notice_sent_once_and_marked_after_success(self):
        memory = _RecordingMemory(PublishOutcome(published=False, notice_needed=True))
        kv = _KV()
        container = _container(memory, kv=kv)
        messenger = _Messenger(ok=True)
        asyncio.run(_publish_memory(
            container, _reading(), _incoming(), "0.12.0", messenger))
        assert messenger.sent == [MEMORY_ENROLL_NOTICE]
        assert kv.data["sf_memory_notice:aiocqhttp:1"] is True
        assert memory.notified == [False]

        # 提示成功后下一轮带 enrollment_notified=True；失败的那次不落账
        memory.outcome = PublishOutcome(published=True)
        again = _Messenger(ok=True)
        asyncio.run(_publish_memory(
            container, _reading(), _incoming(), "0.12.0", again))
        assert again.sent == []
        assert memory.notified == [False, True]

    def test_notice_send_failure_does_not_consume_marker(self):
        memory = _RecordingMemory(PublishOutcome(published=False, notice_needed=True))
        kv = _KV()
        container = _container(memory, kv=kv)
        messenger = _Messenger(ok=False)
        asyncio.run(_publish_memory(
            container, _reading(), _incoming(), "0.12.0", messenger))
        assert messenger.sent == [MEMORY_ENROLL_NOTICE]
        assert kv.data == {}
        assert memory.notified == [False]

    def test_daily_requires_clock_and_uses_reading_day_key(self):
        memory = _RecordingMemory()
        # 没有 clock 无法算次日 00:00 过期时间：不投递
        asyncio.run(_publish_memory(
            _container(memory), _reading(kind="daily", day_key="20261217"),
            _incoming(), "0.12.0"))
        assert memory.events == []
        # reading 带回准备时的日期键，即使投递时跨过午夜也用同一个 day_key
        clock = _clock_sh()
        asyncio.run(_publish_memory(
            _container(memory, clock=clock),
            _reading(kind="daily", day_key="20261216"), _incoming(), "0.12.0"))
        assert memory.events[0].day_key == "20261216"
        assert memory.events[0].expires_at == "2026-12-16T16:00:00Z"


# ---------- 时间边界与 scope 隔离 ----------
class TestDailyExpiryClock:
    def test_next_midnight_in_star_timezone_converted_to_utc(self):
        tz = ZoneInfo("Asia/Shanghai")
        at = Clock(tz, now_fn=lambda: datetime.datetime(2026, 12, 17, 23, 59, tzinfo=tz))
        assert at.today() == "20261217"
        assert at.day_expiry_utc() == "2026-12-17T16:00:00Z"
        assert at.day_expiry_utc("20261217") == "2026-12-17T16:00:00Z"

        after = Clock(tz, now_fn=lambda: datetime.datetime(2026, 12, 18, 0, 0, tzinfo=tz))
        assert after.today() == "20261218"
        assert after.day_expiry_utc() == "2026-12-18T16:00:00Z"
        # 昨天标签的过期时间已过
        assert after.day_expiry_utc("20261217") <= after.now().astimezone(
            datetime.timezone.utc).isoformat().replace("+00:00", "Z")

    def test_same_instant_across_timezones_does_not_drift(self):
        instant = datetime.datetime(2026, 12, 17, 23, 30, tzinfo=datetime.timezone.utc)
        utc_clock = Clock(ZoneInfo("UTC"), now_fn=lambda: instant)
        sh_clock = Clock(ZoneInfo("Asia/Shanghai"), now_fn=lambda: instant.astimezone(
            ZoneInfo("Asia/Shanghai")))
        assert utc_clock.today() == "20261217"
        assert utc_clock.day_expiry_utc() == "2026-12-18T00:00:00Z"
        assert sh_clock.today() == "20261218"
        assert sh_clock.day_expiry_utc() == "2026-12-18T16:00:00Z"


class TestScopeIsolation:
    def test_service_context_scope_must_match_request(self):
        payload = {
            "text": "群里话题", "generated_at": _iso(0), "expires_at": _iso(1),
            "revision": 1, "scope": "group", "tags": [],
        }
        context = parse_service_context(payload, "group")
        assert context is not None
        assert context.is_usable(datetime.datetime.now(datetime.timezone.utc), "group")
        assert not context.is_usable(
            datetime.datetime.now(datetime.timezone.utc), "private")
        assert parse_service_context(payload, "private") is None

    def test_group_key_resolution_escapes_platform_and_group_id(self):
        class _Evt:
            def __init__(self, private=False, group="123", platform="aiocqhttp"):
                self._private = private
                self._group = group
                self._platform = platform

            def is_private_chat(self):
                return self._private

            def get_platform_id(self):
                return self._platform

            def get_platform_name(self):
                return "aiocqhttp"

            def get_group_id(self):
                return self._group

            def get_sender_id(self):
                return "42"

            def unified_msg_origin(self):
                return "umo"

        assert resolve_group_key(_Evt()) == "aiocqhttp:123"
        assert resolve_group_key(_Evt(group="a:b%c")) == "aiocqhttp:a%3Ab%25c"
        assert resolve_group_key(_Evt(private=True)) == ""
        # 缺平台命名空间不退回裸群号：避免不同平台同群号共享作用域
        assert resolve_group_key(_Evt(platform="")) == ""
        incoming = incoming_from_event(_Evt())
        assert incoming.conversation_scope == "group"
        assert incoming.group_id == "aiocqhttp:123"
        incoming = incoming_from_event(_Evt(private=True))
        assert incoming.conversation_scope == "private"
        assert incoming.group_id == ""

    def test_file_feed_never_serves_group_context(self, tmp_path):
        feed = MemoryFeed("0.12.0", root=tmp_path)
        assert asyncio.run(feed.load_context("aiocqhttp:1", "group", "aiocqhttp:9")) is None

    def test_reading_service_group_reads_group_context_with_group_key(self):
        captured = {}

        class Daily:
            async def pick_cached(self, uid, today=None):
                return None

            async def spirit_cached(self, *args, **kwargs):
                return ""

            async def interp_cached(self, *args, **kwargs):
                return None

        class Interp:
            def new_budget(self):
                return None

            async def interpret(self, umo, formation, positions, picks, user_input,
                                detail, persona_eff=None, budget=None,
                                memory_context=None):
                captured["memory_context"] = memory_context
                from data.plugins.astrbot_plugin_star_feather.core.models import (
                    Interpretation,
                )
                return Interpretation(text="解读")

        class Reader:
            def __init__(self):
                self.calls = []

            async def load_context(self, uid, scope, group_id=None):
                self.calls.append((uid, scope, group_id))
                return "本群近期话题"

        class Renderer:
            async def card(self, *args, **kwargs):
                return None

            async def daily_card(self, *args, **kwargs):
                return None

            async def ensure_image(self, image, *args, **kwargs):
                return image

        class Messenger:
            async def send_text(self, text):
                return True

        reader = Reader()
        settings = parse({"memory": {"context_enabled": True}})
        svc = ReadingService(settings=settings, clock=Clock(), daily=Daily(),
                             interpreter=Interp(), renderer=Renderer(),
                             memory_reader=reader)
        prepared = asyncio.run(svc.prepare(build_request("auto", "问感情"), "aiocqhttp:1"))
        ctx = ReadingContext("aiocqhttp:1", "umo", Messenger(), scope="group",
                             group_id="aiocqhttp:98765")
        asyncio.run(svc.run(prepared, ctx, question="问感情"))
        assert reader.calls == [("aiocqhttp:1", "group", "aiocqhttp:98765")]
        assert captured["memory_context"] == "本群近期话题"
        assert prepared.today

        # group_enabled=false 是群聊记忆总开关：关闭后不读取群 context
        reader_off = Reader()
        settings_off = parse({
            "memory": {"context_enabled": True, "group_enabled": False}})
        svc_off = ReadingService(settings=settings_off, clock=Clock(), daily=Daily(),
                                 interpreter=Interp(), renderer=Renderer(),
                                 memory_reader=reader_off)
        prepared_off = asyncio.run(
            svc_off.prepare(build_request("auto", "问感情"), "aiocqhttp:1"))
        captured["memory_context"] = "unchanged"
        asyncio.run(svc_off.run(prepared_off, ctx, question="问感情"))
        assert reader_off.calls == []
        assert captured["memory_context"] is None

    def test_settings_memory_defaults_and_transport_validation(self):
        settings = parse(None)
        assert settings.memory.feed_enabled is True
        assert settings.memory.context_enabled is True
        assert settings.memory.group_enabled is True
        assert settings.memory.daily_tag_enabled is True
        assert settings.memory.transport == DEFAULT_MEMORY_TRANSPORT == "auto"
        assert MEMORY_TRANSPORTS == ("auto", "service", "file")
        for value in MEMORY_TRANSPORTS:
            assert parse({"memory": {"transport": value}}).memory.transport == value
        assert parse({"memory": {"transport": "weird"}}).memory.transport == "auto"

    def test_plugin_never_imports_feather_memory_module(self):
        root = Path(__file__).resolve().parent.parent
        skip = {"tests", "scripts", "tools", "__pycache__", ".git", ".ruff_cache",
                ".pytest_cache", ".mypy_cache"}
        hits = []
        for path in root.rglob("*.py"):
            if any(part in skip for part in path.relative_to(root).parts):
                continue
            text = path.read_text(encoding="utf-8")
            for needle in ("import feather_memory", "from feather_memory",
                           "astrbot_plugin_feather_memory"):
                if needle in text:
                    hits.append(f"{path.relative_to(root)}: {needle}")
        assert not hits, "星羽不 import 羽忆模块：" + "；".join(hits)
