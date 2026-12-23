# Academic Research Suite (`v0.4.0`)

面向学术科研场景的 **Google Antigravity** 轻量插件套件，坚持 **0 常驻 MCP 服务**、**纯 Python 3.12 标准库**与**关键路口人工拍板**原则，提供 **11 个科研技能 + 12 个纯标准库工具模块**，覆盖从文献检索、闭源下载、PDF 解析、本地 Zotero 知识库、精读矩阵、三路口科研绘图协同、实刊文风成文与洗稿保真体检，到双层引文核验与显式授权交叉审稿的完整科研链路。

> 插件详细能力清单与日常使用命令见 [plugin/README.md](plugin/README.md)；第三方开源组件许可证与合规边界见 [THIRD_PARTY.md](THIRD_PARTY.md)。

---

## 一、3 分钟快速安装（核心本体）

### 前置条件
- 已安装 **Google Antigravity**（桌面端或 CLI）
- 已安装 **Python 3.12+** 与 **Git**（确保命令行可执行 `python` / `py -3.12` 与 `git`）

### 步骤 1：克隆仓库

Windows PowerShell 5.1：

```powershell
git clone https://github.com/z2362536803/academic-research-suite.git
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Set-Location academic-research-suite
```

macOS / Linux（bash / zsh）：

```bash
git clone https://github.com/z2362536803/academic-research-suite.git && cd academic-research-suite
```

### 步骤 2：预览并安装插件本体

安装脚本默认只做 dry-run 预览，确认无误后加 `--apply` 写入本机 Antigravity 插件目录（Windows 为 `%USERPROFILE%\.gemini\config\plugins\academic-research-suite`，macOS/Linux 为 `~/.gemini/config/plugins/academic-research-suite`；全新系统若 `~/.gemini/config` 尚未生成，请先启动一次 Antigravity 或手动创建该目录）：

Windows PowerShell 5.1：

```powershell
# 1. 预览安装清单（零磁盘写入）
python -I -B scripts/setup.py install
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 2. 执行首次安装（如已安装旧版，先关闭 Antigravity 再加 --upgrade）
python -I -B scripts/setup.py install --apply
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

macOS / Linux（bash / zsh）：

```bash
python3.12 -I -B scripts/setup.py install
python3.12 -I -B scripts/setup.py install --apply
```

> 若 Windows `PATH` 中的 `python` 不是 3.12，请将 `python` 替换为 `py -3.12`。

### 步骤 3：运行环境体检与启用插件

```powershell
# Windows PowerShell 5.1（macOS / Linux 使用 python3.12 -I -B scripts/setup.py doctor）
python -I -B scripts/setup.py doctor
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

- Antigravity 会自动发现 `~/.gemini/config/plugins/academic-research-suite`（无需手动编辑 `config.json`）；若桌面端插件列表尚未刷新，重启 Antigravity 即可生效。
- **仅装完核心本体即可直接离线使用**：
  - `sci-writing-craft` + `writing_style_check.py`（期刊立标、倒序成文、双轨去 AI 味、改稿 1:1 数值/引文保真对账、投稿巡检）
  - `reading_cards.py`（精读卡片清单初始化、1:1 齐全校验与 Markdown/CSV 对比矩阵）
  - `citation_gate.py`（离线查本地卡片/索引；显式确认加 `--online` 后可联网查 Crossref/OpenAlex 元数据）
- **配好个人令牌即可启用（需联网上传）**：
  - `mineru_cloud.py`（配置个人 `MINERU_API_TOKEN` 并经人工确认后上传 PDF 至 MinerU 云端解析为 Markdown）

### 日常升级已有安装

```powershell
# Windows PowerShell 5.1（升级前请先完全关闭 Antigravity 桌面端，避免 Windows 文件锁）
git pull
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -I -B scripts/setup.py install --apply --upgrade
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

```bash
# macOS / Linux
git pull && python3.12 -I -B scripts/setup.py install --apply --upgrade
```

---

## 二、按需配置可选模块（互不阻塞）

本套件严格隔离外部组件源码与许可证，以下模块按个人科研需要逐项安装即可，不装不影响其他技能：

### 1. M2 科研方法论技能（`ars-deep-research` / `ars-sr-screener` / `ars-academic-paper` / `ars-paper-reviewer`）

这 4 个技能为独立 MIT 薄桥接，运行时只读引用锁定版本 `Imbad0202/academic-research-skills` `v3.24.5` 的 42 个参考文件（`CC-BY-NC 4.0`，**仅限个人科研非商业使用**）。运行以下命令自动稀疏拉取至默认用户目录 `~/.ars-upstream/academic-research-skills` 并校验 SHA-256：

```powershell
# Windows PowerShell 5.1（macOS / Linux 使用 python3.12 -I -B scripts/setup.py install --apply --upgrade --sync-upstream）
python -I -B scripts/setup.py install --apply --upgrade --sync-upstream
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

> 若希望放到自定义本地目录，追加 `--upstream-dir '<本地绝对路径>'` 并配置环境变量 `ARS_UPSTREAM_DIR`。

### 2. MinerU 云端 PDF 解析（`tools/mineru_cloud.py`）

在 MinerU 官网申请个人 API Token（完整 JWT），推荐通过剪贴板安全写入用户环境变量（不进命令历史、跨工作区复用）：

```powershell
# Windows PowerShell 5.1：先 Ctrl+C 复制官网完整 JWT Token
$tok = ([string](Get-Clipboard -Raw)).Trim()
if (-not $tok) { throw '剪贴板为空，请先复制官网完整 JWT Token' }
[Environment]::SetEnvironmentVariable('MINERU_API_TOKEN', $tok, 'User')
Set-Item Env:MINERU_API_TOKEN ([Environment]::GetEnvironmentVariable('MINERU_API_TOKEN', 'User'))
Set-Clipboard ''
```

macOS / Linux 可在 `~/.zshrc` 或 `~/.bashrc` 中配置 `export MINERU_API_TOKEN="<your_mineru_api_token>"`。

### 3. 多源检索与本地 Zotero 10 只读（`paper-search-cli` / `zotero-cli`）

- **多源检索**：按上游 MIT 仓库 [openags/paper-search-mcp](https://github.com/openags/paper-search-mcp) 安装本地 `paper-search` CLI 并确保在 `PATH`（或 `~/.local/bin/`）中。
- **本地 Zotero 只读**：按上游 [54yyyu/zotero-mcp](https://github.com/54yyyu/zotero-mcp) 安装本地 `zotero-cli`（**合规红线：仅使用 MIT 只读子命令，严禁运行 `zotero-cli plugin` 或分发 AGPL `.xpi`**），并在 Zotero 10 Desktop 中勾选：**`设置 -> 高级 -> 允许此计算机上的其他应用程序与 Zotero 通信`**。

### 4. 机构闭源 PDF 下载与 Zotero 本地入库（`ego-literature-download` / `ego-zotero-connector`）

1. 安装本机 `ego lite`（提供 `ego-browser`），并完成所在高校/机构的门户或 WebVPN 登录态认证；若需写入 Zotero，在 `ego lite` 中安装启用 Zotero Connector 扩展。
2. 准备独立目录（例如 `D:\ego-skills` 或 `~/ego-skills`），按上游放置 `ego-literature-download`、`lit-fetch.mjs` 及 [deathcats4/ego-zotero-connector](https://github.com/deathcats4/ego-zotero-connector)。
3. 如路径不是 Windows 默认 `D:\ego-skills`，配置环境变量 `ARS_EGO_SKILLS_DIR` 指向该目录。

### 5. 分图种三路口科研制图桥接（`rda-figure-bridge`）

本套件不打包任何第三方专有绘图插件。请自行从原作者（`AI科研葛师兄`）官方渠道安装 `research-drawing-assistant` 到 `~/.gemini/config/plugins/research-drawing-assistant`（或配置 `ARS_RDA_PLUGIN_DIR`），随后运行 `python -I -B scripts/setup.py doctor` 即可自动识别就绪状态。

---

## 三、环境变量速查表

| 环境变量 | 用途 | 是否必需 | 默认回退 |
| --- | --- | --- | --- |
| `MINERU_API_TOKEN` | MinerU v4 云端 PDF 解析 JWT 令牌 | 可选（用 MinerU 时必需） | 可通过 `--env-file` 或工作区 `.env` 提供 |
| `ARS_UPSTREAM_DIR` | M2 上游 42 文件只读参考目录 | 可选 | `~/.ars-upstream/academic-research-skills` |
| `ARS_ZOTERO_CLI` | 自定义 `zotero-cli` 可执行文件路径 | 可选 | `PATH` 或 `~/.local/bin/zotero-cli(.exe)` |
| `ARS_EGO_SKILLS_DIR` | `ego-literature-download` / `ego-zotero-connector` 根目录 | 可选 | Windows 默认 `D:\ego-skills` |
| `ARS_RDA_PLUGIN_DIR` | 独立插件 `research-drawing-assistant` 目录 | 可选 | `~/.gemini/config/plugins/research-drawing-assistant` |
| `ZOTERO_LOCAL` | 强制 `zotero-cli` 仅走本地 Zotero 10 Desktop | 使用 Zotero 时由技能强制设为 `true` | 无（严禁回退云端） |

---

## 四、合规与安全边界

- **0 常驻 MCP**：全部技能按需加载、工具脚本全部采用 Python 3.12 纯标准库并内建 `sys.dont_write_bytecode = True`。
- **禁用项红线**：继续禁用全自动无人值守 `academic-pipeline`、上游脚本与子代理自动派发、`ARS_CROSS_MODEL`、上游 `calibration` 模式、Zotero 云端回退以及 `zotero-cli plugin`（AGPL-3.0-or-later 隔离）。
- **人工确认停顿**：校园网 PDF 下载、MinerU 云端上传、Zotero 写入、`citation_gate.py --online` 与 `cross-review` 异构预审（仅限作者自研未投稿稿件，严禁外发第三方双盲审稿稿件）均须由用户显式确认后执行。
