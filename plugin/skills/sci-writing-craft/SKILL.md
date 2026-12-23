---
name: sci-writing-craft
description: "面向中英文学术论文与长文章的实刊文风对齐、反防御性写作、科研制图做减法与确定性体检技能：支持参考文献四轨解耦（1份官方投稿指南+1至3篇同刊范文）、初稿语体契约（AI初稿重写与作者成熟手稿精修双轨隔离）及纯标准库文风与改稿1:1保真核对闭环（tools/writing_style_check.py），严禁编造数据引文与无人值守流水线。"
---

# 学术实刊文风、反防御论证与确定性体检（`sci-writing-craft`）

本技能为 `Academic Research Suite` 原生 MIT 写作工艺与机械质量门禁技能，聚焦解决生成式模型（尤其是 Gemini 4 与 GPT 系列）在中英文学术论文起草、改稿、翻译与科研制图中的高频病灶：**初稿修辞浮夸、圆括号塞数据过载、长破折号与聊天加粗/反引号污染正文、防御性写作（自己拆台）、改稿悄悄漏引错数，以及投稿前主附文与匿名细节失配**。

> **插件内互补分工**：宏观论文结构规划（`plan` / `outline-only`）、审稿意见拆解与回复信审计（`revision-coach` / `rebuttal-audit`）及外部题录真实性双层核验（`tools/citation_gate.py`）由 `ars-academic-paper` 承载；调用本机独立插件 `research-drawing-assistant` 执行七类实际出图、三路口分流与图表账本闭合审计（`tools/rda_bridge_probe.py`）由 `rda-figure-bridge` 承载；本技能承载**工作区写作规范自举、目标期刊范文分章立标、看图倒序与连续散文成文、双轨去 AI 味洗稿、写稿侧制图画布做减法指导，以及 `tools/writing_style_check.py` 亚秒级确定性体检与改稿 1:1 保真对账闭环**。

## 1. 六种受控工作模式

| 模式标识 | 适用场景与受控产出 |
| --- | --- |
| `bootstrap-norm` | 盘点当前论文工作区，最多追问 1 轮缺失信息，增量合并生成项目规范（`AGENTS.md` / `GEMINI.md`）、单篇状态与术语备忘（`MANUSCRIPT-CONTEXT.md`）及机械体检配置（`.manuscript_lint.json`） |
| `ref-benchmark` | 按「1 份官方投稿指南 + 1–3 篇同刊精选范文」双线立标：调用 `writing_style_check.py ref-profile` 提取分章节句式节奏基线（`VENUE-PROFILE.md` / 基线 JSON），并将硬格式下沉至 `.manuscript_lint.json` |
| `draft-section` | 基于实测数据（`raw_data/`）、`MANUSCRIPT-CONTEXT.md` 已锁定图表账本与已核实文献池执行「先立科学、后清版面」两阶段成文：推荐在路口 ① 数据图定稿后按 **`Results → Methods → Discussion → Introduction → Abstract`** 倒序看图成文，多维明细数据优先入规范三线表，落盘后强制跑 `audit` 闭环 |
| `polish-dual` | 先确认初稿语体契约（`content-only` vs `approved-anchor`）再执行双轨改写：**模式一（AI 初稿/草纲）**锁死数据事实按期刊范文彻底重写句式；**模式二（作者亲手成熟手稿）**保留原稿句体仅修断层与用词，落盘后强制跑 `audit` + `compare` 双检 |
| `figure-layout` | 写稿侧科研制图版面规范与代码重构（若需调用 Origin/Visio/PPT/PS/AI 桌面软件制图、实物转绘或文献截图提数则交接 `rda-figure-bridge`）：执行「图内做减法，解释留给图外」，合并多子图共享轴/图例/色条，同步导出 SVG/PDF 矢量图 + 高清位图，并强制打开最终尺寸渲染成图完成视觉复检 |
| `submission-check` | 投稿前全套巡检：调用 `writing_style_check.py submission-check` 对主文（`.md/.tex/.docx`）、补充材料、Excel 附表（`.xlsx`）与 Highlights 执行附图附表叫法统一、子图覆盖、摘要字数、本地路径残留及双盲身份泄露核查 |

## 2. 正向实刊语体、语体契约与反防御准则（必守基线）

为避免负向禁令堆砌触发「大象效应」或在长对话上下文压缩（Context Compression）中丢失否定词而发生语义反转，全程采用以下**正向结构指令**（完整细则见 `references/`）：

1. **参考文献四轨严格解耦**：输入文献前先绑定单一用途——① 核对事实与引文、② 对齐专业术语、③ 学写法与看节奏（严格限 **1–3 篇同刊范文**，优先作者本人已发代表作或 **2022 年前**高水平论文，分 `Introduction / Methods / Results / Discussion` 独立对标自然波动区间而非机械凑均值）、④ 摸清期刊硬格式（**永远以官方投稿指南 Author Guidelines 为最高准则**，不被已出版 PDF 印刷版式误导）。**科研底线**：文献发给 AI 仅代表授权阅读；未经作者同意，绝不塞入正文强行做优劣对比，绝不照搬范文事实、原句或整段骨架。
2. **初稿语体契约与四层记忆分离**：
   - 动笔大改前若底稿来源未明，必须询问一次属于 `content-only`（AI 生成初稿或草纲：锁死数据、事实、引用与术语，彻底抛弃原句式按范文重写）还是 `approved-anchor`（作者亲手成熟手稿：保留原有语气与句体，仅修逻辑断层与用词，严禁大批量改写以防反向染上 AI 味）。
   - 将目标期刊规范（`VENUE-PROFILE.md` + `.manuscript_lint.json`）、单篇论文状态与术语（`MANUSCRIPT-CONTEXT.md`）、通用工作区规范（`AGENTS.md`）与可选个人长期偏好（`AUTHOR-VOICE.md`，仅在作者显式确认长期适用后写入，区分本人修改与迁就审稿人的临时妥协）四层物理分离；改投新刊仅替换目标期刊层。
3. **数据优先入表、载体无损保护与括号白名单**：
   - 成组多维统计量优先归纳进规范学术三线表（Table）；正文采用连续学术散文段落叙述趋势转折与机理。正文零聊天列表、零句首报告体粗体小标签（`**Layer A:**`）、零代码反引号（数据表字段名还原为规范学科英语）、零英文长破折号 `—` / 中文 `——`、零波浪号近似符 `~`。
   - 圆括号 `(...)` 仅服务于 5 类法定功能：文献引用、图表与公式索引、首次大写缩写定义（全文首出定义一次，后续直接复用）、短统计标记（如 `p < 0.01`, `n = 3`）及必要物理单位。
   - 在原载体（`.md` / `.tex` / `.docx`）上编辑时，完整保护 LaTeX 引用宏与公式标签、Word 域代码与未决批注；遇到「仅补引文」「局部顺句/互译」请求时严守最小改动边界。
4. **具体工况内置主句、一次定界与功能删除保护（根治防御性自己拆台）**：
   - **写审会话物理隔离**：起草与改稿必须在纯净作者视角会话中进行；若当前窗口刚执行过审稿挑刺或方向切换纠错，须提示在新会话开展正文改写。
   - **一次定界、到点止步**：将结论成立的具体物理工况、固定载量、样本范围与适度情态词直接内置在主句结构内（拒绝「在当前观测条件下」等空壳帽），主句交代清楚后立即句号收口，不在小节末尾连挂免责刹车句。
   - **证据动词归位与功能保护**：按真实证据关系选用支持（`supports / accounts for`）、对比（`contrasts with / exceeds`）、限定（`constrains / bounds`）及中性定量动词（`falls to / increases sharply / contracts to`），拒绝戏剧化拔高词（`Most strikingly / collapses to / plummets / quantitative proof`）与高频刷屏 `is consistent with`；同时严格保护与证据匹配的正常情态词（`may / suggests`）与直接论证词（`demonstrates / reliable / 表明 / 可靠`），删减冗余套话前先核查段落推进与跨节图表/引文链接完好（`KEEP / TIGHTEN / RELOCATE / CUT / QUERY`）。
   - **先立机理、后交代边界**：Discussion 主体先立稳跨尺度核心证据链，不单设 `Methodological Limitations` 或 `First...Second...Third` 自贬专节，不将沿用成熟文献的方法降格写成「初步探索」；未定量解耦的耦合阻力仅在末段收尾处以 1–2 句客观工程权衡引出具体的下一步验证实验。

## 3. 确定性 Python 脚本闭环门禁（强制执行）

绝不依赖模型主观回读自评收尾。凡本地文稿（`.md` / `.tex` / `.docx`）完成长段成文（`draft-section`）、改稿洗稿（`polish-dual`）或投稿巡检（`submission-check`）后，必须在 Windows PowerShell 5.1 中调用随包纯标准库工具 `<PLUGIN_ROOT>\tools\writing_style_check.py`（严禁使用 `&&` 或 `||`）：

```powershell
# 1. 成稿或洗稿后执行文风与体例机械硬检（默认及 --strict 均在 ERROR>0 时返回退出码 1；参数/路径/IO异常返回 2）
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\writing_style_check.py" audit "<稿件路径>" --strict --json
$auditRc = $LASTEXITCODE
if ($auditRc -ge 2) { exit $auditRc }

# 2. 改稿或洗稿前后执行纯正文 1:1 硬核保真对账（5 类引文区间展开、带比较符/正负号/物理单位数值、图号与情态漂移核查）
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\writing_style_check.py" compare "<修改前稿件路径>" "<修改后稿件路径>" --json
$cmpRc = $LASTEXITCODE
if ($cmpRc -ge 2) { exit $cmpRc }

# 3. 投稿前主附文、Excel 附表、Highlights 与双盲匿名全套巡检
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\writing_style_check.py" submission-check "<主稿路径>" --supp "<补充材料路径>" --json
$subRc = $LASTEXITCODE
if ($subRc -ge 2) { exit $subRc }
```

- `<PLUGIN_ROOT>` 为当前已安装插件根目录（可通过当前 `SKILL.md` 路径向上两级解析）。
- **逐项捕获退出码 `1` 并返工自修**：每次调用必须独立保存并检查退出码（避免后一条命令的 `0` 覆盖前一条的待返工状态 `1`）。若 `$auditRc -eq 1`（`error_count > 0`；加 `--fail-on-warn` 时含 `WARN`），Agent 必须依据 `findings` 中的精确 `line`、`col`、`rule_id` 逐行重构句子或收纳数据入表；若 `$cmpRc -eq 1`（`hard_gate_passed == false`），必须对照 `hard_checks`（`numbers` / `citations` / `display_refs` 的 `missing` 与 `added` 字典）及 `advisory_flags` 补回遗漏引文、修正被改歪的数值/单位/不等号/图号，并重跑直至退出码全部归 `0` 方可交付。
- **纯离线与只读铁律**：`writing_style_check.py` 100% 本地纯标准库离线运行（0 网络请求），对所有输入文稿严格只读，绝不原地覆写用户手稿。

## 4. 数据处理归属、M1 交接停止点与合规声明

- **数据处理归属**：本技能处理的手稿、实验数据与范文默认仅由当前本地 AGY 会话模型处理，不向任何外部服务静默传输；成稿后若需调用 `citation_gate.py --online` 或在独立会话交接 `ars-paper-reviewer` 的 `cross-review` 异构预审（仅限作者自研未投稿稿件，**帮期刊审稿的第三方双盲保密稿件一律严禁外发**），须单次征得用户显式同意；未核实原始文献全文的引用支持关系在汇报中须标明「支持尚未核实」。
- **标准 M1 交接停止点**：写作或立标过程中凡需检索候选文献、下载论文 PDF、上传 MinerU 云端解析 PDF 或查询/写入本地 Zotero 10，**一律立即暂停**并输出标准交接块，绝不自动串联：

```text
[M1 交接请求 — 已暂停，等待您确认]
- 目标 M1 技能 / 工具：<paper-search-cli | ego-literature-download | tools/mineru_cloud.py | zotero-cli | ego-zotero-connector>
- 待执行动作与理由：<简述单步动作>
- 须遵守的 M1 硬门禁：<双字段验真 / MinerU 上传单独确认 / Zotero 本地读写隔离 / AGPL 隔离>
- 下一步：请确认是否执行上述 M1 步骤；完成后再由您指示继续当前写作任务。
```

- **继续禁用项**：严禁编造数据或未核实引文，继续全面禁用全自动无人值守 `academic-pipeline`。
- **参考文档与方法论致谢**：
  - 实刊语体细则、学术表达功能保护、Gemini 4 vs GPT 跨模型分工、反防御三步法与章节级套话审计详见 [style-and-anti-defense-rules.md](references/style-and-anti-defense-rules.md)。
  - 参考文献四轨解耦、五维挑范文规程、四层项目记忆、科研制图做减法清单及三大场景提示词套件详见 [reference-tracks-and-prompts.md](references/reference-tracks-and-prompts.md)。
  - 本技能与 `tools/writing_style_check.py` 为面向本仓库门禁独立编写的纯标准库 MIT 实现，其编辑方法论与体检规则设计受开源项目 `deathcats4/scientific-manuscript-editor`（`Copyright (c) 2026 deathcats4`，MIT License）启发并致谢。
