---
name: paper-search-cli
description: "调用本地 paper-search.exe 对 25 个学术数据源执行多源文献检索，输出候选论文标题、DOI、作者、年份与引用量，用于 M1 文献调研与下载清单生成。"
---

# 多源文献检索（`paper-search-cli`）

本技能绑定本机 CLI：`C:\Users\Administrator\.local\bin\paper-search.exe`（MIT 许可，无常驻 MCP 占用）。

## 已验证 CLI 子命令与参数

### 1. 查看可用数据源：`sources`

当前已验证支持的 **25 个学术数据源**：

`acm`, `arxiv`, `base`, `biorxiv`, `citeseerx`, `core`, `crossref`, `dblp`, `doaj`, `europepmc`, `google_scholar`, `hal`, `iacr`, `medrxiv`, `openaire`, `openalex`, `openreview`, `pmc`, `pubmed`, `scopus`, `semantic`, `ssrn`, `unpaywall`, `wos`, `zenodo`

```powershell
& 'C:\Users\Administrator\.local\bin\paper-search.exe' sources
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

### 2. 多源检索：`search`

```text
search [-n MAX_RESULTS] [-s SOURCES] [--source-timeout SECONDS] [-y YEAR] [--sort {relevance,citations,date}] <query>
```

关键参数说明：
- `-n MAX_RESULTS`：每个数据源返回的最大条目数（默认 `5`）。
- `-s SOURCES`：逗号分隔的数据源列表，或 `'fastest'` / `'fast'` / `'all'`（默认 `'all'`）。
- `--source-timeout SECONDS`：单数据源超时上限（秒，含 worker 启动开销，保留已完成源的局部结果）。
- `-y YEAR`：年份过滤（用于 Semantic Scholar，如 `'2024'` 或 `'2020-2025'`）。
- `--sort {relevance,citations,date}`：结果排序方式（`relevance` 保持源内顺序，`citations` 按引用降序，`date` 按日期降序）。

## PowerShell 5.1 检索示例

```powershell
# 针对高信噪比来源检索，设置每源最多 10 条与 25 秒超时
& 'C:\Users\Administrator\.local\bin\paper-search.exe' search -n 10 -s 'openalex,crossref,semantic,arxiv,dblp' --source-timeout 25 --sort relevance "physics-informed neural networks"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

> 注：请仅使用 `sources` 输出中实际存在的 25 个源名。

```powershell
# 示例：组合已验证源并按引用排序
& 'C:\Users\Administrator\.local\bin\paper-search.exe' search -n 15 -s 'openalex,crossref,semantic,arxiv' --source-timeout 30 -y '2021-2026' --sort citations "transformer battery state of health"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

## 检索与整理硬约束

1. **禁止仅按日期硬截断多源结果**：多源并发检索中不同数据源的日期字段完整度与权威性不同，严禁在未核对相关性与经典高引文献的情况下仅用 `--sort date` 或粗暴按年份硬截断多源合并结果。
2. **显式记录超时源，严禁将超时误判为零命中**：当某数据源触发 `--source-timeout` 或网络报错未返回时，必须在检索汇总中明确列出「超时/未返回数据源清单」，**绝不可**将其等同于「该数据库无相关文献（0 命中）」。
3. **下游交接格式**：向 `ego-literature-download` 交接下载任务时，每篇候选必须尽量补全 `doi`、**完整 `title`** 与 `publisher` 提示；若只查到标题而无 DOI，须先通过 Crossref / OpenAlex 结果核实唯一 DOI 或官方文章页 URL。
