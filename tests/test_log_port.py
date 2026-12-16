"""日志端口：中立门面的注入、引用稳定与参数原样转发。

核心层不再 import 框架日志；宿主在启动时把 logger 注入门面。这里守住三条：
已导入的引用在注入后仍有效、注入不增删 handler、级别与异常栈不经二次加工。
"""
import ast
import logging
import os

import pytest
from data.plugins.astrbot_plugin_star_feather.core import log as log_mod


@pytest.fixture(autouse=True)
def _restore_target():
    original = log_mod.log._target
    yield
    log_mod.log._target = original


class _RecordingHandler(logging.Handler):
    """把记录收进列表；用子类而不是替换 emit，保持状态真正的记录器类型。"""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


def _recorder(name: str):
    """独立 logger + 记录器；名字带测试前缀并按用例区分，不污染别的 logger。"""
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    handler = _RecordingHandler()
    logger.addHandler(handler)
    return logger, handler.records


def test_default_target_is_noop_namespace():
    assert isinstance(log_mod.log._target, log_mod._NullLogger)
    assert log_mod.log.name == "star_feather"


def test_early_reference_survives_bind_and_forwards_verbatim():
    early = log_mod.log  # 模拟 `from ..core.log import log`
    logger, records = _recorder("sf.test.log_port.verbatim")
    log_mod.bind(logger)

    assert log_mod.log is early
    early.info("hello %s", "world")
    try:
        raise ValueError("boom")
    except ValueError:
        early.warning("bad", exc_info=True)

    assert [record.getMessage() for record in records] == ["hello world", "bad"]
    assert records[0].levelno == logging.INFO
    assert records[1].exc_info[0] is ValueError


def test_bind_is_idempotent_and_touches_no_handlers():
    logger, records = _recorder("sf.test.log_port.idempotent")
    before = list(logger.handlers)

    log_mod.bind(logger)
    log_mod.bind(logger)
    log_mod.log.warning("once")

    assert list(logger.handlers) == before
    assert len(records) == 1  # 重复绑定不产生重复记录


def test_bind_none_keeps_current_target():
    logger, records = _recorder("sf.test.log_port.keep")
    log_mod.bind(logger)

    log_mod.bind(None)
    log_mod.log.warning("still here")

    assert len(records) == 1


def test_defer_warning_waits_for_bind_then_flushes(monkeypatch):
    queued = []
    monkeypatch.setattr(log_mod, "_PENDING_WARNINGS", queued)
    log_mod.log._target = log_mod._NullLogger()
    logger, records = _recorder("sf.test.log_port.deferred")

    log_mod.defer_warning("late warning")
    assert records == []
    assert queued == ["late warning"]

    log_mod.bind(logger)
    assert [record.getMessage() for record in records] == ["late warning"]
    assert queued == []

    log_mod.defer_warning("after bind")
    assert [record.getMessage() for record in records] == ["late warning", "after bind"]

_RUNTIME_SKIP_DIRS = {"tests", "scripts", "tools", "__pycache__", ".git",
                      ".ruff_cache", ".pytest_cache", ".mypy_cache"}


def _runtime_sources():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for cur, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _RUNTIME_SKIP_DIRS)
        for name in sorted(files):
            if name.endswith(".py"):
                yield os.path.join(cur, name)


def test_runtime_code_does_not_import_stdlib_logging():
    """运行时代码只许经 adapters/log.py 用 astrbot.api.logger，不许碰 stdlib logging。"""
    hits = []
    for path in _runtime_sources():
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "logging" or alias.name.startswith("logging."):
                        hits.append(f"{path}:{node.lineno} import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and (
                node.module == "logging"
                or (node.module or "").startswith("logging.")
            ):
                hits.append(f"{path}:{node.lineno} from logging import ...")
    assert not hits, "运行时代码不得使用 stdlib logging：" + "；".join(hits)

def test_bind_failure_is_exposed(monkeypatch):
    from data.plugins.astrbot_plugin_star_feather.adapters import log as adapter_log

    class FakeHost:
        def __init__(self):
            self.errors = []

        def error(self, *args, **kwargs):
            self.errors.append((args, kwargs))

    def _fail(target):
        raise RuntimeError("no bind")

    fake = FakeHost()
    monkeypatch.setattr(adapter_log, "bind", _fail)
    monkeypatch.setattr(adapter_log, "host_logger", fake)
    monkeypatch.setattr(adapter_log, "_BIND_ERROR", None)

    adapter_log.bind_host_logger()

    assert "no bind" in (adapter_log.bind_error() or "")
    assert fake.errors


def test_bind_failure_falls_back_to_stderr(monkeypatch, capsys):
    from data.plugins.astrbot_plugin_star_feather.adapters import log as adapter_log

    class BrokenHost:
        def error(self, *args, **kwargs):
            raise RuntimeError("host down")

    def _fail(target):
        raise RuntimeError("no bind")

    monkeypatch.setattr(adapter_log, "bind", _fail)
    monkeypatch.setattr(adapter_log, "host_logger", BrokenHost())
    monkeypatch.setattr(adapter_log, "_BIND_ERROR", None)

    adapter_log.bind_host_logger()

    assert "no bind" in (adapter_log.bind_error() or "")
    assert "host logger bind failed" in capsys.readouterr().err
