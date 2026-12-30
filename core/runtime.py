"""轻量运行时原语：有界 LRU 集合/映射与按事件循环隔离的登记表。

收敛此前散落在 handlers / webui / daily / ai.chain / memory_service 中的重复样板，
避免多处手写 OrderedDict 淘汰逻辑与 WeakKeyDictionary 循环清理代码。
"""
from __future__ import annotations

import asyncio
import threading
import weakref
from collections import OrderedDict
from collections.abc import Callable
from typing import Generic, TypeVar

K = TypeVar("K")
V = TypeVar("V")
T = TypeVar("T")


class BoundedLRU(Generic[K, V]):
    """有界 LRU 字典（非线程安全；跨线程调用请由外层加锁）。"""

    def __init__(self, maxsize: int):
        if maxsize <= 0:
            raise ValueError("maxsize 必须大于 0")
        self.maxsize = maxsize
        self._data: OrderedDict[K, V] = OrderedDict()

    def get(self, key: K, default: V | None = None) -> V | None:
        if key not in self._data:
            return default
        self._data.move_to_end(key)
        return self._data[key]

    def set(self, key: K, value: V) -> None:
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self.maxsize:
            self._data.popitem(last=False)

    def __contains__(self, key: object) -> bool:
        return key in self._data

    def __len__(self) -> int:
        return len(self._data)

    def clear(self) -> None:
        self._data.clear()


class BoundedSet(Generic[K]):
    """有界 LRU 集合，常用于幂等记账与一次性告警去重。"""

    def __init__(self, maxsize: int):
        self._lru: BoundedLRU[K, None] = BoundedLRU(maxsize)

    def add(self, key: K) -> None:
        self._lru.set(key, None)

    def touch(self, key: K) -> bool:
        """若存在则刷新新鲜度并返回 True，否则返回 False。"""
        if key in self._lru:
            self._lru.set(key, None)
            return True
        return False

    def __contains__(self, key: object) -> bool:
        return key in self._lru

    def __len__(self) -> int:
        return len(self._lru)

    def clear(self) -> None:
        self._lru.clear()


class PerLoopRegistry(Generic[T]):
    """按运行中事件循环隔离的对象登记表（弱键 + 线程安全 + 自动清理已关闭循环）。

    典型用途：asyncio.Lock、按 Provider 划分的 asyncio.BoundedSemaphore 映射等。
    """

    def __init__(self, factory: Callable[[], T]):
        self._factory = factory
        self._by_loop: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, T] = (
            weakref.WeakKeyDictionary()
        )
        self._guard = threading.Lock()

    def current(self) -> T:
        loop = asyncio.get_running_loop()
        with self._guard:
            for known in [lp for lp in self._by_loop if lp.is_closed()]:
                self._by_loop.pop(known, None)
            item = self._by_loop.get(loop)
            if item is None:
                item = self._factory()
                self._by_loop[loop] = item
            return item

    def __len__(self) -> int:
        with self._guard:
            return len(self._by_loop)

    def clear(self) -> None:
        with self._guard:
            self._by_loop.clear()
