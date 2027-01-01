"""星羽塔罗对外插件服务适配：`star-feather`。

只做结构化抽牌与牌面图路径返回：不调用 AI、不发送消息、不代替调用方说话。
任何失败都返回可判定的错误字典，不把异常抛给调用方。
"""
from __future__ import annotations

from typing import Any

from ..core.intent import build_request
from ..core.log import log
from ..core.models import KIND_HELP
from ..core.spreads import POSITION_BASE, SPREAD_CONTEXT
from ..core.tarot_data import SUIT_CN, TAROT_CARDS, meaning_text
from ..service_protocol import StarFeatherService
from ..services.followup import scope_key

_CARDS_BY_ID = {c["id"]: c for c in TAROT_CARDS}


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
        kind_norm = kind if kind in ("auto", "single", "daily") else "auto"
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
            prepared = await self._container.reading.prepare(request, key)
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
                "today": prepared.today,
                "date_text": prepared.date_text,
                "image_path": image_path,
                "source_version": self._version,
            }
        except Exception as exc:  # noqa: BLE001 - 服务边界不向调用方抛异常
            log.warning(f"star-feather 服务抽牌失败: {type(exc).__name__}: {exc}")
            return {"ok": False, "error": "internal_error"}

    async def get_daily_fortune(self, user_key: str, with_image: bool = True) -> dict[str, Any]:
        return await self.prepare_reading(
            user_key, "今日运势", kind="daily", formation_hint="", with_image=with_image,
        )

    async def get_latest_reading(
        self,
        user_key: str,
        conversation_scope: str = "private",
        group_id: str = "",
    ) -> dict[str, Any] | None:
        key = scope_key(str(user_key or ""), conversation_scope, group_id)
        if not key:
            return None
        store = getattr(self._container, "followup_store", None)
        if store is None:
            return None
        try:
            snapshot = store.get_active(key)
        except Exception:  # noqa: BLE001
            return None
        if snapshot is None:
            return None
        cards = []
        for idx, item in enumerate(snapshot.picks):
            card = _CARDS_BY_ID.get(str(item.get("id", "")), {})
            upright = bool(item.get("upright", True))
            pos = str(item.get("position") or f"第{idx + 1}张")
            if card:
                cards.append(_card_payload(card, upright, pos, snapshot.formation))
            else:
                cards.append({
                    "id": str(item.get("id", "")),
                    "name": str(item.get("cn", item.get("id", ""))),
                    "upright": upright,
                    "orientation": "正位" if upright else "逆位",
                    "position": pos,
                    "position_hint": _position_hint(snapshot.formation, pos),
                    "keywords": [],
                    "meaning": "",
                })
        return {
            "ok": True,
            "formation": snapshot.formation,
            "question": snapshot.question,
            "summary": snapshot.summary,
            "source": snapshot.source,
            "cards": cards,
            "turn_count": int(snapshot.turn_count),
            "remaining_turns": int(snapshot.remaining_turns(store.max_turns)),
            "day_key": snapshot.day_key,
        }


def provide_service(context: Any, container: Any, version: str = "") -> bool:
    """在 initialize() 内注册 star-feather 服务；失败只返回 False，不影响启动。"""
    try:
        registry = getattr(context, "service", None)
        provide = getattr(registry, "provide", None)
        if not callable(provide):
            return False
        provide((StarFeatherService, StarFeatherServiceAdapter(container, version)))
        return True
    except Exception:  # noqa: BLE001
        return False


__all__ = ["StarFeatherServiceAdapter", "provide_service"]
