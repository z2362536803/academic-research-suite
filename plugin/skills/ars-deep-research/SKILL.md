---
name: ars-deep-research
description: "受控 MIT 薄桥接技能（M3）：基于上游方法论只读参考，提供苏格拉底式选题剖析、文献综述综合、三向扫描与审慎核查建议，接线结构化精读卡片清单/校验/矩阵工具（reading_cards.py），并强制执行运行前核验、跨模型禁用与 M1 人工确认交接。"
---

# 深度科研综合与文献剖析（`ars-deep-research`）

本技能为 `Academic Research Suite`（M3）受控单阶段桥接技能，独立定义研究对话与综合分析流程，仅在运行前核验通过后按只读方式参考上游方法论文档。

## 1. 定位与允许模式白名单

本技能聚焦于**用户已提供材料**或**研究问题构思阶段**的深度分析，仅允许以下 **7 种白名单模式**：

| 模式标识 | 适用场景与受控产出 |
| --- | --- |
| `socratic` | 通过结构化追问澄清研究问题、边界条件、核心假设与可行性 |
| `quick` | 针对给定主题或材料生成快速研究脉络概览与关键问题清单 |
| `lit-review` | 基于用户提供的文献题录、摘要或已解析文本生成主题综合与文献矩阵 |
| `three-way-scan` | 从概念框架、实证方法与证据局限三个维度对比分析给定研究文本 |
| `review` | 对已有研究计划或综述草稿执行结构完整性与论证逻辑复盘 |
| `full` | 综合多轮追问、文献矩阵与论证梳理形成完整研究简报（仅基于现有输入） |
| `fact-check-advisory` | **仅基于用户提供材料**输出主张与证据缺口清单及人工复核项；无明确来源的主张一律标注“待核”，**严禁自动搜证、自动改稿或打“已核验通过”标签** |

## 2. 运行前强核验（强制步骤）

在读取任何上游方法论或模板参考前，必须先执行随包离线核验命令（Windows PowerShell 5.1 禁止使用 `&&` 或 `||`；macOS/Linux 使用 `python3.12 -I -B "<PLUGIN_ROOT>/tools/upstream_ars_verify.py" --skill ars-deep-research --json`）：

```powershell
python -I -B "<PLUGIN_ROOT>\tools\upstream_ars_verify.py" --skill ars-deep-research --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

- `<PLUGIN_ROOT>` 为当前已安装插件根目录（可通过当前 `SKILL.md` 路径向上两级解析），**严禁**相对当前工作目录拼接 `.upstream/`。
- **只读最小权限规则**：仅允许以只读方式打开输出 JSON 中 `readable_files` 返回的绝对路径文件作为方法论与质量框架参考，不得读取清单外的任何上游文件。
- **失败即停规则**：若返回非零退出码（`2` 为 `NOT_CONFIGURED` / `NOT_SYNCED`，`3` 为 `UNSAFE_PATH`，`4` 为 `INTEGRITY_FAILED`），必须**立即停止执行**，并将 JSON 中的 `remediation` 提示原样转告用户，不得降级跳过核验。

## 3. 数据处理归属与禁用红线

- **数据处理归属**：须如实告知用户，本次输入的文本材料**仅在当前 AGY 环境内处理：默认由当前会话模型处理；若用户主动启用 `/swarm` 或明确同意，分片精读卡片由同一 AGY 环境内用户选定的工作模型处理，并在文末附录如实注明实际参与的模型；绝不向任何外部跨模型服务（含 `ARS_CROSS_MODEL`）静默传输**。
- **全局禁用项（M2 硬约束）**：
  - 严禁使用 `ARS_CROSS_MODEL` 或任何外部跨模型接口传输数据；
  - 严禁启用 `academic-pipeline`（M2 显式排除，留待 M3）；
  - 严禁执行上游任何 Python / JavaScript / shell 脚本；
  - 严禁触发上游多代理团队提示词、上游流水线合约提示词或自动派发外部子代理，亦不得依赖上游路由标记块或上游插件根目录环境变量。
- **本技能专属禁用项**：
  - 严禁启用 `systematic-review-auto-search` 与 `cross-model-verification`；
  - 严禁在当前技能内自动执行跨库检索、PDF 下载或调用 `/ars-mark-read`；
  - `fact-check-advisory` 模式下严禁联网自动搜证、自动改写原稿或签发任何“已核验通过”结论。

## 4. 标准 M1 交接停止点

凡研究过程需要文献检索、PDF 下载、MinerU 云端解析或 Zotero 本地读写，**一律立即暂停**并输出以下标准交接块，绝不自动串联执行：

```text
[M1 交接请求 — 已暂停，等待您确认]
- 目标 M1 技能 / 工具：<paper-search-cli | ego-literature-download | tools/mineru_cloud.py | zotero-cli | ego-zotero-connector>
- 待执行动作与理由：<简述单步动作>
- 须遵守的 M1 硬门禁：<对应门禁条款：双字段验真 / MinerU 上传单独确认 / Zotero 本地读写隔离 / AGPL 隔离>
- 下一步：请确认是否执行上述 M1 步骤；完成后再由您指示继续当前 M2 任务。
```

**M1 交接与门禁强制执行条款**：
1. **交接确认不替代上传确认**：用户回复确认上述交接块，仅表示同意切换至对应单步 M1 动作，**绝不等同于** MinerU 云端上传确认。
2. **强制加载完整 M1 四条硬门禁**：进入任何 M1 动作前，必须先加载并严格执行 `research-workflow` 中的完整 M1 四条硬门禁——包括：PDF 下载后必须保持 `<EGO_SKILLS_DIR>` 严格只读并独立运行 `verify_pdf.py` 复核同时满足 `doi_match == true` 且 `title_match == true` 双字段（单字段命中一律视作 `unverified` 并停下等待人工核验，无 DOI 论文须完成 `title_match == true`、题录人工视觉核对及用户明确确认）；每次调用 `tools/mineru_cloud.py` 上传 MinerU 云端前必须单独再次获得用户明确确认；Zotero 严格本地读写分离（`zotero-cli` 仅在 `$env:ZOTERO_LOCAL = 'true'` 且清除云端环境变量下执行只读查询，写入一律经由 `ego-zotero-connector` 对接本机 Zotero 10 Desktop，严禁回退云端 API）；严格遵守 AGPL-3.0-or-later 隔离（严禁调用 `zotero-cli plugin` 或打包/转交 AGPL 产物）。
3. **单步收口后回交用户**：该 M1 单步操作完成后，必须停下并等待用户明确指示，再继续当前 M2 任务，严禁自动串联回流或越步执行。

## 5. 多篇全文精读控上下文与直白输出约定

为避免单会话硬读多篇全文导致上下文爆炸，以及正文堆砌流程官话影响科研摸底效率，执行 `lit-review`、`quick`、`full` 时须遵守以下实操约定（细则见 [reading-and-report-guide.md](references/reading-and-report-guide.md)）：

1. **分片精读卡片化与工具接线（`>= 5` 篇 `full.md` 或超 20 万字符触发；经由 `<PLUGIN_ROOT>\tools\reading_cards.py` 确定性校验，仍由用户主动开启并由主会话逐卡验收）**：
   - **严禁**在单个主会话中逐篇全量读入全部 `full.md`；必须通过 `<PLUGIN_ROOT>\tools\reading_cards.py` 的三个子命令闭环管理（PowerShell 5.1）：
     - `init-manifest`：多篇 `full.md` 精读开始前，固化 `cards/_manifest.json` 与 `cards/_manifest.md`（可用 `--scaffold` 生成标准 11 字段卡片骨架），锁定本次纳入论文编号与精确卡片路径；
     - `audit`：抽卡完成后强制校验 `_manifest.json` 登记卡片 1:1 齐全、必填 11 字段非空非占位符、卡片 `paper_id` 一致及分组篇数之和等于总篇数；汇总成文阶段**仅按清单精确路径读取卡片**，**严禁按 `cards/*.md` 通配符混读旧卡**；
     - `matrix`：汇总成文前自动运行严格 `audit` 门禁，通过后生成干净的 Markdown 文献对比矩阵（`--out-md`）与防公式注入 CSV（`--out-csv`）。
   - 若用户主动启用 `/swarm` 或明确同意派发同一 AGY 环境内的工作代理（严禁自动派发，仅在用户主动启用或明确同意后派发），按每组 **5–7 篇**分片交给用户选定的轻量工作模型并行写卡片，经 `audit` 与主会话逐卡验收后立即回收工人，并在文末附录如实注明实际参与的模型；全部处理严格留在当前 AGY 环境内，绝不触发上游多代理提示词、自动派发外部子代理或 `ARS_CROSS_MODEL` 跨模型传输。
2. **默认直白可读，过程与合规台账后置附录**：
   - 除非用户明确要求期刊投稿体例或完整评审框架，正文默认先用 3–5 句话概括现状，再按**谁干了什么、用了什么方法、取得什么定量效果、哪里不好使**直白展开，末尾给落地切入点、避坑提醒与未获全文留档（严禁将 `unverified`/`missing` 混入正文实证）。
   - 数据处理归属（含实际参与的模型）、CC-BY-NC 4.0 上游署名、检索与筛选漏斗统计统一置于**文末附录**（或独立过程台账）；落盘前自检分类篇数加总一致，严禁正文残留算术自纠草稿句。

## 6. M3 能力与禁用边界声明

M3 阶段已启用结构化精读卡片清单/校验/矩阵工具（`<PLUGIN_ROOT>\tools\reading_cards.py`）、双层只读引文核验（`tools/citation_gate.py`）与受控异构交叉审稿（`ars-paper-reviewer` 的 `cross-review` 模式）；**全自动无人值守 `academic-pipeline` 继续禁用**。所有跨阶段衔接均须由用户逐步确认。

## 7. 参考文档与非商业署名指引

- 完整模式对照表、上游只读文件清单与合规署名详见 [modes-and-attribution.md](references/modes-and-attribution.md)；多篇全文分片抽卡片与直白报告体例详见 [reading-and-report-guide.md](references/reading-and-report-guide.md)。
- 本技能涉及的只读参考材料源自 `https://github.com/Imbad0202/academic-research-skills`（`v3.24.5`，提交 `74453f859a4625954e5d2a7dd30c5d716842d060`，`Copyright (c) 2026 Cheng-I Wu`），遵循 `CC-BY-NC 4.0`（`https://creativecommons.org/licenses/by-nc/4.0/`），仅限个人科研非商业使用；上游材料按原样（as-is）提供且无担保，亦无背书。本文件为独立编写的 MIT 适配桥接说明，未复制上游原文。
