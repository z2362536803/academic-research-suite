---
name: ars-paper-reviewer
description: "受控 MIT 薄桥接技能（M2）：基于上游同行评审标准只读参考，提供快速审稿、方法学专项审稿、纯提示词多视角审稿、复审与引导式审稿，并全面禁用 calibration 跨模型校准与评审验证脚本。"
---

# 同行评审与手稿预审（`ars-paper-reviewer`）

本技能为 `Academic Research Suite`（M2）受控单阶段桥接技能，针对用户提供的手稿或修稿材料提供建设性、可定位的模拟同行评审与复审支持。

## 1. 定位与允许模式白名单

本技能严格限定在以下 **5 种白名单模式**内运行：

| 模式标识 | 适用场景与受控产出 |
| --- | --- |
| `quick` | 快速体检式审稿，聚焦重大逻辑漏洞、结构短板与高优先级修改建议 |
| `methodology-focus` | 专项审查研究设计、识别策略、统计报告规范、偏差风险与可复现性 |
| `full` | **纯提示词多视角审稿**：从理论贡献、方法严谨性、实证与表达等维度输出完整评审意见，**不运行任何脚本或外部索引核查** |
| `re-review` | 对照上一轮审稿意见、修稿说明与新版手稿核查各条意见的落实程度 |
| `guided` | 引导式交互审稿，按用户指定的目标期刊定位、审稿侧重点或章节逐段深度点评 |

## 2. 运行前强核验（强制步骤）

在读取任何上游评审标准参考前，必须先执行随包离线核验命令（Windows PowerShell 5.1，禁止使用 `&&` 或 `||`）：

```powershell
& 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\upstream_ars_verify.py" --skill ars-paper-reviewer --json
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
```

- `<PLUGIN_ROOT>` 为当前已安装插件根目录（可通过当前 `SKILL.md` 路径向上两级解析），**严禁**相对当前工作目录拼接 `.upstream/`。
- **只读最小权限规则**：仅允许以只读方式打开输出 JSON 中 `readable_files` 返回的绝对路径文件作为评审维度与统计报告标准参考，严禁读取清单外的任何目录（如 `calibration_mode_protocol.md`）或脚本。
- **失败即停规则**：若返回非零退出码（`2` 为 `NOT_CONFIGURED` / `NOT_SYNCED`，`3` 为 `UNSAFE_PATH`，`4` 为 `INTEGRITY_FAILED`），必须**立即停止执行**，并将 JSON 中的 `remediation` 原样转告用户。

## 3. 数据处理归属与禁用红线

- **数据处理归属**：须如实告知用户，本次输入的待审稿件与回复信**仅由当前 AGY 模型处理**，不会向任何外部跨模型服务静默传输。
- **全局禁用项（M2 硬约束）**：
  - 严禁使用 `ARS_CROSS_MODEL` 或任何外部跨模型接口传输数据；
  - 严禁启用 `academic-pipeline`（M2 显式排除，留待 M3）；
  - 严禁执行上游任何 Python / JavaScript / shell 脚本；
  - 严禁触发上游多代理团队提示词、上游流水线合约提示词或上游子代理自动派发，亦不得依赖上游路由标记块或上游插件根目录环境变量。
- **本技能专属禁用项**：
  - 严禁启用 `calibration`（其两档模式均启用跨模型传输，M2 全面禁用）；
  - 严禁启用 `cross-model-reviewer` 与 `panel-script-verification`；
  - 严禁运行 `verify_panel_recommendations.py` 或调用 `/ars-review`。

## 4. 标准 M1 交接停止点

凡审稿过程需要检索相关文献对照、下载参考文献 PDF、MinerU 解析全文或进行 Zotero 本地读写（`zotero-cli` 只读查询与 `ego-zotero-connector` 本地入库），**一律立即暂停**并输出以下标准交接块，绝不自动串联：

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
