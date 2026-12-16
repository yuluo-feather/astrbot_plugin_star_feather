"""AstrBot 适配：KV 与消息出口。

编排层与纯逻辑层都不 import astrbot，日志走 core/log.py 的中立门面；
需要框架能力时从这里取实现。
"""
from astrbot.api import logger
from astrbot.api.event import MessageChain
from astrbot.api.message_components import Plain


class PluginKV:
    """插件 KV 适配：把宿主插件的 get_kv_data / put_kv_data / delete_kv_data 转给调用方。

    存储故障降级统一收在 adapters/kv_utils.py（kv_get / kv_put / kv_delete），本类只做转调。
    """

    def __init__(self, store):
        # 必须传插件实例自身（Star 基类混入 PluginKVStoreMixin 提供 get/put_kv_data）
        self._store = store

    async def get_kv_data(self, key, default=None):
        return await self._store.get_kv_data(key, default)

    async def put_kv_data(self, key, value):
        await self._store.put_kv_data(key, value)

    async def delete_kv_data(self, key):
        await self._store.delete_kv_data(key)


class EventMessenger:
    """事件消息出口：文本直发与结果对象直发。

    命令入口与工具入口都走 event.send：yield 的结果要等 handler 结束后的响应阶段
    才发送，收尾句的次序就变成了赌窗口。直发让「结果先、收尾后」成为确定顺序。
    """

    def __init__(self, event):
        self.event = event

    async def send_text(self, text: str) -> bool:
        try:
            await self.event.send(MessageChain([Plain(text)]))
            return True
        except Exception as e:
            logger.warning(f"文本发送失败: {e}")
            return False

    async def send_result(self, result) -> bool:
        try:
            await self.event.send(result)
            return True
        except Exception as e:
            logger.warning(f"结果发送失败: {e}")
            return False

    def chain_result(self, chain):
        """把中立链条交给宿主事件构造成它的消息对象；Deliverer 用。"""
        return self.event.chain_result(chain)


def messenger_for(event) -> EventMessenger:
    """给一个事件套上消息端口。"""
    return EventMessenger(event)
