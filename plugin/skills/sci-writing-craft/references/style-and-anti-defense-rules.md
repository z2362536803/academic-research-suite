# 实刊语体规范、学术表达保护与反防御性写作细则

本参考文档是 `sci-writing-craft` 执行正文起草、改稿润色、中英互译与文风扫描时的必读核心规范。全程以**正向结构化指令**指导句法与段落组织，避免堆砌负向禁令触发「大象效应」或在长对话上下文压缩中丢失否定词而导致语义反转。

## 1. Gemini 4 与 GPT 原生脾性差异及协同控制策略

| 维度 | Gemini 4 系列典型特征 | GPT 系列典型特征 | 针对性协同与纠偏策略 |
| --- | --- | --- | --- |
| **初稿体例倾向** | 极爱「做加法」：篇幅偏满，易冒出戏剧化拔高词、单段密集圆括号塞数据、长破折号 `—`、代码反引号与报告体加粗列表 | 外表稳健克制、字数精炼，极少浮夸形容词，初看接近成熟学者语态 | GPT 适合精读文献核查对照实验与搭建紧凑骨架；Gemini 4 适合深度展开多尺度机理与多轮闭环精修 |
| **防御性拆台形态** | **显性型「安全词逃避 + 末尾局限墙」**：长任务爱用 `is consistent with` 替代物理/统计因果推理；常在 Discussion 末尾自发另起 `First...Second...Third` 自贬专节 | **隐蔽型「节尾碎步刹车」**：追求 1:1 数学完备证明，习惯在每小节最后 2 句补「仍属推断 / 不能确立因果」，提醒后仍易反复找补 | 对 GPT 重点检查并裁撤每小节最后 2 句冗余免责尾句；对 Gemini 4 明确收掉局限墙并靠 `writing_style_check.py` 硬性压平括号与破折号 |
| **引用把控与改稿听话度** | 多轮改稿听话度极高（1–2 轮即可按行列号收干净且跨章术语口径稳定），但对跨文献深层机理连接偏浅、引用核对偏粗 | 读文献与核对引用极谨慎，极少乱引文献；但窗口一旦混入审稿或方向纠错历史极易固执叠甲 | 涉及文献实质结论对比须结合精读卡片或 `citation_gate.py` 核实；会话一旦被审稿挑刺或研究方向切换污染，立即新开纯净会话 |

## 2. 正向实刊语体与版面准则

1. **数据优先入表，正文连续散文叙事**：
   - 多组实验测定值、分层参数与相关性检验结果统一规划进结构清晰的规范学术三线表（Table）。
   - 正文全部采用连贯的学术散文段落聚焦趋势转折、组间关键定量对比与机理衔接；叙事正文不使用无序/有序列表，不使用句首报告体粗体冒号标签（如 `**Layer A:**`），不使用装饰性行内加粗（`**Table 1**`），也不使用 Markdown 代码反引号包裹数据表列名或变量（如将 `` `NiCo_Oxide-Pores` `` 转化为规范学科英语 `NiCo oxide and pores`）。
2. **圆括号功能白名单与句法内化**：
   - 圆括号 `(...)` 仅保留给 5 类法定学术用途：① 文献引用、② 图表与公式交叉引用、③ 专业术语首次大写缩写定义、④ 简短标准统计标记（如 `p < 0.01`, `n = 3`, `SD`, `IQR`）、⑤ 必要物理量单位（如 `vol%`, `wt%`）。
   - 实验工况、分组条件、对照数值与补充解释直接融入主谓宾主干、介词短语或定语/状语从句。
   - 句子连接使用逗号、冒号、分号或独立从句；默认正文零英文长破折号 `—`、零中文长破折号 `——`、零非正式波浪号近似符 `~`（英文统一写为 `approximately` 或具体区间，中文写为「约」）。
3. **中性定量动词、单次缩写定义与开场减负**：
   - 采用平实、可证伪的定量描述词（如 `falls to`、`increases sharply`、`contracts to`、`declines`、`accounts for`），替换戏剧化拔高词（如 `Most strikingly`、`collapses to`、`surges to`、`plummets`、`plunges to`）与绝对化伪铁证词（如 `provides quantitative proof`）以及高信号 AI 套话词（如 `delve`、`tapestry`、`pivotal`、`underscores`、`不可或缺`、`赋能`、`随着……的不断发展`）。
   - 删去无实质信息量的空洞起手句（如 `It is important to note that`、`plays a crucial role in`、`sheds new light on`），直接陈述具体科学对象与观测结果。
   - 专业缩略语在正文首次出现时完整展开定义一次，后续章节直接复用缩写，消除跨节二次重复定义。

## 3. 学术表达功能保护（拒绝机械删词与硬凑词频）

去 AI 味必须守住**「先保科学含义与学术功能，再修表层形式」**的顺序，严禁把正常学术表达误判为 AI 腔一刀切改坏：

| 保护层级 | 必须完整保护的对象 | 改稿边界 |
| --- | --- | --- |
| **精确科学内容** | 实测数值、物理单位、正负号、样本编号、数学公式、统计检验值、引用键及要求保留的原话引语 | 洗稿期间 1:1 零变动；若怀疑原稿数字有误，必须在正文外单独向作者核实，绝不私自篡改 |
| **学术推理功能** | 真实不确定性与情态距离（如 `may indicate`、`suggests`、`可能反映`）、已获充分证据支撑的确定判断（如 `Theorem 1 establishes...`、`表明`、`证实`、`可靠`）、必要的被动语态（聚焦实验步骤或受试对象）、平行对照实验的合理平行句式 | 严禁把校准恰当的 `may` 擅自升级为 `prove`，也严禁因害怕肯定句而给定理或确凿结果乱加 `may`；常规论证词正常保留，绝不为了拟合范文词频机械换同义词 |
| **双层删除安全门禁** | 删除或合并任何疑似冗余/套话句之前，必须同时核查：① **段落层**：该句承担的前提、证据、推论或过渡功能在删后是否仍由相邻句完整承接（且不留下悬空代词 `this/该结果`）；② **全稿层**：该句是否包含全稿唯一一次引用的某篇文献、首次引入某张图表/公式/附表的入口，或后文 Discussion/Conclusion 依赖的核心研究缺口（Research Gap） | 若删除会切断跨节依赖或造成孤立未引图表/文献，只重构句式表层而不删实质内容；涉及科学立场取舍时交由作者拍板 |

## 4. 根治「防御性写作（自己拆台）」的源头三步法与五档处置

> **核心判别标尺**：正当的科学限定服务于**真实读者**（帮助读者明确结论成立的条件与证据层级，删掉会引发相关当因果、局部当全局的误读）；过度的防御性写作服务于**假想审稿人**（主句已克制却仍反复叠甲认错、主动自曝研究范围外的未测短板，删掉后科学准确性毫发无损且可读性与说服力显著提升）。

### STEP 1：具体工况内置主句，一次定界、到点止步
- 把结论成立的具体物理/实验工况、固定载量、样本区间与适度情态直接构建在主句内部；每个独立的适用边界只在它管辖推论的位置**陈述一次**，说完立即句号收口。
- 用具体条件替代无信息量的空壳帽（例如用「在 25 °C、1.0 M KOH 与固定 15.3 wt% 载量下，表层孔隙封闭可解释 0.27 V 的极化升高」替代「在当前观测条件下……」或「该结果证明 A 主导 B，但这并不能单独证明 A 是唯一原因」）。

### STEP 2：证据动词精准归位与「先立机理、后交代边界」
- 区分相关性、共定位、模型拟合与因果机制：按真实证据关系选用相容、支持、指示、对比或无法区分的精确措辞，拒绝拿 `is consistent with` / `may potentially suggest` 安全套话通吃全篇。
- Discussion 主体先把核心机理证据链彻底立稳，不单设 `Methodological Scope / Limitations` 自贬专节，也不将沿用已发表文献的成熟方法降格写成「初步尝试 / 初步探索」。确有影响推论的未测耦合项（如检测限或尚未解耦的分项阻力），仅在末段引出下一步验证处客观陈述一句，并立即转向具体可验证实验思路。

### STEP 3：五档功能删除处置 + 章节级套话审计 + 英文回译中文扫雷
1. **对每处限定/免责句执行五档最小处置**：
   - `KEEP`（保留）：删掉会误导读者对证据强度、样本范围或可重复性的理解；
   - `TIGHTEN`（收紧）：把姿态性辩解套话压缩为直接的客观工况条件并收入主句；
   - `RELOCATE`（归位）：属于常规实验前提、仪器分辨率或图注说明的限定，移回 `Methods` 或对应图题；
   - `CUT`（删除）：主句已定界后重复踩刹车的尾句、针对从未声称过的强命题做的「稻草人式预辩解」、或自发罗列的范围外未测道歉清单；
   - `QUERY`（询问作者）：当删改防御退缩句需要作者做出新的科学判断时，给出一条有证据支撑的正向替代写法供作者二选一。
2. **章节级三层套话审计（连续 `>= 3` 段时必查）**：
   - 查**词汇复现**：连接词与报告动词是否在不同证据关系上机械复用；
   - 查**句子与段落模具**：相邻段落是否全部落入「主题句 → 报数据 → 解释 → 抽象拔高收尾」或连续使用 `First... Second... Third...` 枚举骨架；
   - 查**累积推进度**：每一段是否真正向前推进了该节的科学问题，而非原地换词重复上一段前提。
3. **成稿 30 秒三处扫雷 + 英文回译中文终审**：交稿前专扫 ① 小节末 2 句有无「先重后轻 / 碎步刹车」；② 有无 `consistent with` 刷屏；③ Discussion 末尾有无自发单开的局限墙。英文论文定稿后建议通译为中文速读一遍，用中文母语直觉在 30 秒内一眼暴露隐藏在英文 hedging 下的自我拆台句。

## 5. 典型病灶 Before / After 决策对照表

| 病灶场景 | 原生 AI 典型病灶写法（Before） | 实刊规范重构写法（After） |
| --- | --- | --- |
| **符号污染与括号堆数据** | `- **Layer A (\`Cols 1-18\`):** open pores (18.42 vol%)—corresponding to percolation of 68.40% (31.60% isolated, r_clr = -0.81, p < 0.001)...` | 分项统计归入 `Table 1–4`；正文写为连续散文：`In the outer agglomerated skin (Layer A, columns 1–18), connected porosity contracts to 1.96 vol%, leaving 89.4% of the local pore volume isolated (Table 2).` |
| **先夸大再自我撤回** | `This result proves that A dominates B, although this alone cannot prove A is the sole cause.` | `Under high heat flux and fixed catalyst loading, outer pore-throat closure accounts for the elevated polarization resistance.` |
| **主句已定界却节尾猛刹** | `Multiscale constriction provides a plausible explanation for the voltage loss. However, this remains speculative, cannot separate individual resistances, and lacks in-situ measurements.` | `Multiscale constriction accounts for the 0.27 V voltage penalty under matched oxide loading. Paired gas-permeability and local electrolyte-potential measurements on PE-01 and PE-04 can next separate gas-transport, ohmic, and active-area contributions.` |
| **安全词刷屏与自开局限墙** | 每段重复 `is consistent with prior work`，并在讨论结尾自开 `4.4 Limitations: First, we did not measure... Second, voxel size < 85 nm...` | 裁撤自贬专节；用具体孔网曲折度传输机理替代模糊一致词，并将 85 nm 体素分辨率放回 `Methods` 表征参数中客观陈述。 |
