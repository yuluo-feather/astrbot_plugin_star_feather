# 牌义知识层小样评估记录（2026-12-15）

本目录是牌义知识层阶段 1–2 小样盲评的正式留档，供仓库内独立核对逐题评分、计算口径与原始评估记录；
运行脚本与早期原始提示词在开发侧 `tools/`（按项目规范不进 git），本目录保存正式材料与第三轮原始记录。

## 文件清单

| 文件 | 内容 |
|---|---|
| `cases.json` | 固定 10 条用例 E01–E10（牌阵、牌面、正逆位、问题、标签） |
| `round1_report.md` / `round1_scores.json` | 轮 1 报告与解盲后逐题 7 维评分（baseline `b01bce0` vs 候选 `b8c1693`） |
| `round2_report.md` / `round2_scores.json` / `round2_outputs_raw.json` | 轮 2 报告、解盲后评分与 E04 重试原始记录（baseline `b01bce0` vs 候选 `51a7ca8`） |
| `round3_report.md` / `round3_scores.json` | 轮 3 阶段 2 报告与解盲后评分（baseline `3deee4b` vs 候选 `cefe97b`） |
| `round3_prompts.json` | 轮 3 的 baseline/candidate 提示词、素材与 SHA256、模型/版本元数据 |
| `round3_outputs_raw.json` | 轮 3 的 20 次模型原始输出、provider usage、耗时与 E04 重试记录 |

## 固定环境与评分口径

- 模型：`deepseek_default/deepseek-flash`（`deepseek-flash`），`reasoning_effort=low`，`persona=off`，系统提示 `SYSTEM_PROMPT_DIVINE`（sha256 `82d537d1c7bcf8162501d2ba1c028c98a4250fdaf604f2e12a575bf391e6c73f`）。
- 盲评：每题 A/B 顺序按固定 seed `20261215` 随机隐藏，评分后解盲；`scores` JSON 的 `baseline`/`candidate` 列已解盲。
- 7 维各 1~5 分（忠实度、贴题度、牌位契合、牌间综合、可行动性、冗余/模板感、人设一致性）；第 6 项分数越高代表越不冗余、越不模板化。硬性否决项为 V1–V6。
- 单题总分 = 7 维之和（满分 35）；报告中的总分均值、维度均值、分组均值均为对应题目/维度分数的算术平均。
- prompt 字符数取自 `round3_prompts.json`；token 取自 provider 返回的 usage，延迟为单次非流式 `text_chat` 的墙钟耗时（`first_token_ms` 未采集）；中位数/均值与倍率均由 `round3_outputs_raw.json` 现算。
- 第三轮 E04 候选首次输出缺少【总结】，以相同 prompt/模型重试一次并替换；重试说明保存在 `round3_outputs_raw.json` 的 `retries` 字段，全部输出格式合规。

## 三轮摘要

| 轮次 | baseline | 候选 | 总分均值 | 胜/平/负 | 硬否决 |
|---|---|---|---|---|---|
| 轮 1 阶段 1 | `b01bce0` | `b8c1693` | 28.40 → 30.00 | 8 / 1 / 1 | 基线 1，候选 0 |
| 轮 2 阶段 1 瘦身 | `b01bce0` | `51a7ca8` | 29.00 → 31.40 | 8 / 0 / 2 | 双方 0 |
| 轮 3 阶段 2 | `3deee4b` | `cefe97b` | 30.00 → 31.30 | 5 / 3 / 2 | 双方 0 |

阶段 2 第三轮相对阶段 1 基线：`KNOWLEDGE_VERSION` 由 `8bd15cd6…` 变为 `82c013f8…`（随后补充标签指纹的修复提交见仓库历史），`READING_PROMPT_V` 由 `f3057f1e6a84244d` 变为 `3122b8b6d1a124aa`；详见 `round3_report.md` 与 `round3_prompts.json` 的 `meta`。
