# Academic Research Suite (`v0.3.1` · M2)

## 插件定位与 M2 能力边界

Academic Research Suite 是面向日常学术科研场景的轻量插件套件，坚持 **0 常驻 MCP 服务**的省上下文设计：仅在任务需要时加载对应技能，并按需调用本地 CLI 或纯 Python 3.12 标准库工具脚本。

### M2 已启用能力（9 个技能 + 5 个纯标准库工具模块）

- **9 个技能（`plugin/skills/`）**：
  1. `research-workflow`：M1+M2 统一单能力路由入口，将单步科研需求分发至对应 M1/M2 技能或本地工具，并强制执行 M1 四条硬门禁与人工确认交接停止点。
  2. `paper-search-cli`：绑定本地 `paper-search.exe` 多源学术检索 CLI（支持 25 个学术数据源）。
  3. `ego-literature-download`：绑定 D 盘 `ego lite` 机构权限 PDF 下载桥与校园网防封闸门。
  4. `ego-zotero-connector`：绑定本地 `ego lite` Zotero Connector 编程式入库与 PDF 核验（仅写入本机 Zotero 10 Desktop）。
  5. `zotero-cli`：绑定本地 `zotero-cli.exe` 只读检索、读文与路径查询（严格本地模式与 AGPL 隔离）。
  6. `ars-deep-research`：M2 受控薄桥接，聚焦文献探讨、研究框架梳理与人工复核清单（白名单 7 种模式；内置多篇 `full.md` 分片卡片精读与直白报告/附录分离规范）。
  7. `ars-sr-screener`：M2 受控薄桥接，聚焦系统综述纳排协议制定（`protocol`）与小样本单评者初筛（`quick`）。
  8. `ars-academic-paper`：M2 受控薄桥接，聚焦论文大纲、撰写、修改、审稿回复审计与纯文本格式转换指南（白名单 11 种模式）。
  9. `ars-paper-reviewer`：M2 受控薄桥接，聚焦多视角审稿、方法学评估、复审与引导式审稿（白名单 5 种模式）。
- **5 个纯 Python 3.12 标准库工具模块（`plugin/tools/`）**：
  1. `tools/mineru_cloud.py`：MinerU 云端 PDF 解析 CLI（单文件或目录批量解析为 `full.md` + `mineru_manifest.json`）。
  2. `tools/mineru_archive.py`：MinerU 结果压缩包安全校验、防 Zip Slip/Zip Bomb 解压与原子发布辅助模块。
  3. `tools/mineru_inputs.py`：Windows 路径段安全校验、ZIP 中央目录预检、代理校验与脱敏辅助模块。
  4. `tools/upstream_ars_manifest.py`：锁定上游 `v3.24.5` 的 42 文件只读元数据与原始字节 SHA-256 清单。
  5. `tools/upstream_ars_verify.py`：随包离线只读运行时核验器，支持跨任意工作目录与中文/空格路径校验上游 42 文件全闭包。

### M2 受控边界与 M3 暂未启用说明

- **M2 显式关闭的能力**：显式排除 `academic-pipeline`；全面禁止执行上游 Python/JS/shell 脚本、禁止上游子代理自动派发、禁止 `ARS_CROSS_MODEL` 外部跨模型传输、禁止 `calibration` 跨模型审稿模式及大规模双盲自动筛选批处理。
- **M1+M2 人工确认交接**：凡 M2 任务涉及文献检索、PDF 下载、MinerU 云端解析或 Zotero 本地读写，必须先暂停并输出标准 M1 交接请求，经用户确认后再执行对应单步 M1 动作，绝不自动串联。
- **M3（暂未启用）**：四阶段全自动无人值守编排、自动化结构化精读批处理以及学术写作双层引文核验闸门在 M2 均**暂未启用**。

---

## 环境配置与前置条件

### 1. M2 上游参考资料首次同步与运行时校验

M2 四个 `ars-*` 桥接技能本身为独立 MIT 适配说明，不打包任何上游 CC-BY-NC 4.0 原文。首次使用前需在主仓根目录执行原子稀疏同步，将锁定版本 `v3.24.5` 的 42 个参考文件落盘至默认本地隔离目录 `D:\multiple-academic\.upstream\academic-research-skills`（已由 `.gitignore` 忽略，绝不提交主仓 Git）：

```powershell
# 1. 在主仓根目录拉取锁定版本 v3.24.5（42 文件精准稀疏检出并自动全闭包核验）
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B scripts/upstream_ars_sync.py --apply --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2. 若需将本地上游缓存移至其他本地绝对路径，可通过环境变量覆盖（严禁相对路径或 UNC 路径）
$env:ARS_UPSTREAM_DIR = 'D:\multiple-academic\.upstream\academic-research-skills'

# 3. 任意工作目录下运行已安装插件随包核验器（示例：校验 ars-deep-research 可读参考清单）
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite\tools\upstream_ars_verify.py' --skill ars-deep-research --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

- 路径解析顺序固定为：`--upstream-dir` > `$env:ARS_UPSTREAM_DIR` > 默认绝对路径 `D:\multiple-academic\.upstream\academic-research-skills`（绝不相对当前工作目录猜测 `.upstream/`）。
- 核验器退出码：`0` (`OK`)、`2` (`NOT_CONFIGURED` / `NOT_SYNCED` / `INVALID_SKILL`)、`3` (`UNSAFE_PATH`)、`4` (`INTEGRITY_FAILED`)。非零退出时必须立即停止并按输出中的 `remediation` 提示修复。

### 2. MinerU 云端解析配置（`MINERU_API_TOKEN`）

`tools/mineru_cloud.py` 需使用 MinerU 官方 API Token（向 `https://mineru.net:443/api/v4` 上传 PDF 解析，**执行前必须先获得用户明确确认**）。

- **Token 解析优先级**（须填写 MinerU 官网完整 JWT 格式 API Token，勿填账号 ID 或短密钥）：
  1. 环境变量 `$env:MINERU_API_TOKEN`（推荐配置为 Windows 用户环境变量，一次配置跨任意调研目录复用）
  2. 显式参数 `--env-file <路径>`
  3. 当前工作目录下的 `.env` 文件（兜底）
- **使用限制与常用参数**：
  - 单文件限制：**最多 200 页、最大 200 MB**（超出需自行拆分后再解析）。
  - 常用参数：`--json`（输出结构化 JSON 结果）、`--ocr`（启用 OCR 识别扫描件）、`--force`（即使指纹一致仍强制重解析；要求目标目录具有有效 `mineru_manifest.json` 所有权）。
- **PowerShell 5.1 配置与运行示例（安装后请使用已安装插件根目录下的 `tools\mineru_cloud.py`）**：

```powershell
# 推荐（一劳永逸，掩码输入不留命令历史）：写入 Windows 用户环境变量并立即同步到当前会话（勿再执行占位符赋值）
$tok = (New-Object System.Net.NetworkCredential('', (Read-Host '请粘贴 MinerU 官网完整 JWT Token' -AsSecureString))).Password
[Environment]::SetEnvironmentVariable('MINERU_API_TOKEN', $tok, 'User')
Set-Item Env:MINERU_API_TOKEN ([Environment]::GetEnvironmentVariable('MINERU_API_TOKEN', 'User'))
Remove-Variable tok

& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite\tools\mineru_cloud.py' 'D:\ego-skills\downloads\sample.pdf' -o 'D:\ars-outputs\mineru' --ocr --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

若使用 `--env-file`，文件中按行写入 `MINERU_API_TOKEN=<your_mineru_api_token>` 即可（切勿提交 `.env` 至 Git）。

### 3. Zotero 10 Desktop 本地通信开关

`zotero-cli` 本地只读与 `ego-zotero-connector` 本地入库均依赖运行中的本机 Zotero 10 Desktop（`http://127.0.0.1:23119`）：

- 在 Zotero 10 Desktop 中打开：**`设置 -> 高级 -> 允许此计算机上的其他应用程序与 Zotero 通信`** 并勾选启用。
- 本机环回请求（`127.0.0.1` / `localhost`）须绕过无关外网代理。
- 严禁启用 Zotero Web API 云端写入或 `save-to-zotero.org` 云端兜底；同时严格禁止调用 `zotero-cli plugin`（AGPL 隔离红线）。

### 4. `ego lite` 机构登录态与 Zotero Connector 扩展

- 下载闭源文献或向 Zotero 入库前，须先确认本机 `ego lite`（`ego-browser`）已完成对应学校门户 / WebVPN 或出版社登录态认证。
- 使用 `ego-zotero-connector` 前，须确认 `ego lite` 已安装并启用 **Zotero Connector** 浏览器扩展，且已连接至本地 Zotero 10 Desktop。
- 插件开发或自动化测试阶段，**严禁修改 `D:\ego-skills`** 目录内容。

---

## 第三方上游署名与 CC-BY-NC 4.0 合规声明

本插件四个 `ars-*` 技能及工具脚本为独立编写的 MIT 适配与核验代码，未包含或再分发任何上游正文；其在运行时按需只读引用的本地稀疏检出参考资料来自以下上游项目：

- **上游仓库**：`Imbad0202/academic-research-skills`（`https://github.com/Imbad0202/academic-research-skills`）
- **原作者**：Cheng-I Wu (`Imbad0202`)，ORCID：`https://orcid.org/0009-0008-9523-0103`
- **学术引用 DOI**：`10.5281/zenodo.20696614`
- **锁定版本与提交**：`v3.24.5`（2026-11-26），Commit SHA：`74453f859a4625954e5d2a7dd30c5d716842d060`
- **版权声明**：`Copyright (c) 2026 Cheng-I Wu`
- **许可证**：`Creative Commons Attribution-NonCommercial 4.0 International`（`CC-BY-NC 4.0`，`https://creativecommons.org/licenses/by-nc/4.0/`）
- **使用与免责声明**：仅限个人博士科研**非商业**使用，严禁任何商业用途或商业再分发；上游参考资料按原样（as-is）提供且**无担保**；本项目与原作者或其雇主之间**无背书**、无隶属或官方合作关系。

---

## 本地部署与升级提醒

向真实 AGY 插件目录执行部署或原子升级前：

1. **务必先完全关闭 Antigravity（AGY）应用及相关占用进程**，避免 Windows 文件锁（`WinError 32`）导致目录重命名失败。
2. 在确认已经完成仓库四层门禁与终审验收后，再于主仓根目录执行真实安装目录升级：

```powershell
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B scripts/deploy_plugin.py --target 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite' --apply --upgrade
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

> 常规预览或测试仅运行不带 `--apply` 的 dry-run 并指向临时目录，切勿在自动化测试中写入真实插件安装目录。

---

## 目录结构

```text
plugin/
|-- plugin.json                                           # 插件清单 (v0.3.1)
|-- README.md                                             # M2 使用、配置与合规说明
|-- tools/
|   |-- mineru_cloud.py                                   # MinerU 云端解析 CLI
|   |-- mineru_archive.py                                 # ZIP 安全解压与原子发布
|   |-- mineru_inputs.py                                  # 路径校验、ZIP 预检与脱敏辅助
|   |-- upstream_ars_manifest.py                          # 上游 v3.24.5 42 文件只读锁清单
|   `-- upstream_ars_verify.py                            # 随包离线运行时全闭包核验器
`-- skills/
    |-- research-workflow/SKILL.md                        # M1+M2 统一单能力路由入口
    |-- paper-search-cli/SKILL.md                         # 多源文献检索 CLI
    |-- ego-literature-download/
    |   |-- SKILL.md                                      # 机构权限 PDF 下载
    |   `-- references/rate-limit-and-bridge.md           # 限流、输入架构与状态码
    |-- ego-zotero-connector/
    |   |-- SKILL.md                                      # Zotero 10 本地入库
    |   `-- references/local-connector-and-verify.md      # 编程式接口与 PDF 核验
    |-- zotero-cli/SKILL.md                               # Zotero 本地只读检索与读文
    |-- ars-deep-research/
    |   |-- SKILL.md                                      # M2 受控深度文献研究桥接
    |   |-- references/modes-and-attribution.md           # 模式白名单、红线与署名说明
    |   `-- references/reading-and-report-guide.md        # 多篇分片卡片精读与直白报告规范
    |-- ars-sr-screener/
    |   |-- SKILL.md                                      # M2 受控系统综述协议与初筛桥接
    |   `-- references/modes-and-attribution.md           # 模式白名单、红线与署名说明
    |-- ars-academic-paper/
    |   |-- SKILL.md                                      # M2 受控学术论文写作与修订桥接
    |   `-- references/modes-and-attribution.md           # 模式白名单、红线与署名说明
    `-- ars-paper-reviewer/
        |-- SKILL.md                                      # M2 受控学术审稿与复审桥接
        `-- references/modes-and-attribution.md           # 模式白名单、红线与署名说明
```
