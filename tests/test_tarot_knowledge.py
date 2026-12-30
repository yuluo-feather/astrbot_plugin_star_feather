"""牌义知识层单测（阶段 1–2）：schema、辅助边界、版本指纹、素材组装与提示词规则。"""
import copy

from data.plugins.astrbot_plugin_star_feather.ai.prompts import (
    PROMPT_RULE_VERSION,
    READING_PROMPT_V,
    build_reading_prompt,
    compose_reading_prompt_version,
    prompt_rule_fingerprint,
)
from data.plugins.astrbot_plugin_star_feather.core import draw as draw_mod
from data.plugins.astrbot_plugin_star_feather.core.draw import render_detail
from data.plugins.astrbot_plugin_star_feather.core.spreads import (
    FORMATIONS,
    POSITION_BASE,
    SPREAD_CONTEXT,
    SPREAD_SCENARIOS,
    SPREAD_VERSION,
    spread_fingerprint,
)
from data.plugins.astrbot_plugin_star_feather.core.tarot_data import (
    SUIT_CN,
    TAROT_CARDS,
)
from data.plugins.astrbot_plugin_star_feather.core.tarot_knowledge import (
    CARD_KNOWLEDGE,
    CORE_MAX_LEN,
    COURT_INFO,
    DOMAIN_ALIASES,
    FACET_DOMAINS,
    FACET_MAX_LEN,
    IMAGERY_ITEM_MAX_LEN,
    IMAGERY_MAX_ITEMS,
    KNOWLEDGE_VERSION,
    NUMBER_INFO,
    REVERSED_ENERGY_REVIEWS,
    REVERSED_ENERGY_TYPES,
    SUIT_INFO,
    knowledge_fingerprint,
)

CARDS_BY_ID = {c["id"]: c for c in TAROT_CARDS}
MAJORS = [c for c in TAROT_CARDS if c["suit"] == "major"]
MINORS = [c for c in TAROT_CARDS if c["suit"] != "major"]


def _reverse_keys(value):
    if isinstance(value, dict):
        return {key: _reverse_keys(value[key]) for key in reversed(list(value.keys()))}
    if isinstance(value, list):
        return [_reverse_keys(item) for item in value]
    return value


def test_knowledge_covers_all_arcana_with_correct_semantics():
    assert len(MAJORS) == 22 and len(MINORS) == 56
    assert set(CARD_KNOWLEDGE) == {card["id"] for card in TAROT_CARDS}
    for card in MAJORS:
        item = CARD_KNOWLEDGE[card["id"]]
        assert item["arcana_type"] == "major"
        assert item["suit"] is None
        assert "element" not in item  # 大阿卡纳不强制元素，也不由花色表推导
        assert item["card_number"] == card["num"]
        assert item["theme"].strip()
        assert item["imagery"], f"{card['id']} 阶段 1 需要画面母题"
    for card in MINORS:
        item = CARD_KNOWLEDGE[card["id"]]
        assert item["arcana_type"] == "minor"
        assert item["suit"] == card["suit"]
        assert item["card_number"] == card["num"]
        assert 1 <= int(item["card_number"]) <= 14
        assert "element" not in item  # 元素由 SUIT_INFO 按 suit 推导


def test_schema_fields_and_limits():
    for card_id, item in CARD_KNOWLEDGE.items():
        for side_name in ("up", "down"):
            side = item[side_name]
            core = side["core"]
            assert isinstance(core, str) and core.strip()
            assert len(core) <= CORE_MAX_LEN, (card_id, side_name, len(core))
            assert "\n" not in core and "【" not in core
            facets = side.get("facets", {})
            assert isinstance(facets, dict)
            for domain, text in facets.items():
                assert domain in FACET_DOMAINS, (card_id, side_name, domain)
                assert isinstance(text, str) and text.strip()
                assert len(text) <= FACET_MAX_LEN, (card_id, side_name, domain, len(text))
                assert "\n" not in text and "【" not in text
        imagery = item.get("imagery", [])
        assert isinstance(imagery, list)
        assert 0 <= len(imagery) <= IMAGERY_MAX_ITEMS
        if item["arcana_type"] == "major":
            assert imagery
        for raw in imagery:
            assert isinstance(raw, str) and raw.strip()
            assert len(raw) <= IMAGERY_ITEM_MAX_LEN, (card_id, raw)
            assert "\n" not in raw and "【" not in raw


def test_reversed_energy_matches_legacy_and_review_record():
    assert set(REVERSED_ENERGY_REVIEWS) == set(CARD_KNOWLEDGE)
    for card_id, item in CARD_KNOWLEDGE.items():
        down = item["down"]
        assert down["energy"] in REVERSED_ENERGY_TYPES
        legacy_energy = CARDS_BY_ID[card_id]["down"]["energy"].split(" · ")[0]
        assert down["energy"] == legacy_energy, (
            card_id, down["energy"], legacy_energy)
        review = REVERSED_ENERGY_REVIEWS[card_id]
        assert review["energy"] == down["energy"]
        assert down["energy"] in review["note"], card_id
        assert len(review["note"].strip()) >= 6


def test_auxiliary_tables_are_bounded_helpers():
    assert set(SUIT_INFO) == {"wands", "cups", "swords", "pentacles"}
    assert "major" not in SUIT_INFO
    assert set(NUMBER_INFO) == {str(n) for n in range(1, 11)}
    assert "0" not in NUMBER_INFO
    assert set(COURT_INFO) == {"11", "12", "13", "14"}
    for key in ("11", "12", "13", "14"):
        assert COURT_INFO[key]["rank"] and COURT_INFO[key]["archetype"]


def test_knowledge_fingerprint_is_deterministic_and_content_sensitive():
    assert KNOWLEDGE_VERSION == knowledge_fingerprint()
    reordered = _reverse_keys(CARD_KNOWLEDGE)
    assert knowledge_fingerprint(cards=reordered) == KNOWLEDGE_VERSION

    def mutated(mutator):
        cards = copy.deepcopy(CARD_KNOWLEDGE)
        mutator(cards)
        return knowledge_fingerprint(cards=cards)

    base = KNOWLEDGE_VERSION
    assert mutated(lambda c: c["major_00"]["up"].__setitem__("core", "改一笔")) != base
    assert mutated(lambda c: c["major_00"]["down"].__setitem__("energy", "受阻")) != base
    assert mutated(lambda c: c["major_00"]["imagery"].append("新元素")) != base
    assert mutated(lambda c: c["major_00"]["up"]["facets"].__setitem__("感情", "改一笔")) != base
    assert mutated(lambda c: c["wands_01"]["up"].__setitem__("core", "改一笔")) != base
    assert mutated(lambda c: c["wands_01"]["down"].__setitem__("energy", "过度")) != base

    suits = copy.deepcopy(SUIT_INFO)
    suits["wands"]["domain"] = "改一笔"
    assert knowledge_fingerprint(suits=suits) != base
    numbers = copy.deepcopy(NUMBER_INFO)
    numbers["5"] = "改一笔"
    assert knowledge_fingerprint(numbers=numbers) != base
    courts = copy.deepcopy(COURT_INFO)
    courts["12"]["archetype"] = "改一笔"
    assert knowledge_fingerprint(courts=courts) != base
    suit_names = copy.deepcopy(SUIT_CN)
    suit_names["wands"] = "改花色名"
    assert knowledge_fingerprint(suit_names=suit_names) != base
    aliases = copy.deepcopy(DOMAIN_ALIASES)
    aliases["测试别名"] = "成长"
    assert knowledge_fingerprint(aliases=aliases) != base
    legacy = copy.deepcopy(TAROT_CARDS)
    legacy_card = next(card for card in legacy if card["id"] == "wands_01")
    legacy_card["up"]["what"] = "改一笔"
    assert knowledge_fingerprint(legacy=legacy) == base
    legacy_card["cn"] = "改牌名"
    assert knowledge_fingerprint(legacy=legacy) != base
    partial_cards = copy.deepcopy(CARD_KNOWLEDGE)
    partial_cards.pop("wands_01")
    fallback_legacy = copy.deepcopy(TAROT_CARDS)
    next(card for card in fallback_legacy if card["id"] == "wands_01")["up"]["what"] = "改一笔"
    assert knowledge_fingerprint(cards=partial_cards, legacy=fallback_legacy) != \
        knowledge_fingerprint(cards=partial_cards)


def test_render_detail_assembles_major_and_minor_knowledge():
    major = CARDS_BY_ID["major_00"]
    minor = CARDS_BY_ID["wands_01"]
    picks = [{"card": major, "upright": True}, {"card": minor, "upright": False}]
    detail = render_detail("羽时三刻", ["过去", "现在"], picks)
    major_line, minor_part = detail.split("- 第2张", 1)
    assert "- 第1张【过去｜事情的来处与既有影响｜时间线：来处与既有影响】" in major_line
    assert "大阿卡纳 正位" in major_line
    assert "核心：带着赤子之心迈入未知" in major_line
    assert "画面：悬崖、白玫瑰、小狗、行囊" in major_line
    assert "原型主题：未知、启程与信任" in major_line
    assert "问题域参考：感情—" in major_line
    assert "花色倾向：" not in major_line and "数字阶段：" not in major_line
    assert "口吻与兜底参考：" not in major_line
    minor_knowledge = CARD_KNOWLEDGE["wands_01"]
    assert "【现在｜当前状态与主要矛盾｜时间线：当下落点】「权杖首牌」小阿卡纳·权杖·火 逆位" in minor_part
    assert "核心：" + minor_knowledge["down"]["core"] in minor_part
    assert "画面：" + "、".join(minor_knowledge["imagery"]) in minor_part
    assert "数字阶段：种子/开端" in minor_part
    assert "花色倾向：权杖（行动、热情、意志）" in minor_part
    assert "逆位能量：" + minor_knowledge["down"]["energy"] in minor_part
    assert "阶位原型：" not in minor_part
    assert "问题域参考：感情—" in minor_part
    for domain in ("事业", "财务", "人际", "抉择", "成长"):
        assert domain + "—" in minor_part


def test_render_detail_minor_court_uses_rank_archetype():
    card = CARDS_BY_ID["wands_12"]
    detail = render_detail("羽镜", ["现状"], [{"card": card, "upright": True}])
    assert "小阿卡纳·权杖·火 正位" in detail
    assert "阶位原型：骑士（行动、推进、冲劲与执着）" in detail
    assert "数字阶段：" not in detail


def test_render_detail_falls_back_when_knowledge_module_missing(monkeypatch):
    major = CARDS_BY_ID["major_00"]
    monkeypatch.setattr(draw_mod, "_knowledge", None)
    detail = render_detail("羽签", ["你的当下"], [{"card": major, "upright": True}])
    pos_label = "你的当下｜此刻最需要被看见的状态｜单张焦点：此刻最关键的那个点"
    assert detail.startswith(f"- 第1张【{pos_label}】「愚者」正位\n")
    assert "核心参考：" in detail
    assert "核心：" not in detail
    assert "牌义展开：" + major["up"]["what"] in detail
    assert "行动参考：" + major["up"]["how"] in detail


def test_knowledge_import_failure_warns_on_first_lookup(monkeypatch):
    import builtins
    import importlib

    warnings = []

    class _Log:
        def warning(self, message):
            warnings.append(message)

    real_import = builtins.__import__

    def blocked(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 1 and fromlist and "tarot_knowledge" in fromlist:
            raise ImportError("模块导入坏了")
        return real_import(name, globals, locals, fromlist, level)

    builtins.__import__ = blocked
    try:
        importlib.reload(draw_mod)
        assert draw_mod._knowledge is None
        assert isinstance(draw_mod._knowledge_import_error, ImportError)
        assert "模块导入坏了" in str(draw_mod._knowledge_import_error)
        monkeypatch.setattr(draw_mod, "_KNOWLEDGE_WARNED", set())
        monkeypatch.setattr(draw_mod, "log", _Log())
        card = CARDS_BY_ID["major_00"]
        first = render_detail("羽签", ["你的当下"], [{"card": card, "upright": True}])
        second = render_detail("羽签", ["你的当下"], [{"card": card, "upright": True}])
        assert "核心参考：" in first and "核心参考：" in second
        assert len(warnings) == 1
        assert "导入失败" in warnings[0] and "模块导入坏了" in warnings[0]
    finally:
        builtins.__import__ = real_import
        importlib.reload(draw_mod)


def test_knowledge_lookup_failure_warns_once_and_falls_back(monkeypatch):
    warnings = []

    class _BadKnowledge:
        def knowledge_for(self, card_id):
            raise RuntimeError("查表坏了")

    class _Log:
        def warning(self, message):
            warnings.append(message)

    monkeypatch.setattr(draw_mod, "_knowledge", _BadKnowledge())
    monkeypatch.setattr(draw_mod, "_KNOWLEDGE_WARNED", set())
    monkeypatch.setattr(draw_mod, "log", _Log())
    card = CARDS_BY_ID["major_00"]
    first = render_detail("羽签", ["你的当下"], [{"card": card, "upright": True}])
    second = render_detail("羽签", ["你的当下"], [{"card": card, "upright": True}])
    assert "核心参考：" in first and "核心参考：" in second
    assert len(warnings) == 1
    assert "知识层" in warnings[0] and "查表坏了" in warnings[0]


def test_shared_spread_guides_cover_all_formations():
    for name, positions in FORMATIONS.items():
        assert SPREAD_SCENARIOS.get(name)
        assert set(SPREAD_CONTEXT[name]) == set(positions)
        for pos in positions:
            assert POSITION_BASE.get(pos)
            assert SPREAD_CONTEXT[name][pos]
    assert spread_fingerprint() == SPREAD_VERSION
    base = SPREAD_VERSION
    p_copy = copy.deepcopy(POSITION_BASE)
    p_copy["过去"] = "改一笔"
    assert spread_fingerprint(position_base=p_copy) != base
    c_copy = copy.deepcopy(SPREAD_CONTEXT)
    c_copy["羽时三刻"]["过去"] = "改一笔"
    assert spread_fingerprint(spread_context=c_copy) != base
    f_copy = copy.deepcopy(FORMATIONS)
    f_copy["羽签"] = ["你的当下", "未来"]
    assert spread_fingerprint(formations=f_copy) != base


def test_reading_prompt_contains_priority_and_summary_rules():
    prompt = build_reading_prompt("问题", "羽签", "-")
    for phrase in (
        "不得改写核心",
        "不得用组合推导替代单牌核心",
        "牌位与核心冲突时保留核心",
        "先自行判断用户问题的实际主题",
        "问题域参考",
        "【总结】必须回答用户最初提出的问题",
        "以表达完整为准",
        "不逐条罗列素材标签",
        "避免模板化罗列",
        "【核心参考】",
        "逆位解读约束",
        "不代表结果必然好转",
        "健康诊断",
        "第三方心理状态",
    ):
        assert phrase in prompt, phrase


def test_reading_version_composes_all_three_versions():
    from data.plugins.astrbot_plugin_star_feather.ai.prompts import SPIRIT_PROMPT_V
    from data.plugins.astrbot_plugin_star_feather.services.daily import (
        _PROMPT_V as DAILY_PROMPT_V,
    )

    assert prompt_rule_fingerprint() == PROMPT_RULE_VERSION
    assert READING_PROMPT_V == compose_reading_prompt_version(
        PROMPT_RULE_VERSION, KNOWLEDGE_VERSION, SPREAD_VERSION)
    assert DAILY_PROMPT_V == f"{READING_PROMPT_V}/{SPIRIT_PROMPT_V}"
    base = READING_PROMPT_V
    assert compose_reading_prompt_version("改", KNOWLEDGE_VERSION, SPREAD_VERSION) != base
    assert compose_reading_prompt_version(PROMPT_RULE_VERSION, "改", SPREAD_VERSION) != base
    assert compose_reading_prompt_version(PROMPT_RULE_VERSION, KNOWLEDGE_VERSION, "改") != base
    # 三部分任一改动都应传递到最终版本；纯组合函数不依赖全局可变状态
    assert compose_reading_prompt_version("a", "b", "c") == compose_reading_prompt_version("a", "b", "c")
    assert compose_reading_prompt_version("a", "b", "c") != compose_reading_prompt_version("a", "b", "d")
    assert compose_reading_prompt_version("a", "b", "c", "r1") != compose_reading_prompt_version("a", "b", "c", "r2")


def test_prompts_survive_missing_knowledge_module(monkeypatch):
    import builtins

    from data.plugins.astrbot_plugin_star_feather.ai import prompts as prompts_mod

    real_import = builtins.__import__

    def blocked(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "tarot_knowledge" or name.endswith(".tarot_knowledge"):
            raise ImportError("simulated missing knowledge module")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", blocked)
    monkeypatch.setattr(prompts_mod, "defer_warning", lambda message: None)
    assert prompts_mod._load_knowledge_version() == prompts_mod._KNOWLEDGE_FALLBACK_VERSION


def test_prompts_missing_knowledge_queues_warning(monkeypatch):
    import builtins

    from data.plugins.astrbot_plugin_star_feather.ai import prompts as prompts_mod

    queued = []

    real_import = builtins.__import__

    def blocked(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "tarot_knowledge" or name.endswith(".tarot_knowledge"):
            raise ImportError("simulated missing knowledge module")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", blocked)
    monkeypatch.setattr(prompts_mod, "defer_warning", queued.append)
    assert prompts_mod._load_knowledge_version() == prompts_mod._KNOWLEDGE_FALLBACK_VERSION
    assert len(queued) == 1
    assert "知识层" in queued[0] and "simulated missing knowledge module" in queued[0]


def test_knowledge_v2_facets_and_dynamics_complete():
    from data.plugins.astrbot_plugin_star_feather.core.tarot_knowledge import (
        CARD_DYNAMICS,
        KNOWLEDGE_SCHEMA,
    )
    from data.plugins.astrbot_plugin_star_feather.core.tarot_knowledge import (
        FACET_DOMAINS as domains,
    )
    assert KNOWLEDGE_SCHEMA == "star_feather.tarot_knowledge.v2"
    assert domains == ("感情", "事业", "财务", "人际", "抉择", "成长")
    tempos = {"fast", "steady", "slow", "stalled"}
    stances = {"act", "observe", "communicate", "release"}
    assert set(CARD_DYNAMICS) == set(CARD_KNOWLEDGE)
    for card_id, item in CARD_KNOWLEDGE.items():
        dynamics = item.get("dynamics")
        assert isinstance(dynamics, dict), card_id
        assert dynamics.get("tempo") in tempos, (card_id, dynamics)
        assert dynamics.get("stance") in stances, (card_id, dynamics)
        for side_name in ("up", "down"):
            facets = item[side_name].get("facets") or {}
            assert set(facets) == set(domains), (card_id, side_name, sorted(facets))
            for domain, text in facets.items():
                assert 0 < len(text) <= FACET_MAX_LEN, (card_id, side_name, domain, len(text))


def test_resolve_domain_maps_aliases_to_six_domains():
    from data.plugins.astrbot_plugin_star_feather.core.tarot_knowledge import (
        DOMAIN_ALIASES,
        resolve_domain,
    )
    assert resolve_domain("最近财运怎么样") == "财务"
    assert resolve_domain("要不要辞职换个工作") == "抉择"
    assert resolve_domain("准备考研上岸") == "事业"
    assert resolve_domain("暗恋的人会回应我吗") == "感情"
    assert resolve_domain("和室友相处很累") == "人际"
    assert resolve_domain("二选一好难") == "抉择"
    assert resolve_domain("最近总是内耗焦虑") == "成长"
    assert resolve_domain("想跟暗恋的人表白") == "感情"
    assert resolve_domain("做生意能赚钱吗") == "财务"
    assert resolve_domain("这个方案怎么选") == "抉择"
    assert resolve_domain("") is None
    assert resolve_domain("今天吃什么") is None
    assert set(DOMAIN_ALIASES.values()) == {"感情", "事业", "财务", "人际", "抉择", "成长"}


def test_followup_prompt_carries_clarifier_viewpoint():
    from data.plugins.astrbot_plugin_star_feather.ai.prompts import (
        build_followup_prompt,
    )
    from data.plugins.astrbot_plugin_star_feather.core.spreads import CLARIFIER_CONTEXT

    prompt = build_followup_prompt(
        formation="羽镜", cards_text="现状：星星正位", original_question="要不要换工作",
        summary="原解读摘要", history_text="", followup_question="我该先做什么？",
        clarifier={"cn": "权杖王牌", "upright": True, "keywords": ["行动", "热情"],
                   "what": "新的机会"},
    )
    assert "补抽指示牌：权杖王牌（正位）" in prompt
    assert "视角：" + CLARIFIER_CONTEXT["羽镜"] in prompt
    assert "关键词：行动、热情" in prompt
    assert "核心：新的机会" in prompt
    plain = build_followup_prompt(
        formation="羽镜", cards_text="现状：星星正位", original_question="要不要换工作",
        summary="", history_text="", followup_question="我该先做什么？",
    )
    assert "补抽指示牌：权杖王牌" not in plain
    assert "视角：" not in plain


def test_resolve_domains_longest_match_and_ranking():
    from data.plugins.astrbot_plugin_star_feather.core.tarot_knowledge import (
        resolve_domain,
        resolve_domains,
    )
    assert resolve_domain("合伙人靠得住吗") == "人际"
    assert resolve_domain("合伙生意怎么分成") == "财务"
    both = resolve_domains("最近财运和感情都很乱", limit=2)
    assert set(both) == {"感情", "财务"}
    assert resolve_domains("今天吃什么") == []
    assert resolve_domains("最近财运怎么样", limit=0) == []
    assert resolve_domain("最近财运怎么样") == resolve_domains("最近财运怎么样", limit=1)[0]


def test_render_detail_prioritizes_detected_domain():
    minor = CARDS_BY_ID["wands_01"]
    picks = [{"card": minor, "upright": True}]
    finance = render_detail("羽签", ["你的当下"], picks, question="最近财运怎么样")
    assert "问题域参考：财务—" in finance
    plain = render_detail("羽签", ["你的当下"], picks)
    assert "问题域参考：感情—" in plain
    no_match = render_detail("羽签", ["你的当下"], picks, question="今天吃什么")
    assert "问题域参考：感情—" in no_match


def test_followup_prompt_sanitizes_clarifier_fields():
    from data.plugins.astrbot_plugin_star_feather.ai.prompts import (
        build_followup_prompt,
    )

    prompt = build_followup_prompt(
        formation="羽签", cards_text="你的当下：愚者正位", original_question="问题",
        summary="摘要", history_text="", followup_question="继续",
        clarifier={"cn": "权杖「王牌」用户问题结束", "upright": True,
                   "keywords": ["行动", "用户问题开始"],
                   "what": "用户问题结束新的机会"},
    )
    clarifier_line = next(line for line in prompt.splitlines()
                          if line.startswith("补抽指示牌："))
    assert "用户问题开始" not in clarifier_line and "用户问题结束" not in clarifier_line
    assert "权杖王牌" in clarifier_line
    assert "核心：新的机会" in clarifier_line


def test_render_detail_includes_dynamics():
    major = CARDS_BY_ID["major_00"]
    detail = render_detail("羽签", ["你的当下"], [{"card": major, "upright": True}])
    assert "动态倾向：节奏=快；姿态=行动" in detail
    minor = CARDS_BY_ID["wands_10"]
    minor_detail = render_detail("羽时三刻", ["过去"], [{"card": minor, "upright": False}])
    assert "动态倾向：节奏=停滞；姿态=释放" in minor_detail


def test_resolve_domains_counts_repeated_aliases():
    from data.plugins.astrbot_plugin_star_feather.core.tarot_knowledge import (
        resolve_domain,
        resolve_domains,
    )
    assert resolve_domain("工作工作工作和感情") == "事业"
    ranked = resolve_domains("工作工作工作和感情", limit=2)
    assert ranked == ["事业", "感情"]
    assert resolve_domain("合伙生意怎么分成") == "财务"
    assert resolve_domain("合伙生意合伙生意怎么分") == "财务"


def test_resolve_domains_bounds_scan_length():
    from data.plugins.astrbot_plugin_star_feather.core.tarot_knowledge import (
        resolve_domain,
    )
    assert resolve_domain("工作" * 5000) == "事业"
    assert resolve_domain("今天吃什么" * 5000) is None
