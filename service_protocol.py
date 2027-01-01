"""星羽塔罗插件间服务契约：`star-feather`。

供其他插件（如羽之心）通过 AstrBot `ctx.service` 调用；参数与返回值均为 JSON 可序列化类型。
本服务只返回结构化牌面与牌面图路径，不调用 AI、不发消息、不代写牌灵口吻。
"""
from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any, Protocol, TypeVar

_T = TypeVar("_T")


def _fallback_service_contract(_service_id: str) -> Callable[[_T], _T]:
    """旧宿主（AstrBot < 4.30.4）没有 service_contract：退化为无操作装饰器，插件仍可加载。"""
    def _decorator(cls: _T) -> _T:
        return cls
    return _decorator


def _resolve_service_contract() -> Callable[[str], Callable[[_T], _T]]:
    try:
        star_api = importlib.import_module("astrbot.api.star")
    except Exception:  # noqa: BLE001 - 宿主缺席时保证模块可导入
        return _fallback_service_contract
    return getattr(star_api, "service_contract", None) or _fallback_service_contract


service_contract = _resolve_service_contract()


@service_contract("star-feather")
class StarFeatherService(Protocol):
    """星羽塔罗为其他插件提供的只读抽牌服务。"""

    async def get_service_state(self) -> dict[str, Any]:
        """返回服务状态。

        Returns:
            含 `version`、`ai_enabled`、`daily_fixed`、`daily_card`、`send_mode` 的字典。
        """
        ...

    async def prepare_reading(
        self,
        user_key: str,
        question: str = "",
        kind: str = "auto",
        formation_hint: str = "",
        with_image: bool = True,
    ) -> dict[str, Any]:
        """按意图抽牌并返回结构化牌面（不调用 AI、不发送消息）。

        Args:
            user_key: 星羽格式的用户键（`platform_id:escaped_uid`）。
            question: 用户原话或问题主体。
            kind: auto / single / daily；其他值返回 error=invalid_kind。
            formation_hint: 可选牌阵提示（仅规则未判出牌阵时采纳）。
            with_image: 是否渲染牌面图并返回本地路径（text_only 时自动跳过）。

        Returns:
            成功时含 `ok=True`、`kind`、`formation`、`positions`、`picks`、
            `question`、`is_daily`、`fixed_for_day`、`today`、`date_text`、
            `image_path`、`source_version`；
            失败时含 `ok=False` 与 `error`：`missing_user_key` / `invalid_kind` /
            `help_requested` / `daily_limit_reached` / `timeout` / `internal_error`。
        """
        ...

    async def get_daily_fortune(self, user_key: str, with_image: bool = True) -> dict[str, Any]:
        """返回今日牌运的结构化牌面（是否按日固定遵循 `output.daily_fixed` 配置）。"""
        ...
