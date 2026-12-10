# Third-Party Licenses & Compliance

本项目仅作为本地科研工作流插件壳层与门禁脚手架，对外部项目采取严格隔离与按需调用策略，不私自打包、篡改或再分发受限源码。

| # | 项目 / 来源 | 版本 / 阶段 | 许可证 | 本项目使用方式 | 合规边界 |
| --- | --- | --- | --- | --- | --- |
| 1 | `openags/paper-search-mcp` | `v0.1.4`（M1 接入） | MIT | 本地 CLI 按需调用 | 不打包源码进本仓库，仅通过本地命令行接口调用 |
| 2 | `54yyyu/zotero-mcp`（`zotero-mcp-server`） | `v0.17.5` | 双协议：MCP 服务与 `zotero-cli` 为 MIT；附带 Zotero Agent 插件（`.xpi`）为 AGPL-3.0-or-later | 仅调用本地 `zotero-cli` | **严格双协议隔离**：仅使用 MIT 许可的本地 `zotero-cli`，绝不打包、修改或分发其 AGPL-3.0-or-later 插件（`.xpi`）代码 |
| 3 | `ego-literature-download`（本机 `D:\ego-skills\ego-literature-download`） | M0 只读，M1+ 衔接 | MIT | 本地文献下载层衔接调用 | M0 阶段只读不改动，M1+ 仅按接口衔接调用，不直接修改源目录 |
| 4 | `deathcats4/ego-zotero-connector` | M1 引入 | MIT | M1 接入使用 | M1 克隆至 `.upstream/` 后必须复核原仓库 `LICENSE` 原文 |
| 5 | `Imbad0202/academic-research-skills` | M2 引入 | CC-BY-NC 4.0 | 个人博士科研非商业使用 | 须保留原作者署名且**严禁任何商业分发**；不提交进主仓 Git，由 `.gitignore` 忽略 `.upstream/`；M0 保持 100% 离线，M2 通过独立步骤按锁定 commit 拉取并复核 `LICENSE` 与补全署名 |

## 详细合规说明

### 1. `openags/paper-search-mcp` (`v0.1.4`)
- **来源仓库**：`https://github.com/openags/paper-search-mcp`
- **许可证**：MIT
- **使用方式与边界**：M1 阶段接入，仅以本地 CLI 方式按需调用检索能力，不将上游源码打包或复制到本仓库主目录。

### 2. `54yyyu/zotero-mcp` (`zotero-mcp-server v0.17.5`)
- **来源仓库**：`https://github.com/54yyyu/zotero-mcp`
- **许可证（双协议）**：
  - MCP 服务与 `zotero-cli`：MIT
  - 附带 Zotero Agent 插件（`.xpi`）：AGPL-3.0-or-later
- **双协议隔离边界**：本项目仅调用本地安装的 `zotero-cli`（MIT 部分），**绝不**打包、修改或分发其 AGPL-3.0-or-later 的 Zotero Agent 插件（`.xpi`）源码或二进制文件，以此维持插件仓库与宿主环境的清晰协议隔离。

### 3. `ego-literature-download`
- **来源路径**：本机 `D:\ego-skills\ego-literature-download`
- **许可证**：MIT
- **使用方式与边界**：作为本地文献下载层。M0 阶段保持只读不改动（列为只读禁改目录 `D:\ego-skills`），M1+ 阶段通过既定边界衔接调用。

### 4. `deathcats4/ego-zotero-connector`
- **来源仓库**：`https://github.com/deathcats4/ego-zotero-connector`
- **许可证**：MIT
- **使用方式与边界**：M1 阶段引入；拉取到本地 `.upstream/` 后须先核验上游 `LICENSE` 文件原文与适用条款再进行衔接。

### 5. `Imbad0202/academic-research-skills`
- **来源仓库**：`https://github.com/Imbad0202/academic-research-skills`
- **许可证**：CC-BY-NC 4.0
- **使用方式与边界**：
  - 仅限个人博士科研非商业用途使用，须保留完整署名，严禁商业使用或商业再分发。
  - **绝不提交进主仓 Git**：统一放在 `.gitignore` 忽略的 `.upstream/` 目录中。
  - M0 阶段保持 100% 离线，不执行网络拉取；M2 阶段通过独立步骤按锁定 commit 拉取，并复核 `LICENSE` 原文及补全署名信息。
