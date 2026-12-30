"""可视化视图后端（app/webui.py）：今日列表、详情序列化、牌面缩略图与注册守卫。

视图本身是静态页（views/star-feather）；这一域只锁后端数据面，不测 JS。
宿主 KV 不能枚举，今日名单依赖 DailyFortune 的日索引（另一条红线在 test_daily_cache）。
"""
import asyncio
import base64
import io
import sys
import types

import pytest
from data.plugins.astrbot_plugin_star_feather.app.webui import WebUI
from data.plugins.astrbot_plugin_star_feather.core.models import Interpretation
from data.plugins.astrbot_plugin_star_feather.core.settings import (
    STRUCTURE_CHECK_LOOSE,
    STRUCTURE_CHECK_STRICT,
)
from data.plugins.astrbot_plugin_star_feather.core.spreads import (
    FORMATIONS,
    SPREAD_CONTEXT,
)
from data.plugins.astrbot_plugin_star_feather.core.tarot_data import TAROT_CARDS
from data.plugins.astrbot_plugin_star_feather.services.daily import DailyFortune
from PIL import Image
from stubs import PICK

DAY = "20260827"
TOPIC = "事业运势"


class _Ctx:
    def __init__(self, kv):
        self.kv = kv

    async def get_kv_data(self, key, default=None):
        return self.kv.get(key, default)

    async def put_kv_data(self, key, value):
        self.kv[key] = value


class _Interp:
    async def interpret(self, *a, **kw):
        return "【第1张·你的当下】新解读。"

    async def spirit_line(self, *a, **kw):
        return "牌灵的一句话"


def _make(kv, structure_check=STRUCTURE_CHECK_LOOSE):
    daily = DailyFortune(_Ctx(kv), persona="", interpreter=_Interp(),
                         structure_check=structure_check)
    settings = types.SimpleNamespace(
        ai=types.SimpleNamespace(enable_ai=True, spirit_line=True,
                                 structure_check=STRUCTURE_CHECK_LOOSE,
                                 persona="random"),
        output=types.SimpleNamespace(send_mode="forward", daily_card=True),
    )
    clock = types.SimpleNamespace(today=lambda: DAY)
    return daily, WebUI(daily, settings, clock, version="0.10.0")


def _ui_with_today(ui, today):
    return WebUI(ui.daily, ui.settings,
                 types.SimpleNamespace(today=lambda: today), version=ui.version)


def _seed(daily, uid):
    picks = asyncio.run(daily.pick_cached(uid, DAY))[2]
    asyncio.run(daily.spirit_cached(None, uid, picks, TOPIC, None, today=DAY))
    asyncio.run(daily.interp_cached(None, uid, "羽签", ["你的当下"], picks,
                                    TOPIC, today=DAY))
    return picks


def test_daily_list_lists_indexed_users():
    kv = {}
    daily, ui = _make(kv)
    picks = _seed(daily, "u1")
    data = asyncio.run(ui.daily_list())
    assert data["date"] == DAY
    assert [item["uid"] for item in data["items"]] == ["u1"]
    item = data["items"][0]
    assert item["card_cn"] == picks[0]["card"]["cn"]
    assert item["upright"] is picks[0]["upright"]
    assert item["topics"] == 1
    assert item["stale"] is False


def test_daily_list_reports_indexed_total_and_no_truncation():
    kv = {}
    daily, ui = _make(kv)
    _seed(daily, "u1")
    data = asyncio.run(ui.daily_list())
    assert data["indexed_total"] == 1
    assert data["shown"] == 1
    assert data["truncated"] is False


def test_daily_list_skips_invalid_records_until_the_cap_is_filled(monkeypatch):
    """最近的条目没有有效记录时继续往前找，不能让无效条目占掉名额。（#119）"""
    from data.plugins.astrbot_plugin_star_feather.app import webui as webui_module

    monkeypatch.setattr(webui_module, "_MAX_LIST", 2)
    uids = ["u0", "u1", "u2", "u3"]
    kv = {"sf_daily_index": {"date": DAY, "uids": uids}}
    daily, ui = _make(kv)
    _seed(daily, "u0")   # 较早，但有当天记录
    _seed(daily, "u1")   # 较早，但有当天记录
    data = asyncio.run(ui.daily_list())
    assert data["indexed_total"] == 4
    assert data["shown"] == 2
    assert data["truncated"] is False
    # 保持扫描序（最近登记在前），不按 uid 重排
    assert [item["uid"] for item in data["items"]] == ["u1", "u0"]


def test_daily_list_prefers_the_most_recent_valid_users_past_the_cap(monkeypatch):
    """凑满上限后没扫到的旧用户才算截断，且展示的是最近那批。（SF-WEB-02）"""
    from data.plugins.astrbot_plugin_star_feather.app import webui as webui_module

    monkeypatch.setattr(webui_module, "_MAX_LIST", 2)
    uids = ["u0", "u1", "u2", "u3"]
    kv = {"sf_daily_index": {"date": DAY, "uids": uids}}
    daily, ui = _make(kv)
    for uid in uids:
        _seed(daily, uid)
    data = asyncio.run(ui.daily_list())
    assert data["indexed_total"] == 4
    assert data["shown"] == 2
    assert data["truncated"] is True
    # 展示最近登记的那批，且保持最近在前（前端默认打开第一条）
    assert [item["uid"] for item in data["items"]] == ["u3", "u2"]


def test_daily_list_does_not_read_past_the_cap(monkeypatch):
    """凑满 _MAX_LIST 后不再多读记录，避免无效 KV 读取与异常传播。"""
    from data.plugins.astrbot_plugin_star_feather.app import webui as webui_module

    monkeypatch.setattr(webui_module, "_MAX_LIST", 2)
    uids = ["u{}".format(index) for index in range(12)]
    kv = {"sf_daily_index": {"date": DAY, "uids": uids}}
    daily, ui = _make(kv)
    for uid in uids:
        _seed(daily, uid)
    reads = []
    original = daily.read_record

    async def counting_read_record(uid):
        reads.append(uid)
        return await original(uid)

    monkeypatch.setattr(daily, "read_record", counting_read_record)
    data = asyncio.run(ui.daily_list())
    assert [item["uid"] for item in data["items"]] == ["u11", "u10"]
    assert data["truncated"] is True
    assert sorted(reads) == ["u10", "u11"]


def test_daily_list_batches_preserve_recent_first_order():
    """超过单批并发数时仍按最近优先返回全部有效记录。"""
    uids = ["u{}".format(index) for index in range(20)]
    kv = {"sf_daily_index": {"date": DAY, "uids": uids}}
    daily, ui = _make(kv)
    for uid in uids:
        _seed(daily, uid)
    data = asyncio.run(ui.daily_list())
    assert [item["uid"] for item in data["items"]] == list(reversed(uids))
    assert data["indexed_total"] == 20
    assert data["shown"] == 20
    assert data["truncated"] is False


def test_cards_and_spreads_caches_return_isolated_copies():
    _, ui = _make({})
    cards = ui.cards()
    cards[0]["id"] = "mutated"
    cards[0]["up_keywords"].append("mutated")
    again = ui.cards()
    assert again is not cards
    assert again[0]["id"] != "mutated"
    assert "mutated" not in again[0]["up_keywords"]
    assert ui._cards_cache is not None
    spreads = ui.spreads()
    spreads[0]["name"] = "mutated"
    spreads[0]["positions"].append({"name": "额外", "meaning": "改缓存"})
    spreads_again = ui.spreads()
    assert spreads_again[0]["name"] != "mutated"
    assert all(position["name"] != "额外" for position in spreads_again[0]["positions"])
    assert ui._spreads_cache is not None


def test_detail_serializes_topics_and_stale_flag():
    kv = {}
    daily, ui = _make(kv)
    picks = _seed(daily, "u1")
    kv["sf_daily_u1"]["prompt_v"] = "old-version"
    data = asyncio.run(ui.daily_detail("u1"))
    assert data["stale"] is True
    assert data["card"]["id"] == picks[0]["card"]["id"]
    assert data["spirit"] == "牌灵的一句话"
    assert [topic["topic"] for topic in data["topics"]] == [TOPIC]
    assert "新解读" in data["topics"][0]["text"]


def test_detail_bounds_legacy_long_topic_keys():
    from data.plugins.astrbot_plugin_star_feather.core.intent import norm_topic

    kv = {}
    daily, ui = _make(kv)
    asyncio.run(daily.pick_cached("u1", DAY))
    long_question = "工作" + "烦恼" * 3000
    kv["sf_daily_u1"]["interps"] = {long_question: {"text": "旧解读"}}
    data = asyncio.run(ui.daily_detail("u1"))
    assert [topic["topic"] for topic in data["topics"]] == [norm_topic(long_question)]


def test_detail_missing_user_is_none():
    _, ui = _make({})
    assert asyncio.run(ui.daily_detail("nobody")) is None


def test_detail_hides_non_today_record():
    kv = {}
    daily, ui = _make(kv)
    _seed(daily, "u1")
    stale = _ui_with_today(ui, "20260828")
    assert asyncio.run(stale.daily_detail("u1")) is None


def test_detail_handler_returns_404_for_non_today_record(monkeypatch):
    """Handler-level 404 mapping; full HTTP dispatch belongs to AstrBot's web layer."""
    kv = {}
    daily, ui = _make(kv)
    _seed(daily, "u1")
    stale = _ui_with_today(ui, "20260828")
    web = types.ModuleType("astrbot.api.web")
    web.request = types.SimpleNamespace(query={"uid": "u1"})
    monkeypatch.setitem(sys.modules, "astrbot.api.web", web)
    monkeypatch.setattr(sys.modules["astrbot.api"], "web", web, raising=False)
    data, status = asyncio.run(stale.h_daily_detail())
    assert status == 404
    assert data["status"] == "error"


def test_preview_picks_reject_duplicate_cards():
    spread = "羽时三刻"
    card_id = TAROT_CARDS[0]["id"]
    raw = [{"id": card_id, "upright": True} for _ in FORMATIONS[spread]]
    with pytest.raises(ValueError, match="不能重复"):
        WebUI._picks_from_payload(spread, raw)


def test_overview_counts_today_records():
    kv = {}
    daily, ui = _make(kv)
    _seed(daily, "u1")
    _seed(daily, "u2")
    data = asyncio.run(ui.overview())
    assert data["users"] == 2
    assert data["with_spirit"] == 2
    assert data["topics"] == 2
    assert data["stale"] == 0
    assert data["version"] == "0.10.0"
    assert data["settings"]["send_mode"] == "forward"


def test_cards_returns_the_whole_deck():
    _, ui = _make({})
    cards = ui.cards()
    assert len(cards) == len(TAROT_CARDS) == 78
    assert len({card["id"] for card in cards}) == 78


def test_cards_expose_english_names_and_knowledge_summaries():
    _, ui = _make({})
    cards = ui.cards()
    assert all(isinstance(card.get("en"), str) for card in cards)
    assert cards[0]["en"] == TAROT_CARDS[0]["en"]
    assert all(card["up_core"] and card["down_core"] for card in cards)
    assert all(card["theme"] for card in cards if card["suit"] == "major")
    assert all(len(card["up_keywords"]) == 3 and len(card["down_keywords"]) == 3
               for card in cards)


def test_card_detail_exposes_both_orientations_and_canonical_knowledge():
    from data.plugins.astrbot_plugin_star_feather.core.tarot_knowledge import (
        CARD_KNOWLEDGE,
    )

    _, ui = _make({})
    detail = ui.card_detail(PICK["card"]["id"])
    assert detail["cn"] == PICK["card"]["cn"]
    assert detail["up"]["keywords"] and detail["up"]["what"] and detail["up"]["how"]
    assert detail["down"]["keywords"] and detail["down"]["turn"]
    assert detail["knowledge"]["up"]["core"] == CARD_KNOWLEDGE[detail["id"]]["up"]["core"]
    assert detail["knowledge"]["down"]["core"] == CARD_KNOWLEDGE[detail["id"]]["down"]["core"]
    assert detail["knowledge"]["theme"] == CARD_KNOWLEDGE[detail["id"]]["theme"]
    assert detail["knowledge"]["down"]["energy"] == CARD_KNOWLEDGE[detail["id"]]["down"]["energy"]


def test_card_detail_maps_knowledge_for_all_78_cards():
    from data.plugins.astrbot_plugin_star_feather.core.tarot_knowledge import (
        CARD_KNOWLEDGE,
    )

    _, ui = _make({})
    for card in TAROT_CARDS:
        detail = ui.card_detail(card["id"])
        knowledge = detail["knowledge"]
        expected = CARD_KNOWLEDGE[card["id"]]
        assert knowledge["up"]["core"] == expected["up"]["core"]
        assert knowledge["down"]["core"] == expected["down"]["core"]
        assert knowledge["down"]["energy"] == expected["down"]["energy"]
        assert knowledge["theme"] == expected.get("theme", "")
        if card["suit"] == "major":
            assert knowledge["element"] == ""
            assert knowledge["number_stage"] == ""
            assert knowledge["court"] == {}
        else:
            assert knowledge["element"]
            assert knowledge["suit_domain"]
            if card["num"] in ("11", "12", "13", "14"):
                assert knowledge["court"].get("rank")
            else:
                assert knowledge["court"] == {}


def test_card_detail_court_metadata_only_for_minor_court_cards():
    _, ui = _make({})
    for card_id in ("major_11", "major_12", "major_13", "major_14"):
        assert ui.card_detail(card_id)["knowledge"]["court"] == {}, card_id
    court_cards = {
        "wands_11": "侍从", "wands_12": "骑士",
        "wands_13": "王后", "wands_14": "国王",
    }
    for card_id, rank in court_cards.items():
        assert ui.card_detail(card_id)["knowledge"]["court"]["rank"] == rank
    assert ui.card_detail("wands_01")["knowledge"]["court"] == {}


def test_card_detail_rejects_unknown_card():
    _, ui = _make({})
    with pytest.raises(FileNotFoundError):
        ui.card_detail("not-a-card")


def test_spreads_reuse_formation_positions():
    _, ui = _make({})
    spreads = ui.spreads()
    assert [spread["name"] for spread in spreads] == list(FORMATIONS)
    for spread in spreads:
        assert [position["name"] for position in spread["positions"]] == \
            FORMATIONS[spread["name"]]
        assert spread["scenario"]
        for position in spread["positions"]:
            assert position["meaning"] == SPREAD_CONTEXT[spread["name"]][position["name"]]


def test_card_image_is_webp_and_reversed_differs():
    _, ui = _make({})
    upright = ui.card_image(PICK["card"]["id"], True, 120)
    reversed_ = ui.card_image(PICK["card"]["id"], False, 120)
    assert upright["mime"] == "image/webp"
    assert upright["width"] == 120
    raw = base64.b64decode(upright["base64"])
    with Image.open(io.BytesIO(raw)) as img:
        assert img.size == (120, upright["height"])
    assert upright["base64"] != reversed_["base64"]
    assert ui.card_image(PICK["card"]["id"], True, 120) is upright  # 同尺寸只编码一次


@pytest.mark.parametrize("raw,expected_upright", [
    ("1", True),
    ("0", False),
    ("false", False),
    ("False", False),
    (False, False),
])
def test_card_image_handler_parses_false_upright_values(monkeypatch, raw, expected_upright):
    from data.plugins.astrbot_plugin_star_feather.app import webui as webui_module

    _, ui = _make({})
    seen = {}

    async def fake_async(card_id, upright=True, width=180):
        seen["upright"] = upright
        return {"mime": "image/webp"}

    monkeypatch.setattr(ui, "card_image_async", fake_async)
    monkeypatch.setattr(webui_module, "query_params",
                        lambda: {"id": PICK["card"]["id"], "upright": raw, "w": "120"})
    asyncio.run(ui.h_card_image())
    assert seen["upright"] is expected_upright


def test_card_back_image_uses_the_webp_asset():
    from data.plugins.astrbot_plugin_star_feather.render.assets import card_back_path

    path = card_back_path()
    assert path.endswith("背景.webp")
    _, ui = _make({})
    back = ui.card_image("__back__", True, 120)
    assert back["mime"] == "image/webp"
    assert back["width"] == 120
    raw = base64.b64decode(back["base64"])
    with Image.open(io.BytesIO(raw)) as img:
        assert img.size == (120, back["height"])
    # 牌背不随正逆位旋转，且同尺寸复用同一份缓存
    assert ui.card_image("__back__", False, 120) is back


def test_card_image_rejects_unknown_card():
    _, ui = _make({})
    with pytest.raises(FileNotFoundError):
        ui.card_image("not-a-card")


def test_card_image_async_offloads_and_dedupes(monkeypatch):
    import time

    _, ui = _make({})
    card_id = PICK["card"]["id"]
    calls = []
    finished = False

    def slow_card_image(card_id_arg, upright=True, width=180):
        nonlocal finished
        calls.append((card_id_arg, upright, width))
        time.sleep(0.06)
        finished = True
        return {"mime": "image/webp", "width": width, "height": 1, "base64": ""}

    monkeypatch.setattr(ui, "card_image", slow_card_image)

    async def probe():
        await asyncio.sleep(0.01)
        assert finished is False, "缩略图生成阻塞了事件循环"

    async def run():
        first, second, _ = await asyncio.gather(
            ui.card_image_async(card_id, True, 120),
            ui.card_image_async(card_id, True, 120),
            probe(),
        )
        return first, second

    first, second = asyncio.run(run())
    assert first is second
    assert calls == [(card_id, True, 120)]


def test_card_image_handler_awaits_async_path(monkeypatch):
    from data.plugins.astrbot_plugin_star_feather.app import webui as webui_module

    _, ui = _make({})
    seen = {}

    async def fake_async(card_id, upright=True, width=180):
        seen.update(card_id=card_id, upright=upright, width=width)
        return {"mime": "image/webp"}

    monkeypatch.setattr(ui, "card_image_async", fake_async)
    monkeypatch.setattr(webui_module, "query_params",
                        lambda: {"id": PICK["card"]["id"], "upright": "0", "w": "120"})
    result = asyncio.run(ui.h_card_image())
    assert result == {"mime": "image/webp"}
    assert seen == {"card_id": PICK["card"]["id"], "upright": False, "width": 120}


def test_card_image_handler_reports_unreadable_image(monkeypatch):
    from data.plugins.astrbot_plugin_star_feather.app import webui as webui_module

    _, ui = _make({})
    warnings = []

    class StubLog:
        def warning(self, *args, **kwargs):
            warnings.append(args)

    async def broken(card_id, upright=True, width=180):
        raise OSError("broken webp")

    monkeypatch.setattr(ui, "card_image_async", broken)
    monkeypatch.setattr(webui_module, "query_params",
                        lambda: {"id": PICK["card"]["id"], "w": "120"})
    monkeypatch.setattr(webui_module, "log", StubLog())
    result, status = asyncio.run(ui.h_card_image())
    assert status == 500
    assert result == {"status": "error", "message": "牌面图片暂时无法读取"}
    assert warnings


def test_card_image_handler_keeps_404_for_unknown_card(monkeypatch):
    from data.plugins.astrbot_plugin_star_feather.app import webui as webui_module

    _, ui = _make({})

    async def missing(card_id, upright=True, width=180):
        raise FileNotFoundError("没有这张牌")

    monkeypatch.setattr(ui, "card_image_async", missing)
    monkeypatch.setattr(webui_module, "query_params", lambda: {"id": "not-a-card"})
    result, status = asyncio.run(ui.h_card_image())
    assert status == 404
    assert result["status"] == "error"


class _Host:
    def __init__(self):
        self.routes = []

    def register_web_api(self, route, handler, methods, desc):
        self.routes.append((route, methods, desc))


def test_register_needs_host_api_and_uses_plugin_prefix():
    _, ui = _make({})
    assert ui.register(types.SimpleNamespace()) is False

    host = _Host()
    assert ui.register(host) is True
    routes = [route for route, _methods, _desc in host.routes]
    assert len(routes) == 10
    assert all(route.startswith("/astrbot_plugin_star_feather/") for route in routes)
    assert "/astrbot_plugin_star_feather/daily/list" in routes
    assert "/astrbot_plugin_star_feather/card-detail" in routes
    assert "/astrbot_plugin_star_feather/spreads" in routes
    assert "/astrbot_plugin_star_feather/preview/draw" in routes
    assert "/astrbot_plugin_star_feather/preview/interpret" in routes
    assert "/astrbot_plugin_star_feather/preview/followup" in routes


class _PreviewInterp:
    def __init__(self):
        self.calls = 0
        self.last_followup = None
        self.last_interpret = None

    def new_budget(self):
        return types.SimpleNamespace(open_stage=lambda *args, **kwargs: None)

    async def interpret(self, *args, **kwargs):
        self.calls += 1
        self.last_interpret = args
        text = "【第1张·你的当下】预览解读。"
        return Interpretation(text=text, sections=(text,), summary="")

    async def followup(self, **kwargs):
        self.calls += 1
        self.last_followup = kwargs
        return "追问回答"


def _make_preview(kv, enable_ai=True):
    interp = _PreviewInterp()
    daily = DailyFortune(_Ctx(kv), persona="", interpreter=interp)
    settings = types.SimpleNamespace(
        ai=types.SimpleNamespace(enable_ai=enable_ai, spirit_line=True,
                                 structure_check=STRUCTURE_CHECK_LOOSE,
                                 persona="random"),
        output=types.SimpleNamespace(send_mode="forward", daily_card=True),
    )
    clock = types.SimpleNamespace(today=lambda: DAY)
    return WebUI(daily, settings, clock, version="0.10.0"), interp


def test_preview_draw_uses_the_requested_spread():
    ui, _ = _make_preview({})
    data = ui.draw_preview("羽时三刻", "最近怎么样")
    assert data["positions"] == FORMATIONS["羽时三刻"]
    assert len(data["picks"]) == 3
    ids = {card["id"] for card in TAROT_CARDS}
    for pick in data["picks"]:
        assert pick["id"] in ids
        assert pick["keywords"] and pick["what"] and pick["advice"]


def test_preview_draw_rejects_unknown_spread():
    ui, _ = _make_preview({})
    with pytest.raises(ValueError):
        ui.draw_preview("不存在的阵")


def test_preview_interpret_is_opt_in_and_writes_nothing():
    kv = {}
    ui, interp = _make_preview(kv)
    picks = ui.draw_preview("羽签")["picks"]
    raw = [{"id": pick["id"], "upright": pick["upright"]} for pick in picks]
    result = asyncio.run(ui.interpret_preview("羽签", "预览", raw))
    assert result["text"].startswith("【第1张")
    assert interp.calls == 1
    assert kv == {}


def test_preview_interpret_honors_ai_switch():
    ui, interp = _make_preview({}, enable_ai=False)
    with pytest.raises(RuntimeError):
        asyncio.run(ui.interpret_preview(
            "羽签", "", [{"id": "major_00", "upright": True}]))
    assert interp.calls == 0


def test_preview_interpret_rejects_tampered_picks():
    ui, _ = _make_preview({})
    with pytest.raises(ValueError):
        asyncio.run(ui.interpret_preview(
            "羽签", "", [{"id": "not-a-card", "upright": True}]))
    with pytest.raises(ValueError):
        asyncio.run(ui.interpret_preview(
            "羽时三刻", "", [{"id": "major_00", "upright": True}]))


def test_preview_rejects_non_boolean_upright():
    """正逆位只收真布尔：字符串 "false" 不能被 bool() 悄悄转成正位。"""
    ui, _ = _make_preview({})
    card_id = ui.draw_preview("羽签")["picks"][0]["id"]
    for bad in ("false", "true", 0, 1, None):
        with pytest.raises(ValueError):
            ui._picks_from_payload("羽签", [{"id": card_id, "upright": bad}])
    # 字段缺失仍按正位处理（与前端默认一致）
    _, picks = ui._picks_from_payload("羽签", [{"id": card_id}])
    assert picks[0]["upright"] is True


def test_persona_change_is_marked_stale_everywhere():
    kv = {}
    daily, ui = _make(kv)
    _seed(daily, "u1")
    kv["sf_daily_u1"]["persona"] = "gentle"  # 当前实例 persona 是 ""
    detail = asyncio.run(ui.daily_detail("u1"))
    assert detail["stale"] is True
    listing = asyncio.run(ui.daily_list())
    assert listing["items"][0]["stale"] is True
    overview = asyncio.run(ui.overview())
    assert overview["stale"] == 1


def test_overview_counts_beyond_the_list_cap():
    kv = {}
    daily, ui = _make(kv)
    for index in range(201):
        asyncio.run(daily.pick_cached(f"u{index}", DAY))
    data = asyncio.run(ui.overview())
    assert data["users"] == 201


def test_overview_bounds_concurrent_record_reads(monkeypatch):
    """索引再大也只维持固定并发；统计口径与串行版本逐项一致。"""
    daily, ui = _make({})
    uids = [f"u{index}" for index in range(64)]
    inflight = 0
    peak = 0

    async def users_for(today):
        return uids

    async def read_record(uid):
        nonlocal inflight, peak
        inflight += 1
        peak = max(peak, inflight)
        await asyncio.sleep(0)
        inflight -= 1
        number = int(uid[1:])
        if number % 4 == 0:
            return None
        return types.SimpleNamespace(
            date=DAY if number % 3 else "20260828",
            spirit_line="牌灵" if number % 2 else "",
            interps={"事业": "x", "感情": "y"} if number % 5 == 0 else {},
            prompt_v="old" if number % 7 == 0 else daily.prompt_version,
            persona=daily.persona,
            card_id="major_00" if number % 2 else "wands_01",
        )

    monkeypatch.setattr(daily, "users_for", users_for)
    monkeypatch.setattr(daily, "read_record", read_record)
    data = asyncio.run(ui.overview())

    expected_active = expected_spirit = expected_topics = expected_stale = 0
    for number in range(len(uids)):
        if number % 4 == 0 or number % 3 == 0:
            continue
        expected_active += 1
        if number % 2:
            expected_spirit += 1
        if number % 5 == 0:
            expected_topics += 2
        if number % 7 == 0:
            expected_stale += 1

    assert 1 < peak <= 8
    assert data["users"] == expected_active
    assert data["with_spirit"] == expected_spirit
    assert data["topics"] == expected_topics
    assert data["stale"] == expected_stale


def test_bounded_reads_keep_index_order(monkeypatch):
    """并发读取按 uids 下标回填，返回顺序不受完成先后影响。"""
    daily, ui = _make({})
    uids = [f"u{index}" for index in range(20)]

    async def read_record(uid):
        index = int(uid[1:])
        # 越靠前的用户越慢，完成顺序与索引顺序相反
        await asyncio.sleep(0.002 * (len(uids) - index) / 10)
        return types.SimpleNamespace(uid=uid)

    monkeypatch.setattr(daily, "read_record", read_record)
    records = asyncio.run(ui._read_records_bounded(uids))
    assert [record.uid for record in records] == uids


def test_card_image_cache_stays_bounded():
    _, ui = _make({})
    for width in range(60, 160):
        ui.card_image(PICK["card"]["id"], True, width)
    assert len(ui._thumbs) == 96


def test_strict_structure_failure_marks_record_stale():
    kv = {}
    daily, ui = _make(kv, structure_check=STRUCTURE_CHECK_STRICT)
    _seed(daily, "u1")
    assert asyncio.run(ui.daily_detail("u1"))["stale"] is False
    topic = next(iter(kv["sf_daily_u1"]["interps"]))
    kv["sf_daily_u1"]["interps"][topic] = "【第1张·】没有位置名的旧解读"
    assert asyncio.run(ui.daily_detail("u1"))["stale"] is True
    assert asyncio.run(ui.daily_list())["items"][0]["stale"] is True
    assert asyncio.run(ui.overview())["stale"] == 1


def _make_preview_with_followup(kv, **over):
    ui, interp = _make_preview(kv)
    options = {"webui_enabled": True, "allow_clarifier": True,
               "max_turns": 2, "budget_seconds": 20.0}
    options.update(over)
    ui.settings.followup = types.SimpleNamespace(**options)
    return ui, interp


def test_preview_followup_respects_webui_switch():
    ui, interp = _make_preview_with_followup({}, webui_enabled=False)
    with pytest.raises(RuntimeError, match="配置中关闭"):
        asyncio.run(ui.followup_preview(
            "羽签", "问题", [{"id": "major_00", "upright": True}],
            followup_question="继续"))
    assert interp.calls == 0


def test_preview_followup_clarifier_switch_and_round_limit():
    raw = [{"id": "major_00", "upright": True}]
    ui, interp = _make_preview_with_followup({}, allow_clarifier=False, max_turns=1)
    data = asyncio.run(ui.followup_preview(
        "羽签", "问题", raw, followup_question="补抽 我该怎么做"))
    assert data["text"] == "追问回答"
    assert data["clarifier"] is None and data["clarifier_just_drawn"] is False
    assert interp.last_followup["clarifier"] is None
    assert data["max_turns"] == 1
    with pytest.raises(RuntimeError, match="上限（1/1 轮）"):
        asyncio.run(ui.followup_preview(
            "羽签", "问题", raw, followup_question="再问",
            history=[{"question": "问", "answer": "答"}]))

    ui2, _ = _make_preview_with_followup({}, allow_clarifier=True)
    data2 = asyncio.run(ui2.followup_preview(
        "羽签", "问题", raw, followup_question="补抽 我该怎么做"))
    assert data2["clarifier"] is not None and data2["clarifier_just_drawn"] is True
    assert data2["clarifier"]["id"] != "major_00"


def test_preview_interpret_passes_question_domain_to_detail():
    ui, interp = _make_preview({})
    raw = [{"id": "wands_01", "upright": True}]
    asyncio.run(ui.interpret_preview("羽签", "最近财运怎么样", raw))
    detail = interp.last_interpret[5]
    assert "问题域参考：财务—" in detail
