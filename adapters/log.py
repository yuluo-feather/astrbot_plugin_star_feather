"""AstrBot 日志绑定：把框架 logger 注入中立门面。

`astrbot.api.logger` 是按调用模块名路由的代理，插件包内的模块调用时仍落到
`astrbot.plugin.<插件名>`；注入后不重发记录，级别、参数与异常栈原样保留。
绑定失败保持 no-op，但不静默吞掉：直接用宿主 logger 留一条诊断，宿主 logger
本身不可用时退到 stderr；`bind_error()` 供健康检查读取最近一次失败。
"""
import sys

from astrbot.api import logger as host_logger

from ..core.log import bind

_BIND_ERROR: str | None = None


def bind_host_logger() -> None:
    """幂等：只换门面的目标，不增删 handler，不会产生重复日志。"""
    global _BIND_ERROR
    try:
        bind(host_logger)
        _BIND_ERROR = None
    except Exception as e:
        _BIND_ERROR = f"{type(e).__name__}: {e}"
        try:
            host_logger.error(
                "星羽塔罗：宿主日志绑定失败，日志保持 no-op：%s", _BIND_ERROR)
        except Exception:
            sys.stderr.write(
                f"[star_feather] host logger bind failed: {_BIND_ERROR}\n"
            )


def bind_error() -> str | None:
    """最近一次宿主日志绑定失败的原因；成功或尚未绑定时为 None。"""
    return _BIND_ERROR
