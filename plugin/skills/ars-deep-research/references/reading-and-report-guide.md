# 多篇全文精读控上下文与直白报告输出规范（MIT 独立适配）

本文件为 `Academic Research Suite`（`v0.4.0` / M3）独立编写的 **MIT** 实操参考规范，旨在解决多篇 `full.md` 精读时的上下文膨胀、卡片漏篇/算术漂移与报告“流程官话过重”问题，不复制任何上游 `CC-BY-NC 4.0` 原文，亦不突破受控单阶段边界。

## 1. 多篇 `full.md` 分片抽卡片与省上下文规程

当待精读的已解析 `full.md` 达到 **5 篇及以上**（或累计超过 **20 万字符**）时，必须按以下两段式执行，**严禁在单个主会话内连续 `read_file` 塞入全部全文**：

### 1.1 第一段：用 `reading_cards.py init-manifest` 固化本次纳入清单并抽卡
- **先运行 `init-manifest` 固化`本次纳入清单`**：每轮精读开始前，准备本轮纳入论文元数据 JSON（`papers.json`，含 `paper_id`、`title`、`group` 等），在当前调研工作区调用 `<PLUGIN_ROOT>\tools\reading_cards.py` 生成受控清单 `_manifest.json` 与可读版 `_manifest.md`（位于 `cards/` 或独立子目录 `cards/<run-id>/`，避免跨轮复用工作区时混入旧轮次卡片）：
  ```powershell
  & 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\reading_cards.py" init-manifest --input "<papers.json 路径>" --cards-dir "<cards 目录>" --scaffold --json
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  ```
- 按本次纳入清单为每篇论文生成/补全结构化精读卡片（推荐 **1–2 KB**，上限校验默认 6144 字节），卡片采用 `- <key>: <value>` 元数据行，固定包含 `reading_cards.py` 强制校验的 **11 个必填字段**（同时覆盖 6 项核心科研信息）：
  1. **基础题录与分组**：`paper_id`、`group`、`authors`、`year`、`venue`（另可选 `doi`、`title`、`source_md`）；
  2. **真值与对象**：`target_object`（场景/土质/设备频段）、`ground_truth`（是否有钻孔/开挖/实测真值）；
  3. **用了什么方法**：`method_or_sensor`（关键硬件配置、算法路线或联合方案）；
  4. **取得什么定量效果**：`quantitative_result`（核心实测指标、探深、误差、精度或对照差距，保留原单位与数值）；
  5. **哪里不好使（局限与坑）**：`limitation`（衰减盲区、边界条件、纯仿真缺实测或工程限制）；
  6. **关键出处锚点**：`evidence_anchor`（核心数据对应的论文章节、图号或表号，便于后续定向复查）。
- **分片提炼与成本控制**：
  - 若当前会话已由用户主动启用 `/swarm` 或明确同意派发同一 AGY 环境内的工作代理（严禁自动派发，仅在用户主动启用或明确同意后派发），按每组 **5–7 篇**将 `full.md` 路径与清单中对应的精确卡片路径分片交给用户选定的轻量工作模型并行写卡，经主会话逐卡验收后立即回收临时工人，并在文末附录如实注明实际参与的模型；
  - 严禁使用上游多代理团队提示词、自动派发外部子代理或调用 `ARS_CROSS_MODEL` 外部跨模型服务，全部阅读与提炼严格留在当前 AGY 环境内完成。

### 1.2 第二段：用 `audit` 强校验并用 `matrix` 生成矩阵后汇总成文
- **抽卡后强制运行 `audit`**：校验 `_manifest.json` 登记卡片 1:1 存在、11 个必填字段非空非占位符、卡片 `paper_id` 一致及分组篇数之和等于总篇数（工具严格只按 `_manifest.json` 登记路径读取，**严禁按 `cards/*.md` 通配符扫描读取**）：
  ```powershell
  & 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\reading_cards.py" audit --manifest "<cards/_manifest.json 路径>" --json
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  ```
- **汇总前运行 `matrix` 自动出表**：`matrix` 会先执行严格 `audit` 门禁（不通过则拒绝出表），再输出干净的 Markdown 文献对比矩阵与防公式注入 CSV：
  ```powershell
  & 'C:\Users\Administrator\.local\bin\python3.12.exe' -I -B "<PLUGIN_ROOT>\tools\reading_cards.py" matrix --manifest "<cards/_manifest.json 路径>" --out-md "<cards/matrix.md>" --out-csv "<cards/matrix.csv>" --json
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  ```
- 综合撰写综述或选题简报时，汇总阶段主会话**仅基于 `matrix` 产物与本次纳入清单精确读取卡片路径**，核对实际读取卡片数与本次纳入篇数 **1:1 匹配**；仅在核对个别关键争议数值时才定向回读单篇 `full.md` 局部片段；
- 若前序检索/下载/卡片阶段已使当前会话上下文偏大（如超过 15 万 Token），建议先提示用户使用 `/compact` 或新开会话仅基于本次纳入清单、矩阵产物与对应卡片汇总成文，避免高上下文状态切换高配模型造成额度浪费。

---

## 2. 默认“直白精读体”与过程台账分离规范

在 `lit-review`、`quick`、`full` 模式下，除非用户明确指定按投稿期刊体例或完整论证审计格式撰写，否则默认遵循以下可读性优先结构：

1. **开篇先给「3–5 句话看清现状」**：直接点出该方向最关键的物理边界、主流做法、最新突破与卡脖子瓶颈，不在正文开篇堆砌大段合规声明、检索漏斗或方法论术语。
2. **正文按场景/路线直白展开**：
   - 逐篇或按主题分组呈现，每篇默认用平实直白的语言讲清四件事：**谁干了什么 → 用了什么方法 → 取得什么定量效果 → 哪里不好使**；
   - 不滥用空泛修饰语，不强行套用 Toulmin / FINER / 证据等级（Level I–VI）等评审框架术语（仅当用户明确要求开题论证审查或系统综述质量评分时启用）。
3. **结尾给落地建议与未获全文留档**：
   - 给出 2–3 条具体可切入的研究方向与实操避坑提醒；
   - 单独列一节记录本次 `unverified` / `missing` 的关键参考（注明原因与补获建议），**严禁把未读全文的文献混入正文实证结论**。
4. **过程与合规台账后置附录（或独立文件）**：
   - 将数据处理归属声明（含实际参与的模型）、CC-BY-NC 4.0 上游署名、检索词、初筛漏斗统计等必要合规与过程信息统一放进**文末附录**（或单独的 `00_process_audit.md`），做到既 100% 满足合规审计、又不打断读者阅读体验。
5. **落盘前数字一致性自检**：
   - 最终交付前核对正文各分组篇数之和是否等于总篇数（如实测篇数 + 综述篇数 = 已解析总数），确认关键数值与卡片一致，**严禁在正文中残留纠错过程或自言自语备注**。
