"""星羽塔罗对外插件服务适配：`star-feather`。

只做结构化抽牌与牌面图路径返回：不调用 AI、不发送消息、不代替调用方说话。
任何失败都返回可判定的错误字典，不把异常抛给调用方。
"""
from __future__ import annotations

import asyncio
from typing import Any

from ..core.intent import build_request
from ..core.log import log
from ..core.models import KIND_HELP
from ..core.spreads import POSITION_BASE, SPREAD_CONTEXT
from ..core.tarot_data import SUIT_CN, meaning_text
from ..service_protocol import StarFeatherService

_ALLOWED_KINDS = ("auto", "single", "daily")
SERVICE_PREPARE_TIMEOUT_SECONDS = 10.0


def _position_hint(formation: str, position: str) -> str:
    base = str(POSITION_BASE.get(position, "") or "")
    context = str(SPREAD_CONTEXT.get(formation, {}).get(position, "") or "")
    if base and context and context != base:
        return f"{base}；{context}"
    return base or context


def _card_payload(card: dict, upright: bool, position: str, formation: str) -> dict[str, Any]:
    side = card.get("up" if upright else "down", {})
    suit = str(card.get("suit", "") or "")
    return {
        "id": str(card.get("id", "")),
        "name": str(card.get("cn", "") or card.get("id", "")),
        "name_en": str(card.get("en", "") or ""),
        "suit": suit,
        "suit_cn": SUIT_CN.get(suit, suit),
        "number": str(card.get("num", "") or ""),
        "upright": bool(upright),
        "orientation": "正位" if upright else "逆位",
        "position": str(position or ""),
        "position_hint": _position_hint(formation, str(position or "")),
        "keywords": [str(k) for k in (side.get("keywords", []) or [])],
        "meaning": meaning_text(card, upright),
    }


class StarFeatherServiceAdapter(StarFeatherService):
    """把 Container 的抽牌/渲染能力收窄为 JSON 可序列化的插件服务。"""

    def __init__(self, container: Any, version: str = "") -> None:
        self._container = container
        self._version = str(version or "")

    async def get_service_state(self) -> dict[str, Any]:
        settings = self._container.settings
        return {
            "version": self._version,
            "ai_enabled": bool(settings.ai.enable_ai),
            "daily_fixed": bool(settings.output.daily_fixed),
            "daily_card": bool(settings.output.daily_card),
            "send_mode": str(settings.output.send_mode),
        }

    async def _render_image(self, prepared: Any) -> str:
        settings = self._container.settings
        if str(settings.output.send_mode) == "text_only":
            return ""
        renderer = getattr(self._container, "renderer", None)
        if renderer is None:
            return ""
        try:
            if prepared.is_daily and bool(settings.output.daily_card):
                img = await renderer.daily_card(
                    prepared.picks, prepared.uid, prepared.today, prepared.date_text,
                    with_spirit=False,
                )
                if img:
                    return str(img)
            img = await renderer.card(
                prepared.formation, list(prepared.positions), list(prepared.picks),
            )
            return str(img or "")
        except Exception as exc:  # noqa: BLE001 - 图片失败不拆牌面
            log.warning(f"star-feather 服务渲染牌面图失败: {type(exc).__name__}: {exc}")
            return ""

    async def _prepare_with_quota(self, request: Any, key: str) -> Any:
        gate = getattr(self._container, "gate", None)
        check_daily = getattr(gate, "check_daily", None)
        if callable(check_daily):
            block = await check_daily(key)
            if block:
                return {"ok": False, "error": "daily_limit_reached"}
        return await self._container.reading.prepare(request, key)

    async def prepare_reading(
        self,
        user_key: str,
        question: str = "",
        kind: str = "auto",
        formation_hint: str = "",
        with_image: bool = True,
    ) -> dict[str, Any]:
        key = str(user_key or "").strip()
        if not key:
            return {"ok": False, "error": "missing_user_key"}
        kind_norm = kind.strip().lower() if isinstance(kind, str) else ""
        if kind_norm not in _ALLOWED_KINDS:
            return {"ok": False, "error": "invalid_kind"}
        try:
            settings = self._container.settings
            request = build_request(
                kind_norm,
                str(question or ""),
                daily_enabled=bool(settings.output.daily_fixed),
                source="tool",
                formation_hint=str(formation_hint or ""),
            )
            if request.kind == KIND_HELP:
                return {"ok": False, "error": "help_requested"}
            prepared = await asyncio.wait_for(
                self._prepare_with_quota(request, key),
                timeout=SERVICE_PREPARE_TIMEOUT_SECONDS,
            )
            if isinstance(prepared, dict):
                return prepared
            picks = [
                _card_payload(
                    pick["card"], bool(pick["upright"]),
                    prepared.positions[idx] if idx < len(prepared.positions) else f"第{idx + 1}张",
                    prepared.formation,
                )
                for idx, pick in enumerate(prepared.picks)
            ]
            image_path = await self._render_image(prepared) if with_image else ""
            return {
                "ok": True,
                "kind": request.kind,
                "formation": prepared.formation,
                "positions": list(prepared.positions),
                "picks": picks,
                "question": request.question,
                "is_daily": bool(prepared.is_daily),
                "fixed_for_day": bool(request.fixed_for_day),
                "today": prepared.today,
                "date_text": prepared.date_text,
                "image_path": image_path,
                "source_version": self._version,
            }
        except TimeoutError:
            log.warning("star-feather 服务准备超时")
            return {"ok": False, "error": "timeout"}
        except Exception as exc:  # noqa: BLE001 - 服务边界不向调用方抛异常
            log.warning(f"star-feather 服务抽牌失败: {type(exc).__name__}: {exc}")
            return {"ok": False, "error": "internal_error"}

    async def get_daily_fortune(self, user_key: str, with_image: bool = True) -> dict[str, Any]:
        return await self.prepare_reading(
            user_key, "今日运势", kind="daily", formation_hint="", with_image=with_image,
        )


def provide_service(context: Any, container: Any, version: str = "") -> bool:
    """在 initialize() 内注册 star-feather 服务；旧宿主静默跳过，注册表故障记 warning。"""
    try:
        registry = getattr(context, "service", None)
    except Exception:  # noqa: BLE001 - 旧宿主属性访问异常按无注册表处理
        return False
    provide = getattr(registry, "provide", None)
    if not callable(provide):
        return False
    try:
        provide((StarFeatherService, StarFeatherServiceAdapter(container, version)))
        return True
    except Exception as exc:  # noqa: BLE001 - 注册失败不影响插件启动，但要留痕
        log.warning(f"star-feather 插件服务注册失败: {type(exc).__name__}: {exc}")
        return False


__all__ = ["StarFeatherServiceAdapter", "provide_service"]
