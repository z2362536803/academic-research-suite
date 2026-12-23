---
name: ego-literature-download
description: "通过本地已验证的 ego-lite 文献下载层（lit-fetch.mjs 与 verify_pdf.py，默认位于 ARS_EGO_SKILLS_DIR）获取机构权限或闭源学术论文 PDF，强制执行校园网防封闸门与 DOI+标题双重身份验真。"
---

# 机构权限文献下载（`ego-literature-download`）

本技能通过本机 `ego lite`（`ego-browser`）与本地已验证下载资产（根目录 `<EGO_SKILLS_DIR>`，由 `$env:ARS_EGO_SKILLS_DIR` 指定，未设置时 Windows 约定为 `D:\ego-skills`）串联执行学术 PDF 获取与身份核验，**不依赖或修改 InstSci 配置**。

## 本地已验证绑定资产（`<EGO_SKILLS_DIR>`）

| 资产 | 相对/本机路径 | 用途 |
| --- | --- | --- |
| 文献下载技能目录 | `<EGO_SKILLS_DIR>\ego-literature-download` | 上游核心脚本（含 `scripts/verify_pdf.py` 等） |
| 统一批下载桥脚本 | `<EGO_SKILLS_DIR>\lit-fetch.mjs` | 学术工作流与下载层的唯一串行入口 |
| 桥脚本任务清单 | `<EGO_SKILLS_DIR>\lit-fetch.input.json` | 写入待下载篇目列表与限流参数 |
| 下载产物目录 | `<EGO_SKILLS_DIR>\downloads` | 落盘已验真 PDF 与汇总结果 JSON |
| 每日配额台账 | `<EGO_SKILLS_DIR>\quota-ledger.json` | 按自然日跨进程记录本地已用下载额度 |
| 验真 Python 环境 | `<EGO_SKILLS_DIR>\.venv\Scripts\python.exe` | 预装 `pypdf`，供 `verify_pdf.py` 验真调用 |

> **开发与测试禁改红线**：在**插件开发或自动化测试阶段**，**严禁**向 `<EGO_SKILLS_DIR>` 及其任何子文件写入或修改内容！仅在**实际科研下载运行**时按下方串行规程写入 `lit-fetch.input.json` 并读取输出。

## 校园网防封铁律（硬约束）

- `maxBatch <= 8`：单批最多处理 8 篇（超出部分自动延后并标记 `deferred_quota_or_batch`）。
- `cooldownMs >= 20000`：同一出版社连续两篇之间强制冷却至少 20 秒。
- `dailyQuota <= 30`：本地自然日总配额上限 30 篇，由 `<EGO_SKILLS_DIR>\quota-ledger.json` 跨进程守护。
- `perPublisherCircuitBreak = 2`：同一出版社连续失败 2 次立即熔断本批该社剩余篇目（标记 `publisher_circuit_broken`），单篇失败不阻断其他出版社。
- **批跑无交互暂停与认证墙处置**：启动 `lit-fetch.mjs`（`file:///<EGO_SKILLS_DIR_POSIX>/lit-fetch.mjs`）后，受保护桥脚本会顺序跑完批循环并在批末自动关闭其 `TaskSpace`，**无法在批循环中途交互式暂停**。遇到 OTP / CAPTCHA / WebVPN 登录墙时，**严禁**高频重试、换出口 IP 或修改指纹规避拦截，必须按以下规程操作：
  1. **登录态不确定时先探针**：机构或 WebVPN 登录态不确定时，先用单篇批次（`maxBatch = 1`）探针运行，或先打开受监督的 `ego-browser` `TaskSpace` 确认已有效登录，再执行多篇批下载。
  2. **批中遇墙止损并切受监督单篇**：批跑途中遇到阻塞浏览器的 OTP / CAPTCHA / WebVPN 登录墙时，立即终止批进程并切换为保留页面的受监督单篇 `ego-browser` `TaskSpace` 交由用户手工认证；若当前没有阻塞浏览器的认证墙，优先让 `perPublisherCircuitBreak = 2` 正常结束本批，确保 `<EGO_SKILLS_DIR>\quota-ledger.json` 干净写回。**仅在用户完成认证后**，才恢复后续批下载。
  3. **中途终止批进程后的每日配额扣减（防止漏记）**：`lit-fetch.mjs` 仅在批循环内存中计数，并在循环正常结束后才持久化写入 `<EGO_SKILLS_DIR>\quota-ledger.json`；中途强杀批进程会跳过本次先前已落盘篇目的配额写回。凡因认证墙在中途终止批进程，必须在恢复前累计统计该自然日内所有中断运行已保存但未入账的 PDF 总篇数 `cumulative_unledgered_saves_today`（依据控制台 `[i/n] ... -> success|unverified` 输出行或 `<EGO_SKILLS_DIR>\downloads` 中新生成文件计数），并在该自然日剩余时间内将 `<EGO_SKILLS_DIR>\lit-fetch.input.json` 的 `dailyQuota` 下调为 `max(0, 30 - cumulative_unledgered_saves_today)`（因为 `lit-fetch.mjs` 会在运行时自动再减去 `ledger[today]`，切勿重复扣除台账已记次数）。**严禁**手动修改 `<EGO_SKILLS_DIR>\quota-ledger.json`。

## 串行执行与交接规程

1. **严格单进程串行**：实际科研下载时，必须先将清单写入 `<EGO_SKILLS_DIR>\lit-fetch.input.json`，再顺序执行以下命令，**严禁并发启动多个进程同时读写 `lit-fetch.input.json` 或 `quota-ledger.json`**：

```powershell
# 在 Node 内从环境变量解析并强校验绝对路径，避免目录名含单引号或相对路径劫持
ego-browser nodejs -e "import path from 'node:path'; import { pathToFileURL } from 'node:url'; const d = process.env.ARS_EGO_SKILLS_DIR || (process.platform === 'win32' ? 'D:\\ego-skills' : path.join(process.env.HOME || '', 'ego-skills')); const okAbs = process.platform === 'win32' ? /^[A-Za-z]:[\\/]/.test(d) : path.isAbsolute(d); if (!okAbs) throw new Error('ARS_EGO_SKILLS_DIR must be drive-letter/root absolute'); await import(pathToFileURL(path.join(d, 'lit-fetch.mjs')).href);"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

2. **独立只读 `verify_pdf.py` 双字段验真**：`<EGO_SKILLS_DIR>\ego-literature-download\scripts\verify_pdf.py` 内部采用 `any(matches)` 判定 `matched`，而 `lit-fetch.mjs` 会把 `matched` 映射为 `file_status: "success"` 且其汇总结果 JSON 仅暴露 `title_match`、未暴露 `doi_match`。因此仅凭 `file_status == "success"` 可能在 `title_match == true` 但 `doi_match == false` 时发生误放行。交接给 MinerU 前，必须**直接复用只读 `verify_pdf.py` 输出（严禁修改 `<EGO_SKILLS_DIR>` 下任何文件）**独立核验（macOS/Linux 使用 `<EGO_SKILLS_DIR>/.venv/bin/python`）：

```powershell
& "<EGO_SKILLS_DIR>\.venv\Scripts\python.exe" -I -B "<EGO_SKILLS_DIR>\ego-literature-download\scripts\verify_pdf.py" '<pdf_path>' --doi '<doi>' --title '<full_title>'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

3. **MinerU 交接硬门禁**：
   - **第一前置条件**：批汇总结果中必须首先满足 `file_status == "success"`。
   - **双字段正向确认（有 DOI 篇目）**：对上述只读 `verify_pdf.py` 输出，必须同时确认 **`doi_match == true` 且 `title_match == true`**，才允许将 `<pdf_path>` 传入 `tools/mineru_cloud.py`。
   - **单字段命中视作 `unverified` 并执行主动首页辅助核验**：若仅单字段命中（例如仅 `title_match == true` 且 `doi_match == false`，或仅 `doi_match == true` 且 `title_match == false`），**仍必须保持 `unverified` 拦截态，严禁静默放行进 MinerU**；但对于无 DOI 冲突（`identity_status != "conflict"` 且 `valid_pdf == true`）的条目（典型如 IEEE 将 `Digital Object Identifier 10.1109/...` 印在首页左下角脚注导致 `verify_pdf.py` 未将其判为主候选），**不得直接甩给用户自己逐个打开 PDF**，Agent 必须主动完成以下核验再请用户确认：
     1. 检查 `verify_pdf.py` 返回的 `doi_evidence` 中前 2 页非参考文献区（`page <= 2` 且 `in_references == false`）是否已出现与期望 DOI 完全一致的 DOI，并可只读调用本机 `<EGO_SKILLS_DIR>\ego-zotero-connector\.venv\Scripts\python.exe -X utf8 <EGO_SKILLS_DIR>\ego-zotero-connector\scripts\inspect_pdf.py` 做前 3 页二次文本比对；
     2. 主动读取该 PDF 第 1 页做视觉/原文核对（核实标题、第一作者、年份、刊物与页脚/边栏 DOI）；
     3. 按核验结果严格分区汇总成「单字段命中主动核验确认卡」（列明本地路径、页数、首页实见 DOI 与未判主候选原因）：
        - **「建议放行」区准入条件**：仅当 `valid_pdf == true`、`identity_status != "conflict"`、`doi_evidence`（`page <= 2` 且 `in_references == false`）或只读 `inspect_pdf.py` 前 3 页文本命中期望 DOI、且首页视觉核对确认标题/第一作者/年份/刊物/DOI 完全归属该文时，才可列入确认卡的「建议放行」区，交由用户在同一确认回合内一句拍板批量放行或排除。若出现 `doi_match == true` 但 `title_match == false`，同样必须经首页视觉确认标题完全一致后方可列入「建议放行」，否则触发证据不足强制止损。
        - **证据不足强制止损**：凡满足以下任一情形，严禁列入「建议放行」或纳入一句批量放行，必须维持 `unverified` 拦截态，仅可单列在「证据不足·不予放行」区并建议重下/换源/补全标题重跑 `verify_pdf.py`：
          1. `doi_evidence`（`page <= 2` 且 `in_references == false`）与只读 `inspect_pdf.py` 前 3 页文本均未出现与期望 DOI 完全一致的 DOI；
          2. 首页视觉核对时标题、第一作者、年份、刊物任一项不符，或首页扫描模糊无法辨读；
          3. 出现多个互相矛盾的 DOI 候选（`identity_status == "conflict"` 或 `valid_pdf != true` 原本即直接排除）。
   - **无 DOI 篇目**：若论文确实无 DOI，必须完成 `title_match == true`、Agent 主动首页题录视觉核对（作者、年份、刊物）及用户明确确认后，方可上传至 MinerU。
   - 处于 `unverified` 或 `missing` 的结果**必须如实保留状态**，**严禁**静默当作已获取或传入 MinerU / 写作环节。

详细输入 JSON 架构、状态枚举表与已知出版社排坑说明见 [rate-limit-and-bridge.md](references/rate-limit-and-bridge.md)。
