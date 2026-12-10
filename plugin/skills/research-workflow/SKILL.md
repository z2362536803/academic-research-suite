---
name: research-workflow
description: "M1 学术科研工作流统一路由入口：根据用户科研需求按需路由至 paper-search-cli、ego-literature-download、tools/mineru_cloud.py、ego-zotero-connector 或 zotero-cli，并执行下载验真、云端上传确认、Zotero 本地读写隔离与 AGPL 合规硬门禁。"
---

# 科研工作流（M1 单能力路由入口）

本技能是 Academic Research Suite（`v0.2.0` · M1）的统一调度与合规入口。插件保持 **0 常驻 MCP**，仅根据当前单步科研需求按需触发对应技能或本地工具，严禁越权调用未启用阶段的能力。

## 能力路由表

| 用户需求 | 路由目标 | 调用方式 / 说明 |
| --- | --- | --- |
| 按主题、关键词、年份检索学术文献 | `paper-search-cli` | 调用 `C:\Users\Administrator\.local\bin\paper-search.exe` 多源检索并整理候选 DOI/标题 |
| 下载闭源或机构权限论文 PDF | `ego-literature-download` | 使用 `ego-browser` 驱动 `D:\ego-skills\lit-fetch.mjs` 并经 `verify_pdf.py` 双重验真 |
| 将已验真本地 PDF 解析为 Markdown | `tools/mineru_cloud.py` | 经用户确认后调用 pure stdlib CLI（配合 `tools/mineru_archive.py`）输出 `full.md` |
| 查询本地 Zotero 10 题录、笔记、正文或附件路径 | `zotero-cli` | 严格在 `$env:ZOTERO_LOCAL = 'true'` 下执行只读子命令 |
| 将论文题录与 PDF 写入本地 Zotero 10 Desktop | `ego-zotero-connector` | 通过 `ego lite` 内置 Zotero Connector 写入 `http://127.0.0.1:23119` |

## 硬门禁与数据交接红线（必须严格执行）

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
- 调用 `plugin/tools/mineru_cloud.py` 会将本地 PDF 上传至 MinerU 云端（`https://mineru.net:443/api/v4`）。**每次发起上传解析前必须先获得用户明确确认**，并确认已配置 `MINERU_API_TOKEN`（推荐 `$env:MINERU_API_TOKEN` 或 `--env-file`，未配置时兜底读取工作目录 `.env`）。
- 单文件受 MinerU 云端 **200 页 / 200 MB** 上限约束；支持 `--ocr`、`--force` 与 `--json` 结构化输出：

```powershell
$env:MINERU_API_TOKEN = 'your_mineru_api_token_here'
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B plugin/tools/mineru_cloud.py 'D:\ego-skills\downloads\sample.pdf' -o 'D:\ars-outputs\mineru' --ocr --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

### 3. Zotero 本地读写严格分离
- **读操作一律走 `zotero-cli`**：所有 PowerShell 调用前必须显式设置 `$env:ZOTERO_LOCAL = 'true'` 并清除 `ZOTERO_API_KEY` 等云端环境变量；若本地 Zotero 10 Desktop 不可用，**立即报错停止，严禁回退 Zotero 云端 API**。
- **写操作一律走 `ego-zotero-connector`**：仅向本机 Zotero 10 Desktop（`http://127.0.0.1:23119`）写入，严禁使用 Zotero Web API、`zotero-cli add/edit/attach/delete/notes create` 或 `save-to-zotero.org` 云端兜底。

### 4. AGPL-3.0-or-later 合规红线
- **严禁**调用 `zotero-cli plugin`，且**严禁**打包、复制或转交任何包含 AGPL-3.0-or-later 代码的 wheel、Python 安装环境或 `.xpi` 插件产物。

## 暂未启用边界（严禁越界承诺）

- **M2 暂未启用**：`Imbad0202/academic-research-skills` 上游学术技能包在 M1 尚未拉取与启用。
- **M3 暂未启用**：四阶段全自动无人值守流水线编排、自动化精读工作流与学术写作双层引文核验在 M1 均**暂未启用**。
