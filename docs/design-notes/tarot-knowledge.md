# 牌义知识层（阶段 1）

> 2026-12-15 建立。对应计划书 `牌义知识层扩展计划书_20261215.md` v3 的阶段 1；
> 记录牌义知识层的底稿口径、schema、版本联动与回退边界。

## 1. 底稿与范围

- 底稿口径：维特-史密斯体系（Rider-Waite-Smith）经典核心释义与牌面明确可见元素；
  不混入马赛/托特/现代心理塔罗释义。
- 阶段 1 覆盖 22 张大阿卡纳的 `core`、`imagery`、`theme` 与可选三域 `facets`；
  `down.energy` 明确记录现有四类能量之一（过度 / 受阻 / 内化 / 松动）。
- 小阿卡纳暂未进入知识模块，`render_detail` 自动退回旧素材格式；不阻塞后续阶段 2。
- **职责隔离**：旧 `TAROT_CARDS` 字段继续服务本地兜底与卡面，新增 `core/tarot_knowledge.py`
  只服务 AI 知识约束；两者核心方向必须一致，但表达独立。

## 2. 模块与数据约束

| 模块 / 文件 | 职责 |
|---|---|
| `core/tarot_knowledge.py` | 22 张大阿卡纳知识、辅助结构表、逆位审查记录、`KNOWLEDGE_VERSION` |
| `core/spreads.py` | `FORMATIONS` + `POSITION_BASE`（牌位基础语义）+ `SPREAD_CONTEXT`（牌阵上下文）+ `SPREAD_VERSION`；WebUI 场景说明也移到这里 |
| `core/draw.py` | `render_detail` 只做素材组装：按牌 id 查询、取正逆位、拼牌位/问题域标签；模块缺失或未收录时退回旧格式 |
| `ai/prompts.py` | 解读方法、冲突优先级、总结回应原问题；`PROMPT_RULE_VERSION` 与 `READING_PROMPT_V` 合成 |
| `services/daily.py` | `_PROMPT_V = f"{READING_PROMPT_V}/{SPIRIT_PROMPT_V}"`，知识或牌位变更自动失效当日解读缓存，缓存结构不变 |
| `app/webui.py` | 牌阵接口改为引用 `core/spreads.py` 共享定义，接口契约不变 |

约束摘要：

- 命中知识层的牌只输出知识字段（核心/画面/主题/能量/问题域参考），不再重复旧 `TAROT_CARDS` 全文；旧字段只用于未收录牌的旧格式回退与本地兜底/卡面。
- 大阿卡纳：`arcana_type="major"`、`suit=None`、`card_number="0"~"21"`（不套数字阶段）、
  `theme` 为独立原型主题；不强制元素，也不从花色表推导。
- 小阿卡纳：`suit` 必填，元素由 `SUIT_INFO` 单源推导；`card_number` 1~14，
  1~10 走 `NUMBER_INFO` 阶段辅助，11~14 走 `COURT_INFO` 角色原型。
- `SUIT_INFO` / `NUMBER_INFO` / `COURT_INFO` 只作辅助推导，不得组合替代单牌 `core`；
  宫廷牌的阶位差异只定义角色原型，花色下的性格/能量由单牌 `core` / `facets` 表达。
- `core` ≤ 40 字符、单行、不含 `【`；`imagery` 1~4 项、每项 ≤ 12 字符，仅收维特牌面明确元素；
  `facets` 仅三域（感情 / 事业 / 成长）、每项 ≤ 30 字符，为可选增强。
- 冲突优先级：维特核心 > 牌位基础语义与牌阵上下文（只选侧面） > 问题域提示（模型自判，
  匹配才用） > 相邻牌关系综合；无法消解的张力显式说出，不静默改写核心。
- `facets` 不是固定分类器：模型先识别问题实际主题，不匹配/跨域时退回 `core` + 辅助信息。

## 3. 版本指纹与缓存失效

- `KNOWLEDGE_VERSION = sha256(canonical_json(SUIT_INFO, NUMBER_INFO, COURT_INFO, CARD_KNOWLEDGE, TAROT_CARDS))`
  （实际进入 AI 解读的素材，含 render_detail 附带的口吻/兜底参考旧字段；键排序固定、UTF-8、
  不包含自身与审查记录；旧字段变更同样使缓存失效）。
- `SPREAD_VERSION = sha256(canonical_json(FORMATIONS, POSITION_BASE, SPREAD_CONTEXT))`。
- `PROMPT_RULE_VERSION = sha256(提示词规则/系统提示/人设系统段的内容指纹)[:16]`。
- `READING_PROMPT_V = sha256(PROMPT_RULE_VERSION | KNOWLEDGE_VERSION | SPREAD_VERSION)[:16]`；
  `services/daily.py` 的 `_PROMPT_V` 再拼上 `SPIRIT_PROMPT_V`。
- 测试锁定：相同内容不同键序指纹一致；任一参与字段改动指纹变化；旧知识版本写下的
  `sf_daily_*` 记录在新的 `_PROMPT_V` 下不命中并触发重新生成（缓存结构不变）。

## 4. 逆位语义审查记录（2026-12-15 主人已审通过）

> 由 `core/tarot_knowledge.py::REVERSED_ENERGY_REVIEWS` 提供，测试校验每张已录入逆位均有记录
> 且 `energy` 与旧 `TAROT_CARDS` 的 `down.energy` 首段一致。2026-12-15 主人已逐牌审阅
> 并通过本表语义（阶段 1 人工审查验收完成）。

| 卡 id | 牌名 | 采用 energy | 说明 |
|---|---|---|---|
| `major_00` | 愚者 | 过度 | 核心写冲动与准备不足，对应过度型乐观冒险 |
| `major_01` | 魔术师 | 受阻 | 核心写工具齐全却不动手，对应启动受阻 |
| `major_02` | 女祭司 | 内化 | 核心写压抑直觉与内在感受，对应内化 |
| `major_03` | 皇后 | 过度 | 核心写过度付出与忽略自己，对应过度 |
| `major_04` | 皇帝 | 过度 | 核心写控制过强与僵化，对应掌控过度 |
| `major_05` | 教皇 | 受阻 | 核心写旧规则失效与教条束缚，对应受阻 |
| `major_06` | 恋人 | 受阻 | 核心写价值冲突与关系裂痕，对应关系推进受阻 |
| `major_07` | 战车 | 过度 | 核心写方向失控与越急越乱，对应过度用劲 |
| `major_08` | 力量 | 内化 | 核心写情绪失控与自我怀疑，对应内化内耗 |
| `major_09` | 隐士 | 过度 | 核心写过度封闭与拒绝交流，对应独处过度 |
| `major_10` | 命运之轮 | 受阻 | 核心写外部延迟与周期低谷，对应受阻 |
| `major_11` | 正义 | 受阻 | 核心写天平倾斜与公平缺席，对应受阻 |
| `major_12` | 倒吊人 | 受阻 | 核心写无谓牺牲与停滞，对应悬置受阻 |
| `major_13` | 死神 | 内化 | 核心写抗拒改变与拖延告别，对应内化 |
| `major_14` | 节制 | 过度 | 核心写节奏失衡与急于求成，对应过度 |
| `major_15` | 恶魔 | 松动 | 核心写锁链松动与脱离旧瘾，对应松动 |
| `major_16` | 高塔 | 受阻 | 核心写余震与缓慢崩塌，对应受阻迟滞 |
| `major_17` | 星星 | 内化 | 核心写信心受挫与方向模糊，对应内化 |
| `major_18` | 月亮 | 松动 | 核心写迷雾散去与焦虑退潮，对应松动 |
| `major_19` | 太阳 | 受阻 | 核心写光芒被遮与进度延后，对应受阻 |
| `major_20` | 审判 | 内化 | 核心写逃避审判与旧事重提，对应内化 |
| `major_21` | 世界 | 受阻 | 核心写收尾卡壳与循环未闭，对应受阻 |

## 5. 回退与未做项

- `core/draw.py` 保留旧格式路径：知识模块缺失、未收录牌（阶段 1 的小阿卡纳）都按旧
  `- 第N张【位置】「牌名」正/逆（原牌义）` 输出，不迁移用户数据。
- 不改缓存结构，只改版本标识；不引入卡面/字体/WebUI 接口改造；阶段 2/3 另行评审。
- 尚未执行：20~30 条真实模型盲评（需要固定模型环境与主人盲评）；阶段 1 评估集与 rubric
  口径见计划书 §7.2，待真实模型环境运行后回填。
