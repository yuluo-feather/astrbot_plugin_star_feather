"""牌义知识层（阶段 2：22 张大阿卡纳 + 56 张小阿卡纳）。

维特体系（Rider-Waite-Smith）经典核心释义与牌面可见元素的人工整理：
- SUIT_INFO / NUMBER_INFO / COURT_INFO 只作辅助推导信息，不得组合替代单牌 core；
- 大阿卡纳使用 arcana_type="major"、suit=None、card_number 为牌面编号，
  不套用花色与数字阶段；
- 小阿卡纳使用 arcana_type="minor"、suit/card_number 必填（1~10 数字牌、11~14 宫廷牌），
  元素由 SUIT_INFO 推导；imagery 仅对能可靠核实的维特牌面元素选择性录入；
- 逆位 down.energy 必须沿用现有四类能量（过度 / 受阻 / 内化 / 松动），并与
  TAROT_CARDS 的 down.energy 首段一致；
- 逐牌逆位审查记录见 REVERSED_ENERGY_REVIEWS 与 docs/design-notes/tarot-knowledge.md：
  阶段 1 的 22 条 2026-12-15 主人已逐牌审阅通过；阶段 2 的 56 条 2026-12-15 主人已逐牌审阅，
  并按 P1/P2 意见修订入库；
- 本模块是 AI 知识约束，不改现有 TAROT_CARDS、卡面渲染与本地兜底。
"""
import hashlib
import json

from .tarot_data import SUIT_CN, TAROT_CARDS
from .tarot_facets_data import CARD_DYNAMICS, MAJOR_EXTRA_FACETS, MINOR_FACETS

KNOWLEDGE_SCHEMA = "star_feather.tarot_knowledge.v2"
REVERSED_ENERGY_TYPES = ("过度", "受阻", "内化", "松动")
FACET_DOMAINS = ("感情", "事业", "财务", "人际", "抉择", "成长")
DOMAIN_ALIASES = {
    "感情": "感情", "爱情": "感情", "恋爱": "感情", "暗恋": "感情", "复合": "感情",
    "暧昧": "感情", "婚姻": "感情", "伴侣": "感情", "桃花": "感情", "分手": "感情",
    "表白": "感情", "告白": "感情", "约会": "感情", "喜欢": "感情",
    "事业": "事业", "工作": "事业", "求职": "事业", "跳槽": "事业", "升职": "事业",
    "职场": "事业", "学业": "事业", "考研": "事业", "考试": "事业", "答辩": "事业",
    "财务": "财务", "财运": "财务", "钱": "财务", "理财": "财务", "投资": "财务",
    "消费": "财务", "攒钱": "财务", "副业": "财务", "分成": "财务", "收入": "财务",
    "合伙生意": "财务", "做生意": "财务", "生意": "财务", "赚钱": "财务",
    "涨薪": "财务", "工资": "财务", "合伙人": "人际", "合伙": "人际",
    "人际": "人际", "朋友": "人际", "家庭": "人际", "父母": "人际", "同事": "人际",
    "室友": "人际", "社交": "人际", "沟通": "人际", "合作": "人际", "关系": "人际",
    "抉择": "抉择", "选择": "抉择", "二选一": "抉择", "搬家": "抉择", "出国": "抉择",
    "去留": "抉择", "变动": "抉择", "转型": "抉择", "旅行": "抉择", "出行": "抉择",
    "怎么选": "抉择", "选哪个": "抉择", "该不该": "抉择", "要不要": "抉择",
    "成长": "成长", "焦虑": "成长", "内耗": "成长", "情绪": "成长", "心态": "成长",
    "复盘": "成长", "自我": "成长", "疗愈": "成长", "压力": "成长", "状态": "成长",
}
CORE_MAX_LEN = 40
IMAGERY_MAX_ITEMS = 4
IMAGERY_ITEM_MAX_LEN = 12
FACET_MAX_LEN = 30

# 小阿卡纳共享辅助信息：花色只提供领域倾向，元素由 suit 单源推导。
SUIT_INFO = {
    "wands": {"element": "火", "domain": "行动、热情、意志"},
    "cups": {"element": "水", "domain": "情感、关系、直觉"},
    "swords": {"element": "风", "domain": "思考、沟通、冲突"},
    "pentacles": {"element": "土", "domain": "物质、工作、身体"},
}

# 只映射 1~10 的数字牌阶段结构；大阿卡纳与宫廷牌不套用。
NUMBER_INFO = {
    "1": "种子/开端",
    "2": "选择/平衡",
    "3": "合作/初步成果",
    "4": "稳定/结构",
    "5": "变动/冲突",
    "6": "调和/回流",
    "7": "考验/内省",
    "8": "推进/掌控",
    "9": "接近完成",
    "10": "完成/循环结束",
}

# 宫廷牌角色原型，不是完整牌义；具体花色下的性格与能量差异由单牌 core/facets 表达。
COURT_INFO = {
    "11": {"rank": "侍从", "archetype": "学习、消息、初心与试探"},
    "12": {"rank": "骑士", "archetype": "行动、推进、冲劲与执着"},
    "13": {"rank": "王后", "archetype": "内在成熟、滋养与掌控感受"},
    "14": {"rank": "国王", "archetype": "掌握、责任、外在秩序与决断"},
}

# 阶段 1：22 张大阿卡纳（facets 为三域人工覆盖的可选增强；core / imagery 为必要内容）。
# 阶段 2：56 张小阿卡纳（正逆位 core 必填，energy 沿用四类，imagery 选择性录入；facets 暂不填）。
CARD_KNOWLEDGE: dict[str, dict] = {
    "major_00": {
        "arcana_type": "major", "suit": None, "card_number": "0",
        "theme": "未知、启程与信任",
        "imagery": ["悬崖", "白玫瑰", "小狗", "行囊"],
        "up": {
            "core": "带着赤子之心迈入未知，信任直觉也保持基本警觉",
            "facets": {
                "感情": "新的关系阶段或一次坦白的尝试",
                "事业": "新方向或新项目的起点，先试水",
                "成长": "放下过度准备，先迈出第一步",
            },
        },
        "down": {
            "core": "准备不足、冲动冒险，或用自由逃避现实与责任",
            "energy": "过度",
            "facets": {
                "感情": "冲动投入或关系里准备不足的冒险",
                "事业": "方案未成熟就上马，资源没备齐",
                "成长": "把逃避包装成自由，需要落地计划",
            },
        },
    },
    "major_01": {
        "arcana_type": "major", "suit": None, "card_number": "1",
        "theme": "意志、资源与显化",
        "imagery": ["桌面四元素", "无限符号", "一手指天一手指地"],
        "up": {
            "core": "资源与能力已在手，集中意志把想法变成现实",
            "facets": {
                "感情": "主动表达，创造关系里的新可能",
                "事业": "主动创造机会，能力足以推动项目",
                "成长": "把已有资源整合成可执行的行动",
            },
        },
        "down": {
            "core": "工具齐全却迟迟不动，能力被拖延或方向分散浪费",
            "energy": "受阻",
            "facets": {
                "感情": "想推进却停在观望，或沟通流于表面",
                "事业": "计划多落地少，能力没有被用出来",
                "成长": "别等完美条件，先做一个最小动作",
            },
        },
    },
    "major_02": {
        "arcana_type": "major", "suit": None, "card_number": "2",
        "theme": "直觉、潜意识与静观",
        "imagery": ["两根柱子", "石榴帷幕", "月冠", "卷轴"],
        "up": {
            "core": "答案在直觉与潜意识里，保持静观而非急于表态",
            "facets": {
                "感情": "关系里有未说出口的感受，宜静观",
                "事业": "信息尚未明朗，先观察再决策",
                "成长": "倾听内在声音，不急着向外求证",
            },
        },
        "down": {
            "core": "过度压抑直觉，用表面理由盖住内在真实感受",
            "energy": "内化",
            "facets": {
                "感情": "忽视直觉，只看见表面关系状态",
                "事业": "忽略隐忧或关键信息，靠理性硬推",
                "成长": "内在声音被压住，需要独处梳理",
            },
        },
    },
    "major_03": {
        "arcana_type": "major", "suit": None, "card_number": "3",
        "theme": "丰盛、滋养与创造",
        "imagery": ["麦田", "星冠", "维纳斯符号座椅", "河流"],
        "up": {
            "core": "以耐心与滋养让事物自然生长，享受丰盛与创造",
            "facets": {
                "感情": "用心经营关系，享受彼此的滋养",
                "事业": "项目进入生长收获期，重视创造力",
                "成长": "善待自己，允许生活自然丰盛",
            },
        },
        "down": {
            "core": "过度付出或忽略自己，丰盛感被消耗感取代",
            "energy": "过度",
            "facets": {
                "感情": "付出失衡，把自己的需要放到最后",
                "事业": "过度操心或包揽，创造力被消耗",
                "成长": "先把自己填满，才有余力滋养他人",
            },
        },
    },
    "major_04": {
        "arcana_type": "major", "suit": None, "card_number": "4",
        "theme": "秩序、权威与责任",
        "imagery": ["石座公羊头", "权杖与金球", "铠甲", "荒漠山峦"],
        "up": {
            "core": "建立秩序与边界，以稳定权威承担责任",
            "facets": {
                "感情": "关系需要明确边界与稳定承诺",
                "事业": "适合定规则、担责任、搭结构",
                "成长": "练习自律与承担，而非一味任性",
            },
        },
        "down": {
            "core": "控制过强、僵化固执，秩序变成压迫",
            "energy": "过度",
            "facets": {
                "感情": "控制欲或固执让关系失去弹性",
                "事业": "制度僵化或独断，难以听取意见",
                "成长": "放下过度掌控，允许不确定存在",
            },
        },
    },
    "major_05": {
        "arcana_type": "major", "suit": None, "card_number": "5",
        "theme": "传统、指引与规范",
        "imagery": ["教皇冠", "交叉钥匙", "两名追随者", "祝福手势"],
        "up": {
            "core": "借助传统、导师与既有规范获得可靠指引",
            "facets": {
                "感情": "关系走向承诺、婚姻或共同信念",
                "事业": "向师长前辈请教，遵循成熟路径",
                "成长": "从传统与学习中建立自己的准则",
            },
        },
        "down": {
            "core": "旧规则失效或教条束缚，需要质疑与更新",
            "energy": "受阻",
            "facets": {
                "感情": "关系被旧观念或外界期待绑住",
                "事业": "流程僵化，旧方法解决不了新问题",
                "成长": "质疑权威与教条，找到自己的解释",
            },
        },
    },
    "major_06": {
        "arcana_type": "major", "suit": None, "card_number": "6",
        "theme": "选择、结合与价值",
        "imagery": ["天使", "男女与两棵树", "远山", "选择之路"],
        "up": {
            "core": "面对重要选择或关系结合，忠于内在价值",
            "facets": {
                "感情": "关系靠近契合，或需要一次诚实选择",
                "事业": "合作机会出现，看清价值是否一致",
                "成长": "按真实需求做选择，而非讨好他人",
            },
        },
        "down": {
            "core": "价值冲突或错误选择，关系出现裂痕",
            "energy": "受阻",
            "facets": {
                "感情": "表面和谐却价值观不合，需摊开谈",
                "事业": "合作出现分歧，选择摇摆影响推进",
                "成长": "犹豫不决，先确认自己真正要什么",
            },
        },
    },
    "major_07": {
        "arcana_type": "major", "suit": None, "card_number": "7",
        "theme": "意志、方向与推进",
        "imagery": ["战车", "黑白斯芬克斯", "星冠", "城墙"],
        "up": {
            "core": "握紧缰绳，以坚定意志朝目标推进",
            "facets": {
                "感情": "主动争取关系进展，方向要一致",
                "事业": "目标明确，适合冲刺与突破阻力",
                "成长": "用意志力克服拖延，保持方向感",
            },
        },
        "down": {
            "core": "方向失控或动力失衡，越急越容易翻车",
            "energy": "过度",
            "facets": {
                "感情": "步调不一或用力过猛，容易相冲",
                "事业": "急于求成导致失控，先校准目标",
                "成长": "速度与方向失衡，先减速重新对表",
            },
        },
    },
    "major_08": {
        "arcana_type": "major", "suit": None, "card_number": "8",
        "theme": "勇气、耐心与内在力量",
        "imagery": ["女子与狮子", "无限符号", "花环"],
        "up": {
            "core": "以温柔与耐心驾驭本能，柔和胜过硬碰",
            "facets": {
                "感情": "用耐心与包容化解关系张力",
                "事业": "稳住压力，以柔韧方式解决难题",
                "成长": "接纳脆弱，用持续耐心建立自信",
            },
        },
        "down": {
            "core": "情绪失控或自我怀疑，力气耗在内耗",
            "energy": "内化",
            "facets": {
                "感情": "情绪反复或自我怀疑影响关系",
                "事业": "压力下失去耐心，内耗拖慢进度",
                "成长": "别硬撑，先安抚内在的焦躁",
            },
        },
    },
    "major_09": {
        "arcana_type": "major", "suit": None, "card_number": "9",
        "theme": "内省、独处与求索",
        "imagery": ["灯笼", "长杖", "灰色斗篷", "山顶"],
        "up": {
            "core": "退回内在，以独处与自省寻找方向",
            "facets": {
                "感情": "需要空间想清楚，不急着做关系决定",
                "事业": "适合沉淀复盘，向内心确认方向",
                "成长": "留出独处时间，听见真实需求",
            },
        },
        "down": {
            "core": "过度封闭或孤立自己，拒绝交流与回声",
            "energy": "过度",
            "facets": {
                "感情": "过度退缩，把独处变成拒绝沟通",
                "事业": "闭门造车或脱离协作，信息闭塞",
                "成长": "封闭太久，需要适度向外连接",
            },
        },
    },
    "major_10": {
        "arcana_type": "major", "suit": None, "card_number": "10",
        "theme": "周期、转机与无常",
        "imagery": ["轮盘", "四活物", "蛇与胡狼", "天空云层"],
        "up": {
            "core": "周期转动带来转机，顺势把握窗口",
            "facets": {
                "感情": "关系出现转机，顺势推进变化",
                "事业": "机会窗口打开，灵活调整策略",
                "成长": "接受变化是常态，抓住新的转折点",
            },
        },
        "down": {
            "core": "外部延迟或周期低谷，错失时机并非全因你",
            "energy": "受阻",
            "facets": {
                "感情": "关系进入低谷或节奏错位，先稳住",
                "事业": "外部延迟或时机未到，别蛮干",
                "成长": "接受周期起伏，在低谷中积蓄力量",
            },
        },
    },
    "major_11": {
        "arcana_type": "major", "suit": None, "card_number": "11",
        "theme": "公正、因果与取舍",
        "imagery": ["天平", "宝剑", "王冠", "帷幕"],
        "up": {
            "core": "按规则与因果权衡，做出公正取舍",
            "facets": {
                "感情": "关系需要公平沟通与清晰承诺",
                "事业": "按规则处理协议、评估与责任分配",
                "成长": "为自己的选择承担后果，权衡利弊",
            },
        },
        "down": {
            "core": "天平倾斜或逃避责任，公平暂时缺席",
            "energy": "受阻",
            "facets": {
                "感情": "付出失衡或有人回避责任",
                "事业": "偏颇决策或规则漏洞，注意风险",
                "成长": "面对事实，承担自己该负的部分",
            },
        },
    },
    "major_12": {
        "arcana_type": "major", "suit": None, "card_number": "12",
        "theme": "换位、暂停与牺牲",
        "imagery": ["T形木架", "倒悬的人", "光环", "单脚系绳"],
        "up": {
            "core": "暂停行动换个角度看，以等待换取洞见",
            "facets": {
                "感情": "退一步看关系，以等待换理解",
                "事业": "项目暂停或换位思考，别硬推",
                "成长": "主动放下控制，接受一段沉淀期",
            },
        },
        "down": {
            "core": "无谓牺牲或停滞不前，沉没成本拖人",
            "energy": "受阻",
            "facets": {
                "感情": "单方面牺牲或僵持，付出没有回报",
                "事业": "拖延不决，投入越多越难停止",
                "成长": "停止无谓等待，把力气留给值得的事",
            },
        },
    },
    "major_13": {
        "arcana_type": "major", "suit": None, "card_number": "13",
        "theme": "结束、蜕变与告别",
        "imagery": ["白马", "黑旗白花", "镰刀", "落日"],
        "up": {
            "core": "结束旧篇章，放手迎接必要的蜕变",
            "facets": {
                "感情": "关系阶段结束或彻底转变，体面告别",
                "事业": "旧项目收尾，为新的方向腾空间",
                "成长": "放下旧身份或旧习惯，完成蜕变",
            },
        },
        "down": {
            "core": "抗拒改变或拖延告别，留恋旧壳",
            "energy": "内化",
            "facets": {
                "感情": "明知关系该变却迟迟不放手",
                "事业": "该结束的旧模式拖着不放，影响新生",
                "成长": "抗拒转变，停在过去的壳里",
            },
        },
    },
    "major_14": {
        "arcana_type": "major", "suit": None, "card_number": "14",
        "theme": "平衡、调和与耐心",
        "imagery": ["天使", "两杯之间水流", "一脚入水一脚在岸", "鸢尾"],
        "up": {
            "core": "调和两端，耐心找到可持续的平衡点",
            "facets": {
                "感情": "关系需要耐心磨合，找到共同节奏",
                "事业": "协调资源与节奏，稳步推进",
                "成长": "平衡投入与休整，保持长期节奏",
            },
        },
        "down": {
            "core": "节奏失衡或用劲过猛，急于求成",
            "energy": "过度",
            "facets": {
                "感情": "用力过猛或节奏不合，关系失衡",
                "事业": "急于求成导致质量失衡，放慢校准",
                "成长": "生活节奏失调，需要调回可持续状态",
            },
        },
    },
    "major_15": {
        "arcana_type": "major", "suit": None, "card_number": "15",
        "theme": "欲望、束缚与觉察",
        "imagery": ["恶魔", "锁链", "火把", "男女"],
        "up": {
            "core": "看见欲望、诱惑与束缚，觉察代价",
            "facets": {
                "感情": "关系里有强烈吸引或依赖，看清控制感",
                "事业": "名利诱惑或利益绑定，注意代价",
                "成长": "正视欲望与执念，选择是否继续买单",
            },
        },
        "down": {
            "core": "锁链松动，正在脱离旧瘾与束缚",
            "energy": "松动",
            "facets": {
                "感情": "从依赖或控制关系中慢慢抽离",
                "事业": "摆脱不健康的利益绑定或旧模式",
                "成长": "戒断旧习惯的阵痛期，坚持清醒",
            },
        },
    },
    "major_16": {
        "arcana_type": "major", "suit": None, "card_number": "16",
        "theme": "剧变、崩塌与重建",
        "imagery": ["高塔", "闪电", "坠落的皇冠", "跳塔两人"],
        "up": {
            "core": "旧结构被剧变击碎，暴露真相后重建",
            "facets": {
                "感情": "突发矛盾击碎表面和谐，直面真相",
                "事业": "结构性问题爆发，推倒后才能重建",
                "成长": "旧信念崩塌，接受必要的重塑",
            },
        },
        "down": {
            "core": "余震或缓慢崩塌，侥幸维持表面没事",
            "energy": "受阻",
            "facets": {
                "感情": "问题没有彻底解决，裂缝仍在扩大",
                "事业": "风险被暂时压下，隐患还在渗水",
                "成长": "别用侥幸代替检查，先补裂缝",
            },
        },
    },
    "major_17": {
        "arcana_type": "major", "suit": None, "card_number": "17",
        "theme": "希望、疗愈与灵感",
        "imagery": ["裸女倒水", "一颗大星", "七颗小星", "水池与土地"],
        "up": {
            "core": "穿过低谷后的希望与疗愈，方向渐渐清晰",
            "facets": {
                "感情": "关系进入疗愈与重建信任的阶段",
                "事业": "灵感和长期愿景出现，保持耐心",
                "成长": "允许自己慢慢恢复，点亮一个小希望",
            },
        },
        "down": {
            "core": "信心受挫或方向模糊，暂时看不到光",
            "energy": "内化",
            "facets": {
                "感情": "失望累积，暂时看不清关系方向",
                "事业": "信心下滑或灵感枯竭，别急着否定",
                "成长": "自我怀疑期，先做一件恢复能量的小事",
            },
        },
    },
    "major_18": {
        "arcana_type": "major", "suit": None, "card_number": "18",
        "theme": "幻象、不安与潜意识",
        "imagery": ["月亮", "双塔", "狼与狗", "小龙虾"],
        "up": {
            "core": "迷雾中分辨幻象与真实，别被恐惧放大",
            "facets": {
                "感情": "关系中有猜测与隐瞒，先别急着下结论",
                "事业": "信息不明朗，谨防误判与隐性风险",
                "成长": "识别情绪投射，分清事实与想象",
            },
        },
        "down": {
            "core": "迷雾散去，真相浮现，焦虑正在退潮",
            "energy": "松动",
            "facets": {
                "感情": "误会或不安逐渐澄清，关系回稳",
                "事业": "模糊信息变清晰，风险开始退散",
                "成长": "焦虑缓解，看清了就慢慢往前走",
            },
        },
    },
    "major_19": {
        "arcana_type": "major", "suit": None, "card_number": "19",
        "theme": "喜悦、成功与生命力",
        "imagery": ["太阳", "向日葵", "白马孩童", "红旗"],
        "up": {
            "core": "光明与喜悦显现，坦然接住成果与生命力",
            "facets": {
                "感情": "关系明朗温暖，适合坦白与庆祝",
                "事业": "成果显现、认可到来，大方承接",
                "成长": "找回活力与自信，享受当下",
            },
        },
        "down": {
            "core": "光芒被云暂时遮挡，快乐或进度延后",
            "energy": "受阻",
            "facets": {
                "感情": "关系小挫折或快乐延后，别否定全部",
                "事业": "进度延迟或认可迟到，光还在后面",
                "成长": "状态暂时低落，允许自己等云散",
            },
        },
    },
    "major_20": {
        "arcana_type": "major", "suit": None, "card_number": "20",
        "theme": "觉醒、回顾与重生",
        "imagery": ["天使吹号", "复生者", "十字旗帜", "棺木"],
        "up": {
            "core": "回顾旧课题并和解，听见召唤翻新页",
            "facets": {
                "感情": "旧事需要回顾和解，关系迎来重生",
                "事业": "阶段复盘，做出清醒的下一步决定",
                "成长": "宽恕过去、放过自己，轻装向前",
            },
        },
        "down": {
            "core": "逃避审判或旧事重提，自我怀疑缠身",
            "energy": "内化",
            "facets": {
                "感情": "旧账反复被翻起，回避真正的问题",
                "事业": "拖延复盘或逃避决定，错失更新机会",
                "成长": "别假装没听见召唤，正面回应一次",
            },
        },
    },
    "major_21": {
        "arcana_type": "major", "suit": None, "card_number": "21",
        "theme": "圆满、完成与新征程",
        "imagery": ["花环", "四活物", "舞者", "双杖"],
        "up": {
            "core": "一个周期圆满收束，成果完整可放心庆祝",
            "facets": {
                "感情": "关系阶段修成正果，进入新旅程",
                "事业": "项目圆满交付，整合成果再出发",
                "成长": "完成一个重要阶段，给自己一个交代",
            },
        },
        "down": {
            "core": "收尾卡壳或差最后一步，循环尚未闭合",
            "energy": "受阻",
            "facets": {
                "感情": "关系差最后一步承诺或整合",
                "事业": "收尾拖延或缺口未补，难以闭环",
                "成长": "别在临门一脚处放弃，把最后一环扣上",
            },
        },
    },


    # 阶段 2：56 张小阿卡纳（1~10 数字牌 / 11~14 宫廷牌）；imagery 仅收维特牌面明确元素。
    "wands_01": {
        "arcana_type": "minor", "suit": "wands", "card_number": "1",
        "imagery": ["云中伸出的手", "发芽权杖"],
        "up": {"core": "灵感与热情点燃新行动，抓住机会迈出第一步"},
        "down": {"core": "热情受阻或时机未熟，先蓄力别急着否定方向", "energy": "受阻"},
    },
    "wands_02": {
        "arcana_type": "minor", "suit": "wands", "card_number": "2",
        "imagery": ["城墙天台", "手持地球仪", "远望海面"],
        "up": {"core": "已有规划与选择权，立足当下展望更远的可能"},
        "down": {"core": "畏缩犹豫或计划搁浅，需要走出舒适区看清风险", "energy": "受阻"},
    },
    "wands_03": {
        "arcana_type": "minor", "suit": "wands", "card_number": "3",
        "imagery": ["崖边远眺", "海面帆船", "三根权杖"],
        "up": {"core": "前期投入已有回应，拓宽视野等待成果扩展"},
        "down": {"core": "进展延迟或等待落空，需检查计划是否超出承受", "energy": "受阻"},
    },
    "wands_04": {
        "arcana_type": "minor", "suit": "wands", "card_number": "4",
        "imagery": ["四杖花环", "高举花束", "城堡前庆祝"],
        "up": {"core": "阶段成果带来安定与庆祝，关系或合作值得同庆"},
        "down": {"core": "根基未稳或庆祝延迟，先把基础安顿好", "energy": "受阻"},
    },
    "wands_05": {
        "arcana_type": "minor", "suit": "wands", "card_number": "5",
        "imagery": ["五个持杖人", "杂乱交锋"],
        "up": {"core": "多方竞争与意见交锋，在磨合中寻找自己的立场"},
        "down": {"core": "冲突代价显现，争斗缓和或转内耗；辨清是否值得，停止无效争执", "energy": "过度"},
    },
    "wands_06": {
        "arcana_type": "minor", "suit": "wands", "card_number": "6",
        "imagery": ["骑白马者", "桂冠", "人群欢呼"],
        "up": {"core": "努力获得认可与胜利，自信接受掌声继续前进"},
        "down": {"core": "认可缺席或掌声虚浮，别把自我价值交给外界", "energy": "内化"},
    },
    "wands_07": {
        "arcana_type": "minor", "suit": "wands", "card_number": "7",
        "imagery": ["高地防守", "下方六杖"],
        "up": {"core": "占据有利位置坚守立场，面对压力不退让"},
        "down": {"core": "长期防守令人疲惫，信心动摇、想放弃或被压力压倒", "energy": "内化"},
    },
    "wands_08": {
        "arcana_type": "minor", "suit": "wands", "card_number": "8",
        "imagery": ["八杖凌空", "河流丘陵"],
        "up": {"core": "消息与进展迅速到来，顺势推进不要迟疑"},
        "down": {"core": "进度受阻或消息延迟，先理清顺序再行动", "energy": "受阻"},
    },
    "wands_09": {
        "arcana_type": "minor", "suit": "wands", "card_number": "9",
        "imagery": ["绷带守卫", "杖栅栏"],
        "up": {"core": "带伤守住最后防线，以经验和警觉坚持到底"},
        "down": {"core": "戒备过度、身心俱疲，或防线松动、难以再坚持", "energy": "过度"},
    },
    "wands_10": {
        "arcana_type": "minor", "suit": "wands", "card_number": "10",
        "imagery": ["抱十杖前行", "远处城镇"],
        "up": {"core": "重担在肩且接近终点，学会分担别独自硬扛"},
        "down": {"core": "承担过度或不肯放手，放下不属于责任的重担", "energy": "过度"},
    },
    "wands_11": {
        "arcana_type": "minor", "suit": "wands", "card_number": "11",
        "imagery": ["年轻侍从", "手持长杖", "黄衣羽帽"],
        "up": {"core": "被热情与新灵感驱动，带着好奇探索新方向"},
        "down": {"core": "热情发散或只有三分钟热度，需要选定主线坚持", "energy": "过度"},
    },
    "wands_12": {
        "arcana_type": "minor", "suit": "wands", "card_number": "12",
        "imagery": ["冲锋骑士", "跃起战马", "飞扬披风"],
        "up": {"core": "被热情驱使迅速推进，行动力强但需留刹车"},
        "down": {"core": "冲劲过量或鲁莽急躁，方向与后果都要看清", "energy": "过度"},
    },
    "wands_13": {
        "arcana_type": "minor", "suit": "wands", "card_number": "13",
        "imagery": ["狮子王座", "向日葵", "黑猫"],
        "up": {"core": "自信独立且温暖果断，以魅力与行动掌控自己的场域"},
        "down": {"core": "自我怀疑或比较心起，别拿他人光芒否定自己", "energy": "内化"},
    },
    "wands_14": {
        "arcana_type": "minor", "suit": "wands", "card_number": "14",
        "imagery": ["狮子王座", "火焰纹袍", "手持权杖"],
        "up": {"core": "有远见与领导力，果断掌舵并把愿景说清楚"},
        "down": {"core": "专断过头听不进劝，别让面子和冲动替代判断", "energy": "过度"},
    },
    "cups_01": {
        "arcana_type": "minor", "suit": "cups", "card_number": "1",
        "imagery": ["云中托杯", "白鸽", "五道水流"],
        "up": {"core": "新的情感或灵感涌来，敞开心让感受自然流动"},
        "down": {"core": "情感封存或拒绝接收，先允许自己表达与感受", "energy": "内化"},
    },
    "cups_02": {
        "arcana_type": "minor", "suit": "cups", "card_number": "2",
        "imagery": ["两人举杯", "双蛇杖", "狮首"],
        "up": {"core": "彼此吸引与相互回应，平等关系在真诚中靠近"},
        "down": {"core": "关系失衡或步调错位，先把话说开重新对齐", "energy": "受阻"},
    },
    "cups_03": {
        "arcana_type": "minor", "suit": "cups", "card_number": "3",
        "imagery": ["三人举杯", "脚下果实"],
        "up": {"core": "友谊与共享喜悦带来支持，值得庆祝与联结"},
        "down": {"core": "社交超载或闲话界线模糊，适度退场看清真心", "energy": "过度"},
    },
    "cups_04": {
        "arcana_type": "minor", "suit": "cups", "card_number": "4",
        "imagery": ["树下沉思", "云中递杯"],
        "up": {"core": "倦怠沉思让人忽略眼前机会，抬头接住新可能"},
        "down": {"core": "走出阴霾，重新愿意看见机会并回应外界", "energy": "松动"},
    },
    "cups_05": {
        "arcana_type": "minor", "suit": "cups", "card_number": "5",
        "imagery": ["三只倒杯", "身后两只立杯", "披风背影"],
        "up": {"core": "失落与遗憾笼罩，但别只盯着失去而看不见留下"},
        "down": {"core": "悲伤退潮开始回身，把旧账放下看见剩余美好", "energy": "松动"},
    },
    "cups_06": {
        "arcana_type": "minor", "suit": "cups", "card_number": "6",
        "imagery": ["庭院孩童", "递花杯"],
        "up": {"core": "旧日回忆与善意重现，温暖之余别让过去替代现在"},
        "down": {"core": "沉溺旧时光或回避当下，回忆不能替你面对现实", "energy": "内化"},
    },
    "cups_07": {
        "arcana_type": "minor", "suit": "cups", "card_number": "7",
        "imagery": ["云中七杯", "幻象剪影"],
        "up": {"core": "幻想与选择太多迷人眼，需要回归现实做出取舍"},
        "down": {"core": "迷雾渐散、选择渐明，也可能因选项过多而混乱", "energy": "松动"},
    },
    "cups_08": {
        "arcana_type": "minor", "suit": "cups", "card_number": "8",
        "imagery": ["背身离开", "八只叠杯", "月下山路"],
        "up": {"core": "告别熟悉但已不再满足自己的处境，追寻更深意义"},
        "down": {"core": "去留拉扯反复回头，畏惧改变让人动弹不得", "energy": "受阻"},
    },
    "cups_09": {
        "arcana_type": "minor", "suit": "cups", "card_number": "9",
        "imagery": ["抱臂而坐", "九杯陈列"],
        "up": {"core": "愿望达成与满足感洋溢，享受成果而不急着索求更多"},
        "down": {"core": "表面圆满却内心空落，审视真正想要的满足", "energy": "内化"},
    },
    "cups_10": {
        "arcana_type": "minor", "suit": "cups", "card_number": "10",
        "imagery": ["彩虹十杯", "牵手夫妻", "奔跑孩童"],
        "up": {"core": "关系与家庭的情感圆满，共享安宁与归属"},
        "down": {"core": "表面和睦但有未被说出的心事，温度需要修复", "energy": "内化"},
    },
    "cups_11": {
        "arcana_type": "minor", "suit": "cups", "card_number": "11",
        "imagery": ["杯中小鱼", "年轻侍从"],
        "up": {"core": "浪漫消息或创意萌动，保护那份稚气与感性"},
        "down": {"core": "情感不成熟、表达笨拙或创意受阻，也可能情绪外溢", "energy": "过度"},
    },
    "cups_12": {
        "arcana_type": "minor", "suit": "cups", "card_number": "12",
        "imagery": ["白马骑士", "手捧圣杯"],
        "up": {"core": "带着理想与诚意发出邀约，温柔推进但不催促"},
        "down": {"core": "理想化或情绪化，浪漫承诺与行动脱节，承诺容易悬空", "energy": "受阻"},
    },
    "cups_13": {
        "arcana_type": "minor", "suit": "cups", "card_number": "13",
        "imagery": ["水边王座", "带盖圣杯"],
        "up": {"core": "温柔共情且直觉敏锐，能接住他人也守住边界"},
        "down": {"core": "共情超载界限消失，先分清别人的情绪与自己的", "energy": "过度"},
    },
    "cups_14": {
        "arcana_type": "minor", "suit": "cups", "card_number": "14",
        "imagery": ["海上王座", "持杯权杖"],
        "up": {"core": "情感成熟稳重，在风浪里保持平静与担当"},
        "down": {"core": "情绪封舱心口不一，平静表面下积压的话要说出口", "energy": "内化"},
    },
    "swords_01": {
        "arcana_type": "minor", "suit": "swords", "card_number": "1",
        "imagery": ["云中举剑", "王冠", "橄榄枝"],
        "up": {"core": "真相与思路劈开迷雾，以清晰判断切入关键"},
        "down": {"core": "思路打结或表达走偏，先想清楚再开口核对", "energy": "受阻"},
    },
    "swords_02": {
        "arcana_type": "minor", "suit": "swords", "card_number": "2",
        "imagery": ["蒙眼女子", "交叉双剑", "新月"],
        "up": {"core": "蒙眼维持僵局与回避，逃避抉择只是暂时平衡"},
        "down": {"core": "遮罩落地拖延失效，真相逼近必须作出选择", "energy": "松动"},
    },
    "swords_03": {
        "arcana_type": "minor", "suit": "swords", "card_number": "3",
        "imagery": ["三剑穿心", "雨云"],
        "up": {"core": "心碎与刺痛真相无法回避，允许悲伤但要处理伤口"},
        "down": {"core": "痛觉退潮伤口开始愈合，给宽恕与放下留位置", "energy": "松动"},
    },
    "swords_04": {
        "arcana_type": "minor", "suit": "swords", "card_number": "4",
        "imagery": ["石台休憩", "三剑悬墙", "彩窗"],
        "up": {"core": "主动休整暂停战斗，恢复精力才能继续前行"},
        "down": {"core": "倦意未散恢复不足，勉强复出反而拖慢进度", "energy": "受阻"},
    },
    "swords_05": {
        "arcana_type": "minor", "suit": "swords", "card_number": "5",
        "imagery": ["持剑回望", "两人离去", "阴云"],
        "up": {"core": "争执获胜却付出代价，别为了赢伤害关系"},
        "down": {"core": "冲突后现悔意或求和解，仍可能不甘；先承认损耗再决定是否修复", "energy": "松动"},
    },
    "swords_06": {
        "arcana_type": "minor", "suit": "swords", "card_number": "6",
        "imagery": ["渡船一家", "船上六剑"],
        "up": {"core": "离开风暴驶向平静，过渡期虽有旧事同行仍向前"},
        "down": {"core": "旧事拖拽或过渡受阻，轻装才划得动船", "energy": "受阻"},
    },
    "swords_07": {
        "arcana_type": "minor", "suit": "swords", "card_number": "7",
        "imagery": ["抱剑潜行", "留下两剑", "营帐"],
        "up": {"core": "用策略独辟蹊径，聪明行动但别绕过诚信"},
        "down": {"core": "心虚发酵害怕被识破，趁早坦白比被揭穿轻松", "energy": "内化"},
    },
    "swords_08": {
        "arcana_type": "minor", "suit": "swords", "card_number": "8",
        "imagery": ["蒙眼缚手", "八剑环绕"],
        "up": {"core": "自我设限的束缚感强烈，其实绳索并未上锁"},
        "down": {"core": "束缚松动眼界打开，发现一直能走的路", "energy": "松动"},
    },
    "swords_09": {
        "arcana_type": "minor", "suit": "swords", "card_number": "9",
        "imagery": ["床上坐起", "九剑悬墙"],
        "up": {"core": "焦虑失眠反复预演最坏结果，把担心写下来面对"},
        "down": {"core": "焦虑可能缓解，也可能被压抑加深；别把恐惧独自憋着", "energy": "松动"},
    },
    "swords_10": {
        "arcana_type": "minor", "suit": "swords", "card_number": "10",
        "imagery": ["十剑覆背", "一线天光"],
        "up": {"core": "谷底终结彻底痛击，承认结束才有力气重生"},
        "down": {"core": "可能触底回弹，也可能拒绝结束、无法彻底放下", "energy": "松动"},
    },
    "swords_11": {
        "arcana_type": "minor", "suit": "swords", "card_number": "11",
        "imagery": ["风中少年", "持剑警戒"],
        "up": {"core": "敏锐好奇善于观察，把求知变成真正能力"},
        "down": {"core": "口舌超速疑心过盛，先验证再开口避免招祸", "energy": "过度"},
    },
    "swords_12": {
        "arcana_type": "minor", "suit": "swords", "card_number": "12",
        "imagery": ["持剑冲锋", "逆风疾驰"],
        "up": {"core": "果断冲锋直率高效，把锋芒用于解决问题"},
        "down": {"core": "话说太快锋芒扎人，鲁莽操之过急伤及他人", "energy": "过度"},
    },
    "swords_13": {
        "arcana_type": "minor", "suit": "swords", "card_number": "13",
        "imagery": ["云中王座", "竖剑", "侧身而坐"],
        "up": {"core": "独立清醒界限分明，以直言与判断保护自己"},
        "down": {"core": "冷硬过头口舌锋利，别用高墙隔开亲近的人", "energy": "过度"},
    },
    "swords_14": {
        "arcana_type": "minor", "suit": "swords", "card_number": "14",
        "imagery": ["云中王座", "竖剑", "蝴蝶纹饰"],
        "up": {"core": "理智公正逻辑为王，判断经得起推敲"},
        "down": {"core": "理性霸权心肠冷硬，别让对错压过人情温度", "energy": "过度"},
    },
    "pentacles_01": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "1",
        "imagery": ["云中递币", "花园拱门"],
        "up": {"core": "实在机会与资源落地，先迈出能扎根的一步"},
        "down": {"core": "时机擦肩或起步艰难，做足准备等待下一次", "energy": "受阻"},
    },
    "pentacles_02": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "2",
        "imagery": ["两币循环", "无限符号", "海上船只"],
        "up": {"core": "在收支与事务间灵活周转，动态平衡能接住变化"},
        "down": {"core": "事务超载拆东补西，砍掉不必要的事减轻负荷", "energy": "过度"},
    },
    "pentacles_03": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "3",
        "imagery": ["工匠刻币", "三人商议", "教堂拱门"],
        "up": {"core": "团队协作与技能被认可，开工前讲清标准"},
        "down": {"core": "配合错位标准不一，先沟通再动工减少返工", "energy": "受阻"},
    },
    "pentacles_04": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "4",
        "imagery": ["怀抱星币", "头顶脚下星币", "城市背景"],
        "up": {"core": "守住资源与安全感，稳握底线但别抓得太紧"},
        "down": {"core": "过度抓紧、失去控制，或过度花费；也可能是逐渐放手", "energy": "过度"},
    },
    "pentacles_05": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "5",
        "imagery": ["风雪行人", "彩窗星币", "亮灯教堂"],
        "up": {"core": "匮乏与寒冬让人被冷落，仍要朝看得见的援手走"},
        "down": {"core": "寒冬转暖援手出现，接受帮助让生机回笼", "energy": "松动"},
    },
    "pentacles_06": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "6",
        "imagery": ["天平施予", "跪者接币"],
        "up": {"core": "给予与接受保持平衡，账目清楚人情才长久"},
        "down": {"core": "给予失衡人情变债，暗账积累需要摆到明面", "energy": "受阻"},
    },
    "pentacles_07": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "7",
        "imagery": ["农人倚锄", "藤蔓星币"],
        "up": {"core": "投入正在生长为回报，耐心评估并适当修枝"},
        "down": {"core": "回报无期投入悬空，复盘一次决定加码或止损", "energy": "受阻"},
    },
    "pentacles_08": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "8",
        "imagery": ["工匠敲币", "墙上星币"],
        "up": {"core": "专注打磨一项手艺，在重复中积累真正能力"},
        "down": {"core": "敷衍或心思游离，也可能过度追求完美而效率下降", "energy": "内化"},
    },
    "pentacles_09": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "9",
        "imagery": ["葡萄园女子", "手臂猎鹰", "星币藤蔓"],
        "up": {"core": "独立自足享受自己挣来的品质与从容"},
        "down": {"core": "物质安全感与内在满足失衡，或过度依赖物质、失去独立而孤立；重审来源", "energy": "内化"},
    },
    "pentacles_10": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "10",
        "imagery": ["拱门下家族", "白须长者", "星币排列"],
        "up": {"core": "家族与长期基业稳固，积累可以传承的根基"},
        "down": {"core": "家庭关系、长期稳定、共同资源或价值观失衡", "energy": "受阻"},
    },
    "pentacles_11": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "11",
        "imagery": ["少年端详星币", "田野绿树"],
        "up": {"core": "务实学习新技能或计划，打好基础慢慢积累"},
        "down": {"core": "专心难聚执行掉线，把计划砍到最小一步先做完", "energy": "内化"},
    },
    "pentacles_12": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "12",
        "imagery": ["黑马骑士", "手捧星币", "翻耕田地"],
        "up": {"core": "稳扎稳打可靠负责，慢一些但每一步都算数"},
        "down": {"core": "进度粘滞固执原地，给自己设期限推动前进", "energy": "受阻"},
    },
    "pentacles_13": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "13",
        "imagery": ["花园王座", "手捧星币", "脚边兔子"],
        "up": {"core": "务实温暖持家有道，在丰足中照顾生活与身边人"},
        "down": {"core": "过度操劳、照料失衡或忽略自身，或把安全感寄托于付出与物质；先照顾自己", "energy": "过度"},
    },
    "pentacles_14": {
        "arcana_type": "minor", "suit": "pentacles", "card_number": "14",
        "imagery": ["公牛王座", "葡萄藤", "手捧星币"],
        "up": {"core": "事业有成资源稳定，用积累做长远有价值的事"},
        "down": {"core": "物质主义、贪婪或资源控制过度，把安全感押在财富地位；重审掌控欲", "energy": "过度"},
    },
}

# 逆位语义审查记录：每张已录入逆位必须有登记，且 energy 与知识条目一致。
# 阶段 1 的 22 条 2026-12-15 主人已逐牌审阅通过；阶段 2 的 56 条 2026-12-15 主人已逐牌审阅，
# 并按 P1/P2 意见修订入库。说明记录当前主要解释方向，不要求一张逆位只能有一种表现。
REVERSED_ENERGY_REVIEWS = {
    "major_00": {"energy": "过度", "note": "核心写冲动与准备不足，对应过度型乐观冒险"},
    "major_01": {"energy": "受阻", "note": "核心写工具齐全却不动手，对应启动受阻"},
    "major_02": {"energy": "内化", "note": "核心写压抑直觉与内在感受，对应内化"},
    "major_03": {"energy": "过度", "note": "核心写过度付出与忽略自己，对应过度"},
    "major_04": {"energy": "过度", "note": "核心写控制过强与僵化，对应掌控过度"},
    "major_05": {"energy": "受阻", "note": "核心写旧规则失效与教条束缚，对应受阻"},
    "major_06": {"energy": "受阻", "note": "核心写价值冲突与关系裂痕，对应关系推进受阻"},
    "major_07": {"energy": "过度", "note": "核心写方向失控与越急越乱，对应过度用劲"},
    "major_08": {"energy": "内化", "note": "核心写情绪失控与自我怀疑，对应内化内耗"},
    "major_09": {"energy": "过度", "note": "核心写过度封闭与拒绝交流，对应独处过度"},
    "major_10": {"energy": "受阻", "note": "核心写外部延迟与周期低谷，对应受阻"},
    "major_11": {"energy": "受阻", "note": "核心写天平倾斜与公平缺席，对应受阻"},
    "major_12": {"energy": "受阻", "note": "核心写无谓牺牲与停滞，对应悬置受阻"},
    "major_13": {"energy": "内化", "note": "核心写抗拒改变与拖延告别，对应内化"},
    "major_14": {"energy": "过度", "note": "核心写节奏失衡与急于求成，对应过度"},
    "major_15": {"energy": "松动", "note": "核心写锁链松动与脱离旧瘾，对应松动"},
    "major_16": {"energy": "受阻", "note": "核心写余震与缓慢崩塌，对应受阻迟滞"},
    "major_17": {"energy": "内化", "note": "核心写信心受挫与方向模糊，对应内化"},
    "major_18": {"energy": "松动", "note": "核心写迷雾散去与焦虑退潮，对应松动"},
    "major_19": {"energy": "受阻", "note": "核心写光芒被遮与进度延后，对应受阻"},
    "major_20": {"energy": "内化", "note": "核心写逃避审判与旧事重提，对应内化"},
    "major_21": {"energy": "受阻", "note": "核心写收尾卡壳与循环未闭，对应受阻"},
    "wands_01": {"energy": "受阻", "note": "核心写热情受阻或时机未熟，先蓄力别急着否定方向，对应受阻"},
    "wands_02": {"energy": "受阻", "note": "核心写畏缩犹豫或计划搁浅，需要走出舒适区看清风险，对应受阻"},
    "wands_03": {"energy": "受阻", "note": "核心写进展延迟或等待落空，需检查计划是否超出承受，对应受阻"},
    "wands_04": {"energy": "受阻", "note": "核心写根基未稳或庆祝延迟，先把基础安顿好，对应受阻"},
    "wands_05": {"energy": "过度", "note": "核心写冲突代价显现，争斗缓和或转内耗；辨清是否值得，停止无效争执，对应过度"},
    "wands_06": {"energy": "内化", "note": "核心写认可缺席或掌声虚浮，别把自我价值交给外界，对应内化"},
    "wands_07": {"energy": "内化", "note": "核心写长期防守令人疲惫，信心动摇、想放弃或被压力压倒，对应内化"},
    "wands_08": {"energy": "受阻", "note": "核心写进度受阻或消息延迟，先理清顺序再行动，对应受阻"},
    "wands_09": {"energy": "过度", "note": "核心写戒备过度、身心俱疲，或防线松动、难以再坚持，对应过度"},
    "wands_10": {"energy": "过度", "note": "核心写承担过度或不肯放手，放下不属于责任的重担，对应过度"},
    "wands_11": {"energy": "过度", "note": "核心写热情发散或只有三分钟热度，需要选定主线坚持，对应过度"},
    "wands_12": {"energy": "过度", "note": "核心写冲劲过量或鲁莽急躁，方向与后果都要看清，对应过度"},
    "wands_13": {"energy": "内化", "note": "核心写自我怀疑或比较心起，别拿他人光芒否定自己，对应内化"},
    "wands_14": {"energy": "过度", "note": "核心写专断过头听不进劝，别让面子和冲动替代判断，对应过度"},
    "cups_01": {"energy": "内化", "note": "核心写情感封存或拒绝接收，先允许自己表达与感受，对应内化"},
    "cups_02": {"energy": "受阻", "note": "核心写关系失衡或步调错位，先把话说开重新对齐，对应受阻"},
    "cups_03": {"energy": "过度", "note": "核心写社交超载或闲话界线模糊，适度退场看清真心，对应过度"},
    "cups_04": {"energy": "松动", "note": "核心写走出阴霾，重新愿意看见机会并回应外界，对应松动"},
    "cups_05": {"energy": "松动", "note": "核心写悲伤退潮开始回身，把旧账放下看见剩余美好，对应松动"},
    "cups_06": {"energy": "内化", "note": "核心写沉溺旧时光或回避当下，回忆不能替你面对现实，对应内化"},
    "cups_07": {"energy": "松动", "note": "核心写迷雾渐散、选择渐明，也可能因选项过多而混乱，对应松动"},
    "cups_08": {"energy": "受阻", "note": "核心写去留拉扯反复回头，畏惧改变让人动弹不得，对应受阻"},
    "cups_09": {"energy": "内化", "note": "核心写表面圆满却内心空落，审视真正想要的满足，对应内化"},
    "cups_10": {"energy": "内化", "note": "核心写表面和睦但有未被说出的心事，温度需要修复，对应内化"},
    "cups_11": {"energy": "过度", "note": "核心写情感不成熟、表达笨拙或创意受阻，也可能情绪外溢，对应过度"},
    "cups_12": {"energy": "受阻", "note": "核心写理想化或情绪化，浪漫承诺与行动脱节，承诺容易悬空，对应受阻"},
    "cups_13": {"energy": "过度", "note": "核心写共情超载界限消失，先分清别人的情绪与自己的，对应过度"},
    "cups_14": {"energy": "内化", "note": "核心写情绪封舱心口不一，平静表面下积压的话要说出口，对应内化"},
    "swords_01": {"energy": "受阻", "note": "核心写思路打结或表达走偏，先想清楚再开口核对，对应受阻"},
    "swords_02": {"energy": "松动", "note": "核心写遮罩落地拖延失效，真相逼近必须作出选择，对应松动"},
    "swords_03": {"energy": "松动", "note": "核心写痛觉退潮伤口开始愈合，给宽恕与放下留位置，对应松动"},
    "swords_04": {"energy": "受阻", "note": "核心写倦意未散恢复不足，勉强复出反而拖慢进度，对应受阻"},
    "swords_05": {"energy": "松动", "note": "核心写冲突后现悔意或求和解，仍可能不甘；先承认损耗再决定是否修复，对应松动"},
    "swords_06": {"energy": "受阻", "note": "核心写旧事拖拽或过渡受阻，轻装才划得动船，对应受阻"},
    "swords_07": {"energy": "内化", "note": "核心写心虚发酵害怕被识破，趁早坦白比被揭穿轻松，对应内化"},
    "swords_08": {"energy": "松动", "note": "核心写束缚松动眼界打开，发现一直能走的路，对应松动"},
    "swords_09": {"energy": "松动", "note": "核心写焦虑可能缓解，也可能被压抑加深；别把恐惧独自憋着，对应松动"},
    "swords_10": {"energy": "松动", "note": "核心写可能触底回弹，也可能拒绝结束、无法彻底放下，对应松动"},
    "swords_11": {"energy": "过度", "note": "核心写口舌超速疑心过盛，先验证再开口避免招祸，对应过度"},
    "swords_12": {"energy": "过度", "note": "核心写话说太快锋芒扎人，鲁莽操之过急伤及他人，对应过度"},
    "swords_13": {"energy": "过度", "note": "核心写冷硬过头口舌锋利，别用高墙隔开亲近的人，对应过度"},
    "swords_14": {"energy": "过度", "note": "核心写理性霸权心肠冷硬，别让对错压过人情温度，对应过度"},
    "pentacles_01": {"energy": "受阻", "note": "核心写时机擦肩或起步艰难，做足准备等待下一次，对应受阻"},
    "pentacles_02": {"energy": "过度", "note": "核心写事务超载拆东补西，砍掉不必要的事减轻负荷，对应过度"},
    "pentacles_03": {"energy": "受阻", "note": "核心写配合错位标准不一，先沟通再动工减少返工，对应受阻"},
    "pentacles_04": {"energy": "过度", "note": "核心写过度抓紧、失去控制，或过度花费；也可能是逐渐放手，对应过度"},
    "pentacles_05": {"energy": "松动", "note": "核心写寒冬转暖援手出现，接受帮助让生机回笼，对应松动"},
    "pentacles_06": {"energy": "受阻", "note": "核心写给予失衡人情变债，暗账积累需要摆到明面，对应受阻"},
    "pentacles_07": {"energy": "受阻", "note": "核心写回报无期投入悬空，复盘一次决定加码或止损，对应受阻"},
    "pentacles_08": {"energy": "内化", "note": "核心写敷衍或心思游离，也可能过度追求完美而效率下降，对应内化"},
    "pentacles_09": {"energy": "内化", "note": "核心写物质安全感与内在满足失衡，或过度依赖物质、失去独立而孤立；重审来源，对应内化"},
    "pentacles_10": {"energy": "受阻", "note": "核心写家庭关系、长期稳定、共同资源或价值观失衡，对应受阻"},
    "pentacles_11": {"energy": "内化", "note": "核心写专心难聚执行掉线，把计划砍到最小一步先做完，对应内化"},
    "pentacles_12": {"energy": "受阻", "note": "核心写进度粘滞固执原地，给自己设期限推动前进，对应受阻"},
    "pentacles_13": {"energy": "过度", "note": "核心写过度操劳、照料失衡或忽略自身，或把安全感寄托于付出与物质；先照顾自己，对应过度"},
    "pentacles_14": {"energy": "过度", "note": "核心写物质主义、贪婪或资源控制过度，把安全感押在财富地位；重审掌控欲，对应过度"},
}


def _build_knowledge_entry(card_id: str, raw: dict) -> dict:
    """纯函数构造完整知识条目（不原地修改源字典），合并 6 域分面与动态标签。"""
    entry = dict(raw)
    if card_id in CARD_DYNAMICS:
        entry["dynamics"] = dict(CARD_DYNAMICS[card_id])
    extra = MAJOR_EXTRA_FACETS.get(card_id) or MINOR_FACETS.get(card_id)
    if extra:
        for side_name in ("up", "down"):
            side = entry.get(side_name)
            add_facets = extra.get(side_name)
            if not side or not add_facets:
                continue
            new_side = dict(side)
            merged = dict(side.get("facets") or {})
            for domain, val in add_facets.items():
                if domain not in merged:
                    merged[domain] = val
            new_side["facets"] = merged
            entry[side_name] = new_side
    return entry


def build_card_knowledge(raw_cards: dict[str, dict]) -> dict[str, dict]:
    """显式构建完整的 78 张牌知识映射（无原地修改副作用）。"""
    return {cid: _build_knowledge_entry(cid, info) for cid, info in raw_cards.items()}


CARD_KNOWLEDGE = build_card_knowledge(CARD_KNOWLEDGE)

# 按关键词长度降序预先排序：避免短词/靠前词抢占更具体的多字词（如「合伙人」优先于「合伙」）。
_SORTED_DOMAIN_ALIASES: tuple[tuple[str, str], ...] = tuple(
    sorted(DOMAIN_ALIASES.items(), key=lambda kv: (-len(kv[0]), kv[0]))
)


# 问题域匹配只看问题开头这么多字符：避免超长消息里重复别名把区间扫描拖成
# 二次方开销（render_detail 收到的原始问题可能远长于送 AI 的截断上限）。
_DOMAIN_SCAN_MAX_CHARS = 400


def resolve_domains(text: str, *, limit: int = 2) -> list[str]:
    """按最长匹配优先 + 出现次数权重返回最相关的核心问题域列表（仅扫描前 400 字）。"""
    clean = str(text or "").strip()[:_DOMAIN_SCAN_MAX_CHARS]
    if not clean or limit <= 0:
        return []
    scores: dict[str, int] = {}
    matched_spans: list[tuple[int, int]] = []
    for kw, domain in _SORTED_DOMAIN_ALIASES:
        pos = 0
        while True:
            start = clean.find(kw, pos)
            if start == -1:
                break
            end = start + len(kw)
            pos = end
            # 已被更长具体词覆盖的区间不再重复计分；同一别名多次出现按次数累加
            if any(s <= start and end <= e for s, e in matched_spans):
                continue
            matched_spans.append((start, end))
            scores[domain] = scores.get(domain, 0) + len(kw)
    if not scores:
        return []
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], FACET_DOMAINS.index(kv[0])))
    return [dom for dom, _ in ranked[:limit]]


def resolve_domain(text: str) -> str | None:
    """根据用户问题关键词映射到最匹配的 1 个核心问题域；未命中返回 None。"""
    matched = resolve_domains(text, limit=1)
    return matched[0] if matched else None


def knowledge_for(card_id: str) -> dict | None:
    """按牌 id 取知识条目；未收录返回 None，由调用方退回旧素材格式。"""
    return CARD_KNOWLEDGE.get(card_id)


def _canonical_json(data) -> str:
    """确定性序列化：固定键序、UTF-8 编码友好、无多余空白。"""
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def knowledge_fingerprint(*, cards=None, suits=None, numbers=None, courts=None,
                          suit_names=None, legacy=None, aliases=None) -> str:
    """对实际参与 AI 解读的素材计算内容指纹（不含本版本号与审查记录）。

    render_detail 对已收录牌仍从 TAROT_CARDS/SUIT_CN 读取牌名与花色展示名，这些
    标签字段也进入指纹；已收录牌未被 AI 使用的旧 up/down 文本不参与，避免无意义
    地作废解读缓存。未收录牌仍整体进入 legacy 回退素材，兼容未来或部分收录情形。
    """
    effective_cards = CARD_KNOWLEDGE if cards is None else cards
    legacy_cards = TAROT_CARDS if legacy is None else legacy
    fallback_legacy = [card for card in legacy_cards
                       if card.get("id") not in effective_cards]
    covered_labels = [
        {"id": card.get("id", ""), "cn": card.get("cn", ""),
         "suit": card.get("suit", "")}
        for card in legacy_cards if card.get("id") in effective_cards
    ]
    payload = {
        "schema": KNOWLEDGE_SCHEMA,
        "suits": SUIT_INFO if suits is None else suits,
        "numbers": NUMBER_INFO if numbers is None else numbers,
        "courts": COURT_INFO if courts is None else courts,
        "suit_names": SUIT_CN if suit_names is None else suit_names,
        "cards": effective_cards,
        "card_labels": covered_labels,
        "legacy": fallback_legacy,
        "aliases": DOMAIN_ALIASES if aliases is None else aliases,
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


KNOWLEDGE_VERSION = knowledge_fingerprint()
