---
name: ego-zotero-connector
description: "通过本机 ego lite 与 Zotero Connector（<EGO_SKILLS_DIR>/ego-zotero-connector）将论文题录与 PDF 写入运行中的本地 Zotero 10 Desktop，支持预检、查重、编程式调用与缺失 PDF 的同页兜底核验。"
---

# Zotero 10 本地入库与核验（`ego-zotero-connector`）

本技能绑定本机隔离路径：`<EGO_SKILLS_DIR>\ego-zotero-connector`（`<EGO_SKILLS_DIR>` 由 `$env:ARS_EGO_SKILLS_DIR` 指定，未设置时 Windows 约定为 `D:\ego-skills`；MIT 许可，锁定上游提交 `fad9008eaa16730c577956d5981c9166ca30dcdb`），包含核心模块 `scripts/connector.mjs` 与 PDF 核验脚本 `scripts/inspect_pdf.py`（配备独立虚拟环境 `<EGO_SKILLS_DIR>\ego-zotero-connector\.venv\Scripts\python.exe`）。

## 绝对本地边界（严禁云端回退）

- **唯一写入目标**：本机运行中的 **Zotero 10 Desktop（`http://127.0.0.1:23119`）**。
- **严禁路径**：绝不使用 Zotero Web API 执行写入、绝不上传 PDF 至云端存储、绝不触发或同意 Connector 的 `save-to-zotero.org` 云端保存兜底；本地连接不可用时立即停止并保留证据。
- **严禁 Computer Use / 键鼠模拟**：仅使用 `ego-browser` 与 `connector.mjs` 编程式接口；不调用桌面自动化模拟工具栏点击或快捷键。

## 写入前预检清单（Pre-flight）

在发起任何保存动作前，必须依次核实：
1. **Zotero 10 Desktop 已启动且本地通信开启**：确认已勾选 **`设置 -> 高级 -> 允许此计算机上的其他应用程序与 Zotero 通信`**。
2. **环回地址免代理**：确保对 `127.0.0.1` / `localhost` 的请求绕过系统或终端外网代理。
3. **`ego lite` 与 Connector 就绪**：确认 `ego lite` 中已安装启用 Zotero Connector 扩展，且与本地 Desktop 握手正常（通过 `connectorAction(..., { operation: "inspect" })` 核验）。
4. **本地查重与目标分类确认**：
   - 先通过 `zotero-cli`（`$env:ZOTERO_LOCAL = 'true'`）按 **DOI 与标题**检索本地库是否已存在匹配条目与 PDF 附件。
   - **必须确认写入目标分类（Collection）与篇目范围**：Connector 只能写入本地 Zotero 10 **已存在**的分类，不能自动新建文件夹；若用户想新建专题分类（如“边坡检测”），须先请用户在 Zotero Desktop 中建好，或明确指定现有分类（严禁未经确认写入用户活跃科研分类）。

## 编程式保存、批量实操与「仅元数据 / 缺 PDF」兜底规程

1. **编程式调用**：复用同一 `TaskSpace` 打开论文页面与 Zotero Connector 扩展 Options 页，按 `pathToFileURL(path.join(EGO_SKILLS_DIR, 'ego-zotero-connector', 'scripts', 'connector.mjs')).href` 导入 `connector.mjs`，先执行 `inspect` 与 `assessConnectorReadiness(...)`，确认 `ready === true` 后再单次调用 `save`（详见参考文档）。
2. **多篇核心文献批量入库守则**：
   - **按出版社先探后批**：每个出版社路由（如 MDPI、Springer/Nature、ScienceDirect）必须先单篇写入并通过 `zotero-cli` + `inspect_pdf.py` 核实题录与 PDF 落盘，再串行推进同出版社其余篇目；
   - **付费墙与冷却控制**：对 Elsevier（ScienceDirect）等易触发验证的出版社，连续保存之间强制保留 `>= 20` 秒冷却；页面检测到人机验证或登录墙时立即调用 `task.handOff()` 暂停移交用户处理，绝不尝试绕过。
3. **缺 PDF / 仅元数据保存的兜底规则**：
   - 若 Connector 仅创建了元数据父条目而未抓下可用 PDF（例如当前机构未订阅该刊页、页面仅显示 `Purchase PDF`），**必须保留既有父条目（`parentKey`），严禁重复创建第二个父条目**。
   - 若当前页面可读全文，则保持在**当前已打开的同一文章页面**内交由 `ego-literature-download` 直接下载 PDF（保留现有机构登录态，不另开新 `TaskSpace`）；若此前下载阶段已在 `<EGO_SKILLS_DIR>\downloads\` 存有该文 PDF，可直接对该本地 PDF 运行 `inspect_pdf.py` 核验。
   - 核验命令（使用隔离环境校验结构与身份）：

```powershell
& "<EGO_SKILLS_DIR>\ego-zotero-connector\.venv\Scripts\python.exe" -X utf8 "<EGO_SKILLS_DIR>\ego-zotero-connector\scripts\inspect_pdf.py" '<pdf_path>' --title "Expected Paper Title" --doi '10.xxxx/example'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

   - **本地挂载 / 协调边界**：仅在存在已确认支持的本地 Zotero Desktop 附件写入或协调器（如 `zotero-reconcile`）时，才将已验真 PDF 挂载到受保护的既有 `parentKey` 并清理临时条目；若无兼容本地写入接口，则同时保留该既有父条目与已验真本地 PDF，将附件入库状态如实报告为 `pending`，并直接给出该本地 PDF 的可点击路径供用户在 Zotero 中拖入挂载。

详细编程式 API（`connectorAction` / `assessConnectorReadiness` / `diffCreatedItemKeys`）、不可行路线说明与 `inspect_pdf.py` 细节见 [local-connector-and-verify.md](references/local-connector-and-verify.md)。
