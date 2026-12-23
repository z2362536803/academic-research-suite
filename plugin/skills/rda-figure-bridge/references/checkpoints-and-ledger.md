# 三路口图表交接规程与 `MANUSCRIPT-CONTEXT.md` 图表账本规范

## 1. 为什么拆分为三个制图路口？

综合开源科研论文与制图工作流（`claude-scientific-writer` 的 `Findings-First`、`AI-Scientist-v2` 的 `Plot + Visual Critique → Writeup`，以及 `PaperBanana` / `AutoFigure` 的 `Method Text → Diagram`），不同类型的科研插图具有截然相反的上下游依赖：

1. **定量结果图与实物装置图（路口 ① `evidence-first`，必须在写 `Results` 之前）**：
   - 依赖实验原始数据（`raw_data/*.csv` / `.xlsx`）或真实拍摄的实验台照片；
   - 只有先用确定性绘图引擎（Origin `rda-origin` 或 Python `rda-python-plot`）画出曲线、分布和误差棒并完成视觉复检，才能看清真实斜率、拐点与统计显著性，进而按 **`Results → Methods → Discussion → Introduction → Abstract`** 倒序看图成文，从根源消灭占位符与数据漂移。
2. **方法流程图、算法框图与机理示意图（路口 ② `method-to-diagram`，在细纲或 `Methods` 初稿定型之后）**：
   - 依赖稳定的模块划分、数学变量符号与步骤分支；
   - 先用 `ars-academic-paper`（`plan` / `outline-only`）或起草好 `Methods` 段落锁死术语和符号，再交由 `rda-visio`（桌面 Visio 直绘 `VSDX`）、`rda-concept-figure` 或 `rda-editable-figure` 一次性出图，避免因正文改符号而反复重画框图。
3. **图文摘要与审稿返修微调（路口 ③ `post-draft`，在全文定稿或返修阶段）**：
   - Graphical Abstract 需浓缩整篇论文已锤炼定型的核心贡献，宜在全文初稿定稿后制作；
   - 审稿返修或改投换刊时局部调整尺寸、字号或增补对比子图，须先向用户确认保存策略（覆盖原工程或另存新文件），改完回流 `rda_bridge_probe.py audit-ledger` 与 `writing_style_check.py submission-check`。

---

## 2. `MANUSCRIPT-CONTEXT.md` 已定稿图表账本模板

在当前论文工作区的 `MANUSCRIPT-CONTEXT.md` 中维护如下标准 Markdown 表格（支持英文或对应中文表头；`tools/rda_bridge_probe.py audit-ledger` 会自动跳过代码块并解析该表）：

```markdown
## Figure & Table Ledger

| figure_id | checkpoint | source_type | rda_module | asset_path | visual_checked | locked_terms_or_note |
| --- | --- | --- | --- | --- | --- | --- |
| Fig. 1a-c | evidence-first | apparatus_photo | rda-photo-figure | figures/fig1_apparatus.png | yes | Coaxial UAV-GPR rig; Tx-Rx spacing = 0.42 m |
| Fig. 2a-d | evidence-first | raw_data | rda-origin | figures/fig2_spectra.opju | yes | 25 °C, 1.0 M KOH; peak shift at 528 cm^-1 |
| Fig. 3 | evidence-first | digitized_approximation | rda-chart-digitize | figures/fig3_baseline_cmp.svg | yes | Digitized from Famiglietti et al. (2026) [1] for baseline overlay only |
| Fig. 4 | method-to-diagram | method_text | rda-visio | figures/fig4_pipeline.vsdx | yes | Three-stage inversion loop; symbols z_t, L_reg locked |
| Table 1 | evidence-first | raw_data | native-table | tables/table1_summary.md | yes | Mean ± SD (n = 3) across 4 loading tiers |
| Graphical Abstract | post-draft | manuscript_summary | rda-concept-figure | figures/graphical_abstract.png | yes | Core pore-throat sealing mechanism overview |
```

### 字段填写规范
- `figure_id`：规范主图/主表或补充图表编号（如 `Fig. 1`、`Fig. 2a-d`、`Table 1`、`Fig. S1`、`Table S1`、`图 1`、`表 1`、`Graphical Abstract`）。
- `checkpoint`：`evidence-first` | `method-to-diagram` | `post-draft`。
- `source_type`：
  - `raw_data`：作者本课题原始定量实测/仿真数值数据（仅允许配对确定性绘图模块 `rda-origin`、`rda-python-plot` 或原生三线表 `native-table`，严禁配对生成式文生图或实物照片转绘模块）；
  - `apparatus_photo`：真实拍摄的实验装置、样品或现场照片（配对 `rda-photo-figure` 先识别确认再转绘）；
  - `digitized_approximation`：由文献截图经 `rda-chart-digitize` 标定还原的近似数据（必须在备注栏写明来源文献引用，如 `[1]`、`(Author, 2026)` 或 `DOI`）；
  - `method_text` / `manuscript_summary`：基于已定型大纲、方法段落或全文摘要提炼的结构/机理表达。
- `visual_checked`：实际打开最终物理栏宽渲染成图核验无文字重叠、无轴标签裁切、无色盲/黑白不可辨问题后填 `yes`（未复检填 `no`，审计器将发出 `W001_VISUAL_UNCHECKED` 提醒；配合 `--fail-on-warn` 时返回退出码 `1` 强制阻断）。

### JSON 图表账本替代格式与 CLI 参数速查

当工具链需要结构化账本文件（`.json`）替代 Markdown 表格时，顶层采用 `{"figures": [...]}`：

```json
{
  "figures": [
    {
      "figure_id": "Fig. 1a-c",
      "checkpoint": "evidence-first",
      "source_type": "raw_data",
      "rda_module": "rda-python-plot",
      "asset_path": "figures/fig1_trend.svg",
      "visual_checked": true,
      "locked_terms_or_note": "25 °C, 1.0 M KOH; n = 3"
    }
  ]
}
```

- **`route` 子命令 `--figure-kind` 允许枚举值（9 项）**：
  - 路口 ①（`evidence-first`）：`origin-plot`、`python-plot`、`photo-illustration`、`chart-digitize`
  - 路口 ②（`method-to-diagram`）：`visio-diagram`、`concept-figure`、`editable-rebuild`
  - 路口 ③（`post-draft`）：`graphical-abstract`、`revision-edit`
- **常用可选参数**：
  - `probe`：`--rda-dir <本地绝对路径>`、`--require-venv`、`--no-default-fallback`、`--json`
  - `audit-ledger`：`--manuscript <.md/.tex/.docx>`、`--check-assets`（校验 `asset_path` 存在于工作区内且非重解析点）、`--workspace <工作区目录>`、`--fail-on-warn`、`--json`

---

## 3. `rda_bridge_probe.py` 审计规则速查表

| 规则 ID | 级别 | 触发条件与修复方式 |
| --- | --- | --- |
| `E001_EMPTY_OR_MALFORMED_LEDGER` | `ERROR` | 未找到有效图表账本表、缺少必填列/重复列、列数错位、空表、图号/路口/来源/模块名非法或重复 `figure_id`；补齐规范表结构并修正枚举词 |
| `E002_QUANT_GENERATIVE_FORBIDDEN` | `ERROR` | `source_type` 为 `raw_data` 却配对了非确定性定量模块（如 `rda-concept-figure`、`rda-photo-figure`、`rda-visio`、`rda-editable-figure`）；定量实测数值必须改走 `rda-origin`、`rda-python-plot` 或 `native-table` |
| `E003_DIGITIZED_UNATTRIBUTED` | `ERROR` | 使用 `rda-chart-digitize` 却标为 `raw_data`，或 `digitized_approximation` 条目在备注栏缺少明确来源文献引用（如 `[1]` / 年份 / DOI） |
| `E004_UNCATALOGUED_MANUSCRIPT_FIG` | `ERROR` | 传入 `--manuscript` 时，论文正文引用了未在图表账本中锁定的图表编号（支持识别 `Figs. 1–3`、`Tables 1 and 2`、`Fig. S1` 等区间与复数写法） |
| `E005_MISSING_ASSET_FILE` | `ERROR` | 传入 `--check-assets` 时，`asset_path` 为空、越界逃逸工作区、包含重解析点或对应磁盘图件不存在 |
| `W001_VISUAL_UNCHECKED` | `WARN` | `visual_checked` 未标记为 `yes` / `已复检`；打开最终尺寸成图完成视觉验收后再更新状态 |
| `W002_UNUSED_LEDGER_FIG` | `WARN` | 账本已锁定的正式图表（`Graphical Abstract` 除外）在论文正文中从未被引用；在 `Results` / `Methods` 中补齐论述或移至补充材料 |
