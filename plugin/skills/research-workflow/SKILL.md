---
name: research-workflow
description: "M1+M2 学术科研工作流统一单能力路由入口：按需路由至 M1 文献检索/下载/MinerU 解析/Zotero 本地读写能力，或 M2 四个受控学术研究/初筛/写作/审稿薄桥接（ars-deep-research、ars-sr-screener、ars-academic-paper、ars-paper-reviewer），严格执行 M1 四条硬门禁与人工确认交接停止点。"
---

# 科研工作流（M1+M2 统一单能力路由入口）

本技能是 Academic Research Suite（`v0.3.0` · M2）的统一调度与合规入口。插件保持 **0 常驻 MCP**，仅根据当前单步科研需求按需路由至对应技能或纯标准库工具，绝不自动串联多阶段流程，严禁越权调用未启用阶段的能力。

## 能力路由表（M1 + M2 单能力分发）

| 阶段 | 用户需求 | 路由目标 | 调用方式 / 边界说明 |
| --- | --- | --- | --- |
| M1 | 按主题、关键词、年份检索学术文献 | `paper-search-cli` | 调用 `C:\Users\Administrator\.local\bin\paper-search.exe` 多源检索并整理候选 DOI/标题 |
| M1 | 下载闭源或机构权限论文 PDF | `ego-literature-download` | 使用 `ego-browser` 驱动 `D:\ego-skills\lit-fetch.mjs` 并经 `verify_pdf.py` 双字段验真 |
| M1 | 将已验真本地 PDF 解析为 Markdown | `tools/mineru_cloud.py` | 经用户明确确认后调用已安装插件根目录 `<PLUGIN_ROOT>\tools\mineru_cloud.py` 输出 `full.md` |
| M1 | 查询本地 Zotero 10 题录、笔记、正文或附件路径 | `zotero-cli` | 严格在 `$env:ZOTERO_LOCAL = 'true'` 下执行只读子命令 |
| M1 | 将论文题录与 PDF 写入本地 Zotero 10 Desktop | `ego-zotero-connector` | 通过 `ego lite` 内置 Zotero Connector 写入 `http://127.0.0.1:23119` |
| M2 | 文献综述框架探讨、苏格拉底式研究梳理与人工核查清单 | `ars-deep-research` | 先运行随包 `tools/upstream_ars_verify.py --skill ars-deep-research --json`，仅执行允许白名单模式 |
| M2 | 系统综述纳排协议制定与小样本单评者摘要初筛 | `ars-sr-screener` | 仅允许 `protocol` / `quick` 模式；禁止规模化双盲批处理与上游脚本 |
| M2 | 学术论文规划、撰写、修改、审稿回复审计与纯文本格式指南 | `ars-academic-paper` | 仅执行白名单 11 种模式；引用检查仅输出人工复核建议清单 |
| M2 | 多视角同行评审模拟、方法学审查、复审与引导式审稿 | `ars-paper-reviewer` | 仅执行白名单 5 种纯提示词模式；全面禁用 `calibration` 跨模型档位 |

> `<PLUGIN_ROOT>` 指当前已安装插件的根目录（通常为 `C:\Users\Administrator\.gemini\config\plugins\academic-research-suite`，也可由当前 `SKILL.md` 所在路径向上两级解析；在源码仓开发测试时对应 `plugin` 目录）。

## M1 硬门禁与数据交接红线（必须严格执行）

### 1. 下载 -> MinerU 解析交接门禁
- **第一前置条件与独立双字段复核**：仅允许批汇总结果 `file_status == "success"` 的条目进入复核；由于 `D:\ego-skills\ego-literature-download\scripts\verify_pdf.py` 内部采用 `any(matches)` 判定 `matched` 且 `lit-fetch.mjs` 结果 JSON 仅暴露 `title_match`、未暴露 `doi_match`，`file_status == "success"` 可能在 `title_match == true` 而 `doi_match == false` 时出现。因此传入 `tools/mineru_cloud.py` 前，**必须在保留 `D:\ego-skills` 严格只读（不修改其中任何文件）的前提下**，直接运行以下命令并复用其只读输出：

```powershell
& 'D:\ego-skills\.venv\Scripts\python.exe' -I -B 'D:\ego-skills\ego-literature-download\scripts\verify_pdf.py' '<pdf_path>' --doi '<doi>' --title '<full_title>'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

- **放行与拦截判定**：
  - **有 DOI 论文**：必须确认 **同时满足 `doi_match == true` 且 `title_match == true`**，才允许将 PDF 交给 `tools/mineru_cloud.py`。
  - **单字段命中一律视作 `unverified`**：若仅 `title_match == true` 且 `doi_match == false`（或仅 `doi_match == true` 且 `title_match == false`），**必须视作 `unverified` 并立即停止**，经人工视觉核对并获得用户明确确认后方可上传 MinerU。
  - **无 DOI 论文**：若论文不存在 DOI，必须完成 `title_match == true`、题录信息人工视觉核对（作者、年份、刊物）以及用户明确确认后方可上传 MinerU。
- 处于 `unverified`（文件存在但未通过上述身份核验）或 `missing`（未落盘）的条目，**严禁**静默降级或当作「已获取」传给 MinerU 或下游阅读。

### 2. MinerU 云端解析前确认与限制
- 调用 `<PLUGIN_ROOT>\tools\mineru_cloud.py` 会将本地 PDF 上传至 MinerU 云端（`https://mineru.net:443/api/v4`）。**每次发起上传解析前必须先获得用户单独明确确认**（不得与下载确认合并），并确认已配置 `MINERU_API_TOKEN`（推荐 `$env:MINERU_API_TOKEN` 或 `--env-file`，未配置时兜底读取工作目录 `.env`）。
- 单文件受 MinerU 云端 **200 页 / 200 MB** 上限约束；支持 `--ocr`、`--force` 与 `--json` 结构化输出：

```powershell
$env:MINERU_API_TOKEN = 'your_mineru_api_token_here'
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\mineru_cloud.py" 'D:\ego-skills\downloads\sample.pdf' -o 'D:\ars-outputs\mineru' --ocr --json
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
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\upstream_ars_verify.py" --skill <ars-slug> --json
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
3. **M2 禁用红线与非商业约束**：
   - 显式排除 `academic-pipeline`；全面禁止执行上游 Python/JS/shell 脚本、禁止上游子代理自动派发、禁止 `ARS_CROSS_MODEL` 外部跨模型传输及 `calibration` 模式；
   - 如实告知用户当前输入的材料仅由当前 AGY 模型处理，不会向外部跨模型服务静默传输；
   - 本地稀疏检出的上游参考资料（`Imbad0202/academic-research-skills` `v3.24.5`）遵循 `CC-BY-NC 4.0`，仅限个人博士科研非商业使用，按原样（as-is）提供且无担保、无背书。

## 暂未启用边界（严禁越界承诺）

- **M3 暂未启用**：四阶段全自动无人值守流水线编排（含 `academic-pipeline`）、自动化结构化精读批处理与学术写作双层引文核验在 M2 均**暂未启用**。
