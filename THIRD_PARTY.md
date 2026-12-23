# Third-Party Licenses & Compliance

本项目仅作为本地科研工作流插件壳层与门禁脚手架，对外部项目采取严格隔离与按需调用策略，不私自打包、篡改或再分发受限源码。

| # | 项目 / 来源 | 版本 / 阶段 | 许可证 | 本项目使用方式 | 合规边界 |
| --- | --- | --- | --- | --- | --- |
| 1 | `openags/paper-search-mcp` | `v0.1.4`（M1 接入） | MIT | 本地 CLI 按需调用 | 不打包源码进本仓库，仅通过本地命令行接口调用 |
| 2 | `54yyyu/zotero-mcp`（`zotero-mcp-server`） | `v0.17.5`（M1 接入） | 双协议：MCP 服务与 `zotero-cli` 为 MIT；附带 Zotero Agent 插件（`.xpi`）为 AGPL-3.0-or-later | 仅调用本地 `zotero-cli`（MIT 只读子命令） | **严格双协议隔离**：仅调用本地 `zotero-cli`，**严禁调用 `zotero-cli plugin`**，且**严禁打包、复制或转交**任何包含 AGPL-3.0-or-later 代码的整包 wheel、安装环境或 `.xpi` 插件产物 |
| 3 | `ego-literature-download`（本机 `<EGO_SKILLS_DIR>/ego-literature-download`） | M1 衔接 | MIT | 本地文献下载层衔接调用 | 插件开发与测试阶段对 `<EGO_SKILLS_DIR>`（`$env:ARS_EGO_SKILLS_DIR`，Windows 默认 `D:\ego-skills`）保持只读禁改；实际科研运行时仅通过既有接口顺序衔接调用 |
| 4 | `deathcats4/ego-zotero-connector` | M1 引入（锁定 `fad9008eaa16730c577956d5981c9166ca30dcdb`） | MIT（`Copyright (c) 2026 ego-zotero-connector contributors`） | 本地隔离路径 `<EGO_SKILLS_DIR>/ego-zotero-connector` 按需调用 | 已核验上游 `LICENSE` 原文为 MIT；部署于本机独立隔离目录及独立 Python 3.12 虚拟环境，且已通过离线 `unittest` 与 `node --test` 验证，不打包进插件目录 |
| 5 | `Imbad0202/academic-research-skills` | `v3.24.5`（M2 已启用，锁定 `74453f859a4625954e5d2a7dd30c5d716842d060`） | CC-BY-NC 4.0 | 个人博士科研非商业使用；本地 `.upstream/academic-research-skills` 42 文件精准稀疏只读参考 | 完整保留原作者署名、版权、ORCID 与 Zenodo DOI；**严禁任何商业用途或商业再分发**；按原样（as-is）提供且无担保、无背书；绝不提交进主仓 Git（`.gitignore` 忽略 `.upstream/`），绝不复制或打包任何上游原文/模板/脚本进 `plugin/`；排除 `academic-pipeline/` 与全部上游脚本 |
| 6 | `deathcats4/scientific-manuscript-editor` | M3 方法论与体检规则参考（参考提交 `879e6365edf086b09de789612712e3eb582a0799`） | MIT（`Copyright (c) 2026 deathcats4`） | 独立编写的纯标准库 MIT 适配实现（`plugin/skills/sci-writing-craft` 与 `plugin/tools/writing_*.py`） | 已核验上游 `LICENSE` 原文为 MIT；按本仓库 `<= 350` 行纯 Python 3.12 标准库门禁与安全预检规范独立实现，完整保留原作者版权与 MIT 致谢 |
| 7 | `Research Drawing Assistant · 科研绘图助手`（本机独立插件） | `0.25.1`（M3 外部协同接入，作者：`AI科研葛师兄`） | 原作者专有品牌署名分发包（非 MIT 开源组件，含 `attribution-integrity.md` 署名完整性保护） | 本机独立插件目录外部协同路由与纯只读就绪探测（`plugin/skills/rda-figure-bridge` 与 `plugin/tools/rda_bridge_probe.py`） | **严格物理隔离与零源码混入**：对 `~/.gemini/config/plugins/research-drawing-assistant`（或 `$env:ARS_RDA_PLUGIN_DIR`）保持绝对只读，绝不复制、拆包、修改或打包其任何源码、提示词、样例资产、`mcp_config.json` 或 `.venv` 进本仓库，完整保留原作者品牌署名与桌面软件前台现场绘制规范 |

## 详细合规说明

### 1. `openags/paper-search-mcp` (`v0.1.4`)
- **来源仓库**：`https://github.com/openags/paper-search-mcp`
- **许可证**：MIT
- **使用方式与边界**：M1 阶段接入，仅以本地 CLI（`paper-search`，位于 `PATH` 或 `~/.local/bin/`）方式按需调用检索能力，不将上游源码打包或复制到本仓库主目录。

### 2. `54yyyu/zotero-mcp` (`zotero-mcp-server v0.17.5`)
- **来源仓库**：`https://github.com/54yyyu/zotero-mcp`
- **许可证（双协议）**：
  - MCP 服务与 `zotero-cli`：MIT
  - 附带 Zotero Agent 插件（`.xpi`）：AGPL-3.0-or-later
- **AGPL-3.0-or-later 强隔离红线**：
  - 本项目仅调用本地已安装的 `zotero-cli`（位于 `PATH`、`$env:ARS_ZOTERO_CLI` 或 `~/.local/bin/`）MIT 许可只读子命令。
  - **严禁调用 `zotero-cli plugin`**：任何技能文档、脚本或会话均不得触发或引导用户通过 `zotero-cli plugin` 定位/安装 `.xpi`。
  - **严禁制品跨界流转**：**严禁**将包含 AGPL-3.0-or-later 代码的整包 wheel、Python 安装环境或 `.xpi` 插件产物打包、复制、捆绑或转交进本插件仓库、分发包或下游工作流，以此维持 MIT 插件仓库与 AGPL 组件的绝对隔离。

### 3. `ego-literature-download`
- **来源路径**：本机 `<EGO_SKILLS_DIR>/ego-literature-download`（配套桥脚本 `<EGO_SKILLS_DIR>/lit-fetch.mjs`；由 `$env:ARS_EGO_SKILLS_DIR` 指定，Windows 默认 `D:\ego-skills`）
- **许可证**：MIT
- **使用方式与边界**：作为本地文献下载层。插件仓库开发与自动化测试期间 `<EGO_SKILLS_DIR>` 严格保持只读不改；实际科研执行阶段按既定顺序接口与防封闸门衔接调用，不直接改造上游实现。

### 4. `deathcats4/ego-zotero-connector`
- **来源仓库**：`https://github.com/deathcats4/ego-zotero-connector`
- **锁定 Commit SHA**：`fad9008eaa16730c577956d5981c9166ca30dcdb`
- **许可证核验**：已核验上游原始 `LICENSE` 文件为 MIT License（`Copyright (c) 2026 ego-zotero-connector contributors`）。
- **本机隔离部署与验证**：
  - 实际本地隔离路径：`<EGO_SKILLS_DIR>/ego-zotero-connector`
  - 配备独立 Python 3.12 虚拟环境（`<EGO_SKILLS_DIR>/ego-zotero-connector/.venv/`）用于本地 PDF 核验（`scripts/inspect_pdf.py`）。
  - 已于隔离环境离线完成 `unittest` 与 `node --test` 验证，源码不直接复制进插件载体。

### 5. `Imbad0202/academic-research-skills` (`v3.24.5` · M2 已启用)
- **来源仓库**：`https://github.com/Imbad0202/academic-research-skills`
- **原作者**：Cheng-I Wu (`Imbad0202`)，ORCID：`https://orcid.org/0009-0008-9523-0103`
- **学术引用 DOI（Zenodo Concept DOI）**：`10.5281/zenodo.20696614`
- **锁定发布标签与提交**：`v3.24.5`（2026-11-26），Commit SHA：`74453f859a4625954e5d2a7dd30c5d716842d060`
- **版权声明**：`Copyright (c) 2026 Cheng-I Wu`
- **许可证与全文核验**：
  - 许可证：`Creative Commons Attribution-NonCommercial 4.0 International`（`CC-BY-NC 4.0`，`https://creativecommons.org/licenses/by-nc/4.0/`）
  - 上游 `LICENSE` 原文字节长度 `19584`，原始字节 SHA-256：`b3848009d12a173f549ef98d9ee486e64459e8eb5d9f895bff53782b4aa86d7c`（运行同步与随包核验器时强制核对 Git blob 与工作树原始字节一致）。
- **使用方式与强隔离边界**：
  - **非商业限制与免责声明**：仅限个人博士科研**非商业**使用，严禁任何商业用途或商业再分发；上游材料按原样（as-is）提供且**无担保**；本插件仓库与原作者或其雇主之间**无背书**、无官方合作或隶属关系。
  - **物理隔离与不入库边界**：通过 `scripts/upstream_ars_sync.py` 使用 `git sparse-checkout set --no-cone` 精准检出锁清单冻结的 42 个参考文件至 `.upstream/academic-research-skills`（默认本地缓存，支持 `ARS_UPSTREAM_DIR` 覆盖），物理隔离 `academic-pipeline/`、`hooks/`、`scripts/`、`evals/`、`tests/`、`sr-screener/scripts/` 与 `calibration_mode_protocol.md`。`.upstream/` 已由 `.gitignore` 忽略，**绝不提交进主仓 Git**。
  - **载荷零混入边界**：本插件 `plugin/` 仅包含独立编写的 MIT 适配薄桥接与随包只读核验器，**绝不**复制、摘编、翻译或打包任何上游 CC-BY-NC 4.0 原文、模板或脚本；M2 全面关闭上游脚本执行、子代理自动派发与 `ARS_CROSS_MODEL` 外部跨模型传输。

### 6. `deathcats4/scientific-manuscript-editor`（M3 写作工艺与确定性体检参考）
- **来源仓库**：`https://github.com/deathcats4/scientific-manuscript-editor`
- **参考提交 SHA**：`879e6365edf086b09de789612712e3eb582a0799`
- **许可证核验**：已核验上游原始 `LICENSE` 文件为 MIT License（`Copyright (c) 2026 deathcats4`）。
- **本仓库使用方式与边界**：
  - 本插件中的 `plugin/skills/sci-writing-craft/` 及 `plugin/tools/writing_carrier_io.py`、`plugin/tools/writing_fidelity_rules.py`、`plugin/tools/writing_style_check.py` 借鉴其参考文献分轨立标、初稿语体契约、反防御一次定界与机械体检方法论，并严格遵循本仓库单文件 `<= 350` 行、0 第三方依赖、纯离线只读与 OOXML 防爆安全规范独立实现，与第 5 项 `CC-BY-NC 4.0` 上游参考层保持物理与许可证完全隔离。

### 7. `Research Drawing Assistant · 科研绘图助手`（`v0.25.1` · M3 外部协同接入）
- **本地已安装路径**：`~/.gemini/config/plugins/research-drawing-assistant`（支持 `$env:ARS_RDA_PLUGIN_DIR` 覆盖）
- **原作者与品牌署名**：`AI科研葛师兄`（内置 `references/attribution-integrity.md` 署名与欢迎词完整性核验机制）
- **本仓库使用方式与隔离边界**：
  - 本仓库仅通过独立编写的 MIT 薄桥接技能 `plugin/skills/rda-figure-bridge/` 与纯标准库只读工具 `plugin/tools/rda_bridge_probe.py` 实现三路口任务分流、本机就绪只读探测与论文 `MANUSCRIPT-CONTEXT.md` 图表账本审计。
  - **零拷贝与只读保护**：绝不将 `research-drawing-assistant` 的任何代码、子技能文档、内置二进制样例、`mcp_config.json` 或 `.venv` 虚拟环境复制、包装或再分发至 `academic-research-suite`；本仓库开发与自动化测试严禁向该外部插件目录执行任何写入或修改操作。
