---
name: zotero-cli
description: "调用本地 zotero-cli 对运行中的 Zotero 10 Desktop 执行本地只读检索、元数据获取、笔记查看、PDF 分页读取与附件磁盘路径查询；强制要求 ZOTERO_LOCAL=true、禁止云端回退与 AGPL 插件调用。"
---

# Zotero 本地只读访问（`zotero-cli`）

本技能绑定本机 `zotero-cli`（仅使用 MIT 许可的**本地只读**子命令；优先从 `PATH` 或 `$env:ARS_ZOTERO_CLI` 调用，默认回退 `"$env:USERPROFILE\.local\bin\zotero-cli.exe"` / `~/.local/bin/zotero-cli`）。

## 强制隔离前提（每条命令必守）

1. **强制本地模式**：所有 PowerShell 5.1 命令执行前**必须显式设置 `$env:ZOTERO_LOCAL = 'true'`**，并建议先清理云端混合变量（如 `$env:ZOTERO_API_KEY = $null`、`$env:ZOTERO_LIBRARY_ID = $null`），防止进入混合或云端模式。
2. **无本地即止损，严禁云端回退**：执行前需确认 Zotero 10 Desktop 已启动且启用 **`设置 -> 高级 -> 允许此计算机上的其他应用程序与 Zotero 通信`**。若本地接口不可用或报错，**立即报错停止**，**严禁**回退到 Zotero Web API 云端检索或提示用户配置云端 Key。
3. **写操作一律外包**：本技能**仅限只读**；任何创建条目、保存 PDF、修改分类等 Zotero 写入需求，**必须路由至 `ego-zotero-connector`**，禁止调用 `zotero-cli` 的 `add`、`edit`、`attach`、`delete`、`notes create/update/delete` 等写子命令。
4. **AGPL-3.0-or-later 红线**：**严禁调用 `zotero-cli plugin`**，且**严禁**打包、复制或转交任何包含 AGPL-3.0-or-later 代码的 `.xpi` 插件文件、整包 wheel 或安装环境。

## 已验证本地只读子命令清单

仅允许使用以下 5 类已验证只读子命令：

- `search [--json] [--mode {items,tag,citekey,advanced,semantic,notes}] [--collection KEY] [--limit N] [--detail {keys_only,summary,full}] [query]`
- `get [--json] {metadata,bibtex,collections,collection-items,children,tags,recent,fulltext}`
- `notes [--json] list`
- `read [--json] [--start-page N --end-page M | --find TEXT] <item_key>`
- `path [--json] <item_key>`

## PowerShell 5.1 只读命令示例

> 注意：每组命令均必须显式设置 `$env:ZOTERO_LOCAL = 'true'` 并避开云端变量；遵循 PowerShell 5.1 规范，使用 `;` 分隔语句并检查 `$LASTEXITCODE`。为避免在 Windows 上误命中 `.bat`/`.cmd` 或工作目录同名文件，先按以下方式校验并解析绝对路径 `$zotCli`（macOS/Linux 使用 `zotero-cli` 绝对路径）：
> ```powershell
> $zotCli = if ($env:ARS_ZOTERO_CLI) { $env:ARS_ZOTERO_CLI } else { (Get-Command 'zotero-cli.exe' -CommandType Application -ErrorAction SilentlyContinue).Source }
> if (-not $zotCli) { $zotCli = Join-Path $env:USERPROFILE '.local\bin\zotero-cli.exe' }
> if (-not (($zotCli -match '^[A-Za-z]:[\\/]') -and $zotCli.EndsWith('.exe', [System.StringComparison]::OrdinalIgnoreCase) -and (Test-Path -LiteralPath $zotCli -PathType Leaf))) { throw "Invalid zotero-cli.exe path: $zotCli" }
> ```

### 1. 查重检索与分类浏览

```powershell
$env:ZOTERO_LOCAL = 'true'
$env:ZOTERO_API_KEY = $null
& $zotCli search --json --mode items --limit 20 --detail summary "physics-informed neural network"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$env:ZOTERO_LOCAL = 'true'
& $zotCli get --json collections
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

### 2. 读取题录详情、子附件与最近条目

```powershell
$env:ZOTERO_LOCAL = 'true'
$env:ZOTERO_API_KEY = $null
& $zotCli get --json metadata ITEM_KEY
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$env:ZOTERO_LOCAL = 'true'
& $zotCli get --json children ITEM_KEY
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$env:ZOTERO_LOCAL = 'true'
& $zotCli get --json collection-items COLLECTION_KEY --limit 20
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

### 3. 只读笔记、分页读文与附件磁盘路径

```powershell
$env:ZOTERO_LOCAL = 'true'
$env:ZOTERO_API_KEY = $null
& $zotCli notes --json list --item-key ITEM_KEY
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$env:ZOTERO_LOCAL = 'true'
& $zotCli read --json --start-page 1 --end-page 3 ATTACHMENT_OR_ITEM_KEY
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$env:ZOTERO_LOCAL = 'true'
& $zotCli read --json --find "ablation" ATTACHMENT_OR_ITEM_KEY
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$env:ZOTERO_LOCAL = 'true'
& $zotCli path --json ATTACHMENT_KEY
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

## 本地失败止损规程

当任意命令返回非零 `$LASTEXITCODE` 或提示本地服务未响应时：
1. **立即中止**后续 `zotero-cli` 调用，不得尝试去掉 `ZOTERO_LOCAL` 或读取云端。
2. 提示用户检查：Zotero 10 Desktop 是否已打开、本地通信开关是否勾选、环回地址 `127.0.0.1` 是否绕过了本地代理。
