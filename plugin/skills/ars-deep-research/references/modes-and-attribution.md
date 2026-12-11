# `ars-deep-research` 模式对照与合规署名说明

本文件为 `Academic Research Suite`（M2）独立编写的 **MIT** 适配参考文档，**未复制上游** `CC-BY-NC 4.0` 原文或模板内容。

## 1. 模式白名单与禁用模式对照表

| 类别 | 模式标识 | 执行边界说明 |
| --- | --- | --- |
| 允许 | `socratic` | 苏格拉底式结构化追问，协助界定研究问题与假设 |
| 允许 | `quick` | 基于当前上下文快速梳理研究问题与核心概念 |
| 允许 | `lit-review` | 对用户已提供的文献摘要或解析文本进行综述综合 |
| 允许 | `three-way-scan` | 从概念、方法与局限三维度扫描给定研究材料 |
| 允许 | `review` | 复核既有研究思路或综述草稿的论证连贯性 |
| 允许 | `full` | 整合已有分析成果输出完整研究简报（不跨库抓取） |
| 允许 | `fact-check-advisory` | 仅基于用户输入列出主张、证据缺口与人工复核项，无来源标“待核”，严禁自动搜证、自动改稿或打已核验通过标签 |
| 禁用 | `systematic-review-auto-search` | M2 全面禁用自动系统检索与批量入库流水线 |
| 禁用 | `cross-model-verification` | M2 全面禁用 `ARS_CROSS_MODEL` 外部跨模型交叉校验 |
| 禁用 | `academic-pipeline` | M3 阶段全自动流水线在 M2 显式排除 |
| 禁用 | `/ars-mark-read` 及脚本/自动搜证 | 禁用上游命令别名、自动跨库检索/下载及任何上游脚本 |

## 2. 上游只读参考文件清单

仅在 `upstream_ars_verify.py --skill ars-deep-research --json` 返回退出码 `0` 后，方可只读打开 `readable_files` 列表中的以下 17 个文件作为方法论参考（严禁摘抄、复制或分发原文）：

### 2.1 合规与全局参考（5 项）
- `LICENSE`：上游 `CC-BY-NC 4.0` 许可证文本校验基准。
- `NOTICE.md`：上游原作者声明与第三方说明。
- `CITATION.cff`：上游项目学术引用元数据。
- `.claude-plugin/plugin.json`：上游版本与包级元数据核对参考。
- `MODE_REGISTRY.md`：上游模式命名与能力边界索引。

### 2.2 共享规范参考（3 项）
- `shared/mode_spectrum.md`：研究任务深度分档思路参考。
- `shared/ground_truth_isolation_pattern.md`：事实来源与推断隔离原则参考。
- `shared/output_language_pair.md`：双语或指定语种输出组织原则参考。

### 2.3 本技能方法论闭包文件（9 项）
- `deep-research/SKILL.md`：研究任务分流与质量原则总览参考。
- `deep-research/references/mode_selection_guide.md`：不同研究深度模式的选用依据。
- `deep-research/references/socratic_mode_protocol.md`：苏格拉底追问阶段的交互节奏参考。
- `deep-research/references/socratic_questioning_framework.md`：研究问题收敛与追问维度框架。
- `deep-research/references/methodology_patterns.md`：跨学科研究设计常见方法论模式参考。
- `deep-research/references/source_quality_hierarchy.md`：证据可信度与来源层级划分参考。
- `deep-research/references/argumentation_reasoning_framework.md`：学术论证链条与反驳结构参考。
- `deep-research/templates/literature_matrix_template.md`：文献对比矩阵字段组织参考。
- `deep-research/templates/research_brief_template.md`：研究简报章节结构参考。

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
