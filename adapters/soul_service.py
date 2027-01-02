"""羽之魂插件间服务适配：可选只读 feather-soul 状态快照。

单向无环：仅探测并读取 feather-soul 的非敏感摘要（mood / slot / relationship_stage），
绝不依赖羽之心（astrbot_plugin_feather_heart），任何失败都静默返回 None。
"""
from __future__ import annotations

import asyncio
from typing import Any

from ..core.log import log
from ..core.runtime import BoundedSet

SOUL_PLUGIN_ID = "羽落/astrbot_plugin_feather_soul"
SOUL_SERVICE_ID = "feather-soul"
ACQUIRE_TIMEOUT_SECONDS = 0.0
CALL_TIMEOUT_SECONDS = 1.5
_WARNED_MAX = 1024


class SoulServiceClient:
    """feather-soul 只读摘要客户端：探测 / get_snapshot / 异常折叠。"""

    def __init__(
        self,
        context: Any,
        *,
        acquire_timeout: float = ACQUIRE_TIMEOUT_SECONDS,
        call_timeout: float = CALL_TIMEOUT_SECONDS,
    ) -> None:
        self.context = context
        self.acquire_timeout = float(acquire_timeout)
        self.call_timeout = float(call_timeout)
        self._warned: BoundedSet[str] = BoundedSet(_WARNED_MAX)

    def _warn_once(self, key: str, message: str) -> None:
        if self._warned.touch(key):
            return
        self._warned.add(key)
        log.warning(message)

    def probe(self) -> bool:
        registry = getattr(self.context, "service", None)
        probe = getattr(registry, "probe", None)
        if not callable(probe):
            return False
        try:
            return bool(probe(SOUL_PLUGIN_ID, SOUL_SERVICE_ID))
        except Exception as exc:  # noqa: BLE001
            self._warn_once("probe", f"羽之魂服务探测失败（按无魂状态处理）: {exc}")
            return False

    async def load_hint(self, user_key: str) -> str | None:
        """读取非敏感魂状态并格式化为简短口吻提示（无可用服务时返回 None）。"""
        key = str(user_key or "").strip()
        if not key or not self.probe():
            return None
        registry = getattr(self.context, "service", None)
        require = getattr(registry, "require", None)
        if not callable(require):
            return None
        try:
            async with asyncio.timeout(self.acquire_timeout + 0.1):
                handle = await require(
                    SOUL_PLUGIN_ID, SOUL_SERVICE_ID, timeout=self.acquire_timeout,
                )
            getter = getattr(handle, "get_snapshot", None)
            if not callable(getter):
                return None
            async with asyncio.timeout(self.call_timeout):
                payload = await getter(key, allow_sensitive=False)
        except Exception as exc:  # noqa: BLE001
            self._warn_once("get_snapshot", f"羽之魂快照读取失败（按无魂状态处理）: {exc}")
            return None
        if not isinstance(payload, dict):
            self._warn_once("invalid_response", "羽之魂服务返回非对象响应（按无魂状态处理）")
            return None
        if payload.get("ok") is not True:
            self._warn_once("not_ok", "羽之魂服务返回未就绪响应（按无魂状态处理）")
            return None
        snap = payload.get("snapshot")
        if not isinstance(snap, dict):
            self._warn_once("invalid_snapshot", "羽之魂快照格式不符（按无魂状态处理）")
            return None
        parts: list[str] = []
        mood = str(snap.get("mood") or "").strip()
        slot = str(snap.get("slot") or snap.get("time_slot") or "").strip()
        stage = str(snap.get("relationship_stage") or snap.get("stage") or "").strip()
        if mood:
            parts.append(f"当前心情：{mood}")
        if slot:
            parts.append(f"当前时段：{slot}")
        if stage:
            parts.append(f"关系阶段：{stage}")
        if not parts:
            return None
        return "牌灵状态参考（仅润色口吻）：" + "；".join(parts)
