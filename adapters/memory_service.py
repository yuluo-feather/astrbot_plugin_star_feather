"""羽忆插件间服务适配：feather-memory 客户端与双通道选择。

只有这一层碰 `ctx.service`；core / app 不 import astrbot，也不 import 羽忆模块。
任何服务失败都按「本次无羽忆」处理，绝不影响占卜主流程。
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any

from ..core.log import log
from ..core.memory_contracts import (
    MemoryContext,
    ReadingEvent,
    parse_service_context,
    parse_ts,
)
from .memory_feed import MemoryFeed, PublishOutcome

FEATHER_PLUGIN_ID = "羽落/feather_memory"
FEATHER_SERVICE_ID = "feather-memory"
ACQUIRE_TIMEOUT_SECONDS = 0.0  # probe 通过后立刻 require，不等待
CALL_TIMEOUT_SECONDS = 2.0     # 单次服务调用预算；超时按无记忆处理
_WARNED_MAX = 4096
_VALID_SCOPES = ("private", "group")
_VALID_KINDS = ("spread", "single", "daily")


def _now() -> datetime:
    return datetime.now(timezone.utc)


class MemoryServiceClient:
    """feather-memory 服务客户端：探测 / 四方法 / 返回校验 / 异常折叠。"""

    def __init__(self, context, version: str = "", *,
                 acquire_timeout: float = ACQUIRE_TIMEOUT_SECONDS,
                 call_timeout: float = CALL_TIMEOUT_SECONDS):
        self.context = context
        self.version = str(version)
        self.acquire_timeout = float(acquire_timeout)
        self.call_timeout = float(call_timeout)
        self._warned: OrderedDict[str, None] = OrderedDict()

    # ---- 服务发现 -----------------------------------------------------

    def probe(self) -> bool:
        """当前是否有可用的 feather-memory 服务；旧宿主没有 ctx.service 即 False。"""
        registry = getattr(self.context, "service", None)
        if registry is None:
            return False
        probe = getattr(registry, "probe", None)
        if probe is None:
            return False
        try:
            return bool(probe(FEATHER_PLUGIN_ID, FEATHER_SERVICE_ID))
        except Exception as exc:
            self._warn_once("probe", f"羽忆服务探测失败（按无记忆处理）: {exc}")
            return False

    async def _handle(self) -> Any | None:
        registry = getattr(self.context, "service", None)
        require = getattr(registry, "require", None)
        if registry is None or require is None:
            return None
        try:
            async with asyncio.timeout(self.acquire_timeout + 0.1):
                return await require(
                    FEATHER_PLUGIN_ID, FEATHER_SERVICE_ID,
                    timeout=self.acquire_timeout)
        except Exception as exc:
            self._warn_once("require", f"羽忆服务不可用（按无记忆处理）: {exc}")
            return None

    async def _call(self, method_name: str, *args, **kwargs) -> Any | None:
        if not self.probe():
            return None
        handle = await self._handle()
        if handle is None:
            return None
        method = getattr(handle, method_name, None)
        if method is None:
            self._warn_once(
                method_name, f"羽忆服务缺少方法 {method_name}（按无记忆处理）")
            return None
        try:
            async with asyncio.timeout(self.call_timeout):
                return await method(*args, **kwargs)
        except Exception as exc:
            self._warn_once(
                method_name,
                f"羽忆服务 {method_name} 调用失败（按无记忆处理）: {exc}")
            return None

    # ---- 四个契约方法 -------------------------------------------------

    async def get_service_state(self) -> dict | None:
        payload = await self._call("get_service_state")
        if not isinstance(payload, dict):
            self._invalid("get_service_state", payload)
            return None
        version = payload.get("version")
        if not isinstance(version, str):
            self._invalid("get_service_state", payload)
            return None
        result: dict[str, Any] = {"version": version}
        for key in ("auto_enroll", "group_enabled", "daily_tag_enabled"):
            value = payload.get(key)
            if not isinstance(value, bool):
                self._invalid("get_service_state", payload)
                return None
            result[key] = value
        return result

    async def get_user_state(self, user_key: str,
                             conversation_scope: str = "private",
                             group_id: str | None = None) -> dict | None:
        scope = str(conversation_scope)
        if scope not in _VALID_SCOPES:
            return None
        if scope == "group":
            if not isinstance(group_id, str) or not group_id.strip():
                return None
        else:
            group_id = None
        payload = await self._call(
            "get_user_state", str(user_key), scope, group_id=group_id)
        if not isinstance(payload, dict):
            self._invalid("get_user_state", payload)
            return None
        result: dict[str, Any] = {}
        for key in ("registered", "enabled", "auto_history", "store_topic"):
            value = payload.get(key)
            if not isinstance(value, bool):
                self._invalid("get_user_state", payload)
                return None
            result[key] = value
        cutoff = payload.get("context_valid_after")
        if cutoff is not None and not isinstance(cutoff, str):
            self._invalid("get_user_state", payload)
            return None
        got_scope = payload.get("scope")
        if got_scope not in _VALID_SCOPES or got_scope != scope:
            self._invalid("get_user_state", payload)
            return None
        result["context_valid_after"] = cutoff
        result["scope"] = got_scope
        return result

    async def submit_reading(self, user_key: str, event: dict,
                             enrollment_notified: bool) -> dict | None:
        if not isinstance(event, dict):
            return None
        scope = event.get("conversation_scope")
        if scope not in _VALID_SCOPES:
            return None
        if scope == "group" and not str(event.get("group_id") or "").strip():
            return None
        kind = event.get("kind")
        if kind not in _VALID_KINDS:
            return None
        for key in ("event_id", "created_at", "platform_id", "user_key",
                    "spread", "cards"):
            if key not in event:
                return None
        if not isinstance(event.get("cards"), list):
            return None
        if kind == "daily":
            if (not str(event.get("day_key") or "").strip()
                    or not str(event.get("expires_at") or "").strip()):
                return None
        payload = await self._call(
            "submit_reading", str(user_key), dict(event),
            bool(enrollment_notified))
        if not isinstance(payload, dict):
            self._invalid("submit_reading", payload)
            return None
        published = payload.get("published")
        notice_needed = payload.get("notice_needed")
        reason = payload.get("reason")
        if (not isinstance(published, bool) or not isinstance(notice_needed, bool)
                or not isinstance(reason, str)):
            self._invalid("submit_reading", payload)
            return None
        return {
            "published": published,
            "notice_needed": notice_needed,
            "reason": reason,
        }

    async def read_context(self, user_key: str,
                           conversation_scope: str = "private",
                           group_id: str | None = None) -> MemoryContext | None:
        scope = str(conversation_scope)
        if scope not in _VALID_SCOPES:
            return None
        if scope == "group":
            if not isinstance(group_id, str) or not group_id.strip():
                return None
        else:
            group_id = None
        payload = await self._call(
            "read_context", str(user_key), scope, group_id=group_id)
        if payload is None:
            return None
        context = parse_service_context(payload, scope)
        if context is None:
            self._invalid("read_context", payload)
            return None
        if not context.is_usable(_now(), scope):
            return None
        # 防御性复核：服务端已完成授权/清空校验；星羽仍按与文件契约同一口径
        # 拒绝早于或等于 context_valid_after 的旧 context，避免清空后残留被注入。
        state = await self.get_user_state(user_key, scope, group_id)
        if state is None:
            return None
        cutoff = state.get("context_valid_after")
        if isinstance(cutoff, str) and cutoff.strip():
            try:
                if parse_ts(context.generated_at) <= parse_ts(cutoff):
                    return None
            except (TypeError, ValueError):
                return None
        return context

    # ---- 内部 ---------------------------------------------------------

    def _invalid(self, method_name: str, payload: object) -> None:
        self._warn_once(
            f"{method_name}:invalid",
            f"羽忆服务 {method_name} 返回字段不合法（按无记忆处理）: "
            f"{type(payload).__name__}")

    def _warn_once(self, key: str, message: str) -> None:
        if key in self._warned:
            self._warned.move_to_end(key)
            return
        self._warned[key] = None
        while len(self._warned) > _WARNED_MAX:
            self._warned.popitem(last=False)
        log.warning(message)


class MemoryChannels:
    """按 memory.transport 为每次 publish / load_context 选且只选一个通道。"""

    def __init__(self, feed: MemoryFeed, service: MemoryServiceClient | None,
                 transport: str = "auto"):
        self.feed = feed
        self.service = service
        self.transport = transport if transport in ("auto", "service", "file") else "auto"

    def sweep(self) -> None:
        self.feed.sweep()

    def service_available(self) -> bool:
        return self.service is not None and self.service.probe()

    async def publish(self, event) -> bool:
        return (await self.publish_event(event)).published

    async def publish_event(self, event, *,
                            enrollment_notified: bool = False) -> PublishOutcome:
        payload = self._payload(event)
        if payload is None:
            return PublishOutcome()
        use_service = self.transport == "service" or (
            self.transport == "auto" and self.service_available())
        if use_service:
            if self.service is None:
                return PublishOutcome()
            result = await self.service.submit_reading(
                str(payload.get("user_key", "")), payload,
                bool(enrollment_notified))
            return _outcome(result)
        if self.transport in ("auto", "file"):
            # 文件契约 v1 只兜底私聊 spread/single；群聊与每日永不回退旧文件。
            if payload.get("conversation_scope") != "private":
                return PublishOutcome()
            if payload.get("kind") not in ("spread", "single"):
                return PublishOutcome()
            feed_event = _event_object(payload) if isinstance(event, dict) else event
            if feed_event is None:
                return PublishOutcome()
            return await self.feed.publish_event(
                feed_event, enrollment_notified=enrollment_notified)
        return PublishOutcome()

    async def load_context(self, user_key: str, conversation_scope: str,
                           group_id: str | None = None) -> str | None:
        scope = str(conversation_scope)
        if scope not in _VALID_SCOPES:
            return None
        use_service = self.transport == "service" or (
            self.transport == "auto" and self.service_available())
        if use_service:
            if self.service is None:
                return None
            context = await self.service.read_context(user_key, scope, group_id)
            return context.text if context is not None else None
        if self.transport in ("auto", "file"):
            if scope != "private":
                return None
            return await self.feed.load_context(user_key, scope, group_id)
        return None

    @staticmethod
    def _payload(event) -> dict | None:
        if isinstance(event, dict):
            return dict(event)
        to_dict = getattr(event, "to_dict", None)
        if callable(to_dict):
            payload = to_dict()
            return payload if isinstance(payload, dict) else None
        return None


def _event_object(payload: dict) -> ReadingEvent | None:
    """把字典事件还原成文件契约认识的事件对象；字段缺失按无法投递处理。"""
    cards_raw = payload.get("cards")
    if not isinstance(cards_raw, list):
        return None
    try:
        cards = tuple(
            {"id": str(card.get("id", "")), "upright": bool(card.get("upright"))}
            for card in cards_raw if isinstance(card, dict))
        return ReadingEvent(
            event_id=str(payload["event_id"]),
            created_at=str(payload["created_at"]),
            source_version=str(payload.get("source_version", "")),
            platform_id=str(payload.get("platform_id", "")),
            user_key=str(payload["user_key"]),
            conversation_scope=str(payload.get("conversation_scope", "")),
            kind=str(payload.get("kind", "")),
            spread=str(payload.get("spread", "")),
            cards=cards,
            topic_key=str(payload.get("topic_key", "")),
            spirit_line_present=bool(payload.get("spirit_line_present", False)),
            group_id=str(payload.get("group_id", "")),
            day_key=str(payload.get("day_key", "")),
            expires_at=str(payload.get("expires_at", "")),
        )
    except (KeyError, TypeError, ValueError):
        return None


def _outcome(result: dict | None) -> PublishOutcome:
    if not result:
        return PublishOutcome()
    return PublishOutcome(
        published=bool(result.get("published")),
        notice_needed=bool(result.get("notice_needed")))
