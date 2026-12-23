# 桥脚本输入架构、状态字典与出版社排坑

## 1. `<EGO_SKILLS_DIR>\lit-fetch.input.json` 输入架构

> `<EGO_SKILLS_DIR>` 由 `$env:ARS_EGO_SKILLS_DIR` 指定（未设置时 Windows 约定为 `D:\ego-skills`）。

实际科研运行前写入该文件（严禁多个进程并发读写该文件或 `<EGO_SKILLS_DIR>\quota-ledger.json`）：

```json
{
  "maxBatch": 8,
  "cooldownMs": 20000,
  "dailyQuota": 30,
  "perPublisherCircuitBreak": 2,
  "papers": [
    {
      "key": "smith-2025-pinn",
      "doi": "10.1109/EXAMPLE.2025.000001",
      "title": "Exact Full Paper Title Required for Verification",
      "publisher": "ieee"
    }
  ]
}
```

字段约束：
- `maxBatch`：必须 `<= 8`；`cooldownMs`：必须 `>= 20000`；`dailyQuota`：必须 `<= 30`；`perPublisherCircuitBreak`：固定 `2`。
- `papers[].key`：纯 ASCII 短标识（字母、数字、`_`、`-`），用作下载文件名 `<key>.pdf`。
- `papers[].title`：**必须提供完整标题**（与 `doi` 或 `url` 配合用于 `verify_pdf.py` 双重核验）。

---

## 2. 输出状态对照表（供上游路由与 MinerU 门禁消费）

每次运行在 `<EGO_SKILLS_DIR>\downloads\result-<timestamp>.json` 落盘汇总 JSON。

### `file_status` 三态定义

| `file_status` | 含义 | 下游 MinerU 与精读权限 |
| --- | --- | --- |
| `success` | PDF 文件头与页数有效，且 `verify_pdf.py` 返回 `matched`（**第一前置条件**；汇总 JSON 仅暴露 `title_match`） | **仍须独立复核只读 `verify_pdf.py` 输出**：确认 `doi_match == true` 且 `title_match == true`（无 DOI 时须标题核验 + 题录视觉复核 + 用户明确确认）后，方可交由 `tools/mineru_cloud.py` |
| `unverified` | 文件已落盘但身份未确证（`identity_unresolved` / `pdf_candidate_conflict` / `pdf_invalid`，或只读 `verify_pdf.py` 仅单字段命中） | **禁止**直接进入 MinerU 与写作；须人工视觉复核并取得用户明确确认，或补全标题后重跑 |
| `missing` | 未成功保存任何 PDF 文件 | **禁止**进入 MinerU；依据 `standard_status` 排查或转人工 |

> **MinerU 上游交接双字段复核（强制只读复用 `verify_pdf.py`）**：
> `<EGO_SKILLS_DIR>\ego-literature-download\scripts\verify_pdf.py` 内部采用 `any(matches)` 判定 `matched`，且 `lit-fetch.mjs` 将 `matched` 映射为 `file_status: "success"` 时，其汇总 JSON 仅暴露 `title_match` 而不暴露 `doi_match`。因此 `file_status == "success"` 仅作为**第一前置条件**，不能排除 `title_match == true` 而 `doi_match == false` 的情况。
> 传入 `tools/mineru_cloud.py` 前，**严禁修改 `<EGO_SKILLS_DIR>` 内任何文件**，必须直接以只读方式调用并检查返回 JSON：
> ```powershell
> & "<EGO_SKILLS_DIR>\.venv\Scripts\python.exe" -I -B "<EGO_SKILLS_DIR>\ego-literature-download\scripts\verify_pdf.py" '<pdf_path>' --doi '<doi>' --title '<full_title>'
> ```
> - **有 DOI 论文**：必须同时确认 `doi_match == true` **且** `title_match == true` 后才允许上传 MinerU。
> - **单字段命中与主动辅助核验**：若仅 `title_match == true` 且 `doi_match == false`（或反之），**必须保持 `unverified` 拦截态、严禁静默放行**。仅当 `valid_pdf == true`、`identity_status != "conflict"`、`doi_evidence`（`page <= 2` 且 `in_references == false`）或只读 `inspect_pdf.py` 前 3 页文本命中期望 DOI、且首页视觉核对确认标题/第一作者/年份/刊物/DOI 完全归属该文时，才可列入确认卡的「建议放行」区，由用户回复一句批量放行或排除（避免要求用户手动逐个打开 PDF）。若出现 `doi_match == true` 但 `title_match == false`，同样必须经首页视觉确认标题完全一致后方可列入「建议放行」，否则触发证据不足强制止损。
> - **证据不足强制止损**：凡满足以下任一情形，严禁列入「建议放行」或纳入一句批量放行，必须维持 `unverified` 拦截态，仅可单列在「证据不足·不予放行」区并建议重下/换源/补全标题重跑 `verify_pdf.py`：
>   1. `doi_evidence`（`page <= 2` 且 `in_references == false`）与只读 `inspect_pdf.py` 前 3 页文本均未出现与期望 DOI 完全一致的 DOI；
>   2. 首页视觉核对时标题、第一作者、年份、刊物任一项不符，或首页扫描模糊无法辨读；
>   3. 出现多个互相矛盾的 DOI 候选（`identity_status == "conflict"` 或 `valid_pdf != true` 原本即直接排除）。
> - **无 DOI 论文**：必须完成标题核对 + 题录信息（作者、期刊/会议、年份）视觉核对 + 用户明确确认后才可上传 MinerU。

### 常见 `standard_status` 取值

| `standard_status` | 含义 | 推荐处置 |
| --- | --- | --- |
| `success` | 下载有效且 `verify_pdf.py` 返回 `matched`（含单字段命中情形） | 仅作前置条件；须经只读 `verify_pdf.py` 确认双字段匹配（或无 DOI 人工视觉确认）后再交 MinerU |
| `viewer_requires_save` | 已打开内置阅读器或文章页，但未定位到可用下载控件或点击未触发事件 | 检查当前页面或交用户手动在阅读器保存 |
| `capture_failed` | 定位到 PDF 入口但下载事件未落盘或流保存失败 | 检查登录态/代理后单篇重试 |
| `identity_unresolved` | PDF 有效但前几页文本未匹配期望 DOI 与标题 | 人工核对首页截图或补全准确 `title` |
| `pdf_candidate_conflict` | 提取出的主 DOI 与期望 DOI 冲突 | 立即拒绝该文件，检查跳转链接是否串篇 |
| `pdf_invalid` | 文件损坏、加密需密码或实为 HTML 错误页 | 丢弃文件并检查机构权限状态 |
| `deferred_quota_or_batch` | 超出 `maxBatch`（8）或当日 `dailyQuota`（30） | 次日或下一批继续 |
| `publisher_circuit_broken` | 同出版社连续失败达 `perPublisherCircuitBreak`（2）次触发熔断 | 本批不再撞库，排查出版社权限或验证码 |
| `no_identifier` | 条目同时缺失 `doi` 与 `url` | 回到 `paper-search-cli` 补全标识 |

---

## 3. 已知出版社与运行时坑点

1. **IEEE `stamp.jsp` 套娃页**：IEEE 的 `stamp/stamp.jsp?arnumber=...` 只是外层包裹页，真正进入内置 PDF 阅读器的入口为 `stampPDF/getPDF.jsp?tp=&arnumber=...&ref=`（`lit-fetch.mjs` 已自动规范化改写）。
2. **阅读器内置「下载」按钮路线**：IEEE 与 Elsevier（`/pdfft?...&pid=...pdf`）等在导航到 PDF 入口后默认进入浏览器内置 PDF 阅读器，不会自动触发原生下载，须点击阅读器工具栏的 `下载` / `Download` 按钮并等待保存事件。
3. **IEEE 首页脚注 / 页眉 DOI 导致单字段拦截**：IEEE 期刊（如 *IEEE TGRS*、*IEEE TAP*、*IEEE Sensors*、*IEEE Access*）常将 `Digital Object Identifier 10.1109/...` 印在首页左下角脚注或页眉边栏，导致 `verify_pdf.py` 虽在 `doi_evidence`（`page == 1`、`in_references == false`）中提取到了匹配 DOI，仍将其 `primary_candidate` 判为 `false` 而返回 `doi_match: false`。此时须保持 `<EGO_SKILLS_DIR>` 只读，由 Agent 主动核对 `doi_evidence`、可辅以只读 `inspect_pdf.py` 前 3 页文本比对并直接视觉核验 PDF 第 1 页；仅在标题/第一作者/年份/刊物/DOI 全部确认为同一篇论文后方可列入确认卡「建议放行」区请用户批量放行，否则一律触发**证据不足强制止损**，仅单列于「证据不足·不予放行」区。
4. **安全与隐私脱敏**：输出日志与结果清单中**严禁**记录签名 PDF URL 的敏感查询参数、Cookie、SSO Ticket 或浏览器会话凭据，仅保留公开干净的入口 URL 用于追溯。

---

## 4. `lit-fetch.mjs` 批跑执行模型与认证墙（OTP / CAPTCHA / WebVPN）处置规程

- **不可中途交互暂停**：一旦启动 `<EGO_SKILLS_DIR>\lit-fetch.mjs`，受保护桥脚本会顺序执行其批循环并在批末自动关闭其 `TaskSpace`，**不支持**在批循环中途暂停并把同一批跑 `TaskSpace` 留给用户交互。
- **操作规程**：
  1. **登录态不确定时先探针**：机构或 WebVPN 登录态不确定时，先以单篇批次（`maxBatch = 1`）做探针运行，或先打开受监督的 `ego-browser` `TaskSpace` 确认当前处于有效登录态，然后再启动多篇批下载。
  2. **批中遇墙止损并切换受监督单篇**：批跑途中若遇到阻塞浏览器的 OTP、CAPTCHA 或 WebVPN 登录墙，应立即终止批进程，并切换到**受监督的单篇 `ego-browser` `TaskSpace`** 保留页面交由用户人工处理；若当前没有阻塞浏览器的认证墙，优先让 `perPublisherCircuitBreak = 2` 正常结束本批，确保 `<EGO_SKILLS_DIR>\quota-ledger.json` 正常写入落盘。仅在用户完成认证并确认登录态恢复后，才恢复后续批下载。
  3. **中途终止批进程后的每日配额扣减（防止漏记）**：`lit-fetch.mjs` 仅在批循环内存中累计配额，并在循环正常结束后才持久化写入 `<EGO_SKILLS_DIR>\quota-ledger.json`；中途强杀批进程会导致该次先前已保存的 PDF 漏记。凡因认证墙在中途终止批进程，必须累计统计该自然日内所有中断运行已保存但未入账的 PDF 总篇数 `cumulative_unledgered_saves_today`（依据控制台 `[i/n] ... -> success|unverified` 输出行或 `<EGO_SKILLS_DIR>\downloads` 中新创建的 PDF 文件），并在该自然日剩余时间内将 `<EGO_SKILLS_DIR>\lit-fetch.input.json` 中的 `dailyQuota` 下调为 `max(0, 30 - cumulative_unledgered_saves_today)`（`lit-fetch.mjs` 运行时会自动扣除 `ledger[today]`，勿重复减除台账已记次数）。**严禁**手动编辑 `<EGO_SKILLS_DIR>\quota-ledger.json`。
