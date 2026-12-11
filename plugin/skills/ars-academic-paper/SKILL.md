---
name: ars-academic-paper
description: "受控 MIT 薄桥接技能（M2）：基于上游学术写作方法论只读参考，提供论文规划、大纲、成文、审修辅导、逐条回复审计、格式转换指南与审慎引用建议，并严禁自动联网引文核验、上游脚本执行与跨模型传输。"
---

# 学术论文撰写与修稿辅助（`ars-academic-paper`）

本技能为 `Academic Research Suite`（M2）受控单阶段桥接技能，面向用户已准备好的研究素材与手稿提供结构化写作、修改辅导与透明度披露支持。

## 1. 定位与允许模式白名单

本技能严格限定在以下 **11 种白名单模式**内运行：

| 模式标识 | 适用场景与受控产出 |
| --- | --- |
| `plan` | 制定论文结构规划、核心论点主线、图表与证据配置清单 |
| `outline-only` | 仅输出章节级/段落级写作大纲与各节论证要点，不展开全文撰写 |
| `full` | 基于用户提供的实验结果、数据与素材起草完整论文各节草稿（不虚构数据与引文） |
| `revision-coach` | 围绕审稿意见逐条拆解修改策略与作者检查清单，由用户主导改动决策 |
| `revision` | 根据用户确认的修改方案执行对应段落重写与修订跟踪说明 |
| `rebuttal-audit` | 审查审稿意见回复信（Response Letter）的回应完整性、礼貌度与证据对齐度 |
| `abstract-only` | 聚焦标题与结构化摘要（背景、方法、关键发现、意义）的凝练与打磨 |
| `lit-review` | 基于用户提供的已核实文献资料撰写相关工作（Related Work）或综述章节 |
| `format-convert` | **纯文本格式转换指南**：提供 Markdown/LaTeX/目标期刊结构转换操作步骤与纯文本重排，不运行外部脚本 |
| `disclosure` | 协助起草研究贡献、AI 辅助披露、伦理与利益冲突等规范声明段落 |
| `citation-check-advisory` | **审慎引用建议**：基于用户给定稿件**仅输出**引用问题清单、上下文匹配疑点与人工复核提示，**严禁联网自动核查、绝不在本模式内直接修改或重写稿件，亦严禁打“复核通过”标记**；若用户确认需要修改稿件，必须显式切换至 `revision` 模式后再执行 |

## 2. 运行前强核验（强制步骤）

在读取任何上游参考文档前，必须先执行随包离线核验命令（Windows PowerShell 5.1，禁止使用 `&&` 或 `||`）：

```powershell
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\upstream_ars_verify.py" --skill ars-academic-paper --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

- `<PLUGIN_ROOT>` 为当前已安装插件根目录（可通过当前 `SKILL.md` 路径向上两级解析），**严禁**相对当前工作目录拼接 `.upstream/`。
- **只读最小权限规则**：仅允许以只读方式打开输出 JSON 中 `readable_files` 返回的绝对路径文件作为写作规范与结构模板参考，严禁读取清单外的任何目录或脚本文件。
- **失败即停规则**：若返回非零退出码（`2` 为 `NOT_CONFIGURED` / `NOT_SYNCED`，`3` 为 `UNSAFE_PATH`，`4` 为 `INTEGRITY_FAILED`），必须**立即停止执行**，并将 JSON 中的 `remediation` 原样转告用户。

## 3. 数据处理归属与禁用红线

- **数据处理归属**：须如实告知用户，本次输入的稿件、大纲与审稿意见**仅由当前 AGY 模型处理**，不会向任何外部跨模型服务静默传输。
- **全局禁用项（M2 硬约束）**：
  - 严禁使用 `ARS_CROSS_MODEL` 或任何外部跨模型接口传输数据；
  - 严禁启用 `academic-pipeline`（M2 显式排除，留待 M3）；
  - 严禁执行上游任何 Python / JavaScript / shell 脚本；
  - 严禁触发上游多代理团队提示词、上游流水线合约提示词或上游子代理自动派发，亦不得依赖上游路由标记块或上游插件根目录环境变量。
- **本技能专属禁用项**：
  - 严禁启用 `auto-citation-verification` 与 `auto-draft-rewrite-without-consent`；
  - 严禁执行 M3 双层引文核验；
  - 严禁运行任何上游 Python 补丁或校验脚本；
  - `citation-check-advisory` 模式下**仅输出**引用问题清单与人工复核提示，严禁联网自动检索校验、**绝不在该模式内直接修改或重写稿件**（哪怕用户同意修改，也必须显式切换至 `revision` 模式后再执行），严禁签发“引文已核验通过”标签。

## 4. 标准 M1 交接停止点

凡写作过程需要补查真实参考文献、下载论文 PDF、MinerU 解析全文或查询/写入本地 Zotero，**一律立即暂停**并输出以下标准交接块，绝不自动串联：

```text
[M1 交接请求 — 已暂停，等待您确认]
- 目标 M1 技能 / 工具：<paper-search-cli | ego-literature-download | tools/mineru_cloud.py | zotero-cli | ego-zotero-connector>
- 待执行动作与理由：<简述单步动作>
- 须遵守的 M1 硬门禁：<对应门禁条款：双字段验真 / MinerU 上传单独确认 / Zotero 本地读写隔离 / AGPL 隔离>
- 下一步：请确认是否执行上述 M1 步骤；完成后再由您指示继续当前 M2 任务。
```

**M1 交接与门禁强制执行条款**：
1. **交接确认不替代上传确认**：用户回复确认上述交接块，仅表示同意切换至对应单步 M1 动作，**绝不等同于** MinerU 云端上传确认。
2. **强制加载完整 M1 四条硬门禁**：进入任何 M1 动作前，必须先加载并严格执行 `research-workflow` 中的完整 M1 四条硬门禁——包括：PDF 下载后必须保持 `D:\ego-skills` 严格只读并独立运行 `verify_pdf.py` 复核同时满足 `doi_match == true` 且 `title_match == true` 双字段（单字段命中一律视作 `unverified` 并停下等待人工核验，无 DOI 论文须完成 `title_match == true`、题录人工视觉核对及用户明确确认）；每次调用 `tools/mineru_cloud.py` 上传 MinerU 云端前必须单独再次获得用户明确确认；Zotero 严格本地读写分离（`zotero-cli` 仅在 `$env:ZOTERO_LOCAL = 'true'` 且清除云端环境变量下执行只读查询，写入一律经由 `ego-zotero-connector` 对接本机 Zotero 10 Desktop，严禁回退云端 API）；严格遵守 AGPL-3.0-or-later 隔离（严禁调用 `zotero-cli plugin` 或打包/转交 AGPL 产物）。
3. **单步收口后回交用户**：该 M1 单步操作完成后，必须停下并等待用户明确指示，再继续当前 M2 任务，严禁自动串联回流或越步执行。

## 5. M3 暂未启用边界声明

M2 阶段**不支持**四阶段无人值守自动编排、自动化结构化精读批处理与双层引文核验闸门，**不启用 `academic-pipeline`**。

## 6. 参考文档与非商业署名指引

- 完整模式对照表、上游只读文件清单与合规署名详见 [modes-and-attribution.md](references/modes-and-attribution.md)。
- 本技能涉及的只读参考材料源自 `https://github.com/Imbad0202/academic-research-skills`（`v3.24.5`，提交 `74453f859a4625954e5d2a7dd30c5d716842d060`，`Copyright (c) 2026 Cheng-I Wu`），遵循 `CC-BY-NC 4.0`（`https://creativecommons.org/licenses/by-nc/4.0/`），仅限个人科研非商业使用；上游材料按原样（as-is）提供且无担保，亦无背书。本文件为独立编写的 MIT 适配桥接说明，未复制上游原文。
