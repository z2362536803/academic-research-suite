---
name: research-workflow
description: "M1+M2+M3 学术科研工作流统一单能力路由入口：按需路由至 M1 检索/下载/MinerU/Zotero、M2 四个受控学术桥接技能与 M3 精读卡片矩阵、双层只读引文核验及显式授权异构交叉审稿，继续禁用全自动无人值守 academic-pipeline。"
---

# 科研工作流（M1+M2+M3 统一单能力路由入口）

本技能是 Academic Research Suite（`v0.4.0` · M3）的统一调度与合规入口。插件保持 **0 常驻 MCP**，采用「阶段内高效执行 + 关键风险路口人工拍板」原则，继续禁用全自动无人值守 `academic-pipeline`。

## 能力路由表（M1 + M2 + M3 按需分发）

| 阶段 | 用户需求 | 路由目标 | 调用方式 / 边界说明 |
| --- | --- | --- | --- |
| M1 | 按主题、关键词、年份检索学术文献 | `paper-search-cli` | 调用本机 `paper-search` CLI（`PATH` 或 `~/.local/bin/paper-search`）多源检索并整理候选 DOI/标题 |
| M1 | 下载闭源或机构权限论文 PDF | `ego-literature-download` | 使用 `ego-browser` 驱动 `<EGO_SKILLS_DIR>\lit-fetch.mjs` 并经 `verify_pdf.py` 双字段验真 |
| M1 | 将已验真本地 PDF 解析为 Markdown | `tools/mineru_cloud.py` | 经用户明确确认后调用已安装插件根目录 `<PLUGIN_ROOT>\tools\mineru_cloud.py` 输出 `full.md` |
| M1 | 查询本地 Zotero 10 题录、笔记、正文或附件路径 | `zotero-cli` | 严格在 `$env:ZOTERO_LOCAL = 'true'` 下执行只读子命令 |
| M1 | 将论文题录与 PDF 写入本地 Zotero 10 Desktop | `ego-zotero-connector` | 通过 `ego lite` 内置 Zotero Connector 写入 `http://127.0.0.1:23119` |
| M2/M3 | 文献综述梳理、分片抽卡片与参数对比矩阵 | `ars-deep-research` + `tools/reading_cards.py` | 先运行 `tools/upstream_ars_verify.py --skill ars-deep-research --json`；多篇精读使用 `reading_cards.py`（`init-manifest` / `audit` / `matrix`） |
| M2 | 系统综述纳排协议制定与小样本单评者摘要初筛 | `ars-sr-screener` | 仅允许 `protocol` / `quick` 模式；禁止规模化双盲批处理与上游脚本 |
| M2/M3 | 学术论文规划、撰写、修稿与双层只读引文核验 | `ars-academic-paper` + `tools/citation_gate.py` | 白名单 11 种模式；引文核验默认离线查本地 Zotero/卡片，仅经用户明确同意加 `--online` 查 Crossref/OpenAlex 元数据，绝不私自改稿 |
| M3 | 分图种三路口科研制图桥接、只读预检与图表账本 1:1 审计 | `rda-figure-bridge` + `tools/rda_bridge_probe.py` | 按写前数据/实物立骨（⑤ Origin / ⑥ Python / ④ 实物转绘 / ② 文献截图提数）、细纲或方法段后以文定图（⑦ Visio / ③ 文生图 / ① 转可编辑）、定稿后图文摘要与返修三路口协同调用本机独立插件 `research-drawing-assistant`（零源码混入、严格只读保留原作者署名） |
| M3 | 期刊范文分轨立标、去 AI 味/反防御双轨改写、科研制图做减法与改稿 1:1 保真硬检 | `sci-writing-craft` + `tools/writing_style_check.py` | 支持工作区规范自举、1份投稿指南+1至3篇范文立标、看图倒序成文、双轨洗稿（`audit` 硬错误清零 + `compare` 5 类纯正文引文与数值保真）及投稿前主附文/Excel/双盲巡检 |
| M2/M3 | 同行评审模拟、复审与显式授权异构交叉审稿 | `ars-paper-reviewer` | 白名单 6 种模式（含默认关闭的 `cross-review`：仅适用于作者自研未投稿稿件且须单次显式同意调用 AGY 异构模型或本机 Codex CLI——须如实告知 Codex 会将待审内容发往 OpenAI 云端推理；帮期刊审稿的第三方双盲保密稿件无论是否脱敏，一律严禁外发至外部模型；禁用上游 `calibration`） |

> `<PLUGIN_ROOT>` 指当前已安装插件的根目录（Windows 默认 `$env:USERPROFILE\.gemini\config\plugins\academic-research-suite`，macOS/Linux 默认 `~/.gemini/config/plugins/academic-research-suite`，也可由当前 `SKILL.md` 所在路径向上两级解析；在源码仓开发测试时对应 `plugin` 目录）。`<EGO_SKILLS_DIR>` 由 `$env:ARS_EGO_SKILLS_DIR` 指定（未设置时 Windows 约定为 `D:\ego-skills`）。下文 `python` 均指 Python 3.12+ 解释器（若 `PATH` 中 `python` 非 3.12，可替换为 `py -3.12` 或本机 Python 3.12 绝对路径）。

## M1 硬门禁与数据交接红线（必须严格执行）

### 1. 下载 -> MinerU 解析交接门禁
- **第一前置条件与独立双字段复核**：仅允许批汇总结果 `file_status == "success"` 的条目进入复核；由于 `<EGO_SKILLS_DIR>\ego-literature-download\scripts\verify_pdf.py` 内部采用 `any(matches)` 判定 `matched` 且 `lit-fetch.mjs` 结果 JSON 仅暴露 `title_match`、未暴露 `doi_match`，`file_status == "success"` 可能在 `title_match == true` 而 `doi_match == false` 时出现。因此传入 `tools/mineru_cloud.py` 前，**必须在保留 `<EGO_SKILLS_DIR>` 严格只读（不修改其中任何文件）的前提下**，直接运行以下命令并复用其只读输出：

```powershell
# Windows（macOS/Linux 将 .venv\Scripts\python.exe 替换为 .venv/bin/python）
& "<EGO_SKILLS_DIR>\.venv\Scripts\python.exe" -I -B "<EGO_SKILLS_DIR>\ego-literature-download\scripts\verify_pdf.py" '<pdf_path>' --doi '<doi>' --title '<full_title>'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

- **放行与拦截判定**：
  - **有 DOI 论文**：必须确认 **同时满足 `doi_match == true` 且 `title_match == true`**，才允许将 PDF 交给 `tools/mineru_cloud.py`。
  - **单字段命中一律视作 `unverified` 并主动辅助核验**：若仅 `title_match == true` 且 `doi_match == false`（或反之），**必须保持 `unverified` 拦截态，严禁静默放行进 MinerU**；仅当 `valid_pdf == true`、`identity_status != "conflict"`、`doi_evidence`（`page <= 2` 且 `in_references == false`）或只读 `inspect_pdf.py` 前 3 页文本命中期望 DOI（如 IEEE 首页左下角 `Digital Object Identifier` 脚注）、且首页视觉核对确认标题/第一作者/年份/刊物/DOI 完全归属该文时，才可列入确认卡的「建议放行」区，请用户在上传确认回合内一句批复放行或排除（不再要求用户手动逐个打开 PDF）。若出现 `doi_match == true` 但 `title_match == false`，同样必须经首页视觉确认标题完全一致后方可列入「建议放行」，否则触发证据不足强制止损。
    - **证据不足强制止损**：凡满足以下任一情形，严禁列入「建议放行」或纳入一句批量放行，必须维持 `unverified` 拦截态，仅可单列在「证据不足·不予放行」区并建议重下/换源/补全标题重跑 `verify_pdf.py`：
      1. `doi_evidence`（`page <= 2` 且 `in_references == false`）与只读 `inspect_pdf.py` 前 3 页文本均未出现与期望 DOI 完全一致的 DOI；
      2. 首页视觉核对时标题、第一作者、年份、刊物任一项不符，或首页扫描模糊无法辨读；
      3. 出现多个互相矛盾的 DOI 候选（`identity_status == "conflict"` 或 `valid_pdf != true` 原本即直接排除）。
  - **无 DOI 论文**：若论文不存在 DOI，必须完成 `title_match == true`、Agent 主动首页题录视觉核对（作者、年份、刊物）以及用户明确确认后方可上传 MinerU。
- 处于 `unverified`（文件存在但未通过上述身份核验）或 `missing`（未落盘）的条目，**严禁**静默降级或当作「已获取」传给 MinerU 或下游阅读。

### 2. MinerU 云端解析前确认与限制
- 调用 `<PLUGIN_ROOT>\tools\mineru_cloud.py` 会将本地 PDF 上传至 MinerU 云端（`https://mineru.net:443/api/v4`）。**每次发起上传解析前必须先获得用户单独明确确认**（不得与下载确认合并），并确认已配置 `MINERU_API_TOKEN`（推荐配置为 Windows 用户环境变量一次配置跨目录复用，或使用 `$env:MINERU_API_TOKEN` / `--env-file`，未配置时兜底读取工作目录 `.env`；须填写官网完整 JWT 格式 API Token）。
- 单文件受 MinerU 云端 **200 页 / 200 MB** 上限约束；支持 `--ocr`、`--force` 与 `--json` 结构化输出：

```powershell
# 未配置时先按 README「MinerU 云端解析配置」通过剪贴板（Get-Clipboard）一次性写入用户环境变量；当前会话已有值时自动跳过
if (-not $env:MINERU_API_TOKEN) { Set-Item Env:MINERU_API_TOKEN ([Environment]::GetEnvironmentVariable('MINERU_API_TOKEN', 'User')) }
python -I -B "<PLUGIN_ROOT>\tools\mineru_cloud.py" '<pdf_path>' -o '<output_dir>' --ocr --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

### 3. Zotero 本地读写严格分离
- **读操作一律走 `zotero-cli`**：所有 PowerShell 调用前必须显式设置 `$env:ZOTERO_LOCAL = 'true'` 并清除 `ZOTERO_API_KEY` 等云端环境变量；若本地 Zotero 10 Desktop 不可用，**立即报错停止，严禁回退 Zotero 云端 API**。
- **写操作一律走 `ego-zotero-connector`**：仅向本机 Zotero 10 Desktop（`http://127.0.0.1:23119`）写入，严禁使用 Zotero Web API、`zotero-cli add/edit/attach/delete/notes create` 或 `save-to-zotero.org` 云端兜底。

### 4. AGPL-3.0-or-later 合规红线
- **严禁**调用 `zotero-cli plugin`，且**严禁**打包、复制或转交任何包含 AGPL-3.0-or-later 代码的 wheel、Python 安装环境或 `.xpi` 插件产物。

## M2 受控桥接与人工确认交接规则

1. **运行前全闭包强核验**：每次进入任一 `ars-*` 技能前，必须先执行：
```powershell
python -I -B "<PLUGIN_ROOT>\tools\upstream_ars_verify.py" --skill <ars-slug> --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```
   - 仅允许只读打开 `readable_files` 返回的绝对路径文件作为方法论/评审标准参考；返回非零时立即停止并将 `remediation` 转告用户；严禁相对当前工作目录拼接 `.upstream/`。
2. **M2 -> M1 强制暂停交接（绝不自动串联）**：无论从本统一路由还是直呼 `ars-*` 技能进入，凡涉及检索、下载、MinerU 云端解析或 Zotero 本地读写，必须立即停止并输出以下交接块，等待用户明确确认后再执行单步 M1 动作并遵守上述 4 条 M1 硬门禁：
```text
[M1 交接请求 — 已暂停，等待您确认]
- 目标 M1 技能 / 工具：<paper-search-cli | ego-literature-download | tools/mineru_cloud.py | zotero-cli | ego-zotero-connector>
- 待执行动作与理由：<简述单步动作>
- 须遵守的 M1 硬门禁：<对应门禁条款：双字段验真 / MinerU 上传单独确认 / Zotero 本地读写隔离 / AGPL 隔离>
- 下一步：请确认是否执行上述 M1 步骤；完成后再由您指示继续当前 M2 任务。
```
3. **多篇精读卡片矩阵与调研收尾入库建议**：
   - 精读 `>= 5` 篇已解析 `full.md` 时，须遵守 `ars-deep-research` 的分片抽卡片规程，并使用 `<PLUGIN_ROOT>\tools\reading_cards.py`（`init-manifest` → 落盘 1–2 KB 结构化卡片 → `audit` 校验 1:1 齐全与分组篇数一致 → `matrix` 生成 Markdown 矩阵与 CSV），严禁通配符混读旧卡；在用户主动启用 `/swarm` 或明确同意分片时可大幅降低上下文成本；
   - 文献精读与综述产出完成后，可主动提醒用户是否将核心论文经 `ego-zotero-connector` 写入本地 Zotero 10 指定已有分类（仍须经用户确认分类与篇目范围后再执行单步 M1 动作）。
4. **M3 启用能力、异构交叉审稿与禁用红线**：
   - **已启用 M3 能力**：结构化精读卡片与矩阵 CLI（`tools/reading_cards.py`）、双层只读引文核验 CLI（`tools/citation_gate.py`，默认纯离线查本地 Zotero/卡片，仅经用户明确同意加 `--online` 发送 DOI/标题元数据查 Crossref/OpenAlex）、分图种三路口科研制图协同与图表账本审计 CLI（`rda-figure-bridge` + `tools/rda_bridge_probe.py`，只读探测并按路口协同本机独立插件 `research-drawing-assistant`，强制隔离定量实测数据与生成式生图/截图近似提取值）、实刊文风对齐与改稿 1:1 保真体检 CLI（`sci-writing-craft` + `tools/writing_style_check.py`，纯离线只读扫描与前后对账）、受控异构交叉审稿（`ars-paper-reviewer` 的 `cross-review` 模式，默认关闭，仅适用于作者自研未投稿稿件且须单次显式同意调用 AGY 异构模型或本机 Codex CLI 只读评审；**通过 `oil-delegate` 调用本机 Codex CLI 时待审内容会被发送到 OpenAI 云端进行推理（并非纯离线本地运行），必须在单次征求用户同意时如实告知**；**帮期刊审稿的第三方双盲保密稿件无论是否脱敏，一律严禁外发至外部模型**）。
   - **继续禁用的红线**：显式排除全自动无人值守 `academic-pipeline`；全面禁止执行上游 Python/JS/shell 脚本、禁止上游子代理自动派发、禁止上游 `ARS_CROSS_MODEL` 静默跨模型传输及上游 `calibration` 模式；
   - **数据处理归属**：默认仅由当前 AGY 会话模型处理；若用户主动启用 `/swarm`、明确同意 AGY 同环境分片读卡、或在 `cross-review` 模式下单次显式授权调用 AGY 异构模型 / 本机 Codex CLI（调用 Codex CLI 会将待审内容发送至 OpenAI 云端推理，并非纯离线本地运行，须在征求同意时如实告知），须在文末附录或评审报告中如实注明实际参与的模型，绝不向任何未获授权的外部服务（含 `ARS_CROSS_MODEL`）静默传输；
   - 本地稀疏检出的上游参考资料（`Imbad0202/academic-research-skills` `v3.24.5`）遵循 `CC-BY-NC 4.0`，仅限个人博士科研非商业使用，按原样（as-is）提供且无担保、无背书。

## Orca 科研机器人（`antigravity` 底座）协同边界

- 当本插件由 Orca 持久化科研机器人（`--agent antigravity`）调用时，可直接复用全部 M1/M2/M3 技能与工具；机器人日常仅在用户指定的科研工作区执行任务，严禁修改插件源码仓或 `<EGO_SKILLS_DIR>`。
- 文献检索、摘要初筛、读卡片与生成矩阵、起草正文与离线引文核验可在单阶段内连续推进；**校园网闭源 PDF 下载、MinerU 云端上传、写入 Zotero 正式分类、开启 `--online` 联网引文核验与 `cross-review` 异构交叉审稿**，仍须在关键路口停下等待用户确认。
- **继续禁用项**：四阶段全自动无人值守串联（`academic-pipeline`）在 M3 仍**继续禁用**。
