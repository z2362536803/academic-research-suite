# Academic Research Suite (`v0.4.0` · M3)

## 插件定位与 M3 能力边界

Academic Research Suite 是面向日常学术科研场景与 Orca 持久化科研机器人（`antigravity` 底座）的轻量插件套件，坚持 **0 常驻 MCP 服务**的省上下文设计：仅在任务需要时加载对应技能，并按需调用本地 CLI 或纯 Python 3.12 标准库工具脚本（全部随包工具已内建 `sys.dont_write_bytecode = True`，避免在已安装插件目录生成 `__pycache__`）。

### M3 已启用能力（11 个技能 + 12 个纯标准库工具模块）

- **11 个技能（`plugin/skills/`）**：
  1. `research-workflow`：M1+M2+M3 统一单能力路由入口，遵循「阶段内高效执行 + 关键路口人工拍板」，强制执行 M1 四条硬门禁与人工确认交接停止点。
  2. `paper-search-cli`：绑定本地 `paper-search.exe` 多源学术检索 CLI（支持 25 个学术数据源）。
  3. `ego-literature-download`：绑定 D 盘 `ego lite` 机构权限 PDF 下载桥、校园网防封闸门与单字段主动首页核验确认卡。
  4. `ego-zotero-connector`：绑定本地 `ego lite` Zotero Connector 编程式入库与 PDF 核验（仅写入本机 Zotero 10 Desktop）。
  5. `zotero-cli`：绑定本地 `zotero-cli.exe` 只读检索、读文与路径查询（严格本地模式与 AGPL 隔离）。
  6. `ars-deep-research`：受控文献研究薄桥接（白名单 7 种模式；内置多篇 `full.md` 分片卡片精读、直白报告/附录分离规范，并对接 `tools/reading_cards.py`）。
  7. `ars-sr-screener`：受控系统综述薄桥接，聚焦纳排协议制定（`protocol`）与小样本单评者初筛（`quick`）。
  8. `ars-academic-paper`：受控学术写作薄桥接（白名单 11 种模式；对接 `tools/citation_gate.py` 双层只读引文核验与自研稿件显式确认 `cross-review` 预审）。
  9. `ars-paper-reviewer`：受控同行评审薄桥接（白名单 6 种模式；含默认关闭、显式授权启用的 `cross-review` AGY+Codex 异构交叉审稿）。
  10. `sci-writing-craft`：原生 MIT 实刊文风对齐、反防御性写作、科研制图做减法与确定性体检技能（6 种受控模式，对接 `tools/writing_style_check.py`）。
  11. `rda-figure-bridge`：分图种三路口科研制图协同与图表账本桥接技能（对接本机独立插件 `research-drawing-assistant` 七项制图能力与 `tools/rda_bridge_probe.py`，保持 0 常驻 MCP 与零源码混入）。
- **12 个纯 Python 3.12 标准库工具模块（`plugin/tools/`）**：
  1. `tools/mineru_cloud.py`：MinerU 云端 PDF 解析 CLI（单文件或目录批量解析为 `full.md` + `mineru_manifest.json`）。
  2. `tools/mineru_archive.py`：MinerU 结果压缩包安全校验、防 Zip Slip/Zip Bomb 解压与原子发布辅助模块。
  3. `tools/mineru_inputs.py`：Windows 路径段安全校验、ZIP 中央目录预检、代理校验与脱敏辅助模块。
  4. `tools/upstream_ars_manifest.py`：锁定上游 `v3.24.5` 的 42 文件只读元数据与原始字节 SHA-256 清单。
  5. `tools/upstream_ars_verify.py`：随包离线只读运行时核验器，支持跨任意工作目录与中文/空格路径校验上游 42 文件全闭包。
  6. `tools/reading_cards.py`：精读卡片清单初始化（`init-manifest`）、1:1 齐全与分组篇数核验（`audit`）及 Markdown/CSV 对比矩阵生成（`matrix`）。
  7. `tools/citation_extract.py`：面向 `.md` / `.tex` / `.bib` 稿件的参考文献提取、DOI/arXiv 规范化与元数据冲突比对模块。
  8. `tools/citation_gate.py`：双层只读引文核验 CLI（默认离线查本地 Zotero 10 与本地卡片清单；仅显式加 `--online` 发送 DOI/标题元数据查 Crossref/OpenAlex，绝不改稿）。
  9. `tools/writing_carrier_io.py`：面向 `.md` / `.tex` / `.docx` / `.xlsx` 的纯标准库安全只读解析器（含 OOXML 压缩比与实体防爆预检）与 4 类非散文元素掩码模块。
  10. `tools/writing_fidelity_rules.py`：纯正文 5 类引文区间展开提取、带符号数值与图表引用 1:1 对账、分章节句式剖析与主附文双盲巡检规则模块。
  11. `tools/writing_style_check.py`：确定性学术文风硬检（`audit`）、改稿前后 1:1 保真比对（`compare`）、范文基线剖析（`ref-profile`）与投稿前巡检（`submission-check`）CLI。
  12. `tools/rda_bridge_probe.py`：面向本机 `research-drawing-assistant` 的纯只读就绪与署名完整性探针（`probe`）、三路口合规分流校验（`route`）及 `MANUSCRIPT-CONTEXT.md` 图表账本与论文正文 1:1 闭合审计（`audit-ledger`）CLI。

### M3 受控边界与继续禁用项

- **继续禁用的能力**：显式排除全自动无人值守四阶段串联（`academic-pipeline`）；全面禁止执行上游 Python/JS/shell 脚本、禁止上游子代理自动派发、禁止上游 `ARS_CROSS_MODEL` 静默传输、禁止上游 `calibration` 模式及大规模双盲自动筛选批处理。
- **受控异构交叉审稿红线**：`ars-paper-reviewer` 的 `cross-review` 模式默认关闭，仅在用户单次显式同意后对自研未投稿稿件调用 AGY 异构模型与本机 Codex 只读评审；**严禁将帮期刊审稿的第三方双盲保密稿件外发至外部模型**。
- **人工确认交接**：凡涉及校园网 PDF 下载、MinerU 云端上传、Zotero 本地写入、开启 `--online` 联网引文核验或 `cross-review` 异构交叉审稿，均须停下等待用户确认。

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
# 推荐（一劳永逸，不留命令历史也不受长 JWT 粘贴截断影响）：先 Ctrl+C 复制官网完整 JWT Token 并确认剪贴板非空（建议关闭 Windows 剪贴板历史/云同步以免凭据残留），再写入 Windows 用户环境变量、同步当前会话并立即清空剪贴板
$tok = ([string](Get-Clipboard -Raw)).Trim()
if (-not $tok) { throw '剪贴板为空，请先复制官网完整 JWT Token' }
[Environment]::SetEnvironmentVariable('MINERU_API_TOKEN', $tok, 'User')
Set-Item Env:MINERU_API_TOKEN ([Environment]::GetEnvironmentVariable('MINERU_API_TOKEN', 'User'))
Set-Clipboard ''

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

### 5. M3 实用工具与 Orca 科研机器人用法

```powershell
# 1. 精读卡片清单初始化、1:1 核验与对比矩阵生成
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite\tools\reading_cards.py' init-manifest --input papers.json --cards-dir cards --scaffold --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite\tools\reading_cards.py' audit --manifest cards\_manifest.json --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite\tools\reading_cards.py' matrix --manifest cards\_manifest.json --out-md matrix.md --out-csv matrix.csv --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2. 学术写作双层只读引文核验（默认纯离线；仅显式确认后加 --online 查 Crossref/OpenAlex 元数据）
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite\tools\citation_gate.py' draft.md --cards-manifest cards\_manifest.json --out citation_audit.md --json
if ($LASTEXITCODE -ge 2) { exit $LASTEXITCODE }

# 3. 实刊文风体检、改稿前后 1:1 保真比对与投稿前巡检（纯离线只读）
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite\tools\writing_style_check.py' audit draft.md --strict --json
if ($LASTEXITCODE -ge 2) { exit $LASTEXITCODE }
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite\tools\writing_style_check.py' compare before.md after.md --json
if ($LASTEXITCODE -ge 2) { exit $LASTEXITCODE }

# 4. 科研绘图助手只读就绪探测与图表账本 1:1 闭合审计（零写入外部插件）
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite\tools\rda_bridge_probe.py' probe --json
if ($LASTEXITCODE -ge 2) { exit $LASTEXITCODE }
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B 'C:\Users\Administrator\.gemini\config\plugins\academic-research-suite\tools\rda_bridge_probe.py' audit-ledger MANUSCRIPT-CONTEXT.md --manuscript draft.md --fail-on-warn --json
if ($LASTEXITCODE -ge 2) { exit $LASTEXITCODE }
```

- `citation_gate.py` 退出码语义：`0` = 全部核实无冲突；`1` = 存在未核实/冲突/0 引文（属于正常核验结论，需输出报告给用户）；`2` = 参数/路径/IO 异常。

- **Orca 科研机器人（`--agent antigravity`）**：直接复用本插件目录全部技能与工具；机器人日常仅读写指定科研工作区，严禁改动本插件源码仓或 `D:\ego-skills`，并在闭源下载、MinerU 上传、Zotero 写入、联网引文核验与异构交叉审稿节点等待用户确认。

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
|-- plugin.json                                           # 插件清单 (v0.4.0)
|-- README.md                                             # M3 使用、配置与合规说明
|-- tools/
|   |-- mineru_cloud.py                                   # MinerU 云端解析 CLI
|   |-- mineru_archive.py                                 # ZIP 安全解压与原子发布
|   |-- mineru_inputs.py                                  # 路径校验、ZIP 预检与脱敏辅助
|   |-- upstream_ars_manifest.py                          # 上游 v3.24.5 42 文件只读锁清单
|   |-- upstream_ars_verify.py                            # 随包离线运行时全闭包核验器
|   |-- reading_cards.py                                  # M3 精读卡片清单、核验与矩阵 CLI
|   |-- citation_extract.py                               # M3 文献引用提取与元数据比对模块
|   |-- citation_gate.py                                  # M3 双层只读引文核验 CLI
|   |-- writing_carrier_io.py                             # M3 多载体安全只读读取与非散文掩码模块
|   |-- writing_fidelity_rules.py                         # M3 5 类纯正文引文/数值保真与投稿巡检模块
|   |-- writing_style_check.py                            # M3 确定性学术文风硬检与 1:1 保真对账 CLI
|   `-- rda_bridge_probe.py                               # M3 科研绘图助手只读探针、三路口分流与图表账本审计 CLI
`-- skills/
    |-- research-workflow/SKILL.md                        # M1+M2+M3 统一单能力路由入口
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
    |-- ars-paper-reviewer/
    |   |-- SKILL.md                                      # M2 受控学术审稿与复审桥接
    |   `-- references/modes-and-attribution.md           # 模式白名单、红线与署名说明
    |-- sci-writing-craft/
    |   |-- SKILL.md                                      # M3 原生实刊文风对齐与反防御体检技能
    |   |-- references/style-and-anti-defense-rules.md    # 实刊语体规范、表达保护与反防御三步法
    |   `-- references/reference-tracks-and-prompts.md    # 文献四轨解耦、四层记忆与三大提示词套件
    `-- rda-figure-bridge/
        |-- SKILL.md                                      # M3 分图种三路口科研制图协同与图表账本桥接技能
        `-- references/checkpoints-and-ledger.md          # 三路口分流规程、图表账本模板与审计规则表
```
