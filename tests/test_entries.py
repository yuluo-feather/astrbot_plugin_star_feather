"""入口编排单测：意图 → 抽牌 → 占卜服务 → 呈现。

这一份回答「一条占卜从进门到落地怎么走」：ReadingService 的阶段顺序、
命令入口的帮助/限流/异常分支，以及结果先于收尾句的确定顺序。
"""
import asyncio
import datetime
import types
from typing import TYPE_CHECKING

import pytest
from data.plugins.astrbot_plugin_star_feather.adapters.astrbot_io import messenger_for
from data.plugins.astrbot_plugin_star_feather.adapters.clock import Clock
from data.plugins.astrbot_plugin_star_feather.adapters.event import (
    delivery_capabilities,
    incoming_from_event,
)
from data.plugins.astrbot_plugin_star_feather.app import handlers
from data.plugins.astrbot_plugin_star_feather.core.dto import DeliveryCapabilities
from data.plugins.astrbot_plugin_star_feather.core.intent import (
    build_request,
    is_daily_request,
)
from data.plugins.astrbot_plugin_star_feather.core.settings import parse
from data.plugins.astrbot_plugin_star_feather.core.tarot_data import TAROT_CARDS
from data.plugins.astrbot_plugin_star_feather.core.texts import RESULT_EPILOGUE
from data.plugins.astrbot_plugin_star_feather.services.daily import _daily_pick
from data.plugins.astrbot_plugin_star_feather.services.reading import (
    ReadingContext,
    ReadingService,
)
from stubs import PICK

if TYPE_CHECKING:
    # 相对包名给 mypy 用；运行时仍走 AstrBot 包路径（tests/conftest.py 搭链）
    from core.models import Interpretation
else:
    from data.plugins.astrbot_plugin_star_feather.core.models import Interpretation


def _settings(**over):
    cfg = {"ai": {"persona": "off", "parallel_stages": True},
           "output": {"send_mode": "plain", "shuffle_lines": True,
                      "daily_fixed": True, "daily_card": True}}
    for group, values in over.items():
        cfg.setdefault(group, {}).update(values)
    return parse(cfg)


class FakeMessenger:
    def __init__(self):
        self.texts = []
        self.results = []

    async def send_text(self, text):
        self.texts.append(text)
        return True

    async def send_result(self, result):
        self.results.append(result)
        return True


class FakeDaily:
    def __init__(self, cached: tuple | None = None, spirit: str = "sig",
                 interp: Interpretation | None = None) -> None:
        self.cached = cached
        self.spirit = spirit
        self.interp = interp
        self.spirit_calls = 0

    async def pick_cached(self, uid, today=None):
        return self.cached

    async def spirit_cached(self, umo, uid, picks, topic, persona_eff, budget=None,
                            *, today=None):
        self.spirit_calls += 1
        return self.spirit

    async def interp_cached(self, umo, uid, formation, positions, picks, clean,
                            persona_eff=None, budget=None, *,
                            today=None) -> Interpretation:
        return self.interp if self.interp is not None else Interpretation(text=f"DAILY:{clean}")


class FakeInterpreter:
    def __init__(self, text: str = "AI", capture: dict | None = None) -> None:
        self.text = text
        self.capture = capture

    def new_budget(self):
        from data.plugins.astrbot_plugin_star_feather.ai.chain import AiBudget
        return AiBudget(120)

    async def interpret(self, umo, formation, positions, picks, user_input, detail,
                        persona_eff=None, budget=None,
                        memory_context=None) -> Interpretation:
        if self.capture is not None:
            self.capture.update(umo=umo, user_input=user_input, detail=detail,
                                persona_eff=persona_eff, budget=budget,
                                memory_context=memory_context)
        return Interpretation(text=self.text)


class FakeRenderer:
    def __init__(self, image=None, daily_image=None):
        self.image = image
        self.daily_image = daily_image
        self.cards = []
        self.daily_cards = []
        self.daily_with_spirit = True

    async def card(self, formation, positions, picks):
        self.cards.append((formation, positions, picks))
        return self.image

    async def daily_card(self, picks, uid, today, date_text, *, with_spirit=True):
        self.daily_cards.append((picks, uid, today, date_text))
        self.daily_with_spirit = with_spirit
        return self.daily_image

    async def ensure_image(self, img, formation, positions, picks):
        return img


def _service(*, daily=None, interpreter=None, renderer=None, settings=None, rng=None,
             memory_reader=None, soul_reader=None):
    return ReadingService(
        settings=settings or _settings(), clock=Clock(),
        daily=daily or FakeDaily(), interpreter=interpreter or FakeInterpreter(),
        renderer=renderer or FakeRenderer(), rng=rng,
        memory_reader=memory_reader, soul_reader=soul_reader)


# ---------- 今日固定牌运 ----------
class TestDailyRequest:
    def test_hit_fortune_words(self):
        assert is_daily_request("看看今天的运势")
        assert is_daily_request("今日运势怎么样")
        assert is_daily_request("最近运气不错吧")
        assert is_daily_request("来张每日牌运")
        assert is_daily_request("daily luck?")

    def test_specific_questions_not_daily(self):
        assert not is_daily_request("今天她理我吗")
        assert not is_daily_request("我和她的感情")
        assert not is_daily_request("下周面试")
        assert not is_daily_request("")

    def test_time_words_with_specific_topic_not_daily(self):
        assert not is_daily_request("最近她对我什么感觉")
        assert not is_daily_request("我最近的学业怎么样")
        assert not is_daily_request("近期和他复合还有可能吗")
        assert not is_daily_request("最近和男朋友吵架了，占卜一下关系")
        assert not is_daily_request("今天她理我吗")
        assert is_daily_request("最近怎么样")
        assert is_daily_request("每日一签")


class TestDailyPick:
    def test_deterministic_same_day_user(self):
        a = _daily_pick("12345", "20260824")
        b = _daily_pick("12345", "20260824")
        assert a == b
        assert a[0] in TAROT_CARDS
        assert isinstance(a[1], bool)

    def test_different_users_differ(self):
        base = _daily_pick("u1", "20260824")
        diffs = sum(1 for i in range(10) if _daily_pick(f"u{i}", "20260824") != base)
        assert diffs >= 9

    def test_does_not_use_global_random(self):
        import random as _random
        _random.seed(42)
        expect = _random.random()
        _random.seed(42)
        _daily_pick("u", "20260824")
        assert _random.random() == expect

    def test_pick_orientation_is_bool_by_seed(self):
        for uid in ("u1", "u2"):
            for day in ("20260824", "20260825"):
                card, upright = _daily_pick(uid, day)
                assert card in TAROT_CARDS and isinstance(upright, bool)


# ---------- 抽牌分流 prepare ----------
class TestPrepare:
    def _service(self, cached=None):
        daily = FakeDaily(cached=cached)
        return _service(daily=daily), daily

    def test_daily_hit(self):
        cached = ("羽签", ["你的当下"], [PICK])
        svc, _ = self._service(cached)
        req = build_request("auto", "看看今日运势")
        assert req.kind == "daily" and req.fixed_for_day
        prepared = asyncio.run(svc.prepare(req, "u1"))
        assert prepared.is_daily and prepared.formation == "羽签"
        assert prepared.positions == ["你的当下"]

    def test_daily_disabled_falls_to_random(self):
        req = build_request("auto", "今日运势", daily_enabled=False)
        assert req.kind == "spread"
        svc, _ = self._service(("羽签", ["你的当下"], [PICK]))
        prepared = asyncio.run(svc.prepare(req, "u1"))
        assert prepared.formation == "羽时三刻"

    def test_single_request_never_uses_daily_cache(self):
        req = build_request("single", "")
        assert req.kind == "single" and not req.fixed_for_day
        svc, _ = self._service(("羽签", ["你的当下"], [PICK]))
        prepared = asyncio.run(svc.prepare(req, "u1"))
        assert prepared.formation == "羽签" and not prepared.is_daily

    def test_cache_miss_falls_back_random(self):
        svc, _ = self._service(None)
        req = build_request("auto", "今日运势")
        prepared = asyncio.run(svc.prepare(req, "u1"))
        assert prepared.formation == "羽签"

    def test_specific_question_uses_selected_formation(self):
        svc, _ = self._service(None)
        req = build_request("auto", "考研复习计划")
        assert req.spread == "羽镜"
        prepared = asyncio.run(svc.prepare(req, "u1"))
        assert prepared.formation == "羽镜"


# ---------- 一次占卜的日期上下文 ----------
class TestDailyDateContext:
    """请求跨过午夜时，抽牌、两个缓存与海报仍用同一个日期。

    prepare 之后时钟再被读到的都会是新一天：任何一处重新取日期，都会在这里露馅。
    """

    def test_date_captured_at_prepare_is_used_by_every_stage(self):
        calls = []

        def now_fn():
            calls.append(1)
            # 第一次（prepare 取日期快照）还在 27 日，之后一律跨到 28 日
            return (datetime.datetime(2026, 8, 27, 23, 59, 59) if len(calls) <= 1
                    else datetime.datetime(2026, 8, 28, 0, 0, 1))

        seen = {}

        class Daily(FakeDaily):
            async def pick_cached(self, uid, today=None):
                seen["pick"] = today
                return ("羽签", ["你的当下"], [PICK])

            async def spirit_cached(self, umo, uid, picks, topic, persona_eff, budget=None,
                                    *, today=None):
                seen["spirit"] = today
                return "sig"

            async def interp_cached(self, umo, uid, formation, positions, picks, clean,
                                    persona_eff=None, budget=None, *,
                                    today=None) -> Interpretation:
                seen["interp"] = today
                return Interpretation(text="DAILY")

        renderer = FakeRenderer(daily_image="poster.jpg")
        svc = ReadingService(settings=_settings(), clock=Clock(now_fn=now_fn),
                             daily=Daily(), interpreter=FakeInterpreter(),
                             renderer=renderer)

        prepared = asyncio.run(svc.prepare(build_request("daily", "今日运势"), "u1"))
        reading = asyncio.run(svc.run(prepared, ReadingContext("u1", "umo", FakeMessenger()),
                                      question="今日运势"))

        assert (prepared.today, prepared.date_text) == ("20260827", "8月27日·周四")
        assert len(calls) == 1, "一次占卜只许读一次时钟（snapshot 取一次，后续不再读）"
        assert seen == {"pick": prepared.today, "spirit": prepared.today,
                        "interp": prepared.today}
        _picks, _uid, today, date_text = renderer.daily_cards[0]
        assert (today, date_text) == (prepared.today, prepared.date_text)
        assert reading.image == "poster.jpg"

    def test_real_daily_cache_stores_the_prepared_date(self):
        """真实缓存方法也吃 prepared 的日期：不是只把参数转发给替身。

        替身只能证明 ReadingService 转发了日期；这里的 KV + 走动的时钟才能证明
        DailyFortune 三个入口没有各自回头再读一次时钟。
        """
        from data.plugins.astrbot_plugin_star_feather.services.daily import DailyFortune

        calls = []

        def now_fn():
            calls.append(1)
            # 第一次（prepare 快照）还是 27 日，之后一律是 28 日
            return (datetime.datetime(2026, 8, 27, 23, 59, 59) if len(calls) <= 1
                    else datetime.datetime(2026, 8, 28, 0, 0, 1))

        class KV:
            def __init__(self):
                self.store = {}

            async def get_kv_data(self, key, default=None):
                return self.store.get(key, default)

            async def put_kv_data(self, key, value):
                self.store[key] = value

        class Interp:
            def new_budget(self):
                return None

            async def spirit_line(self, *a, **kw):
                return "牌灵的一句话"

            async def interpret(self, *a, **kw) -> Interpretation:
                return Interpretation(text="【第1张·你的当下】一段解读。")

        kv = KV()
        clock = Clock(now_fn=now_fn)
        svc = ReadingService(settings=_settings(), clock=clock,
                             daily=DailyFortune(kv, clock=clock, interpreter=Interp()),
                             interpreter=Interp(),
                             renderer=FakeRenderer(daily_image="poster.jpg"))
        prepared = asyncio.run(svc.prepare(build_request("daily", "今日运势"), "u1"))
        asyncio.run(svc.run(prepared, ReadingContext("u1", "umo", FakeMessenger()),
                            question="今日运势"))

        assert prepared.today == "20260827"
        record = kv.store["sf_daily_u1"]
        assert record["date"] == prepared.today
        card, upright = _daily_pick("u1", prepared.today)
        assert (record["card_id"], record["upright"]) == (card["id"], upright)
        assert len(calls) == 1, "缓存方法回头再读时钟会在这里露馅"


# ---------- 占卜流程 run ----------
class TestRunReading:
    def _run(self, svc, *, question="问感情", epilogue=False, request=None):
        request = request or build_request("auto", question)
        prepared = asyncio.run(svc.prepare(request, "u1"))
        messenger = FakeMessenger()
        ctx = ReadingContext("u1", "umo", messenger)
        reading = asyncio.run(svc.run(prepared, ctx, question=question,
                                      epilogue=epilogue))
        return reading, messenger

    def test_one_budget_shared_by_spirit_and_interpret(self):
        """一次占卜只开一笔 AI 总预算，两段拿到的是同一个对象。"""
        seen = {}

        class Daily(FakeDaily):
            async def spirit_cached(self, umo, uid, picks, topic, persona_eff, budget=None,
                                    *, today=None):
                seen["spirit"] = budget
                return "sig"

        class Interp(FakeInterpreter):
            async def interpret(self, umo, formation, positions, picks, user_input,
                                detail, persona_eff=None, budget=None,
                                memory_context=None) -> Interpretation:
                seen["interpret"] = budget
                return Interpretation(text="AI")

        reading, _ = self._run(_service(daily=Daily(), interpreter=Interp()))
        assert reading.interpretation is not None
        assert reading.interpretation.text == "AI"
        assert seen["spirit"] is not None
        assert seen["spirit"] is seen["interpret"]

    def test_spirit_and_interpret_run_concurrently(self):
        """两段 AI 没有数据依赖：并发执行，总耗时取较慢的一段。"""
        spirit_started = asyncio.Event()
        interpret_started = asyncio.Event()

        class Daily(FakeDaily):
            async def spirit_cached(self, umo, uid, picks, topic, persona_eff, budget=None,
                                    *, today=None):
                spirit_started.set()
                await asyncio.wait_for(interpret_started.wait(), timeout=1)
                return "sig"

        class Interp(FakeInterpreter):
            async def interpret(self, umo, formation, positions, picks, user_input,
                                detail, persona_eff=None, budget=None,
                                memory_context=None) -> Interpretation:
                interpret_started.set()
                await asyncio.wait_for(spirit_started.wait(), timeout=1)
                return Interpretation(text="AI")

        reading, _ = self._run(_service(daily=Daily(), interpreter=Interp()))
        assert reading.spirit == "sig"
        assert reading.interpretation is not None
        assert reading.interpretation.text == "AI"

    def test_long_question_spirit_topic_keeps_original_question(self):
        """牌灵提示词拿原问题，不拿封顶后的缓存键（前缀 + 哈希会丢主题）。"""
        long_question = "工作" + "烦恼" * 3000
        seen = {}

        class Daily(FakeDaily):
            async def spirit_cached(self, umo, uid, picks, topic, persona_eff, budget=None,
                                    *, today=None):
                seen["topic"] = topic
                return "sig"

        self._run(_service(daily=Daily(), interpreter=FakeInterpreter()),
                  question=long_question)
        assert seen["topic"] == long_question
        assert "#" not in seen["topic"]

    def test_empty_interpretation_from_interpreter_becomes_none(self):
        svc = _service(interpreter=FakeInterpreter(text=""))
        out = asyncio.run(svc.interpret(None, "羽签", ["你的当下"], [PICK], "问题"))
        assert out is None

    def test_parallel_stages_switch_serializes(self):
        """ai.parallel_stages=false：牌灵的话跑完才开解读。"""
        order = []

        class Daily(FakeDaily):
            async def spirit_cached(self, umo, uid, picks, topic, persona_eff, budget=None,
                                    *, today=None):
                order.append("spirit-start")
                await asyncio.sleep(0)
                order.append("spirit-end")
                return "sig"

        class Interp(FakeInterpreter):
            async def interpret(self, umo, formation, positions, picks, user_input,
                                detail, persona_eff=None, budget=None,
                                memory_context=None) -> Interpretation:
                order.append("interp-start")
                return Interpretation(text="AI")

        svc = _service(daily=Daily(), interpreter=Interp(),
                       settings=_settings(ai={"parallel_stages": False}))
        self._run(svc)
        assert order == ["spirit-start", "spirit-end", "interp-start"]

    def test_parallel_stage_exception_cancels_sibling(self):
        """一段抛异常时另一段必须被取消：gather 只抛不取消，后台会继续烧 AI 预算。"""
        spirit_started = asyncio.Event()
        cancelled = asyncio.Event()

        class Daily(FakeDaily):
            async def spirit_cached(self, umo, uid, picks, topic, persona_eff, budget=None,
                                    *, today=None):
                spirit_started.set()
                try:
                    await asyncio.sleep(3600)
                except asyncio.CancelledError:
                    cancelled.set()
                    raise

        class Interp(FakeInterpreter):
            async def interpret(self, umo, formation, positions, picks, user_input,
                                detail, persona_eff=None, budget=None,
                                memory_context=None) -> Interpretation:
                await spirit_started.wait()
                raise RuntimeError("解读炸了")

        svc = _service(daily=Daily(), interpreter=Interp())
        req = build_request("auto", "问感情")
        prepared = asyncio.run(svc.prepare(req, "u1"))
        with pytest.raises(Exception):  # TaskGroup 包成 ExceptionGroup，仍是 Exception
            asyncio.run(svc.run(prepared, ReadingContext("u1", "umo", FakeMessenger()),
                                question="问感情"))
        assert cancelled.is_set(), "兄弟任务没有被取消"

    def test_daily_card_switch_off_skips_poster(self):
        renderer = FakeRenderer()
        svc = _service(daily=FakeDaily(cached=("羽签", ["你的当下"], [PICK])),
                       renderer=renderer,
                       settings=_settings(output={"daily_card": False}))
        req = build_request("daily", "今日运势")
        prepared = asyncio.run(svc.prepare(req, "u1"))
        reading = asyncio.run(svc.run(prepared, ReadingContext("u1", "umo", FakeMessenger()),
                                      question="今日运势"))
        assert renderer.daily_cards == []
        assert reading.interpretation is not None
        assert reading.interpretation.text == "DAILY:今日运势"

    def test_persona_resolved_once_for_spirit_and_reading(self, monkeypatch):
        """random 时牌灵的话与解读正文必须同一人格：一次占卜只掷一次骰子。"""
        from data.plugins.astrbot_plugin_star_feather.services import (
            reading as reading_mod,
        )
        seen = {}

        def counting_resolve(persona, seed=None):
            seen["calls"] = seen.get("calls", 0) + 1
            return "persona#" + str(seen["calls"])

        monkeypatch.setattr(reading_mod, "resolve_persona", counting_resolve)

        class Daily(FakeDaily):
            async def spirit_cached(self, umo, uid, picks, topic, persona_eff, budget=None,
                                    *, today=None):
                seen["spirit"] = persona_eff
                return "sig"

        class Interp(FakeInterpreter):
            async def interpret(self, umo, formation, positions, picks, user_input,
                                detail, persona_eff=None, budget=None,
                                memory_context=None) -> Interpretation:
                seen["interpret"] = persona_eff
                return Interpretation(text="AI")

        reading, _ = self._run(_service(daily=Daily(), interpreter=Interp()))
        assert seen["calls"] == 1
        assert seen["spirit"] == seen["interpret"] == "persona#1"
        assert reading.persona_eff == "persona#1"

    def test_random_branch_ai(self):
        reading, messenger = self._run(
            _service(daily=FakeDaily(spirit="sig"), interpreter=FakeInterpreter("AI")))
        assert reading.spirit == "sig"
        assert reading.interpretation is not None
        assert reading.interpretation.text == "AI"

    def test_daily_branch_uses_cache(self):
        reading, _ = self._run(
            _service(daily=FakeDaily(cached=("羽签", ["你的当下"], [PICK]), spirit="sig"),
                     interpreter=FakeInterpreter("AI")),
            question="今日运势", request=build_request("daily", "今日运势"))
        assert reading.interpretation is not None
        assert reading.interpretation.text == "DAILY:今日运势"

    def test_empty_question_uses_fallback(self):
        capture = {}
        svc = _service(interpreter=FakeInterpreter("AI", capture))
        self._run(svc, question="", request=build_request("spread", ""))
        assert capture["user_input"] == "（未提具体问题，请作一般运势解读）"

    def test_question_stripped_before_ai(self):
        capture = {}
        svc = _service(interpreter=FakeInterpreter("AI", capture))
        self._run(svc, question=" 我的问题 ")
        assert capture["user_input"] == "我的问题"

    def test_epilogue_only_for_command_entry(self):
        reading, _ = self._run(_service(), epilogue=True)
        assert reading.epilogue in RESULT_EPILOGUE
        reading2, _ = self._run(_service(), epilogue=False)
        assert reading2.epilogue == ""

    def test_epilogue_draws_exactly_once(self, monkeypatch):
        """epilogue=True 只从收尾池抽一次；命令入口与工具入口共用这条路径。"""
        from data.plugins.astrbot_plugin_star_feather.services import (
            reading as reading_module,
        )

        calls = []
        real_choice = reading_module.random.choice

        def counting_choice(seq):
            if seq is RESULT_EPILOGUE:
                calls.append(1)
            return real_choice(seq)

        monkeypatch.setattr(reading_module.random, "choice", counting_choice)
        self._run(_service(), epilogue=True)
        assert len(calls) == 1

    def test_shuffle_hint_sent_for_multi_card_only(self):
        svc = _service()
        reading, messenger = self._run(svc, question="考研复习计划")
        assert len(messenger.texts) == 1 and "洗牌中" in messenger.texts[0]
        assert reading.spirit == "sig"

        reading2, messenger2 = self._run(_service(), question="单抽")
        assert messenger2.texts == []

    def test_hint_send_failure_merges_into_preface(self):
        class BrokenMessenger(FakeMessenger):
            async def send_text(self, text):
                raise RuntimeError("send down")

        # Messenger 端口约定由适配器吞异常；这里模拟适配器返回 False
        class FalseMessenger(FakeMessenger):
            async def send_text(self, text):
                return False

        svc = _service()
        req = build_request("auto", "考研复习计划")
        prepared = asyncio.run(svc.prepare(req, "u1"))
        reading = asyncio.run(svc.run(
            prepared, ReadingContext("u1", "umo", FalseMessenger()),
            question="考研复习计划"))
        assert "洗牌中" in reading.spirit and reading.spirit.endswith("sig")


# ---------- 命令入口 ----------
def _event(uid="u1", text=""):
    e = types.SimpleNamespace(unified_msg_origin="umo", message_str=text)
    e.get_sender_id = lambda: uid
    e.get_platform_id = lambda: ""
    e.get_platform_name = lambda: "aiocqhttp"
    e.get_self_id = lambda: "12345"
    e.should_call_llm = lambda v: None
    e.sent = []

    async def send(chain):
        e.sent.append(chain)
    e.send = send
    e.chain_result = lambda chain: chain
    e.plain_result = lambda t: t
    return e


def _handler_args(p, ev):
    """与 main.py 同口径：事件在入口处转成 DTO / 能力 / 消息端口。"""
    caps = delivery_capabilities(ev, p.container.settings.output.send_mode == "forward")
    return p.container, incoming_from_event(ev), caps, messenger_for(ev)


def _plugin(*, settings=None, gate=None, prepare=None, reading=None, presenter=None):
    settings = settings or _settings()
    if gate is None:
        async def gate_check(incoming, for_command):
            return None
        gate = types.SimpleNamespace(check=gate_check, session_throttle=None)
    if prepare is None:
        async def prepare(request, uid):
            return types.SimpleNamespace(
                request=request, uid=uid, formation="羽签",
                positions=["你的当下"], picks=[PICK], is_daily=False)
    if reading is None:
        reading = ReadingService(settings=settings, clock=Clock(), daily=FakeDaily(),
                                 interpreter=FakeInterpreter(), renderer=FakeRenderer())
    if presenter is None:
        class FakePresenter:
            def __init__(self):
                self.used = []
            async def present(self, r, messenger, caps):
                self.used.append(r)
                await messenger.send_text("RESULT")
        presenter = FakePresenter()
    container = types.SimpleNamespace(settings=settings, gate=gate,
                                      reading=types.SimpleNamespace(
                                          prepare=prepare, run=reading.run),
                                      presenter=presenter)
    p = types.SimpleNamespace(container=container,
                              context=types.SimpleNamespace())
    return p


class TestCommandEntry:
    def _run(self, p, ev, text="问题", **kw):
        kw.setdefault("version", "0.0.0")
        kw.setdefault("err_tpl", "断了")
        asyncio.run(handlers.command_entry(*_handler_args(p, ev), text, **kw))

    def test_help_request_sends_help(self):
        ev = _event()
        p = _plugin()
        self._run(p, ev, "帮助")
        assert ev.sent and "星羽塔罗" in ev.sent[-1].chain[0].text
        assert p.container.presenter.used == []

    def test_gate_block_sends_message(self):
        async def block(event, for_command):
            return "BLOCK"
        p = _plugin(gate=types.SimpleNamespace(check=block, session_throttle=None))
        ev = _event()
        self._run(p, ev)
        assert ev.sent[-1].chain[0].text == "BLOCK"

    def test_gate_block_send_failure_is_logged(self, monkeypatch):
        async def block(event, for_command):
            return "BLOCK"
        p = _plugin(gate=types.SimpleNamespace(check=block, session_throttle=None))
        ev = _event()

        async def broken_send(chain):
            raise RuntimeError("send down")
        ev.send = broken_send
        warnings = []
        monkeypatch.setattr(
            handlers, "log",
            types.SimpleNamespace(warning=lambda msg: warnings.append(msg)))
        self._run(p, ev)
        assert warnings and "限流拦截文案发送失败" in warnings[0]

    def test_error_sends_friendly_text(self):
        async def boom(request, uid):
            raise RuntimeError("internal path /secret")
        p = _plugin(prepare=boom)
        ev = _event()
        self._run(p, ev, err_tpl="断了")
        assert ev.sent[-1].chain[0].text == "断了"

    def test_intent_kind_reaches_prepare(self):
        seen = {}

        async def prepare(request, uid):
            seen["kind"] = request.kind
            return types.SimpleNamespace(request=request, uid=uid, formation="羽签",
                                         positions=["你的当下"], picks=[PICK],
                                         is_daily=False)
        p = _plugin(prepare=prepare)
        self._run(p, _event(), "", intent_kind="single")
        assert seen["kind"] == "single"

    def test_result_sent_before_epilogue(self):
        """结果先落地，收尾句后发：顺序由 await 保证，不靠窗口。"""
        from data.plugins.astrbot_plugin_star_feather.adapters.deliver import Deliverer
        from data.plugins.astrbot_plugin_star_feather.adapters.presenter import (
            Presenter,
        )
        settings = _settings()
        presenter = Presenter(Deliverer(settings.output.segment_size,
                                        settings.output.disclaimer))
        p = _plugin(settings=settings, presenter=presenter)
        # 让服务返回带收尾句的 Reading
        async def run(prepared, ctx, **kw):
            from data.plugins.astrbot_plugin_star_feather.core.models import Reading
            return Reading(prepared.request, "u1", "羽签", ("你的当下",), (PICK,),
                           "sig", "AI", None, epilogue="收尾")
        p.container.reading.run = run
        ev = _event()
        self._run(p, ev)
        assert len(ev.sent) == 3
        assert not isinstance(ev.sent[0], str)   # 结果链
        assert "仅供娱乐" in ev.sent[1][0].text  # 免责声明单独一条
        assert ev.sent[2].chain[0].text == "收尾"


# ---------- 单抽命令 ----------
class TestSingleCommand:
    def test_single_command_is_a_fresh_draw(self):
        seen = {}

        async def prepare(request, uid):
            seen["kind"] = request.kind
            seen["fixed"] = request.fixed_for_day
            return types.SimpleNamespace(request=request, uid=uid, formation="羽签",
                                         positions=["你的当下"], picks=[PICK],
                                         is_daily=False)
        p = _plugin(prepare=prepare)
        self._run_cmd(p, "单抽")
        assert seen == {"kind": "single", "fixed": False}

    def _run_cmd(self, p, text):
        asyncio.run(handlers.command_entry(*_handler_args(p, _event()), text,
                                          version="0.0.0", err_tpl="断了",
                                          intent_kind="single"))


class TestPresenterFallback:
    """结果发送失败时降级纯文字；成功与否必须回传，失败时不发收尾句。"""

    class Messenger:
        def __init__(self, result_ok=False, text_ok=True):
            self.result_ok = result_ok
            self.text_ok = text_ok
            self.texts = []
            self.results = []

        async def send_result(self, result):
            self.results.append(result)
            return self.result_ok

        async def send_text(self, text):
            self.texts.append(text)
            return self.text_ok

        def chain_result(self, chain):
            return chain

    @staticmethod
    def _reading(epilogue=""):
        from data.plugins.astrbot_plugin_star_feather.core.models import (
            Interpretation,
            Reading,
            ReadingRequest,
        )
        return Reading(ReadingRequest("spread", "羽签", "问题", "问题", False),
                       "u1", "羽签", ("你的当下",), (PICK,), "sig",
                       Interpretation(text="AI"), None, epilogue=epilogue)

    @staticmethod
    def _present(messenger, reading, disclaimer=""):
        from data.plugins.astrbot_plugin_star_feather.adapters.deliver import Deliverer
        from data.plugins.astrbot_plugin_star_feather.adapters.presenter import (
            Presenter,
        )
        return asyncio.run(Presenter(Deliverer(300, disclaimer)).present(
            reading, messenger, DeliveryCapabilities(False, "0")))

    def test_failed_result_falls_back_to_text(self):
        messenger = self.Messenger()
        reading = self._reading()
        assert self._present(messenger, reading) is True
        assert messenger.results
        assert any("AI" in text for text in messenger.texts)

    def test_fallback_text_keeps_disclaimer(self):
        messenger = self.Messenger()
        reading = self._reading()
        assert self._present(messenger, reading, disclaimer="【免责声明】") is True
        assert any("【免责声明】" in text for text in messenger.texts)

    def test_both_sends_fail_reports_undelivered_and_skips_epilogue(self):
        messenger = self.Messenger(text_ok=False)
        reading = self._reading(epilogue="收尾句")
        assert self._present(messenger, reading) is False
        assert messenger.texts  # 补发尝试过
        assert "收尾句" not in messenger.texts

    def test_epilogue_sent_only_after_delivery(self):
        messenger = self.Messenger()
        reading = self._reading(epilogue="收尾句")
        assert self._present(messenger, reading) is True
        assert messenger.texts[-1] == "收尾句"

    def test_fallback_text_uses_local_meanings_for_empty_interpretation(self):
        from dataclasses import replace

        messenger = self.Messenger(result_ok=False, text_ok=True)
        reading = replace(self._reading(),
                          interpretation=Interpretation(text=""))
        assert self._present(messenger, reading) is True
        assert any("🔮 牌阵：羽签" in text for text in messenger.texts)

    def test_auxiliary_result_failure_does_not_resend_full_text(self):
        """免责声明单独一条时发送失败：主结果已送达，不再整段重发。"""
        from data.plugins.astrbot_plugin_star_feather.adapters.deliver import Deliverer
        from data.plugins.astrbot_plugin_star_feather.adapters.presenter import (
            Presenter,
        )

        class TwoResultDeliverer(Deliverer):
            async def deliver(self, *args, **kwargs):
                yield ["RESULT"]
                yield ["DISCLAIMER"]

        class Messenger:
            def __init__(self):
                self.results = []
                self.texts = []

            async def send_result(self, result):
                self.results.append(result)
                return len(self.results) == 1  # 第二条（免责声明）失败

            async def send_text(self, text):
                self.texts.append(text)
                return True

            def chain_result(self, chain):
                return chain

        presenter = Presenter(TwoResultDeliverer(300, ""))
        messenger = Messenger()
        assert asyncio.run(presenter.present(
            self._reading(), messenger, DeliveryCapabilities(False, "0"))) is True
        assert len(messenger.results) == 2
        assert messenger.texts == []  # 没有整段重发

    def test_auxiliary_success_does_not_mask_result_failure(self):
        """主结果与纯文字兜底都失败时，免责声明成功也不能算结果已送达。"""
        from data.plugins.astrbot_plugin_star_feather.adapters.deliver import Deliverer
        from data.plugins.astrbot_plugin_star_feather.adapters.presenter import (
            Presenter,
        )

        class TwoResultDeliverer(Deliverer):
            async def deliver(self, *args, **kwargs):
                yield ["RESULT"]
                yield ["DISCLAIMER"]

        class Messenger:
            def __init__(self):
                self.results = []

            async def send_result(self, result):
                self.results.append(result)
                return len(self.results) > 1  # 只有免责声明成功

            async def send_text(self, text):
                return False  # 纯文字兜底也失败

            def chain_result(self, chain):
                return chain

        presenter = Presenter(TwoResultDeliverer(300, ""))
        messenger = Messenger()
        assert asyncio.run(presenter.present(
            self._reading(epilogue="收尾句"), messenger,
            DeliveryCapabilities(False, "0"))) is False
        assert len(messenger.results) == 2


class TestExceptionDetail:
    def test_exception_group_is_expanded(self):
        from data.plugins.astrbot_plugin_star_feather.app import handlers

        group = ExceptionGroup("unhandled errors in a TaskGroup", [ValueError("boom")])
        detail = handlers._exc_detail(group)
        assert "ValueError: boom" in detail


class TestSpiritLineSwitch:
    """ai.spirit_line=false：整段牌灵的话不生成、不发送（连池内签文也不取）。"""

    @staticmethod
    def _read(settings, daily):
        svc = _service(daily=daily, settings=settings)
        prepared = asyncio.run(svc.prepare(build_request("auto", "今天天气不错"), "u1"))
        return asyncio.run(svc.run(prepared, ReadingContext("u1", "umo", FakeMessenger()),
                                   question="今天天气不错"))

    def test_default_on_keeps_the_line(self):
        daily = FakeDaily(spirit="牌灵说")
        assert self._read(_settings(), daily).spirit == "牌灵说"
        assert daily.spirit_calls == 1

    def test_off_skips_call_and_line(self):
        daily = FakeDaily(spirit="牌灵说")
        reading = self._read(_settings(ai={"spirit_line": False}), daily)
        assert reading.spirit == ""
        assert daily.spirit_calls == 0

    @staticmethod
    def _read_daily(settings, renderer):
        svc = _service(daily=FakeDaily(cached=("羽签", ["你的当下"], [PICK])),
                       renderer=renderer, settings=settings)
        prepared = asyncio.run(svc.prepare(build_request("daily", "今日运势"), "u1"))
        return asyncio.run(svc.run(prepared, ReadingContext("u1", "umo", FakeMessenger()),
                                   question="今日运势"))

    def test_daily_poster_follows_the_switch(self):
        renderer = FakeRenderer(daily_image="poster.jpg")
        reading = self._read_daily(_settings(ai={"spirit_line": False}), renderer)
        assert reading.spirit == ""
        assert renderer.daily_with_spirit is False

    def test_daily_poster_keeps_the_signature_by_default(self):
        renderer = FakeRenderer(daily_image="poster.jpg")
        self._read_daily(_settings(), renderer)
        assert renderer.daily_with_spirit is True


class TestPersonaErrorTexts:
    """错误提示与 AI 降级说明按当前人设选文案；未知/关闭人设回退中性。"""

    def test_error_and_fail_note_texts_follow_persona(self):
        from data.plugins.astrbot_plugin_star_feather.ai.persona import (
            error_text_for,
            fail_note_for,
        )
        personas = ("tsundere", "gentle", "mystic")
        for kind in ("divine", "single", "daily"):
            texts = {p: error_text_for(p, kind) for p in personas}
            assert len(set(texts.values())) == 3, (kind, texts)
            assert error_text_for("off", kind) == error_text_for("neutral", kind)
            assert error_text_for("unknown", kind) == error_text_for("neutral", kind)
        assert len({fail_note_for(p) for p in personas}) == 3
        assert fail_note_for("off") == fail_note_for("neutral")
        assert fail_note_for(None) == fail_note_for("off")
        assert "哼" in error_text_for("tsundere", "divine")


class TestRememberFollowupPersona:
    def test_remember_followup_keeps_resolved_persona(self):
        from data.plugins.astrbot_plugin_star_feather.core.settings import (
            parse as parse_settings,
        )
        from data.plugins.astrbot_plugin_star_feather.services.followup import (
            FollowupService,
            FollowupStore,
        )
        store = FollowupStore(ttl=1800, max_turns=3, cooldown=0.0)
        service = FollowupService(store=store, interpreter=None, settings=parse_settings(None))
        container = types.SimpleNamespace(
            settings=parse_settings({"ai": {"persona": "random"}}), followup=service)
        reading = types.SimpleNamespace(
            uid="u1", formation="羽签", positions=["你的当下"],
            picks=({"card": {"id": "major_00", "cn": "愚者"}, "upright": True},),
            interpretation=None, day_key="20261230", persona_eff="gentle")
        incoming = types.SimpleNamespace(
            user_id="u1", conversation_scope="private", group_id="")
        handlers._remember_followup(container, reading, incoming,
                                    question="q", source="spread")
        snap = store.get_active("p:u1")
        assert snap is not None and snap.persona_eff == "gentle"


class TestSoulHintInjection:
    """羽之魂状态提示：仅私聊读取、追加在记忆上下文之后、任何失败静默忽略。"""

    class _Soul:
        def __init__(self, hint="牌灵状态参考（仅润色口吻）：当前心情：平静", error=None):
            self.hint = hint
            self.error = error
            self.calls = []

        async def load_hint(self, uid):
            self.calls.append(uid)
            if self.error:
                raise self.error
            return self.hint

    class _Memory:
        def __init__(self, text="本群近期话题"):
            self.text = text
            self.calls = []

        async def load_context(self, uid, scope, group_id=""):
            self.calls.append((uid, scope, group_id))
            return self.text

    @staticmethod
    def _run(svc, *, scope="private", group_id=""):
        prepared = asyncio.run(svc.prepare(build_request("auto", "问感情"), "u1"))
        ctx = ReadingContext("u1", "umo", FakeMessenger(), scope=scope, group_id=group_id)
        return asyncio.run(svc.run(prepared, ctx, question="问感情"))

    def test_private_appends_soul_hint_after_memory(self):
        capture = {}
        soul, memory_reader = self._Soul(), self._Memory()
        svc = _service(interpreter=FakeInterpreter("AI", capture),
                       memory_reader=memory_reader, soul_reader=soul)
        self._run(svc, scope="private")
        assert soul.calls == ["u1"]
        assert capture["memory_context"] == (
            "本群近期话题\n牌灵状态参考（仅润色口吻）：当前心情：平静")

    def test_group_does_not_read_soul_hint(self):
        capture = {}
        soul, memory_reader = self._Soul(), self._Memory()
        svc = _service(interpreter=FakeInterpreter("AI", capture),
                       memory_reader=memory_reader, soul_reader=soul)
        self._run(svc, scope="group", group_id="aiocqhttp:9")
        assert soul.calls == []
        assert capture["memory_context"] == "本群近期话题"

    def test_soul_only_private_without_memory_and_errors_are_swallowed(self):
        capture = {}
        soul = self._Soul()
        svc = _service(interpreter=FakeInterpreter("AI", capture), soul_reader=soul)
        self._run(svc, scope="private")
        assert capture["memory_context"] == soul.hint
        capture2 = {}
        failing = self._Soul(error=RuntimeError("soul down"))
        svc2 = _service(interpreter=FakeInterpreter("AI", capture2), soul_reader=failing)
        self._run(svc2, scope="private")
        assert failing.calls == ["u1"]
        assert capture2["memory_context"] is None


class TestSoulHintPromptBudget:
    class _Soul:
        def __init__(self, hint="牌灵状态参考（仅润色口吻）：当前心情：平静"):
            self.hint = hint
            self.calls = []

        async def load_hint(self, uid):
            self.calls.append(uid)
            return self.hint

    class _Memory:
        def __init__(self, text):
            self.text = text

        async def load_context(self, uid, scope, group_id=""):
            return self.text

    @staticmethod
    def _run(svc):
        prepared = asyncio.run(svc.prepare(build_request("auto", "问感情"), "u1"))
        ctx = ReadingContext("u1", "umo", FakeMessenger(), scope="private")
        return asyncio.run(svc.run(prepared, ctx, question="问感情"))

    def test_soul_hint_reserves_space_within_prompt_limit(self):
        from data.plugins.astrbot_plugin_star_feather.ai.prompts import (
            MEMORY_CONTEXT_MAX_CHARS,
        )
        capture = {}
        soul = self._Soul()
        svc = _service(interpreter=FakeInterpreter("AI", capture),
                       memory_reader=self._Memory("记" * 600), soul_reader=soul)
        self._run(svc)
        merged = capture["memory_context"]
        assert merged.endswith(soul.hint)
        assert len(merged) <= MEMORY_CONTEXT_MAX_CHARS
        assert merged.startswith("记")

    def test_ai_disabled_skips_soul_lookup(self):
        capture = {}
        soul = self._Soul()
        svc = _service(settings=_settings(ai={"enable_ai": False}),
                       interpreter=FakeInterpreter("AI", capture), soul_reader=soul)
        self._run(svc)
        assert soul.calls == []
        assert capture["memory_context"] is None
