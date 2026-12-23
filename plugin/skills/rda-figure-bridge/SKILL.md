---
name: rda-figure-bridge
description: "科研绘图分图种三路口协同桥接技能（M3）：保持 0 常驻 MCP 与零源码混入，按写前数据与实物立骨、细纲/方法段后直绘框图、定稿后图文摘要与返修三个标准路口对接本机 research-drawing-assistant 七项能力，并通过 rda_bridge_probe.py 执行只读预检与图表账本 1:1 审计。"
---

# 科研绘图分图种三路口协同桥接（`rda-figure-bridge`）

本技能为 `Academic Research Suite`（M3）的科研制图分流、学术诚信护栏与「图 ↔ 文」账本桥接入口。本套件继续保持 **0 常驻 MCP 服务**与纯标准库架构，**绝不复制、拆包、修改或包装**本机外部插件 `research-drawing-assistant`（科研绘图助手）的任何源码、`.venv` 或提示词文件，而是按主流开源科研论文工作流收敛的**分图种三路口（Three Checkpoints）**规律，将本套件的期刊立标、大纲规划、倒序成文与投稿巡检同本机 `research-drawing-assistant` 的 7 大制图能力精准衔接。

## 1. 分图种三路口路由表（拒绝一刀切“全在写前”或“全在写后”）

开展任何论文制图前，先对齐目标期刊 `VENUE-PROFILE.md`（单栏/双栏物理尺寸、无衬线字号层级、`Fig.` vs `Figure` 简称与跨图一致配色），再按图种进入对应路口：

| 制图路口 | 触发时机与前置条件 | 适用图种与路由目标（`research-drawing-assistant`） | 成图后下游衔接动作 |
| --- | --- | --- | --- |
| **路口 ① · 写前数据与实物立骨**（`evidence-first`） | 实验已产出 `raw_data/`（CSV/Excel）或实验台实物照片，**在动笔写 `Results` 正文之前** | ⑤ `rda-origin`（Origin 原生 `OPJU` + `PNG`）<br>⑥ `rda-python-plot`（Python 矢量 `SVG/PDF` + `PNG` + 可重跑脚本）<br>④ `rda-photo-figure`（实物照片先识别圈疑点确认，再转科研插图）<br>② `rda-chart-digitize`（**仅限文献调研对比**：曲线截图提取近似值，强制打标 `digitized_approximation`） | 实际查看最终栏宽渲染图确认零重叠/零截断后，将图号、子图标签（`a/b/c`）、物理量单位、装置标准命名与定量转折锁入 `MANUSCRIPT-CONTEXT.md` 图表账本，再进入 `sci-writing-craft` 按 **`Results → Methods → Discussion → Introduction → Abstract`** 倒序看图成文 |
| **路口 ② · 细纲/方法段后以文定图**（`method-to-diagram`） | 经 `ars-academic-paper`（`plan` / `outline-only`）或 `Methods` 初稿**锁死变量符号、公式标识与模块边界之后** | ⑦ `rda-visio`（文字直绘桌面 Visio 技术路线图、实验流程图、研究框架图、算法流程图、系统架构图，交付 `VSDX` + `PNG`）<br>③ `rda-concept-figure`（机理示意图与概念流程图，先成图、按需转 PPT）<br>① `rda-editable-figure`（参考图/PDF 或已生图重建为 PowerPoint/WPS/SVG/draw.io/PSD/AI/VSDX 可编辑工程） | 核对框图节点术语、数学符号与 `Methods` 正文 1:1 一致，补登记入 `MANUSCRIPT-CONTEXT.md` 图表账本 |
| **路口 ③ · 定稿点睛与审稿返修**（`post-draft`） | 全文核心贡献锤炼定稿后，或处于审稿返修（`revision`）/ 改投换刊阶段 | ③ `rda-concept-figure`（提炼全文核心卖点制作 **Graphical Abstract 图文摘要**）<br>⑤/①/⑦/⑥ 原工程局部续编或换刊尺寸重导出（**修改已有成果前必须先问用户覆盖原文件还是另存新文件**） | 运行 `tools/rda_bridge_probe.py audit-ledger` 与 `tools/writing_style_check.py submission-check`，确认正文 `Fig. / Table` 及子图编号 1:1 全闭合 |

## 2. 四条硬性学术诚信与外部协同红线（强制执行）

1. **定量证据与生成式生图物理隔离（Evidence-to-Visual 契约）**：凡源自 `raw_data/` 的定量实验结果（曲线、误差棒、分布、消融对比、光谱），**严禁**路由至生成式文生图模块（`rda-concept-figure` / `rda-photo-figure`）猜像素，亦严禁无依据平滑、归一化或删异常点；必须走确定性数据绘图（⑤ Origin 或 ⑥ Python）或规范学术三线表。
2. **截图数字化近似值强隔离（`digitized_approximation` 红线）**：第 ② 项 `rda-chart-digitize` 提取的数值本质为像素近似还原值，**仅限文献调研基线对比且必须在账本、图注或说明中显式绑定来源文献引用**，严禁混入 `raw_data/` 冒充作者原始实测数据。
3. **画布做减法与「先看真图、再入账本」视觉门禁**：全程落实 `sci-writing-craft`「图内做减法，解释留给图外」（画布内不塞方法参数表、成串圆括号统计汇总与机理长句；多子图合并共享轴/图例/色条）。每次出图后**必须实际查看最终物理尺寸渲染图**，通过视觉复检（`visual_checked = yes`）后方可登记入 `MANUSCRIPT-CONTEXT.md` 供正文引用。
4. **外部插件只读隔离与原作者署名保护**：对 `C:\Users\Administrator\.gemini\config\plugins\research-drawing-assistant` 严格保持**只读不改**；进入该插件执行具体制图任务时，完整遵守其原作者（`AI科研葛师兄`）规定的署名完整性检查（`attribution-integrity.md`）、首次欢迎规范与桌面软件前台现场绘制规则（新建图从可见空白画布开始，结束停在最终可编辑工程窗口）。

## 3. 确定性预检、路由校验与图表账本审计 CLI（Windows PowerShell 5.1）

交接制图前与锁入图表账本后，必须调用随包纯标准库只读工具 `<PLUGIN_ROOT>\tools\rda_bridge_probe.py`（严禁使用 `&&` 或 `||`，每次独立捕获 `$LASTEXITCODE`）：

```powershell
# 1. 制图前只读探测本机 research-drawing-assistant 就绪状态、7 子模块与署名完整性（0=就绪，1=未装/缺失，2=路径异常）
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\rda_bridge_probe.py" probe --json
$probeRc = $LASTEXITCODE
if ($probeRc -ge 2) { exit $probeRc }

# 2. 按当前路口、图种与数据来源校验标准路由与合规拦截（定量 raw_data 误配文生图时返回退出码 1 阻断）
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\rda_bridge_probe.py" route --checkpoint evidence-first --figure-kind python-plot --source-type raw_data --json
$routeRc = $LASTEXITCODE
if ($routeRc -ne 0) { exit $routeRc }

# 3. 审计 MANUSCRIPT-CONTEXT.md 图表账本及与论文正文的 Fig./Table 引用 1:1 闭合（ERROR 恒返回 1；加 --fail-on-warn 时未完成视觉复检等 WARN 亦返回 1；输入异常返回 2）
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\rda_bridge_probe.py" audit-ledger "<MANUSCRIPT-CONTEXT.md 路径>" --manuscript "<稿件路径>" --fail-on-warn --json
$ledgerRc = $LASTEXITCODE
if ($ledgerRc -ge 2) { exit $ledgerRc }
```

- `<PLUGIN_ROOT>` 为当前已安装插件根目录（可通过当前 `SKILL.md` 所在路径向上两级解析）。
- 若 `$probeRc -eq 1`，须将 `errors` 与 `remediation` 如实告知用户（例如提示先独立安装或修复 `research-drawing-assistant`），严禁在未安装时伪造已生成工程；若 `$ledgerRc -eq 1`，必须先修正未标引用的 `digitized_approximation`、未登记图号或未完成视觉复检的图件，重跑归 `0` 后再推进成文或投稿。

## 4. 标准 M1 交接停止点与全局红线

- **标准 M1 交接停止点**：制图准备或基线对比过程中，凡需检索外部文献、下载闭源 PDF、上传 MinerU 云端解析或查询/写入本地 Zotero 10，**一律立即暂停**并输出标准交接块，等待用户确认后再执行单步 M1 动作，绝不自动串联：

```text
[M1 交接请求 — 已暂停，等待您确认]
- 目标 M1 技能 / 工具：<paper-search-cli | ego-literature-download | tools/mineru_cloud.py | zotero-cli | ego-zotero-connector>
- 待执行动作与理由：<简述单步动作>
- 须遵守的 M1 硬门禁：<双字段验真 / MinerU 上传单独确认 / Zotero 本地读写隔离 / AGPL 隔离>
- 下一步：请确认是否执行上述 M1 步骤；完成后再由您指示继续当前制图桥接任务。
```

- **继续禁用项**：严禁启用全自动无人值守 `academic-pipeline`，严禁向未获授权的外部跨模型服务静默传输未发表实验数据或图表草稿。
- 图表账本标准 Markdown/JSON 模板、三路口交接字段与常见违规错误码对照详见 [checkpoints-and-ledger.md](references/checkpoints-and-ledger.md)。
