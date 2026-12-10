# Academic Research Suite (`v0.2.0` · M1)

## 插件定位与 M1 能力边界

Academic Research Suite 是面向日常学术科研场景的轻量插件套件，坚持 **0 常驻 MCP 服务**的省上下文设计：仅在任务需要时加载对应技能，并按需调用本地 CLI 或纯标准库工具脚本。

### M1 已启用能力（5 个技能 + 3 个 MinerU 标准库工具模块）

- **5 个技能（`plugin/skills/`）**：
  1. `research-workflow`：M1 统一能力路由入口，将具体科研动作分发至对应技能或工具并执行硬门禁检查。
  2. `paper-search-cli`：绑定本地 `paper-search.exe` 多源学术检索 CLI（支持 25 个学术数据源）。
  3. `ego-literature-download`：绑定 D 盘 `ego lite` 机构权限 PDF 下载桥与校园网防封闸门。
  4. `ego-zotero-connector`：绑定本地 `ego lite` Zotero Connector 编程式入库与 PDF 核验（仅写入本机 Zotero 10 Desktop）。
  5. `zotero-cli`：绑定本地 `zotero-cli.exe` 只读检索、读文与路径查询（严格本地模式与 AGPL 隔离）。
- **3 个纯 Python 3.12 标准库工具模块（`plugin/tools/`）**：
  1. `tools/mineru_cloud.py`：MinerU 云端 PDF 解析 CLI（单文件或目录批量解析为 `full.md` + `mineru_manifest.json`）。
  2. `tools/mineru_archive.py`：MinerU 结果压缩包安全校验、防 Zip Slip/Zip Bomb 解压与原子发布辅助模块。
  3. `tools/mineru_inputs.py`：Windows 路径段安全校验、ZIP 中央目录预检、代理校验与脱敏辅助模块。

### 尚未启用阶段（明确边界）

- **M2（暂未启用）**：`Imbad0202/academic-research-skills` 上游学术技能包尚未引入与启用。
- **M3（暂未启用）**：四阶段全自动无人值守编排、结构化精读流水线及写作双层引文核验尚未启用。

---

## 环境配置与前置条件

### 1. MinerU 云端解析配置（`MINERU_API_TOKEN`）

`tools/mineru_cloud.py` 需使用 MinerU 官方 API Token（向 `https://mineru.net:443/api/v4` 上传 PDF 解析，**执行前必须先获得用户明确确认**）。

- **Token 解析优先级**：
  1. 环境变量 `$env:MINERU_API_TOKEN`（推荐）
  2. 显式参数 `--env-file <路径>`
  3. 当前工作目录下的 `.env` 文件（兜底）
- **使用限制与常用参数**：
  - 单文件限制：**最多 200 页、最大 200 MB**（超出需自行拆分后再解析）。
  - 常用参数：`--json`（输出结构化 JSON 结果）、`--ocr`（启用 OCR 识别扫描件）、`--force`（即使指纹一致仍强制重解析；要求目标目录具有有效 `mineru_manifest.json` 所有权）。
- **PowerShell 5.1 配置与运行示例**：

```powershell
# 推荐：当前会话临时注入 Token（勿将真实 Token 写入仓库文件）
$env:MINERU_API_TOKEN = 'your_mineru_api_token_here'

& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B plugin/tools/mineru_cloud.py 'D:\ego-skills\downloads\sample.pdf' -o 'D:\ars-outputs\mineru' --ocr --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

若使用 `--env-file`，文件中按行写入 `MINERU_API_TOKEN=<your_mineru_api_token>` 即可（切勿提交 `.env` 至 Git）。

### 2. Zotero 10 Desktop 本地通信开关

`zotero-cli` 本地只读与 `ego-zotero-connector` 本地入库均依赖运行中的本机 Zotero 10 Desktop（`http://127.0.0.1:23119`）：

- 在 Zotero 10 Desktop 中打开：**`设置 -> 高级 -> 允许此计算机上的其他应用程序与 Zotero 通信`** 并勾选启用。
- 本机环回请求（`127.0.0.1` / `localhost`）须绕过无关外网代理。
- 严禁启用 Zotero Web API 云端写入或 `save-to-zotero.org` 云端兜底；同时严格禁止调用 `zotero-cli plugin`（AGPL 隔离红线）。

### 3. `ego lite` 机构登录态与 Zotero Connector 扩展

- 下载闭源文献或向 Zotero 入库前，须先确认本机 `ego lite`（`ego-browser`）已完成对应学校门户 / WebVPN 或出版社登录态认证。
- 使用 `ego-zotero-connector` 前，须确认 `ego lite` 已安装并启用 **Zotero Connector** 浏览器扩展，且已连接至本地 Zotero 10 Desktop。
- 插件开发或自动化测试阶段，**严禁修改 `D:\ego-skills`** 目录内容。

---

## 本地部署与升级提醒

向真实 AGY 插件目录执行部署或原子升级前：

1. **务必先完全关闭 Antigravity（AGY）应用及相关占用进程**，避免 Windows 文件锁（`WinError 32`）导致目录重命名失败。
2. 在确认已经完成仓库门禁自检后，再于主仓根目录执行真实安装目录升级：

```powershell
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B scripts/deploy_plugin.py --target 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite' --apply --upgrade
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

> 常规预览或测试仅运行不带 `--apply` 的 dry-run 并指向临时目录，切勿在自动化测试中写入真实插件安装目录。

---

## 目录结构

```text
plugin/
|-- plugin.json                                           # 插件清单 (v0.2.0)
|-- README.md                                             # M1 使用与配置说明
|-- tools/
|   |-- mineru_cloud.py                                   # MinerU 云端解析 CLI
|   |-- mineru_archive.py                                 # ZIP 安全解压与原子发布
|   `-- mineru_inputs.py                                  # 路径校验、ZIP 预检与脱敏辅助
`-- skills/
    |-- research-workflow/SKILL.md                        # M1 能力路由入口
    |-- paper-search-cli/SKILL.md                         # 多源文献检索 CLI
    |-- ego-literature-download/
    |   |-- SKILL.md                                      # 机构权限 PDF 下载
    |   `-- references/rate-limit-and-bridge.md           # 限流、输入架构与状态码
    |-- ego-zotero-connector/
    |   |-- SKILL.md                                      # Zotero 10 本地入库
    |   `-- references/local-connector-and-verify.md      # 编程式接口与 PDF 核验
    `-- zotero-cli/SKILL.md                               # Zotero 本地只读检索与读文
```
