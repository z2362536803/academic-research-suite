# `ars-academic-paper` 模式对照与合规署名说明

本文件为 `Academic Research Suite`（M3）独立编写的 **MIT** 适配参考文档，**未复制上游** `CC-BY-NC 4.0` 原文或模板内容。

## 1. 模式白名单与禁用模式对照表

| 类别 | 模式标识 | 执行边界说明 |
| --- | --- | --- |
| 允许 | `plan` | 论文整体结构规划与论点/证据布局 |
| 允许 | `outline-only` | 仅输出章节级与段落级写作大纲 |
| 允许 | `full` | 基于用户提供素材起草完整论文草稿（严禁编造数据与文献） |
| 允许 | `revision-coach` | 审稿意见拆解与逐条修改建议指导 |
| 允许 | `revision` | 经用户确认后执行对应段落修订与改动说明 |
| 允许 | `rebuttal-audit` | 审稿回复信完整性与论证充分性审计 |
| 允许 | `abstract-only` | 仅针对标题与摘要执行结构化凝练 |
| 允许 | `lit-review` | 基于用户已提供素材撰写相关工作/综述段落 |
| 允许 | `format-convert` | 纯文本格式转换指南，不运行外部编译或转换脚本 |
| 允许 | `disclosure` | 贡献声明、AI 使用披露与伦理声明草拟 |
| 允许 | `citation-check-advisory` | 可调用 `<PLUGIN_ROOT>\tools\citation_gate.py` 执行只读引文审计：默认纯离线核查本地 Zotero 10（`ZOTERO_LOCAL=true`）与 `--cards-manifest`，仅在用户显式同意后才加 `--online` 查 Crossref/OpenAlex（仅发 DOI/标题元数据，绝不发正文段落）；**绝不在本模式内直接修改或重写稿件**，亦绝不给未核实条目打“已核验通过”标签；修改稿件须显式切换 `revision` 模式 |
| 允许（显式交接） | 交接 `ars-paper-reviewer` (`cross-review`) | 自研稿件完成后，经用户显式确认可交接给 `ars-paper-reviewer` 的 `cross-review` 模式做受控异构交叉预审（严禁静默外发或外发第三方双盲保密稿件） |
| 禁用 | `auto-citation-verification` | 严禁上游自动联网引文核验脚本及未经用户显式同意的 `--online` 联网检索 |
| 禁用 | `auto-draft-rewrite-without-consent` | 严禁未经用户明确确认自动重写或直接覆盖手稿 |
| 禁用 | `academic-pipeline` | 全自动无人值守 `academic-pipeline` 继续禁用 |
| 禁用 | 上游脚本与跨模型传输 | 禁用 `ARS_CROSS_MODEL`、上游 Python 补丁/校验脚本及外部子代理自动派发 |

## 2. 上游只读参考文件清单

仅在 `upstream_ars_verify.py --skill ars-academic-paper --json` 返回退出码 `0` 后，方可只读打开 `readable_files` 列表中的以下 18 个文件作为写作规范参考（严禁摘抄、复制或分发原文）：

### 2.1 合规与全局参考（5 项）
- `LICENSE`：上游 `CC-BY-NC 4.0` 许可证文本校验基准。
- `NOTICE.md`：上游原作者声明与第三方说明。
- `CITATION.cff`：上游项目学术引用元数据。
- `.claude-plugin/plugin.json`：上游版本与包级元数据核对参考。
- `MODE_REGISTRY.md`：上游模式命名与能力边界索引。

### 2.2 共享规范参考（3 项）
- `shared/mode_spectrum.md`：任务分档与阶段控制参考。
- `shared/ground_truth_isolation_pattern.md`：事实来源与模型生成隔离原则参考。
- `shared/output_language_pair.md`：双语输出结构原则参考。

### 2.3 本技能方法论闭包文件（10 项）
- `academic-paper/SKILL.md`：学术写作模式分流与诚信边界总览参考。
- `academic-paper/references/mode_selection_guide.md`：不同写作阶段的模式选择参考。
- `academic-paper/references/plan_mode_protocol.md`：论文规划阶段核心要素清单参考。
- `academic-paper/references/paper_structure_patterns.md`：常见实证与综述论文结构范式参考。
- `academic-paper/references/academic_writing_style.md`：客观、精确、克制的学术表达风格参考。
- `academic-paper/references/writing_quality_check.md`：文稿自检清单与逻辑连贯性核查维度参考。
- `academic-paper/references/abstract_writing_guide.md`：结构化摘要要素组织参考。
- `academic-paper/references/disclosure_mode_protocol.md`：AI 披露与学术伦理声明覆盖范围参考。
- `academic-paper/templates/imrad_template.md`：IMRAD 章节要素组织结构参考。
- `academic-paper/templates/revision_tracking_template.md`：审修追踪表与回复对齐字段参考。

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
