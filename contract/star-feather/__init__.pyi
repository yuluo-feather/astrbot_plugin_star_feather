"""`star-feather` 插件服务契约类型存根（供宿主发现与消费方类型提示）。"""
from typing import Any, Protocol

class StarFeatherService(Protocol):
    """星羽塔罗为其他插件提供的只读抽牌服务。"""

    async def get_service_state(self) -> dict[str, Any]:
        """返回版本、AI/每日牌运开关与输出模式。"""
        ...

    async def prepare_reading(
        self,
        user_key: str,
        question: str = "",
        kind: str = "auto",
        formation_hint: str = "",
        with_image: bool = True,
    ) -> dict[str, Any]:
        """按意图抽牌并返回结构化牌面与可选牌面图路径。"""
        ...

    async def get_daily_fortune(self, user_key: str, with_image: bool = True) -> dict[str, Any]:
        """返回今日固定牌运的结构化牌面。"""
        ...

    async def get_latest_reading(
        self,
        user_key: str,
        conversation_scope: str = "private",
        group_id: str = "",
    ) -> dict[str, Any] | None:
        """返回最近一次仍有效的占卜快照摘要。"""
        ...
