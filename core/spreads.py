"""牌阵与牌位定义：阵名 → 牌位列表，以及 WebUI / AI 共用的牌位共享语义。

选阵与问题清洗已收进 core/intent.py（2026-11-02）：这里只留牌阵本身的数据，
core.draw 抽牌、intent 校验/选阵、deliver 展示都读同一份。
牌位说明分两层：POSITION_BASE 是基础语义，SPREAD_CONTEXT 是该牌阵里的具体角色；
SPREAD_SCENARIOS 供 WebUI 展示，不参与 AI 版本指纹。
"""
import hashlib
import json

FORMATIONS = {
    "羽签": ["你的当下"],
    "羽时三刻": ["过去", "现在", "未来"],
    "羽镜": ["现状", "阻碍", "建议"],
    "恋羽十字": ["你", "对方", "关系现状", "未来走向"],
}

# 牌位基础语义：这个位置通常关注什么。
POSITION_BASE = {
    "你的当下": "此刻最需要被看见的状态",
    "过去": "事情的来处与既有影响",
    "现在": "当前状态与主要矛盾",
    "未来": "当前趋势与可能的发展方向",
    "现状": "事情现在的样子",
    "阻碍": "卡住你的那一点",
    "建议": "可以试着挪动的地方",
    "你": "你在这段关系里的状态",
    "对方": "对方此刻的状态",
    "关系现状": "两个人之间的实际温度",
    "未来走向": "照当前趋势的走向",
}

# 牌阵上下文：同一基础牌位在当前牌阵中承担的具体角色。
SPREAD_CONTEXT = {
    "羽签": {"你的当下": "单张焦点：此刻最关键的那个点"},
    "羽时三刻": {
        "过去": "时间线：来处与既有影响",
        "现在": "时间线：当下落点",
        "未来": "时间线：照当前趋势的走向",
    },
    "羽镜": {
        "现状": "镜面：当前卡点所在",
        "阻碍": "镜面：主要阻力",
        "建议": "镜面：可实践的一步",
    },
    "恋羽十字": {
        "你": "关系中的你",
        "对方": "关系中的对方",
        "关系现状": "两人之间的实际温度",
        "未来走向": "关系趋势",
    },
}

# 牌阵适用场景（WebUI 展示用；与牌位说明一起供视图调用）。
SPREAD_SCENARIOS = {
    "羽签": "一句话、一件小事、此刻的状态。抽一张，看当下最关键的那点。",
    "羽时三刻": "想看一件事怎么走到现在、接下来往哪去。三张牌按时间线排开。",
    "羽镜": "拿不定主意、想看清卡点与下一步。像照镜子一样照出阻力。",
    "恋羽十字": "两个人的关系：各自的状态、关系本身，以及照当前趋势的走向。",
}


def _canonical_json(data) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def spread_fingerprint(*, formations=None, position_base=None, spread_context=None) -> str:
    """牌位规则内容指纹：只覆盖实际进入 AI 解读的牌阵/牌位定义。"""
    payload = {
        "formations": FORMATIONS if formations is None else formations,
        "position_base": POSITION_BASE if position_base is None else position_base,
        "spread_context": SPREAD_CONTEXT if spread_context is None else spread_context,
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


SPREAD_VERSION = spread_fingerprint()

# 补抽指示牌视角：追问阶段从剩余牌堆补抽 1 张时，按原牌阵给出对应的解读侧重。
CLARIFIER_CONTEXT = {
    "羽签": "补抽指示牌：对主牌核心提示的进一步细化与行动落地",
    "羽时三刻": "补抽指示牌：当前阶段最容易被忽略的转折点或关键变量",
    "羽镜": "补抽指示牌：突破阻碍时最值得优先调整的一个动作",
    "恋羽十字": "补抽指示牌：这段关系里尚未明说但真正影响走向的潜台词",
}
