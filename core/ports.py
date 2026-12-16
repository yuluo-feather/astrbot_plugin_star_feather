"""核心端口：纯逻辑只依赖这些 Protocol，不 import astrbot。

端口只描述「需要什么能力」，不描述「谁提供」。框架相关的实现放在
adapters/astrbot_io.py；测试可以直接给 fake。
"""
from typing import Any, Protocol, runtime_checkable

from .models import Interpretation


@runtime_checkable
class Clock(Protocol):
    """日期边界：today() 给键，date_text() 给海报卡面，snapshot() 一次取两者。"""

    def today(self) -> str: ...

    def date_text(self) -> str: ...

    def snapshot(self) -> tuple[str, str]: ...


@runtime_checkable
class Rng(Protocol):
    """抽牌随机源：只要 random() 与 sample() 两个能力。"""

    def random(self) -> float: ...

    def sample(self, population: Any, k: int) -> list: ...


@runtime_checkable
class Messenger(Protocol):
    """消息出口：文本与已构造好的结果对象，返回是否发送成功。"""

    async def send_text(self, text: str) -> bool: ...

    async def send_result(self, result: Any) -> bool: ...


@runtime_checkable
class ResultMessenger(Messenger, Protocol):
    """带宿主结果构造能力的消息出口；只在适配器内部使用。

    应用层只依赖 `Messenger` 的发送能力；`chain_result` 是宿主把中立链条
    组装成自己的消息对象那一步，不进入业务逻辑。
    """

    def chain_result(self, chain: Any) -> Any: ...


@runtime_checkable
class MemoryEventPublisher(Protocol):
    """把一次成功送达的占卜交给羽忆；授权 / 租约 / 文件失败都返回 False。"""

    async def publish(self, event: Any) -> bool: ...

    async def publish_event(self, event: Any, *,
                            enrollment_notified: bool = False) -> Any:
        """返回 adapters.memory_feed.PublishOutcome（是否投递、是否需要提示）。"""
        ...


@runtime_checkable
class MemoryContextReader(Protocol):
    """按用户读取羽忆上下文；没有有效上下文时返回 None。"""

    async def load_context(self, user_key: str, conversation_scope: str,
                           group_id: str | None = None) -> str | None: ...


@runtime_checkable
class InterpreterPort(Protocol):
    """AI 解读端口：开一笔预算，产出结构化解读；失败回 None。"""

    def new_budget(self) -> Any: ...

    async def interpret(self, umo: str | None, formation: str, positions: list[str],
                        picks: list[Any], user_input: str, detail: str,
                        persona_eff: str | None = None, budget: Any = None,
                        memory_context: str | None = None) -> Interpretation | None: ...


@runtime_checkable
class DailyPort(Protocol):
    """每日牌运端口：固定抽牌、牌灵的话与按主题缓存的解读。"""

    async def pick_cached(self, uid: str,
                          today: str | None = None) -> tuple | None: ...

    async def spirit_cached(self, umo: str | None, uid: str, picks: list[Any],
                            topic: str, persona_eff: str | None,
                            budget: Any = None, *,
                            today: str | None = None) -> str: ...

    async def interp_cached(self, umo: str | None, uid: str, formation: str,
                            positions: list[str], picks: list[Any], clean: str,
                            persona_eff: str | None = None, budget: Any = None, *,
                            today: str | None = None) -> Interpretation | None: ...
