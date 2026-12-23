# `ars-paper-reviewer` 模式对照与合规署名说明

本文件为 `Academic Research Suite`（M3）独立编写的 **MIT** 适配参考文档，**未复制上游** `CC-BY-NC 4.0` 原文或模板内容。

## 1. 模式白名单与禁用模式对照表

| 类别 | 模式标识 | 执行边界说明 |
| --- | --- | --- |
| 允许 | `quick` | 快速审稿，定位结构、逻辑与表达上的首要问题 |
| 允许 | `methodology-focus` | 方法学与统计报告规范专项审查 |
| 允许 | `full` | 纯提示词多视角审稿，不运行任何脚本或外部索引核查 |
| 允许 | `re-review` | 逐条对照修稿说明与新版手稿执行复审 |
| 允许 | `guided` | 由用户指定审稿目标、期刊取向或重点章节的引导式审稿 |
| 允许 | `cross-review` | 受控异构交叉审稿（默认关闭、显式授权启用）：仅适用于作者自研未投稿稿件且须单次显式同意，仅限 AGY 内异构模型与本机 Codex CLI（`oil-delegate --runner codex --role review` 只读评审角色；调用 Codex CLI 时待审内容会被发送至 OpenAI 云端进行推理，并非纯离线本地运行，须在单次征求同意时如实告知）；帮期刊审稿的第三方双盲保密稿件无论是否脱敏，一律严禁外发至外部模型；须写明实际参与模型并汇总「双模型共识硬伤 / 分歧项 / 修改优先级」 |
| 禁用 | `calibration` | 上游两档校准模式（含 `calibration_mode_protocol.md`）继续全面禁用 |
| 禁用 | `cross-model-reviewer` | 继续全面禁用 `ARS_CROSS_MODEL` 上游外部模型静默传输 |
| 禁用 | `panel-script-verification` | 继续全面禁用审稿委员会脚本化校验流程 |
| 禁用 | `academic-pipeline` | 全自动无人值守 `academic-pipeline` 继续禁用 |
| 禁用 | `/ars-review` 与验证脚本 | 严禁运行 `verify_panel_recommendations.py` 等脚本或调用 `/ars-review` |

## 2. 上游只读参考文件清单

仅在 `upstream_ars_verify.py --skill ars-paper-reviewer --json` 返回退出码 `0` 后，方可只读打开 `readable_files` 列表中的以下 17 个文件作为评审维度参考（严禁摘抄、复制或分发原文）：

### 2.1 合规与全局参考（5 项）
- `LICENSE`：上游 `CC-BY-NC 4.0` 许可证文本校验基准。
- `NOTICE.md`：上游原作者声明与第三方说明。
- `CITATION.cff`：上游项目学术引用元数据。
- `.claude-plugin/plugin.json`：上游版本与包级元数据核对参考。
- `MODE_REGISTRY.md`：上游模式命名与能力边界索引。

### 2.2 共享规范参考（3 项）
- `shared/mode_spectrum.md`：任务深度分档参考。
- `shared/ground_truth_isolation_pattern.md`：事实证据与模型评判隔离原则参考。
- `shared/output_language_pair.md`：评审意见输出语种组织原则参考。

### 2.3 本技能方法论闭包文件（9 项）
- `academic-paper-reviewer/SKILL.md`：审稿视角、边界与伦理约束总览参考。
- `academic-paper-reviewer/references/review_criteria_framework.md`：原创性、严谨性与清晰度评审维度框架。
- `academic-paper-reviewer/references/quality_rubrics.md`：手稿质量分项评价量规参考。
- `academic-paper-reviewer/references/editorial_decision_standards.md`：编辑部常见接收/大修/拒稿判断尺度参考。
- `academic-paper-reviewer/references/re_review_mode_protocol.md`：复审阶段对照修改点核查协议参考。
- `academic-paper-reviewer/references/guided_mode_protocol.md`：引导式交互审稿流程参考。
- `academic-paper-reviewer/references/statistical_reporting_standards.md`：统计指标、效应量与不确定性报告检查标准。
- `academic-paper-reviewer/templates/peer_review_report_template.md`：同行评审报告结构字段参考。
- `academic-paper-reviewer/templates/revision_response_template.md`：审稿复审反馈表字段参考。

## 3. 完整 CC-BY-NC 4.0 署名与合规声明

- **上游项目**：`https://github.com/Imbad0202/academic-research-skills`
- **发布版本与锁定提交**：`v3.24.5`（Commit SHA：`74453f859a4625954e5d2a7dd30c5d716842d060`）
- **原作者**：`Cheng-I Wu`（GitHub：`Imbad0202`）
- **ORCID**：`https://orcid.org/0009-0008-9523-0103`
- **学术引用 DOI**：`10.5281/zenodo.20696614`
- **版权声明**：`Copyright (c) 2026 Cheng-I Wu`
- **上游许可证**：`CC-BY-NC 4.0`（`https://creativecommons.org/licenses/by-nc/4.0/`）
- **使用范围限制**：仅限个人博士科研**非商业**用途使用，严禁用于任何商业分发或商业服务。
- **无担保声明**：上游参考材料按原样（**as-is**）提供，**无担保**（不附带任何明示或暗示的适用性或准确性担保）。
- **无背书声明**：本桥接技能及其输出结果**无背书**（不代表原作者或其雇主任何形式的背书、认可或关联）。
- **本地桥接独立性声明**：本桥接文件与同目录 `SKILL.md` 均采用 **MIT** 许可独立编写，**未复制上游** `CC-BY-NC 4.0` 正文、提示词或模板内容。
