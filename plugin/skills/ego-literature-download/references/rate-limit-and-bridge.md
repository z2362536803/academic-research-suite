# 桥脚本输入架构、状态字典与出版社排坑

## 1. `D:\ego-skills\lit-fetch.input.json` 输入架构

实际科研运行前写入该文件（严禁多个进程并发读写该文件或 `D:\ego-skills\quota-ledger.json`）：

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

每次运行在 `D:\ego-skills\downloads\result-<timestamp>.json` 落盘汇总 JSON。

### `file_status` 三态定义

| `file_status` | 含义 | 下游 MinerU 与精读权限 |
| --- | --- | --- |
| `success` | PDF 文件头与页数有效，且 `verify_pdf.py` 身份核验 `matched` | **允许**交由 `tools/mineru_cloud.py` 解析 |
| `unverified` | 文件已落盘但身份未确证（`identity_unresolved` / `pdf_candidate_conflict` / `pdf_invalid`） | **禁止**进入 MinerU 与写作；须人工视觉复核或补全标题后重跑 |
| `missing` | 未成功保存任何 PDF 文件 | **禁止**进入 MinerU；依据 `standard_status` 排查或转人工 |

### 常见 `standard_status` 取值

| `standard_status` | 含义 | 推荐处置 |
| --- | --- | --- |
| `success` | 下载并验真通过 | 可交 MinerU 解析 |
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
3. **DOI 页眉导致漏判**：IEEE 等排版常把 DOI 放在页眉横幅而非正文首部，`verify_pdf.py` 必须同时传入 `--doi` 与 `--title`。
4. **安全与隐私脱敏**：输出日志与结果清单中**严禁**记录签名 PDF URL 的敏感查询参数、Cookie、SSO Ticket 或浏览器会话凭据，仅保留公开干净的入口 URL 用于追溯。
