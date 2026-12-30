"""抽牌与牌面文本：纯函数，不依赖框架、不碰存储与 AI。

塔罗的「本体」只剩这些：抽什么牌、每张牌展示什么、无 AI 时怎么把牌义写成文字。
渲染、发送、缓存都不在这里。
"""
import random as _random
from typing import Any

from .log import log
from .models import Pick
from .ports import Rng
from .spreads import FORMATIONS, POSITION_BASE, SPREAD_CONTEXT
from .tarot_data import SUIT_CN, TAROT_CARDS, meaning_text

# 牌面素材（render_detail 输出）的格式/算法版本：改动了提示词素材的拼装规则、
# dynamics 输出或问题域前置等行为时递增，READING_PROMPT_V 随之变化使旧缓存失效。
RENDER_DETAIL_VERSION = "2"

_knowledge: Any = None
_knowledge_import_error: Exception | None = None
_KNOWLEDGE_WARNED: set[str] = set()


def _warn_knowledge_fallback(reason: str, error: Exception | None = None) -> None:
    """知识层故障只提示一次，避免回退路径在每次渲染时刷屏。"""
    if reason in _KNOWLEDGE_WARNED:
        return
    _KNOWLEDGE_WARNED.add(reason)
    detail = f"：{error}" if error else ""
    log.warning(f"牌义知识层不可用（{reason}{detail}），AI 解读素材回退旧格式")


try:  # 新知识层缺失或损坏时退回旧素材格式（回退契约）
    from . import tarot_knowledge as _knowledge_module
    _knowledge = _knowledge_module
except Exception as exc:
    _knowledge = None
    _knowledge_import_error = exc
    # 不在导入期告警：模块 import 发生在宿主 logger 绑定之前，warning 会被
    # 中立门面的 no-op 目标吞掉，还会先占用去重集合；首次查表时再统一报一次。


def draw(formation: str, rng: Rng | None = None) -> tuple[list[str], list[Pick]]:
    """从 78 张牌里无放回抽 len(阵位) 张，正逆位各 50%。

    Args:
        formation: 牌阵名，必须在 spreads.FORMATIONS 里。
        rng: 随机源，默认全局 random；测试可注入固定种子。

    Returns:
        (牌位名列表, 抽中的牌列表)。
    """
    positions = list(FORMATIONS[formation])
    source = rng if rng is not None else _random
    cards = source.sample(TAROT_CARDS, len(positions))
    return positions, [Pick(card=card, upright=source.random() < 0.5) for card in cards]


def pick_info(pick: Pick) -> tuple[str, str, str, str]:
    """一张牌的展示信息四元组：(花色, 牌名, 正/逆位, 对应牌义)。"""
    card = pick["card"]
    upright = bool(pick["upright"])
    return (card["suit"], card["cn"], "正位" if upright else "逆位",
            meaning_text(card, upright))


def render_text(formation: str, positions: list[str], picks: list[Pick]) -> str:
    """本地牌义兜底文案：AI 解读拿不到时全靠它撑场面。"""
    lines = [f"🔮 牌阵：{formation}", "─" * 28]
    for i, (pos, pick) in enumerate(zip(positions, picks), 1):
        _, cn, state, meaning = pick_info(pick)
        # 牌名已自带花色，别再补「（花色）」——红线 test_core 会拦。
        lines.append(f"🃏 第{i}张 ·【{pos}】\n「{cn}」{state}\n   {meaning}")
    return "\n".join(lines)


def _knowledge_for(card_id: str):
    if _knowledge is None:
        _warn_knowledge_fallback("导入失败", _knowledge_import_error)
        return None
    try:
        return _knowledge.knowledge_for(card_id)
    except Exception as exc:
        _warn_knowledge_fallback("查询失败", exc)
        return None


def _position_label(formation: str, pos: str) -> str:
    base = POSITION_BASE.get(pos, "")
    context = SPREAD_CONTEXT.get(formation, {}).get(pos, "")
    parts = [pos]
    if base:
        parts.append(base)
    if context and context != base:
        parts.append(context)
    return "｜".join(parts)


def _card_meta(card: dict, knowledge: dict) -> str:
    if knowledge.get("arcana_type") == "minor":
        suit = knowledge.get("suit") or card.get("suit", "")
        suit_cn = SUIT_CN.get(suit, suit)
        info = getattr(_knowledge, "SUIT_INFO", {}).get(suit, {}) if _knowledge else {}
        element = info.get("element", "")
        return f"小阿卡纳·{suit_cn}·{element}" if element else f"小阿卡纳·{suit_cn}"
    return "大阿卡纳"


_DYNAMICS_TEMPO_CN = {
    "fast": "快",
    "steady": "稳",
    "slow": "慢",
    "stalled": "停滞",
}
_DYNAMICS_STANCE_CN = {
    "act": "行动",
    "observe": "观察",
    "communicate": "沟通",
    "release": "释放",
}


def _knowledge_block(index: int, pos_label: str, card: dict, upright: bool,
                     knowledge: dict, state: str,
                     preferred_domain: str | None = None) -> str:
    side = knowledge.get("up" if upright else "down") or {}
    lines = [f"- 第{index}张【{pos_label}】「{card.get('cn', '')}」"
             f"{_card_meta(card, knowledge)} {state}"]
    if side.get("core"):
        lines.append(f"  核心：{side['core']}")
    dynamics = knowledge.get("dynamics") or {}
    if dynamics:
        tempo = str(dynamics.get("tempo", "") or "").strip()
        stance = str(dynamics.get("stance", "") or "").strip()
        parts = []
        if tempo:
            parts.append("节奏=" + _DYNAMICS_TEMPO_CN.get(tempo, tempo))
        if stance:
            parts.append("姿态=" + _DYNAMICS_STANCE_CN.get(stance, stance))
        if parts:
            lines.append("  动态倾向：" + "；".join(parts))
    imagery = knowledge.get("imagery") or []
    if imagery:
        lines.append("  画面：" + "、".join(imagery))
    if knowledge.get("arcana_type") == "minor":
        number = str(knowledge.get("card_number", ""))
        court = getattr(_knowledge, "COURT_INFO", {}).get(number) if _knowledge else None
        if court:
            lines.append(f"  阶位原型：{court['rank']}（{court['archetype']}）")
        else:
            number_info = getattr(_knowledge, "NUMBER_INFO", {}).get(number) if _knowledge else ""
            if number_info:
                lines.append(f"  数字阶段：{number_info}")
        suit = knowledge.get("suit") or card.get("suit", "")
        suit_info = getattr(_knowledge, "SUIT_INFO", {}).get(suit, {}) if _knowledge else {}
        if suit_info:
            lines.append(f"  花色倾向：{SUIT_CN.get(suit, suit)}（{suit_info.get('domain', '')}）")
        if knowledge.get("theme"):
            lines.append(f"  辅助主题：{knowledge['theme']}")
    elif knowledge.get("theme"):
        lines.append(f"  原型主题：{knowledge['theme']}")
    if not upright and side.get("energy"):
        lines.append(f"  逆位能量：{side['energy']}")
    facets = side.get("facets") or {}
    if facets:
        order = getattr(_knowledge, "FACET_DOMAINS", ()) if _knowledge else ()
        domains = [domain for domain in order if domain in facets]
        domains += [domain for domain in facets if domain not in domains]
        if preferred_domain and preferred_domain in domains:
            domains.remove(preferred_domain)
            domains.insert(0, preferred_domain)
        lines.append("  问题域参考：" + "；".join(
            f"{domain}—{facets[domain]}" for domain in domains))
    return "\n".join(lines) + "\n"


def _fallback_block(index: int, pos_label: str, card: dict, upright: bool, state: str) -> str:
    """未收录知识时的旧牌义素材：拆成带标签字段，和知识卡遵守同一套提示词口径。"""
    side = card.get("up" if upright else "down") or {}
    keywords = "、".join(str(k) for k in (side.get("keywords") or []))
    energy = str(side.get("energy") or "").strip()
    what = str(side.get("what") or "").strip()
    tail = str(side.get("how") or side.get("turn") or "").strip()
    lines = [f"- 第{index}张【{pos_label}】「{card.get('cn', '')}」{state}"]
    if keywords:
        lines.append(f"  核心参考：{keywords}")
    if energy:
        lines.append(f"  {'正位' if upright else '逆位'}能量：{energy}")
    if what:
        lines.append(f"  牌义展开：{what}")
    if tail:
        lines.append(f"  行动参考：{tail}")
    return "\n".join(lines) + "\n"


def render_detail(formation: str, positions: list[str], picks: list[Pick],
                  question: str = "") -> str:
    """送 AI 的牌面素材：只做查询与组装；命中问题域时将其前置以便模型聚焦。"""
    preferred_domain = None
    if question and _knowledge is not None and hasattr(_knowledge, "resolve_domain"):
        try:
            preferred_domain = _knowledge.resolve_domain(question)
        except Exception:
            preferred_domain = None
    lines = []
    for i, (pos, pick) in enumerate(zip(positions, picks), 1):
        card = pick["card"]
        upright = bool(pick["upright"])
        knowledge = _knowledge_for(str(card.get("id", "")))
        state = "正位" if upright else "逆位"
        pos_label = _position_label(formation, pos)
        if knowledge is not None:
            lines.append(_knowledge_block(
                i, pos_label, card, upright, knowledge, state,
                preferred_domain=preferred_domain))
        else:
            lines.append(_fallback_block(i, pos_label, card, upright, state))
    return "".join(lines)
