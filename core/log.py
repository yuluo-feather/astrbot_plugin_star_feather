"""日志出口：中立门面，默认 no-op，宿主可在启动时注入自己的 logger。

调用点一律 `from ..core.log import log`，不再直接 import 框架日志。门面对象
是稳定的：注入只换它委托的目标，已经持有的引用（`from ... import log`）继续有效。

优先级：绑定了宿主 logger 就用宿主（AstrBot 侧由 adapters/log.py 注入
`astrbot.api.logger`，仍落在 `astrbot.plugin.<插件名>` 路由）；没绑定或绑定失败
就用 no-op——核心层不依赖标准库 logging，也不会因为宿主缺席而不可导入。
"""
from typing import Any


class _NullLogger:
    """没有宿主时的静默目标：不写任何地方，调用方无需判空。"""

    name = "star_feather"

    def debug(self, *args: Any, **kwargs: Any) -> None:
        return None

    def info(self, *args: Any, **kwargs: Any) -> None:
        return None

    def warning(self, *args: Any, **kwargs: Any) -> None:
        return None

    def error(self, *args: Any, **kwargs: Any) -> None:
        return None

    def exception(self, *args: Any, **kwargs: Any) -> None:
        return None

    def critical(self, *args: Any, **kwargs: Any) -> None:
        return None

    def __getattr__(self, name: str) -> Any:
        """未知方法也保持静默，避免门面在绑定前因属性缺失而抛错。"""
        def _noop(*args: Any, **kwargs: Any) -> None:
            return None
        return _noop


class _LoggerProxy:
    """把日志方法原样转发给当前目标；参数、级别与异常栈都不经二次加工。"""

    __slots__ = ("_target",)

    def __init__(self, target: Any) -> None:
        self._target = target

    def __getattr__(self, name: str) -> Any:
        return getattr(self._target, name)


log = _LoggerProxy(_NullLogger())
_PENDING_WARNINGS: list[str] = []


def defer_warning(message: str) -> None:
    """启动期关键警告：已绑定宿主 logger 就立即写，否则排队到 bind() 后补发。

    普通日志在绑定前仍按门面默认语义静默丢弃；这里只给「降级会影响运行、
    必须留痕」的启动告警用。
    """
    if isinstance(log._target, _NullLogger):
        _PENDING_WARNINGS.append(message)
    else:
        log.warning(message)


def _flush_pending_warnings() -> None:
    if not _PENDING_WARNINGS:
        return
    pending = list(_PENDING_WARNINGS)
    _PENDING_WARNINGS.clear()
    for message in pending:
        log.warning(message)


def bind(target: Any) -> None:
    """注入宿主 logger；None 视为“不注入”，保持当前目标。

    只做目标替换，不给任何 logger 增删 handler，因此重复调用不会产生重复输出。
    """
    if target is not None:
        log._target = target
        _flush_pending_warnings()
