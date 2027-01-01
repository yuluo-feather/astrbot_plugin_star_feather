"""限流闸门：会话节流与每日计数的 KV 粘合层（纯逻辑在 limiter.py）。

main.py 只做入口编排：「读写 KV + 生成拦截文案」收敛于此。
设计原则（与 limiter.py 一致）：
- 判定纯逻辑在 limiter（可单测）；本层只做 KV 读写与降级裁定——读写经 kv_utils
  安全层（吞异常+打日志，区分存储故障与无记录），本层按 ok 值决定放行还是计数
  （宁可不限流，也不能让占卜入口报错）。
- 键按「单 key 覆盖式」设计：数据随时间/日期自然失效，零清理任务。
- 会话级节流（sf_cmd_cd_*）与用户级每日计数（sf_cmd_cnt_*）维度不同，
  各自独立判定，互不干扰。

说人话：想连刷？牌灵会累的——但牌灵也懂体谅，存储挂了就放行。
"""
# 本模块不打日志：闸门放行/拒绝的读数由调用点（main 的三入口）负责打，避免同一事件两处留痕。
import asyncio
import math
import time

from ..adapters.clock import Clock
from ..adapters.kv_utils import kv_get, kv_put
from ..core.dto import IncomingEvent
from ..core.limiter import cooldown_remaining, daily_remaining, daily_touch


class LimitGate:
    """限流闸门：供命令入口与工具入口共用。

    kv_store 须提供 get_kv_data/put_kv_data（插件实例自身即可）；
    cmd_rate_limit / daily_count_limit 来自 Settings 解析结果；
    clock 给日期边界（每日计数跨天重置）用，不传则跟随本地时区自建一份。
    """

    def __init__(self, kv_store, cmd_rate_limit: int, daily_count_limit: int, clock=None):
        self.kv_store = kv_store
        self.cmd_rate_limit = cmd_rate_limit
        self.daily_count_limit = daily_count_limit
        self.clock = clock or Clock()
        # 读-判-写原子化：KV 没有事务/CAS，并发请求会读到旧值、整体绕过限流
        #（2026-09-06 渗透实测）。锁只覆盖同一实例；热重载两代与多进程都不互保，
        # 边界与取舍见 docs/design-notes/concurrency-and-locks.md。
        self._kv_lock = asyncio.Lock()

    async def session_throttle(self, key: str, cooldown: int) -> int:
        """会话级节流（命令/工具入口共用）：返回剩余冷却秒（0=放行并可继续）。

        KV 读写异常静默放行——宁可不限流，也不能把占卜入口拦坏。
        命令入口与工具入口的冷却维度不同，key 各自独立，互不干扰。
        记录时间戳即可，无需会话标识（key 已含 umo 前缀区分维度）。
        """
        if cooldown <= 0:
            return 0
        async with self._kv_lock:  # 读-判-写原子化，防并发读旧值绕过冷却（渗透实测）
            last_ts, _ok = await kv_get(self.kv_store, key, 0, "会话节流")
            try:
                last_ts = float(last_ts or 0)
            except (TypeError, ValueError):
                last_ts = 0.0  # 坏数据当「没有记录」：放行，别把入口拦成「这场断了」
            if not math.isfinite(last_ts):
                # NaN 进 cooldown_remaining 会在 math.ceil 处抛 ValueError；±Inf 同属坏时间戳
                last_ts = 0.0
            remain = cooldown_remaining(last_ts, time.time(), cooldown)
            if remain > 0:
                return remain
            # 存浮点时间戳：截成整秒会让实测经过时间偏大，实际冷却提前不到 1 秒结束
            await kv_put(self.kv_store, key, time.time(), "会话节流")
            return 0

    async def check(self, incoming: IncomingEvent, for_command: bool) -> str | None:
        """限流闸门（三入口共用）：返回 None 放行，返回文案表示拦截本次占卜。

        - 命令入口会话级节流（仅 for_command=True 时查，防连点刷屏）：
          sf_cmd_cd_{会话键} 存上次时间戳，cmd_rate_limit 秒内不重复放行；
        - 每用户每日次数（三入口统一查，防 AI 解读被刷爆 token）：
          sf_cmd_cnt_{用户ID} 存 {date, count}，按日期判失效、跨天自动重置。

        KV 异常一律静默放行（宁可不限流，不能拦坏占卜入口）；uid 取不到时
        跳过每日计数（宁放过不误伤）。读-判-写经实例级 asyncio.Lock 串行化
        （单进程内原子，多进程部署不覆盖，见 __init__ 注释）；KV 异常降级放行
        语义不变。
        """
        # ① 命令入口会话级节流
        if for_command:
            remain = await self.session_throttle(
                f"sf_cmd_cd_{incoming.conversation_key}", self.cmd_rate_limit)
            if remain > 0:
                # 会话级节流按消息源（群/私聊）维度：群里别人刚问过，等于整个会话歇口气，
                # 文案别把「为别人算」套在用户头上，用中性的“刚忙完，歇口气”。
                return f"牌灵刚忙完一卦，让它歇 {remain} 秒再来问~"
        # ② 每用户每日次数（三入口统一）
        return await self.check_daily(incoming.user_id)

    async def check_daily(self, uid: str) -> str | None:
        """每用户每日次数（命令/工具/对外服务统一）：None 放行并计数，文案表示拦截。"""
        if self.daily_count_limit <= 0:
            return None
        if not uid:
            return None
        # 日期键走 clock（与今日牌运/牌灵的话同一口径）：会话节流那条时间戳另用
        # time.time()，两者各管各的——一个是墙钟时长，一个是日期边界，别混
        today = self.clock.today()
        key = f"sf_cmd_cnt_{uid}"
        async with self._kv_lock:  # 读-判-写原子化，防并发读旧值超发配额（渗透实测）
            data, ok = await kv_get(self.kv_store, key, None, "每日计数")
            data = (data or {}) if ok else None  # 读失败：放行且不计数
            if data is not None:
                remain = daily_remaining(self.daily_count_limit, data, today)
                if remain == 0:
                    return (f"今天已经问过牌灵 {self.daily_count_limit} 次啦~ "
                            "明天零点牌运刷新后再来。")
                if remain > 0:
                    await kv_put(self.kv_store, key, daily_touch(data, today), "每日计数")
        return None
