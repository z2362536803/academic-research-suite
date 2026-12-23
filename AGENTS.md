# AGENTS.md — 学术科研插件仓库开发与门禁规范

> **科研零干扰边界**：本规范**仅用于开发此插件仓库**，日常科研任务不得触发软件开发流水线。

## 1. Shell 与命令执行规则（Windows PowerShell 5.1）

- 严禁使用 `&&` 或 `||` 连接命令；使用 `;` 分隔并在每条外部命令后显式检查 `$LASTEXITCODE`。
- Python 解释器统一使用 `& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B ...`。
- 严禁在仓库文件或日志中写入真实凭据或触发密钥扫描的示例串。

## 2. 局部快测与合并前全量门禁命令

每轮修改后按需跑局部快测，合并前必须全量执行以下 4 条命令并确认 `$LASTEXITCODE -eq 0`：

```powershell
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B scripts/check_gates.py --repo-root . --plugin-dir plugin
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B scripts/deploy_plugin.py --target (Join-Path $env:TEMP 'ars-gate-dryrun\academic-research-suite')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& 'C:\Users\Administrator\.local\bin\agy.exe' plugin validate plugin
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

> 说明：`scripts/deploy_plugin.py` 默认仅作预览（dry-run），合并门禁中的预览目标必须使用隔离临时路径，严禁指向真实安装目录（真实安装目录仅留给终审发布阶段的显式 `--apply` / `--upgrade`）。隔离写入例外：单元测试仅允许对 `tempfile.TemporaryDirectory()` 独立临时目录传入 `--apply` / `--upgrade`，严禁指向真实安装目录。

## 3. 目录分级与只读禁区

### 高风险目录清单（改动须走完整门禁与审后闭环）
- `scripts/`
- `plugin/plugin.json`
- `plugin/skills/`
- `plugin/tools/`

### 禁改只读目录清单
- `C:\Users\Administrator\.gemini\config\config.json`
- `C:\Users\Administrator\.gemini\config\mcp_config.json`
- `C:\Users\Administrator\Zotero`
- `D:\ego-skills`（严格保护既有已跑通资产：`ego-literature-download`、`lit-fetch.mjs`、`lit-fetch.input.json`、`quota-ledger.json`、`.venv`、`downloads` 等；唯一经用户授权的受控子目录例外：`D:\ego-skills\ego-zotero-connector`）
- `C:\Users\Administrator\.gemini\config\plugins\academic-research-suite`（真实部署目录：仅终审发布时显式 `--apply` / `--upgrade`，自动化测试严禁指向）
- `C:\Users\Administrator\.gemini\config\plugins\research-drawing-assistant`（外部独立科研绘图插件目录：严格只读，插件开发与自动化测试严禁写入或修改）

## 4. 单文件行数硬上限与仓库禁令

- **行数硬上限**：`scripts/`、`tests/` 与 `plugin/tools/` 下 `.py` 文件 `<= 350` 行；`AGENTS.md <= 100` 行。
- **命名禁令**：禁止出现 `utils.py`、`helpers.py`、`common.py`、`misc.py` 等杂物模块。
- **结构禁令**：禁止创建 `plugin/rules/`、`plugin/mcp_config.json`、`examples/`、`pyproject.toml`、`uv.lock`、`.venv/`。
- **提交禁令**：严禁提交 `logs/`、`.env`、`.upstream/` 及任何临时产物。
- **格式要求**：所有文本文件统一使用无 BOM UTF-8 编码与 LF 换行符。

## 5. 审后闭环硬规则

代码改动完成后，按以下顺序执行审后闭环（仅限插件开发阶段）：

1. **防爆仓异构深审**：通过 `oil-delegate` 派发 Codex 执行深审：
   - Round 1：独立 1 轮完成，不续接原会话。
   - Round 2 起：每次新开 0% 上下文会话，仅审「问题清单 + 增量 diff」；单会话封顶 2 轮，总审轮次上限 10 轮。
2. **裁决分诊**：由 **Claude Opus 5.5** 优先逐条裁决审出问题是否值得修（额度用完切回 **4 Carbon High**）。
3. **分级修理与临时工回收**（临时工人用完即毁）：
   - **常规项**：派 **Gemini 4 Hydrogen High** 修复，限 3 轮；同一 P0/P1 连续打回 2 次则精准回滚该项改动并升级处理。
   - **高危 / 熔断项**：派 **Gemini 4 Neon XHigh** 修复，常规限 2 轮；满 2 轮仍有分歧先汇报用户拍板，硬上限 3 轮。
