---
name: ego-literature-download
description: "通过 D 盘已验证的 ego-lite 文献下载层（lit-fetch.mjs 与 verify_pdf.py）获取机构权限或闭源学术论文 PDF，强制执行校园网防封闸门与 DOI+标题双重身份验真。"
---

# 机构权限文献下载（`ego-literature-download`）

本技能通过本机 `ego lite`（`ego-browser`）与 D 盘已验证下载资产串联执行学术 PDF 获取与身份核验，**不依赖或修改 InstSci 配置**。

## D 盘已验证绑定资产

| 资产 | 本机路径 | 用途 |
| --- | --- | --- |
| 文献下载技能目录 | `D:\ego-skills\ego-literature-download` | 上游核心脚本（含 `scripts/verify_pdf.py` 等） |
| 统一批下载桥脚本 | `D:\ego-skills\lit-fetch.mjs` | 学术工作流与下载层的唯一串行入口 |
| 桥脚本任务清单 | `D:\ego-skills\lit-fetch.input.json` | 写入待下载篇目列表与限流参数 |
| 下载产物目录 | `D:\ego-skills\downloads` | 落盘已验真 PDF 与汇总结果 JSON |
| 每日配额台账 | `D:\ego-skills\quota-ledger.json` | 按自然日跨进程记录本地已用下载额度 |
| 验真 Python 环境 | `D:\ego-skills\.venv\Scripts\python.exe` | 预装 `pypdf`，供 `verify_pdf.py` 验真调用 |

> **开发与测试禁改红线**：在**插件开发或自动化测试阶段**，**严禁**向 `D:\ego-skills` 及其任何子文件写入或修改内容！仅在**实际科研下载运行**时按下方串行规程写入 `lit-fetch.input.json` 并读取输出。

## 校园网防封铁律（硬约束）

- `maxBatch <= 8`：单批最多处理 8 篇（超出部分自动延后并标记 `deferred_quota_or_batch`）。
- `cooldownMs >= 20000`：同一出版社连续两篇之间强制冷却至少 20 秒。
- `dailyQuota <= 30`：本地自然日总配额上限 30 篇，由 `D:\ego-skills\quota-ledger.json` 跨进程守护。
- `perPublisherCircuitBreak = 2`：同一出版社连续失败 2 次立即熔断本批该社剩余篇目（标记 `publisher_circuit_broken`），单篇失败不阻断其他出版社。
- **OTP / CAPTCHA / WebVPN 过期处理**：遇到需要人工扫码、短信 OTP、复杂人机验证或学校 WebVPN 登录态失效时，**立即暂停并把同一 `TaskSpace` 交由用户手工处理**，切勿高频重试、换出口 IP 或修改指纹规避拦截。

## 串行执行与交接规程

1. **严格单进程串行**：实际科研下载时，必须先将清单写入 `D:\ego-skills\lit-fetch.input.json`，再顺序执行以下命令，**严禁并发启动多个进程同时读写 `lit-fetch.input.json` 或 `quota-ledger.json`**：

```powershell
ego-browser nodejs -e "await import('file:///D:/ego-skills/lit-fetch.mjs')"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

2. **DOI + 完整标题双重身份验真**：`verify_pdf.py` 对将 DOI 印在页眉的版式（如 IEEE）只传 `--doi` 会误判 `unresolved`，因此校验单篇 PDF 时**必须同时传入 `--doi` 与完整 `--title`**：

```powershell
& 'D:\ego-skills\.venv\Scripts\python.exe' -I -B 'D:\ego-skills\ego-literature-download\scripts\verify_pdf.py' 'D:\ego-skills\downloads\example.pdf' --doi '10.xxxx/example' --title "Full Exact Article Title"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

3. **MinerU 交接硬门禁**：
   - **仅 `file_status == "success"`**（PDF 结构有效且身份 `matched`）的 `file.path` 才允许交给 `tools/mineru_cloud.py` 解析与精读。
   - 处于 `unverified` 或 `missing` 的结果**必须如实保留状态**，**严禁**静默当作已获取或传入 MinerU / 写作环节。

详细输入 JSON 架构、状态枚举表与已知出版社排坑说明见 [rate-limit-and-bridge.md](references/rate-limit-and-bridge.md)。
