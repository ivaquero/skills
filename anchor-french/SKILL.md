---
name: anchor-french
description: >
  交互式法语角主持资料生成器，面向「≤10 人、90 分钟」固定规格的平等圆桌讨论。每次调用先通过提问确认本次「核心语法点」「参与者水平」「规模」；话题从题库选择 / 随机一个 / 自定义输入。随后生成一页沉浸式法文主持脚本：主持词穿插 30 个按话题分 3 部分递进、带 DELF/DALF 语法等级标注的讨论问题；并按词性分类生成生词表。触发词：法语角、French corner、主持法语角、法语口语、法语讨论、法语话题、法语会话。
agent_created: true
---

# 法语角主持助手（French Corner Host）

**技能类型**：混合型 —— 硬约束管「这不做什么」（平等圆桌、仅法语），工序管「先问清楚再产出」的 intake 与生成工作流。

为每周法语角生成一套**可直接朗读/使用**的主持材料。交互式：先问清楚本次要练什么，再产出。

本文档**只描述流程、风格与方法论**，不含任何可选项数据 —— 语法点、水平、规模、话题维度、
时间分配、词汇量、DELF/DALF 等级一律以 `assets/fr-corner-config.json` 为准。
增删选项只改 JSON，无需改动本文件。

## 定位与硬约束

- **形式定位（最重要）**：**平等参与的圆桌讨论**，所有参与者地位相同，主持人以「参与者之一」的身份引导话题与节奏。
  不含任何辅导 / 教学环节，无分组讨论，不布置作业；不讲解语法、不做一对一纠正、不充当教师。
- **语言范围**：**仅法语**。本技能包只加载 `assets/fr-corner-config.json`，不含西语数据与逻辑。
  西语角请用独立技能包 `anchor-spanish`。
- **规模与时长**：**≤10 人 / 固定 90 分钟**（来自 `constraints.max_participants`、`constraints.duration_minutes`）。
- **水平范围**：B1–C2（含「混合（B1–C2）」），不出现 A1 / A2。
- **产出物**：单页 Markdown 主持脚本，路径模板见 `style.output_path_template`（`docs/fr-{topic}.md`）；
  外加本次问题的题库 `assets/questions/<slug>.json` —— 问题先入库，md 里的问题全部由它取出并回查。
  可选再导出同名朗读版 PDF（`scripts/corner_pdf.py`，见「导出朗读版 PDF」）。

## 技能包结构与运行

本包是**自包含技能包**（skill-creator 标准结构）：脚本、参考文档、数据资产齐备，只服务法语，可整体复制到
`~/.workbuddy/skills/` 使用。

标准布局、各文件的职责边界、运行时管线（谁解析、谁收集、谁产出）与顶层字段的消费方，都在
`references/corner-architecture.md`（「技能包标准布局」与「顶层键的消费方」两节；本包实例取值见「本包实例取值」）。本节只留跑得起来的那部分。

```bash
# 在技能包根目录执行
python scripts/corner_config.py          # 加载并校验 assets/fr-corner-config.json
python scripts/corner_skill.py           # 驱动 intake 并导出简报
python scripts/corner_bank.py check      # 校验 assets/questions/ 下全部题库
python scripts/corner_pdf.py docs/fr-x.md # 可选：md → 朗读版 PDF（需 typst）
python scripts/corner_audit.py           # schema / 身份 / 文档 ↔ 配置 / 纯度审计
```

`corner_audit.py` 是唯一的机械闸门，五段依次跑：schema 引用 → 包身份 → 本文件 ↔ 配置取值 → 内容纯度 → 题库。
报出不一致时退出码 `1`；自检自身跑不下去（包布局不对、配置或正文读不了）时退出码 `2`。

## 交互契约（intake）

用 **AskUserQuestion** 收集；编排由 `question_plan` 驱动，**逐题询问（一问一答）**。若用户在消息里已给全，可跳过对应题。

| #  | 语义键              | 内容           | 类型 | 上限 | 依赖 | 询问方式                                       |
| -- | ------------------- | -------------- | ---- | ---- | ---- | ---------------------------------------------- |
| Q1 | `grammar_primary`   | 核心一级语法点 | 多选 | 2    | —    | 询问                                           |
| Q2 | `grammar_secondary` | 核心二级语法点 | 多选 | —    | Q1   | 询问（选项由 Q1 动态决定）                     |
| Q3 | `level`             | 参与者水平     | 单选 | 1    | —    | 询问                                           |
| Q4 | `topics`            | 话题           | 多选 | 2    | —    | 询问：`topic_pool` 题库 / 🎲 随机一个 / 自定义 |
| Q5 | `scale`             | 参与规模       | 单选 | 1    | —    | 询问                                           |

交互原则：

- 选项一律**鼠标可勾选**。
- 单题选项数超过 `constraints.ask_options_per_question`（6）时，按「每 ≤6 个一组」拆成多个子问题 ——
  同一语义键，标题标注 `（i/n）`。
- 优先用选项给出推荐，同时允许用户自定义（"Other"）。
- **不要替用户脑补语法点**；Q1 未答则 Q2 不展开。
- **话题三种来源（Q4 逐题询问）**：
  - ① 从 `topic_pool` 题库勾选；
  - ② 选「🎲 随机选一个」，由 `random_topics()` 从题库抽取；
  - ③ 直接输入自定义话题（`allow_custom`）。
  用户若在消息里已给话题，以其为准，不再追问。

## 工作流

### 读取简报

先读**当前工作目录**下的 `fr-corner-brief.md`（文件名见 `meta.brief_filename`，由 `scripts/corner_skill.py` 的
`export_brief()` 落盘），从中取得：

- 水平、一 / 二级语法点
- 话题、规模、词汇量目标
- 阶段名、POS 分组
- DELF/DALF 标注规则与 rubric

**简报已确定的参数不再询问**。

### 题库优先：问题先进 JSON，md 的问题一律取自 JSON

**问题只写一次，写在题库里。** `assets/questions/<slug>.json` 是问题的唯一真源，md 只是它的一次呈现；
md 里出现题库没有的问题、或把题库的题改了字，都算违约（`verify` 会逐条打回）。

1. **定 slug**：入池话题用 topic id（`voyage`）；自定义话题按法文题名取 kebab-case（`projets-5ans`）。
   同一话题再生成时**追加到同一份文件**、沿用 `id` 续号，不要新建第二份。
2. **写题库**：结构照 `assets/question-bank.schema.v1.json`。`meta` 的 `skill_name` / `lang` / `kind` / `slug` /
   `topic_id` / `topic_in_pool` / `exam_family` 必须与本包身份和配置一致，`topic_label` 与配置 `topic_pool` 的 label 逐字一致；
   每题只带 `cefr`（单个 CEFR 档位：源标注 `DELF B2` 就写 `B2`，是区间（`B1 → B2`）时取首档）。
   家族前缀不逐题重复——`meta.levels` 是它唯一的家，`dump` 据此还原 `(DELF B2)` 这样的标注。
   **题库内不出现中文** —— 配置 `topic_pool` 的 label 同样只写目标语言，中文只留在 `desc` 这类说明字段。
   **题库提示词只写目标语言**，第二语言的括号夹注只出现在 md 呈现层——取哪种语言，先问用户再写。
3. **过闸门**：`python scripts/corner_bank.py check assets/questions/<slug>.json` —— 验结构、等级 ⊂ `exam_family`、
   `cefr` 落在 `meta.levels` 的档位里、提示词条数、话题池对齐、整篇无中文。
4. **取题目块**：`python scripts/corner_bank.py dump assets/questions/<slug>.json`（`--part N` 只取一部分）
   直接输出可粘贴的题目行 + 提示词行：编号连续、等级标注（`cefr` 反查 `meta.levels`）与提示词逐字来自题库。
5. **写主持词**：只在题目行之间写开场 / 过渡 / 结语。**题目行与提示词行一个字都不改** ——
   要改就改题库，再重新 dump。
6. **回查**：`python scripts/corner_bank.py verify assets/questions/<slug>.json <md 路径>` ——
   题文、等级、提示词、顺序、题数逐条比对；md 多出或缺失题目一律报错。提示词允许 md 在词条后
   带一层括号夹注（双语呈现层），比对前会剥掉，题库原文仍须逐字在场。

### 生成主持词（纯法文；30 题穿插其中）

输出为**一页可朗读的主持脚本**：问题不单列成块，而是穿插在主持词中、由引出语自然带出。
题目行与提示词行一律取自上节题库（`corner_bank.py dump` 的输出），本节只写题目之间的主持词与过渡语。

- **开场（Ouverture）**：欢迎语（法文）→ 点明本次语法点 + 话题 + 目标。
- **破冰（Brise-glace）**：一句轻松小问让全员开口，直接并入 Partie 1 第 1 题。
- **话题引入（Thème）**：简述话题背景（法文），过渡到第一部分。
- **讨论（Discussion，含 30 题，分 3 部分）**：
  - 每部分以一个**主持引出句**开场（如 « Passons à la partie suivante : … »）；
  - 该部分 10 题**逐题由主持过渡语引出**，如 « À tour de rôle, répondez : » / « Et vous, qu'en pensez-vous ? »；
    问题本身仅法文 + DELF/DALF 标注；每题下方**另起一行**给 3–5 个法文提示词（以 `·` 分隔），
    选用该话题最可能用上的表达；
  - 三部分按话题相似度聚类、内部递进（个人化 → 展开 → 辩论），难度随题号递增。
- **结语（Clôture）**：复述要点（法文）→ 预告下次（**无作业**）。

### 30 题生成规则（DELF/DALF 标注 · 按话题聚类 · 递进）

围绕话题与语法点，**先按话题相似度聚成 3 个部分**，**每个部分内部保持递进**：
个人化、易开口 → 开放式展开 → 观点 / 辩论，难度随题号递增。

用户已给话题时按其子主题拆（如旅行 → 「过往经历 / 理想旅行 / 旅行与社会」）。

- 每题标注 DELF/DALF 等级，标签形如 `(DELF B1)` / `(DELF B2)` / `(DALF C1)` / `(DALF C2)`。
  仅使用 B1–C2 档，不出现 A1 / A2；映射规则与 rubric 取自配置的 `exam`（`levels` / `rules` / `rubric`），并已写入简报。
- 「混合」水平时按 B1→C2 梯度高低搭配，每部分内避免连续同档。
- **不再单列「热身 / 深入 / 辩论」区块**，递进体现在部分内部与主持词穿插中。
- **语言**：问题本身**仅保留法文**（不附中文括注）；由主持人现场口译。
- **提示词**：每题下方**另起一行**给出 3–5 个法文提示词（条数区间见 `constraints.hint_words_range`），
  以 `·` 分隔，选自本话题与所选语法点最可能用上的表达。它只是一份「开口用的词表」——
  不讲解语法、不做纠正；不附中文、不用英文。

部分划分、题号分段与通用引导句见「30 题生成框架」；生成时保证 3 部分 × 10 题嵌入主持词即可。

### 生成生词表（按词性 · 话题例句）

分组取自 `style.pos_groups`：Noms / Verbes / Adjectifs / Adverbes / Prépositions·Conjonctions / Pronoms / Autres。

每组只写两项：`mot → exemple en français` —— **不写释义**
（不给 `définition`，不附中文 / 英文），词义与用法由例句自己交代。

例句必须落在**本次话题**的场景里：话题是旅行，就写旅途现场会说的话，不用通用套句；
一个词一句，不复用同一句覆盖多个词。

优先覆盖话题与语法所需高频词，总量按简报中的 `vocab_targets` 区间控制。

### 产出与呈现

- 写入**单个 Markdown 文件**，路径按 `style.output_path_template`（`docs/fr-{topic}.md`）。
  `{topic}` 为法文话题名（如 旅行 → `docs/fr-voyage.md`）；目录不存在则创建。
  若不在该仓库工作，写到当前工作区 `./docs/`。
- 固定生成「环节时间分配」表（数值取自 `time_allocation`，见「环节时间分配与规模备注」）。
- 写入后**尝试执行 `rumdl fmt <文件路径>`** 格式化；若 `rumdl` 不可用或报错，跳过并在交付说明里
  提一句「未格式化」（不阻断产出）。
- 用 **present_files** 打开预览，并附一句简要说明。

### 导出朗读版 PDF（可选）

md 定稿并通过 `corner_bank.py verify` 后，可用包内 `scripts/corner_pdf.py` 排成 A4 朗读版 PDF：

```bash
python scripts/corner_pdf.py docs/fr-vie-urbaine.md          # 输出同名 .pdf
python scripts/corner_pdf.py docs/fr-vie-urbaine.md --keep-typ
```

- **只排版不改字**：题目、等级、提示词一律取自 md，故 PDF 与题库始终一致；要改内容先改题库。
- 需要 `typst` 在 PATH 上（较新版本即可：本包只调用 `typst compile`，不锁定版本）。缺 typst 时脚本直接报错退出，md 产出不受影响，交付说明里提一句「未生成 PDF」。
- 版式为现场朗读优化：题号悬挂缩进 + 等级标签右置 + 斜体提示词行；生词表按词性分组、词头加粗、例句斜体；
  问题总览单独起页双栏，供主持人打勾。
- 中间 `.typ` 默认与 PDF 同名、编译后删除（`--keep-typ` 保留，便于微调版式）。

## 风格约定

- **纯法文（无中文・无英文）**：主持词正文、问题、每题下方的提示词、生词例句，以及所有标题、结构化标签与词性分类名一律用法文书写。
  - 结构化标签指环节名：Ouverture / Brise-glace / Thème / Discussion / Clôture。
  - 例外：`(DELF B1)`、`(DALF C1)` 这类等级标注属法文专有名词，可保留。
- **不使用水平分割线 `---`**（`style.no_hr`）：区块之间用标题层级与空行分隔。
- **用标题代替整行加粗**（`style.no_full_line_bold`）：元信息 / 小节标题使用 `##` / `###`。
  禁止用整行 `**加粗**` 充当标题（避免 rumdl MD036 告警）。
- **开头基本信息用列表**（`style.meta_as_list`）：标题之后的项目信息（水平 / 语法点 / 话题 / 规模）逐行写成无序列表项 `- `，不使用引用块 `>`。
- 难度贴合所选水平；生词例句必须落在本次话题的场景里；问题明确标注 DELF/DALF 等级。

## 踩坑点

都是这套包与它自己闸门的实际行为，不是偏好。发现一个加一个，写成「现象 → 原因 → 对策」。

- **演示模式会把简报写进当前工作目录。**
  现象：跑 `python scripts/corner_skill.py`（不带 `selftest`）后，当前目录多出一份
  `fr-corner-brief.md`。
  原因：`export_brief()` 按 `Path.cwd()` 落盘 —— 包目录要能整体同步进
  `~/.workbuddy/skills/`，运行产物不能写回包内。
  对策：只想看演示就换到临时目录跑，或跑 `selftest`（它在导出前退出，不落盘）。
- **`corner_audit.py` 只能当文件执行，不能被 import。**
  现象：`import scripts.corner_audit` 报 `No module named 'corner_config'`。
  原因：脚本用同目录平级导入，只有直接执行脚本文件时，解释器才会把 `scripts/` 放进
  `sys.path`。
  对策：一律 `python scripts/corner_audit.py`；cwd 随意，从别处用绝对路径跑同样成立。
- **Q4 会拆成 3 组，最后一组不满 6 个。**
  现象：话题题返回 `Q4#1` / `Q4#2` / `Q4#3`，选项数是 6 / 6 / 3。
  原因：题库 14 项 + 随机哨兵 1 项 = 15，按每题 6 个拆；哨兵置顶是为了首组就能看见。
  对策：回填用带 `#` 的子问题 id；「Q4 只问一次」是错觉。
- **选择上限按整题累计，不按分组算。**
  现象：组 1 选满 2 个后再在组 2 选 1 个，`submit()` 抛「累计上限 2 个（去重后 3 个）」。
  原因：它把「已有 + 本次」去重后再判长度；只看单组会放过越界。
  对策：分组只是展示手段，上限对整题生效。
- **题库加到 24 项就崩。**
  现象：`build_ask_payload()` 抛「需拆成 5 组，超过 `questions_max_per_call=4`」。
  原因：每组 6 个 × 单次上限 4 组 = 单次最多 24 个选项（含哨兵），到 25 就超，
  尾部选项永远不可达。
  对策：题库最多 23 项；要再加就同步抬高 `questions_max_per_call`，或拆成两个语义键。
- **改配置必须同步正文，否则审计直接失败。**
  现象：改了 JSON 取值后 `corner_audit.py` 报「未出现」或「环节时间分配与规模备注」缺行或数值不符。
  原因：审计拿正文里的取值与 JSON 逐条比对 —— 时间分配表的占比 / 分钟、词汇量区间
  `25–35`、提示词条数 `3–5`（两者都是**短破折号**不是连字符）、POS 分组名、
  阶段标签、等级标签、`（6）`，都要一字不差。
  对策：改 JSON 的同时改正文，改完跑一次审计。
- **正文里不要出现别的语言的配置名。**
  现象：顺手举了个「误拷他语言资产」的例子，审计判失败。
  原因：末段扫全包 `.md` / `.py` / `.json`，出现非本包的 `<lang>-corner-config.json`
  即报错。
  对策：举例时用「其它语言的配置」这类措辞，别把文件名写出来。
- **取值非法不报错，静默退化。**
  现象：`level` 传了配置里没有的值，简报的词汇量退成「混合」那一档，等级标签却原样照抄。
  原因：`_resolve_answers()` 用 `level in vocab_targets else "mixed"` 兜底，
  `label_of_level()` 找不到就返回原值。
  对策：`level` 只从配置的 `participant_levels` 里取。
- **手改 md 里的题目，闸门会打回。**
  现象：`corner_bank.py verify` 报「第 N 条题文与题库不符」。
  原因：md 不是题目的真源，题库才是 —— 主持词随便改，题文 / 等级 / 提示词不行。
  对策：改题库 → 重新 `dump` → 再 `verify`。
- **题库里带中文会被 check 拦下。**
  现象：报「含 N 个中日韩字符/全角标点」。
  原因：题库只存法文；配置 `topic_pool` 的 label 也只写目标语言，中文只留在 `desc`。
  对策：`meta.topic_label` 与配置 label 逐字一致。
- **C 档写 DALF，不是 DELF。**
  现象：`check` 报 `meta.levels` 的某项家族不在 `exam_family` 内。
  原因：`exam_family` 是 `DELF/DALF`，B1 / B2 属DELF、C1 / C2 属DALF。
  对策：`meta.levels` 逐项核对前缀，`dump` 的 `(DALF C1)` 全靠它拼。

## 附录 A · 生成框架与方法（无法数据化的部分）

> 以下为方法论：话题生成、30 题框架、句型复杂度、规模备注。
> 题型骨架表已下沉到 `references/corner-architecture.md`（「按语法点的题型骨架」节）。
> 所有**可选项数据**以 `assets/fr-corner-config.json` 为准，由 `scripts/corner_config.py` 加载；增删选项只改 JSON。

### 话题生成方法（适用于任何语法点）

不限定具体话题。选定语法点后，按「三个通用生活维度」生成 2–4 个候选话题，保证任意语法点都能落地。

做法：取该语法点的「典型使用场景」，套入任一维度即可。例如：

- 条件式 → 「理想旅行 / 假设情景 / 礼貌请求」
- 被动语态 → 「新闻事件 / 环保 / 社会议题」

用户可自定义，无需受限于示例。

若用户说「没想好 / 随便 / 你来定」，直接用上述维度为该语法点生成 2 个话题，不再追问。

> 三个通用生活维度（个人经历 / 日常、愿望 / 假设、社会 / 比较 / 观点）及其示例已外置为
> `topic_dimensions`（label + desc），供话题生成时参考；Q4 的备选题库则来自 `topic_pool`。

### 30 题生成框架（3 部分递进，适用于任何话题）

先按「话题相似度」把 30 题聚成 3 个部分（每部分 10 题）。

- 用户给了 1 个话题：用「个人 → 展开 → 社会 / 观点」三维度拆分。
- 用户给了 2 个话题：各占部分或合并。

每部分内部保持递进（本规格水平 B1–C2，不出现 A1 / A2）：

1. 第 1–3 题：封闭、个人化、易开口（`(DELF B1)`）
2. 第 4–7 题：开放式展开，融入更复杂语法（`(DELF B1)–(DELF B2)`）
3. 第 8–10 题：观点 / 辩论，引入抽象与论证（`(DELF B2) / (DALF C1) / (DALF C2)`）

通用引导句（可复用，把 {S} 替换为本次话题）：

- 开场引出：*Passons à la partie suivante : {S}.*
- 逐题过渡：*À tour de rôle, répondez :* / *Et vous, qu'en pensez-vous ?*
- 递进示例：*Parlez de {S} selon votre expérience.* → *Qu'est-ce qui a marqué votre {S} ?*
  → *Faut-il changer notre rapport à {S} ?*

### 按语法点的题型骨架（通用，可替换话题）

每条语法点 3 档难度骨架的完整表格（把 {S} 换成本次话题，再打上对应等级标签）在
`references/corner-architecture.md`（「按语法点的题型骨架」节）—— 一次生成只查其中几条，留在正文里
占的篇幅不划算。

### 词汇量与句型复杂度（B1–C2）

词汇量区间以 `vocab_targets` 为准（当前：B1 25–35 / B2 28–40 / C1·C2 40–55 / 混合 25–55 词）。各水平句型复杂度：

- B1：条件式 / 虚拟式入门、连贯叙述
- B2：复杂从句、被动
- C1 / C2：抽象论证、语体转换
- 混合：分档标注

### 环节时间分配与规模备注（固定 90 分钟）

数值以 `time_allocation` 为准（解析器会校验：分钟合计须等于 `scales.minutes`，pct 合计须 ≈ 1.0）：

| 环节                                | 占比  | 分钟 |
| ----------------------------------- | ----- | ---- |
| 开场（Ouverture）                   | 11.1% | 10   |
| 破冰（Brise-glace）                 | 6.7%  | 6    |
| 话题引入（Thème）                   | 15.6% | 14   |
| 讨论（Discussion，含 3 部分 30 题） | 55.5% | 50   |
| 结语（Clôture）                     | 11.1% | 10   |

> 规格固定为 **≤10 人 / 90 分钟** 的平等圆桌，**不含辅导 / 教学环节、无分组讨论**。
> 小班（2–4 人）可加重讨论、压缩开场；大班（9–10 人）可改为全员轮流发言。

## 篇幅说明

本文档 321 行 / 估算 ~6.4k token，超「5000 token / 500 行」的软门槛。**不拆的理由：附录 A 是审计的比对基准。**
`corner_audit.py` 把正文里的取值与 `assets/fr-corner-config.json` 逐条对照，附录 A 的表格正是被对照的那一份；
搬进 `references/` 之后审计扫不到，等于拆掉「配置改了、正文没跟上」的唯一拦截点。可下沉的已经下沉：
「按语法点的题型骨架」在 `references/corner-architecture.md`，风格约定只保留可判定的条目。

**再增内容时先判断审计是否扫它：不扫就下沉到 `references/`；扫就先扩审计的扫描范围，再决定搬不搬。**
