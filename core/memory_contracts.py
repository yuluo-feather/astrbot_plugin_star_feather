"""羽忆记忆事件与上下文契约的核心模型：不 import astrbot。

字段与失败语义见羽忆契约文档（插件间服务 v1）；
本文件只保留星羽核心需要产生 / 读取的那部分。
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

SCHEMA_EVENT = "star_feather.reading_event.v1"

CONTEXT_TEXT_MAX_CHARS = 600
CONTEXT_ITEMS_MAX = 5
VALID_MEMORY_SCOPES = ("private", "group")
SERVICE_CONTEXT_SOURCE = "feather-memory"

_ULID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _ulid_encode(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(_ULID_ALPHABET[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))


def new_event_id() -> str:
    """26 字符 ULID：48-bit 毫秒时间 + 80-bit 随机，按时间字典序可排。"""
    millis = int(time.time() * 1000) & ((1 << 48) - 1)
    randomness = int.from_bytes(os.urandom(10), "big")
    return _ulid_encode(millis, 10) + _ulid_encode(randomness, 16)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_ts(value: str) -> datetime:
    text = str(value or "").strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include timezone")
    return parsed.astimezone(timezone.utc)


@dataclass(frozen=True)
class ReadingEvent:
    event_id: str
    created_at: str
    source_version: str
    platform_id: str
    user_key: str
    conversation_scope: str
    kind: str
    spread: str
    cards: tuple[dict, ...] = field(default_factory=tuple)
    topic_key: str = ""
    spirit_line_present: bool = False
    group_id: str = ""
    day_key: str = ""
    expires_at: str = ""

    def to_dict(self) -> dict:
        payload = {
            "schema": SCHEMA_EVENT,
            "event_id": self.event_id,
            "created_at": self.created_at,
            "source_version": self.source_version,
            "platform_id": self.platform_id,
            "user_key": self.user_key,
            "conversation_scope": self.conversation_scope,
            "kind": self.kind,
            "spread": self.spread,
            "cards": [{"id": str(c.get("id", "")), "upright": bool(c.get("upright"))}
                      for c in self.cards],
            "topic_key": self.topic_key,
            "spirit_line_present": bool(self.spirit_line_present),
        }
        # 可选扩展字段只在有值时出现，保持既有事件负载形状不变。
        if self.group_id:
            payload["group_id"] = self.group_id
        if self.day_key:
            payload["day_key"] = self.day_key
        if self.expires_at:
            payload["expires_at"] = self.expires_at
        return payload


def event_from_reading(reading, incoming, version: str, topic_key: str = "", *,
                       day_key: str = "", expires_at: str = "") -> ReadingEvent:
    """从一次成功送达的 Reading 构造事件。

    群聊带 group_key（platform_id:escaped_group_id）与发言者 user_key；daily 带
    day_key / expires_at（由调用方按星羽唯一时钟源算好）。不携带问题原文。
    """
    picks = tuple(
        {"id": str((p.get("card") or {}).get("id", "")), "upright": bool(p.get("upright"))}
        for p in reading.picks
    )
    scope = str(incoming.conversation_scope)
    group_id = str(getattr(incoming, "group_id", "") or "") if scope == "group" else ""
    return ReadingEvent(
        event_id=new_event_id(),
        created_at=utc_now_iso(),
        source_version=str(version),
        platform_id=str(incoming.platform_id),
        user_key=str(incoming.user_id),
        conversation_scope=scope,
        kind=str(reading.request.kind),
        spread=str(reading.formation),
        cards=picks,
        topic_key=topic_key,
        spirit_line_present=bool(getattr(reading, "spirit_line_present", False)),
        group_id=group_id,
        day_key=day_key,
        expires_at=expires_at,
    )


@dataclass(frozen=True)
class MemoryContext:
    revision: int
    generated_at: str
    expires_at: str
    source: str
    scope: str
    items: tuple[dict, ...] = field(default_factory=tuple)
    text: str = ""
    tags: tuple = field(default_factory=tuple)

    def is_usable(self, now: datetime, scope: str | None = None) -> bool:
        """上下文是否可用于本次注入；scope 给了就要求与当前请求一致。"""
        try:
            fresh = now < parse_ts(self.expires_at)
        except ValueError:
            return False
        scope_ok = (
            self.scope in VALID_MEMORY_SCOPES
            and (scope is None or self.scope == scope)
        )
        return (
            fresh
            and scope_ok
            and bool(self.text.strip())
            and len(self.text) <= CONTEXT_TEXT_MAX_CHARS
            and len(self.items) <= CONTEXT_ITEMS_MAX
        )


def parse_service_context(payload: object, expected_scope: str) -> MemoryContext | None:
    """校验插件服务 read_context 返回的 dict；scope 必须与当前请求一致。"""
    if not isinstance(payload, dict):
        return None
    try:
        revision = payload.get("revision")
        if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
            return None
        generated_at = payload.get("generated_at")
        expires_at = payload.get("expires_at")
        scope = payload.get("scope")
        text = payload.get("text")
        tags_raw = payload.get("tags")
        if not isinstance(generated_at, str) or not generated_at.strip():
            return None
        if not isinstance(expires_at, str) or not expires_at.strip():
            return None
        if scope not in VALID_MEMORY_SCOPES or scope != expected_scope:
            return None
        if not isinstance(text, str) or not isinstance(tags_raw, list):
            return None
        for tag in tags_raw:
            if not isinstance(tag, (str, dict)):
                return None
        parse_ts(generated_at)
        parse_ts(expires_at)
        return MemoryContext(
            revision, generated_at, expires_at, SERVICE_CONTEXT_SOURCE, scope,
            (), text, tuple(tags_raw))
    except (TypeError, ValueError):
        return None
