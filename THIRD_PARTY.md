# Third-Party Licenses & Compliance

本项目仅作为本地科研工作流插件壳层与门禁脚手架，对外部项目采取严格隔离与按需调用策略，不私自打包、篡改或再分发受限源码。

| # | 项目 / 来源 | 版本 / 阶段 | 许可证 | 本项目使用方式 | 合规边界 |
| --- | --- | --- | --- | --- | --- |
| 1 | `openags/paper-search-mcp` | `v0.1.4`（M1 接入） | MIT | 本地 CLI 按需调用 | 不打包源码进本仓库，仅通过本地命令行接口调用 |
| 2 | `54yyyu/zotero-mcp`（`zotero-mcp-server`） | `v0.17.5`（M1 接入） | 双协议：MCP 服务与 `zotero-cli` 为 MIT；附带 Zotero Agent 插件（`.xpi`）为 AGPL-3.0-or-later | 仅调用本地 `zotero-cli`（MIT 只读子命令） | **严格双协议隔离**：仅调用本地 `zotero-cli`，**严禁调用 `zotero-cli plugin`**，且**严禁打包、复制或转交**任何包含 AGPL-3.0-or-later 代码的整包 wheel、安装环境或 `.xpi` 插件产物 |
| 3 | `ego-literature-download`（本机 `D:\ego-skills\ego-literature-download`） | M1 衔接 | MIT | 本地文献下载层衔接调用 | 插件开发与测试阶段对 `D:\ego-skills` 保持只读禁改；实际科研运行时仅通过既有接口顺序衔接调用 |
| 4 | `deathcats4/ego-zotero-connector` | M1 引入（锁定 `fad9008eaa16730c577956d5981c9166ca30dcdb`） | MIT（`Copyright (c) 2026 ego-zotero-connector contributors`） | 本地隔离路径 `D:\ego-skills\ego-zotero-connector` 按需调用 | 已核验上游 `LICENSE` 原文为 MIT；部署于本机独立隔离目录及独立 Python 3.12 虚拟环境，且已通过离线 `unittest` 与 `node --test` 验证，不打包进插件目录 |
| 5 | `Imbad0202/academic-research-skills` | M2 引入（**当前 M1 暂未启用**） | CC-BY-NC 4.0 | 个人博士科研非商业使用（待 M2 接入） | 须保留原作者署名且**严禁任何商业分发**；不提交进主仓 Git，由 `.gitignore` 忽略 `.upstream/`；M1 保持不拉取、不启用，留待 M2 通过独立步骤按锁定 commit 拉取并复核 `LICENSE` 与补全署名 |

## 详细合规说明

### 1. `openags/paper-search-mcp` (`v0.1.4`)
- **来源仓库**：`https://github.com/openags/paper-search-mcp`
- **许可证**：MIT
- **使用方式与边界**：M1 阶段接入，仅以本地 CLI（`C:\Users\Administrator\.local\bin\paper-search.exe`）方式按需调用检索能力，不将上游源码打包或复制到本仓库主目录。

### 2. `54yyyu/zotero-mcp` (`zotero-mcp-server v0.17.5`)
- **来源仓库**：`https://github.com/54yyyu/zotero-mcp`
- **许可证（双协议）**：
  - MCP 服务与 `zotero-cli`：MIT
  - 附带 Zotero Agent 插件（`.xpi`）：AGPL-3.0-or-later
- **AGPL-3.0-or-later 强隔离红线**：
  - 本项目仅调用本地已安装的 `zotero-cli`（`C:\Users\Administrator\.local\bin\zotero-cli.exe`）MIT 许可只读子命令。
  - **严禁调用 `zotero-cli plugin`**：任何技能文档、脚本或会话均不得触发或引导用户通过 `zotero-cli plugin` 定位/安装 `.xpi`。
  - **严禁制品跨界流转**：**严禁**将包含 AGPL-3.0-or-later 代码的整包 wheel、Python 安装环境或 `.xpi` 插件产物打包、复制、捆绑或转交进本插件仓库、分发包或下游工作流，以此维持 MIT 插件仓库与 AGPL 组件的绝对隔离。

### 3. `ego-literature-download`
- **来源路径**：本机 `D:\ego-skills\ego-literature-download`（配套桥脚本 `D:\ego-skills\lit-fetch.mjs`）
- **许可证**：MIT
- **使用方式与边界**：作为本地文献下载层。插件仓库开发与自动化测试期间 `D:\ego-skills` 严格保持只读不改；实际科研执行阶段按既定顺序接口与防封闸门衔接调用，不直接改造上游实现。

### 4. `deathcats4/ego-zotero-connector`
- **来源仓库**：`https://github.com/deathcats4/ego-zotero-connector`
- **锁定 Commit SHA**：`fad9008eaa16730c577956d5981c9166ca30dcdb`
- **许可证核验**：已核验上游原始 `LICENSE` 文件为 MIT License（`Copyright (c) 2026 ego-zotero-connector contributors`）。
- **本机隔离部署与验证**：
  - 实际本地隔离路径：`D:\ego-skills\ego-zotero-connector`
  - 配备独立 Python 3.12 虚拟环境（`D:\ego-skills\ego-zotero-connector\.venv\Scripts\python.exe`）用于本地 PDF 核验（`scripts/inspect_pdf.py`）。
  - 已于隔离环境离线完成 `unittest` 与 `node --test` 验证，源码不直接复制进插件载体。

### 5. `Imbad0202/academic-research-skills`
- **来源仓库**：`https://github.com/Imbad0202/academic-research-skills`
- **许可证**：CC-BY-NC 4.0
- **使用方式与边界（M2 延期边界）**：
  - 仅限个人博士科研非商业用途使用，须保留完整署名，严禁商业使用或商业再分发。
  - **绝不提交进主仓 Git**：统一放在 `.gitignore` 忽略的 `.upstream/` 目录中。
  - **M1 暂未启用**：M1 阶段不执行网络拉取且不启用该上游技能包；留待 M2 阶段通过独立步骤按锁定 commit 拉取，并复核 `LICENSE` 原文及补全署名信息。
