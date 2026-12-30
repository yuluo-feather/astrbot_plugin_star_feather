"""羽忆记忆投递服务：从入口层 app/handlers.py 剥离出来的独立协作者。

职责：
- 根据 memory.* 配置与私聊/群聊作用域执行投递门控
- 为每日牌运附带 day_key / expires_at（按星羽“今天”时区次日 00:00）
- 维护私聊首次默认登记的一次性提示（进程内弱引用锁 + 有界 LRU + KV 持久化）
- 所有失败一律记录告警并静默吞掉，绝不影响已经送达的占卜结果
"""
from __future__ import annotations

import asyncio
import weakref

from ..adapters.kv_utils import kv_get, kv_put
from ..core.log import log
from ..core.memory_contracts import event_from_reading
from ..core.memory_topic import classify_topic
from ..core.models import KIND_DAILY, KIND_SINGLE, KIND_SPREAD
from ..core.runtime import BoundedSet
from ..core.texts import MEMORY_ENROLL_NOTICE

MEMORY_NOTICE_KEY_PREFIX = "sf_memory_notice:"
_NOTICE_SENT_MAX = 4096


def _exc_detail(exc: BaseException) -> str:
    if isinstance(exc, BaseExceptionGroup):
        return " | ".join(f"{type(x).__name__}: {x}" for x in exc.exceptions)
    return f"{type(exc).__name__}: {exc}"


async def _deliver_memory(memory, event, enrollment_notified: bool):
    """兼容旧版仅实现 publish(event) 的测试替身。"""
    publisher = getattr(memory, "publish_event", None)
    if publisher is None:
        await memory.publish(event)
        return None
    return await publisher(event, enrollment_notified=enrollment_notified)


class MemoryFeedService:
    """占卜成功送达后的羽忆事件投递服务。"""

    def __init__(self, *, settings, memory, kv, clock):
        self.settings = settings
        self.memory = memory
        self.kv = kv
        self.clock = clock
        self._notice_locks: weakref.WeakValueDictionary[str, asyncio.Lock] = (
            weakref.WeakValueDictionary()
        )
        self._notice_sent: BoundedSet[str] = BoundedSet(_NOTICE_SENT_MAX)

    async def publish_after_reading(self, reading, incoming, version: str,
                                    messenger=None) -> None:
        try:
            mem_cfg = getattr(self.settings, "memory", None)
            if mem_cfg is None or not getattr(mem_cfg, "feed_enabled", False):
                return
            scope = getattr(incoming, "conversation_scope", "group")
            if scope not in ("private", "group"):
                return
            kind = reading.request.kind
            if kind not in (KIND_SPREAD, KIND_SINGLE, KIND_DAILY):
                return
            if scope == "group":
                if not getattr(mem_cfg, "group_enabled", False):
                    return
                if not str(getattr(incoming, "group_id", "") or "").strip():
                    return
            if kind == KIND_DAILY and not getattr(mem_cfg, "daily_tag_enabled", False):
                return
            if self.memory is None:
                return

            if kind == KIND_DAILY:
                day_key = str(getattr(reading, "day_key", "") or "")
                if not day_key and self.clock is not None:
                    day_key = self.clock.today()
                if self.clock is None or not day_key:
                    return
                expires_at = self.clock.day_expiry_utc(day_key)
                topic_key = ""
            else:
                day_key = expires_at = ""
                topic_key = classify_topic(reading.request.question)

            event = event_from_reading(
                reading, incoming, version, topic_key,
                day_key=day_key, expires_at=expires_at)

            if scope == "group":
                await _deliver_memory(self.memory, event, True)
                return

            user_key = str(event.user_key)
            lock = self._notice_locks.setdefault(user_key, asyncio.Lock())
            async with lock:
                notified = self._notice_sent.touch(user_key)
                if self.kv is not None:
                    value, ok = await kv_get(
                        self.kv, MEMORY_NOTICE_KEY_PREFIX + user_key,
                        False, "羽忆首次提示标记")
                    if ok and value:
                        notified = True
                outcome = await _deliver_memory(self.memory, event, notified)
                if outcome is None or not outcome.notice_needed or messenger is None:
                    return
                if kind == KIND_DAILY:
                    return
                if await messenger.send_text(MEMORY_ENROLL_NOTICE):
                    self._notice_sent.add(user_key)
                    if self.kv is not None:
                        await kv_put(
                            self.kv, MEMORY_NOTICE_KEY_PREFIX + user_key,
                            True, "羽忆首次提示标记")
        except Exception as exc:
            log.warning(f"羽忆事件投递失败（不影响占卜）: {_exc_detail(exc)}")
