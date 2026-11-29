# anchor-spanish 配置架构与数据接口规范

> 本技能包的权威 schema 与接口文档，随包分发、按需查阅。
>
> - 配置数据：`assets/es-corner-config.json`（唯一数据源）
> - 解析层：`scripts/corner_config.py`
> - skill 主体：`scripts/corner_skill.py`（`init_skill()` 从 assets 加载本包配置）
> - 一致性守卫：`scripts/corner_audit.py`（文档 ↔ 配置 + 包身份 / 内容纯度）
> - 工作流正文：`SKILL.md`；生成框架与方法见其「附录 A · 生成框架与方法」
>
> **本包只服务西班牙语。** 其中不含任何其它语言的配置、分支或文案。
> 其它语言角是各自独立的技能包，彼此不共享文件、不做交叉校验。

## 技能包标准布局

本包是**自包含技能包**（skill-creator 标准结构），可整体复制进宿主的技能目录使用：

```text
anchor-spanish/
├── SKILL.md                           工作流正文
├── scripts/                           确定性代码（仅 stdlib，不调用 LLM）
│   ├── corner_config.py               本包解析层：JSON → SkillConfig + 查询 API
│   ├── identity.py                    本包身份：包名 / 语言键 / 配置名 / PDF 页眉表
│   ├── corner_skill.py                skill 主体：intake 状态机 + 简报导出
│   ├── corner_bank.py                 题库守卫：new / check / dump / verify
│   ├── corner_pdf.py                  排版层：md → 朗读版 PDF（调用外部 typst）
│   └── corner_audit.py                一致性守卫：schema / 身份 / 文档 ↔ 配置 / 纯度
├── references/
│   ├── corner-architecture.md         字段 schema 与接口契约（本文件）
│   └── field-visit.md                 实地场景的取材、路线与现场清单（仅 `SKILL.md` 引用）
└── assets/
    ├── es-corner-config.json          唯一数据源（可选项 + 提问编排 + 风格 + i18n）
    ├── corner-config.schema.v1.json   配置的 JSON Schema（编辑器补全 / 校验，跨包一致）
    └── questions/<slug>.json          每次西语角的题库（题文 / 等级 / 提示词）
```

五份引擎（`corner_config` / `corner_skill` / `corner_bank` / `corner_pdf` / `corner_audit`）与同族其它语言包**逐字节相同**，
唯一可编辑的副本在仓库根的 `anchor_core/scripts/`：改引擎只改那一处，再跑 `python tools/sync_core.py` 同步；
`--check` 只比不写，有漂移退出 `1`。语言差异只允许落在 `scripts/identity.py` —— 加一门语言 = 复制整包 + 改这个文件。

解析层用 `skill_root()` / `assets_dir()` 定位文件。脚本**必须**位于 `<skill>/scripts/`、与 `SKILL.md` 同级，
否则直接报错（已不再兼容历史上的扁平布局）。

运行命令（在技能包根目录执行）：

```bash
python scripts/corner_config.py      # 加载并校验 assets/es-corner-config.json
python scripts/corner_skill.py       # intake 状态机 + 简报导出
python scripts/corner_skill.py selftest   # 自检：auto_recommend 配对 + 公共 API
python scripts/corner_bank.py new <slug>  # 从配置生成题库骨架（questions 留空）
python scripts/corner_bank.py check  # 题库结构 / 等级 / 提示词 / 纯度
python scripts/corner_pdf.py docs/es-x.md   # 可选：md → 朗读版 PDF（需 typst）
python scripts/corner_audit.py       # 文档 ↔ 配置 + 包身份 / 纯度审计
```

以上全部（两包一起）加 `ruff` / `ty` / `rumdl` / 行尾 / 表格，由仓库根的
`python tools/verify_all.py` 一次跑完；漏跑一组不会报错，这正是它存在的理由。

## 设计动机

早期把「可选项 / 参数 / 配置项」硬编码进 Markdown 正文，正文一改就要全文核对，且数据无法被程序读取。现统一为：

- **单一结构真源**：所有可选项、提问编排、风格与文案都在 `assets/es-corner-config.json`。
  增删选项只改 JSON，`SKILL.md` 无需改动；
- **单一解析层**：`scripts/corner_config.py` 只做「JSON → `SkillConfig` + 查询 API」。
  展示文案全部来自 `style.i18n`，模块内不硬编码任何文案；
- **语言专一**：本包只认 `es-corner-config.json`，函数签名里没有 `lang` 参数，也不做多语言探测。
  误读到别的语言配置本身就是错误；
- **可测试**：`SkillConfig` 是纯数据对象，可单测、可回显；
- **编辑器友好**：`assets/` 内附 `corner-config.schema.v1.json`（JSON Schema draft 2020-12），
  编辑器据此对配置做补全与实时校验；该 schema 与语言无关，各包逐字节一致；
- **主体与生成解耦**：intake 完成后由 `export_brief()` 导出 Markdown 简报（`es-corner-brief.md`）。
  skill 主体读取该文件产出主持脚本，不依赖任何 LLM / openai。

## 运行时管线（谁负责什么）

```text
assets/es-corner-config.json   唯一数据源（可选项 + 提问编排 + 风格 + i18n 文案）
        │
        ▼  scripts/corner_config.py（本包解析层，仅 stdlib，不硬编码任何文案）
   SkillConfig 类型化对象 + 查询 API
        │
        ▼  scripts/corner_skill.py（skill 主体，驱动 intake 状态机）
   es-corner-brief.md（Markdown 简报，落盘到记忆目录）
        │
        ▼  本 skill（读入简报，先把问题写进题库）
   assets/questions/<slug>.json（本题题库 —— 问题的唯一真源）
        │
        ▼  scripts/corner_bank.py（check → dump → verify）
   docs/es-<topic>.md（最终主持脚本，问题逐字取自题库；路径相对文档仓库根）
```

| 环节                           | 职责                                             | 不做什么                           |
| ------------------------------ | ------------------------------------------------ | ---------------------------------- |
| `assets/es-corner-config.json` | 存所有可选项与文案                               | —                                  |
| `scripts/corner_config.py`     | 解析、校验、派生（推荐话题、提问负载、简报渲染） | 不调用 LLM、不硬编码任何文案       |
| `scripts/corner_skill.py`      | 按 `question_plan` 逐题收集、导出简报            | 不生成内容                         |
| `assets/questions/<slug>.json` | 存本题全部问题（题文 / 等级 / 难度 / 提示词）    | 不含西文以外的文字；不改 md        |
| `scripts/corner_bank.py`       | 生成题库骨架、校验题库、导出题目块、回查 md      | 不写题目、不改 md                  |
| `scripts/corner_pdf.py`        | 把定稿 md 排成朗读版 PDF（Typst → A4）           | 不改 md 一个字、不生成内容         |
| `scripts/corner_audit.py`      | 校验 schema 引用、包身份、配置取值与题库         | 不改任何文件                       |
| 本 skill（`SKILL.md`）         | 读简报 → 写题库 → 产出西文主持脚本               | 不重新询问已收集的参数；不手改题目 |

> 工作流正文见 `SKILL.md`；表中「本 skill」一行即指它。文档 ↔ 配置的取值比对也以它为准。

## JSON 字段结构

顶层键（除 `$schema` 外均为 schema 的 `required`）：

| 键                   | 类型                              | 说明                                                                                                                                                                   |
| -------------------- | --------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `$schema`            | string                            | 本目录内 JSON Schema（`corner-config.schema.v1.json`）的相对路径，供编辑器做补全与实时校验；审计会校验它能解析到真实文件                                               |
| `meta`               | object                            | 元信息：`skill_name` / `version` / `display_name` / `config_owner` / `source_of_truth` / `brief_filename` / `note`                                                     |
| `constraints`        | object                            | 全局硬约束（见下）                                                                                                                                                     |
| `grammar_points`     | object{id: {id,label,children[]}} | **`grammar_primary` → `grammar_secondary`（一级 → 二级）** 的嵌套映射，是依赖解析的核心                                                                                |
| `participant_levels` | array[Option]                     | `level` 水平选项（B1/B2/C1/C2/混合）                                                                                                                                   |
| `scales`             | array[Option]                     | `scale` 规模选项（含 people_min/max/minutes）                                                                                                                          |
| `topic_dimensions`   | array[Option]                     | 话题生成维度（方法论参考），含 `desc`                                                                                                                                  |
| `topic_pool`         | array[Option]                     | `topics` 话题题库（选题库 / 🎲 随机 / 自定义来源），含 `desc`                                                                                                          |
| `scenarios`          | array[Scenario]                   | `scenario` 场地选项（圆桌 / 户外 / 历史博物馆 / 艺术博物馆 / 科技博物馆），含 `desc`、`recommended_grammar` 与非圆桌场地的 `topics`；首项为默认场地                    |
| `cities`             | array[City]                       | **`city` 城市**（场馆两级定位的第一级）：`id` / `label` / `note`；未收录城市由 `allow_custom` 兜底                                                                     |
| `venues`             | array[Venue]                      | **`venue` 场馆**：`id` / `scenario` / `city` / `label` / `note`，三段一起决定题库文件名                                                                                |
| `cities`             | array[City]                       | **`city` 城市**（场馆两级定位的第一级）：`id` / `label` / `note`；未收录城市由 `allow_custom` 兜底                                                                     |
| `venues`             | array[Venue]                      | **`venue` 场馆**：`id` / `scenario` / `city` / `label` / `note`，三段一起决定题库文件名                                                                                |
| `field_visit`        | object                            | 实地场景参数：`applies_to` / `stations` / `minutes_per_station` / `questions_per_station` / `station_rhythm[]` / `time_allocation[]`；整键缺省即未启用                 |
| `time_allocation`    | array[TimeSlot]                   | 固定 90 分钟环节分配（phase/label/pct/minutes）                                                                                                                        |
| `vocab_targets`      | object{level:[min,max]}           | 各水平生词量区间                                                                                                                                                       |
| `exam`               | object                            | `levels` / `rules` / `rubric[]`：本包的评分体系对照（西语 DELE）                                                                                                       |
| `question_plan`      | array[QuestionSpec]               | **交互问题编排**（驱动 intake 状态机）                                                                                                                                 |
| `style`              | object                            | 风格约定：`pure_spanish` / `no_hr` / `no_full_line_bold` / `meta_as_list` / `output_path_template` / `pos_groups[]` / `phase_labels{}` / `section_labels{}` / `i18n{}` |

> `brief_filename`（meta 内）：简报文件名（`<lang>-corner-brief.md`）；`export_brief()` 据此决定名字，默认落在记忆目录（包外），不硬编码。

### `constraints`

```json
{
  "max_participants": 10,
  "duration_minutes": 90,
  "max_grammar_primary": 2,
  "max_topics": 2,
  "level_range": ["B1","B2","C1","C2"],
  "level_mixed_label": "混合（B1–C2）",
  "ask_options_per_question": 6,
  "questions_max_per_call": 4,
  "hint_words_range": [3, 5]
}
```

- `ask_options_per_question=6`：单个 AskUserQuestion 选项上限。
  超过则按 6 个一组拆成多个子问题（id 形如 `Q1#1`、`Q1#2`）。
- `questions_max_per_call=4`：单次调用最多提问数（与工具限制对齐）。
- `hint_words_range=[3, 5]`：每题提示词的条数区间；`SKILL.md` 须写出同一串 `3–5`，
  由 `corner_audit.py` 逐字比对（与 `ask_options_per_question` 同法）。

### `grammar_points`（依赖解析底座）

```json
"adj_adv": {
  "id": "adj_adv",
  "label": "形容词与副词",
  "children": [
    {"id": "adj_comparative", "label": "比较级"}
  ]
}
```

- 一级 `id` 即 `scenario` 的答案值；其 `children[].id` 即 `grammar_secondary` 的答案值。
- `secondary_grammar_options(primary_ids)` 用这些 id 做 O(1) 查找并去重。

#### 二级条目的粒度约定

一条二级条目 = 一张「可单独练」的语法卡：一个能命名的结构，括号里列出它的具体形态、触发词与例外。粒度是否合适，用一句话检验 —— 能否在圆桌讨论里把它单独当作一次练习目标。做不到就该并入相邻条目，做得到而且能再拆就该拆。

- 每组 5–7 条。六张结构组（形容词与副词 / 直陈式动词系统 / 代词系统 / 关系从句与连词 / 语式系统 / 非谓语与被动态）只收结构本身；介词辨析、动词辨析这类零散点不下挂结构组，统一留在 `fragmentos`。
- **六张结构组之间不重复**：同一个 `id` 只出现一次，同一个点只归一个组。`ser vs estar`、`por vs para` 不再挂进「关系从句与连词」，命令式归「语式系统」而不在「代词系统」。
- 单组 ≤6 条时 Q2 不拆组；`fragmentos`（7 条）必拆成 `Q2#1` / `Q2#2`。任选两组并集最多 13 条，拆成 3 组，仍在 `questions_max_per_call`（4）之内。
- `fragmentos` 是速选层：既有跨章节组合（`indefinido · imperfecto · pluscuamperfecto`），也有无结构组归属的零散辨析（`ser vs estar`、`por vs para`、疑问句、数字与量词）。组合类按概念跨组引用，与 `anchor-french` 的碎片组同构。

### `question_plan`（intake 状态机蓝图）

每个元素字段：

| 字段               | 含义                                                                                                                                      |
| ------------------ | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `id`               | 问题编号（Q1–Q6），仅用于展示与日志                                                                                                       |
| `key`              | **语义键**，写入 `SkillSession.answers` 的索引（如 `grammar_primary`）                                                                    |
| `order`            | 提问顺序                                                                                                                                  |
| `ask`              | 是否向用户提问（`false`=自动产出，如 auto_recommend 的话题题）                                                                            |
| `type`             | `multi` / `single`                                                                                                                        |
| `title` / `header` | 展示标题 / 工具分组标签                                                                                                                   |
| `source`           | 选项来源表达式：`scenarios` / `grammar_points(keys)` / `grammar_points[chosen].children` / `participant_levels` / `scales` / `topic_pool` |
| `max_choices`      | 最多选几个（`null`=不限）                                                                                                                 |
| `depends_on`       | 依赖的**语义键**（如 `grammar_primary`），用于动态选项与 skip 判断                                                                        |
| `ask_if`           | 条件提问：`{key, in[]}`，前置键命中其中任一取值才问；与 `depends_on`（选项依赖）分工不同                                                  |
| `allow_custom`     | 是否允许用户自定义                                                                                                                        |
| `mode`             | `select`（询问）或 `auto_recommend`（自动推荐）                                                                                           |
| `allow_random`     | 为 true 时在选项首位追加「🎲 随机选一个」哨兵项（`__random__`），由 `expand_choices()` 展开为题库随机话题                                 |

> 本包 `question_plan` 的八题：Q1 场地（`source: "scenarios"`，单选，取首项圆桌为默认）→
> Q2 城市（`source: "cities"`，`ask_if` 限定三类博物馆，可自填）→
> Q3 场馆（`source: "venues"`，按场地类型与城市过滤，可自填）→
> Q4 一级语法点（该场地的推荐项置顶）→ Q5 二级条目（依赖 Q4）→ Q6 水平 →
> Q7 话题（`ask:true, mode:"select"`，选项来自 `topic_pool`，同时开启 `allow_custom` 与 `allow_random`）→ Q8 规模。
>
> 场地排第一位是有意的：语法点、水平、话题、规模在两种场景下都要用，先问不会白问；而它一旦选定，
> 城市与场馆是否出现、语法点题（Q4）的推荐顺序、产出结构（30 题圆桌 / 五站路线）随之切换，简报里的阶段与结构行也跟着换。
>
> `ask_if` 与 `depends_on` 分工不同：`depends_on` 说「这题的选项依赖谁」，`ask_if` 说「这题问不问」。
> 少了 `ask_if`，圆桌与户外也会被追问城市 —— 而它们根本没有场馆题库。
>
> 场馆还决定题库文件名：`venue_bank_slug()` 拼出「场地-城市-场馆」，已知场馆一律走配置 id，
> 自填的退化为 slug 化标签。简报里给出完整路径，宿主据此复用或新建题库。
>
> 非圆桌场地本来就不问话题：`scenarios[].topics` 声明默认话题，`ask_next()` 先用
> `derive_scenario_answers()` 写进 state，话题题随之跳过 —— 圆桌不受影响。

### `style.i18n`（文案外置的关键）

`style.i18n` 存放**所有面向人的展示文案**，使 `corner_config.py` 不硬编码任何文案。键名固定，取值随包提供：

| 键                                                                              | 用途                         | 占位符                              |
| ------------------------------------------------------------------------------- | ---------------------------- | ----------------------------------- |
| `brief_title`                                                                   | 简报一级标题                 | —                                   |
| `brief_intro`                                                                   | 简报导语                     | —                                   |
| `constraints_header` / `constraint_form` / `constraint_output_lang`             | 基础约束段                   | —                                   |
| `exam_label`                                                                    | 评分体系标签行前缀           | —                                   |
| `collected_header`                                                              | 已收集参数段标题             | —                                   |
| `level_line` / `grammar1_line` / `grammar2_line` / `topics_line` / `scale_line` | 各字段行                     | `{v}`                               |
| `vocab_line`                                                                    | 词汇量目标行                 | `{lo}` `{hi}`                       |
| `phases_line` / `pos_line`                                                      | 阶段 / 词性分组行            | `{v}`                               |
| `output_req_header` / `output_req_intro`                                        | 产出要求段                   | —                                   |
| `structure_line` / `vocab_note_line`                                            | 结构 / 词汇说明行            | —                                   |
| `exam_rules_prefix`                                                             | 评分规则行前缀               | —                                   |
| `rubric_line`                                                                   | 评分 rubric 行               | `{level}` `{abilities}` `{feature}` |
| `no_hr_rule`                                                                    | 风格约束行                   | —                                   |
| `scenario_line` / `recommend_line`                                              | 场地 / 推荐语法点行          | `{v}` `{site}`                      |
| `topic_derived_note`                                                            | 话题行的来源标注（场地派生） | —                                   |
| `recommend_tag`                                                                 | Q2 选项的推荐标签            | `{v}`                               |
| `structure_line_field` / `field_note_line`                                      | 实地结构行 / 现场约束提示    | `{v}`（站点摘要）                   |

> 文案一律不含行首 `-` 前缀（列表符由解析层统一添加）。
> `structure_line` / `vocab_note_line` 例外，由解析层以 `-` 前缀拼装。

### 包专属键

除 `i18n` 取值外，`style` 里只有一个是本包专属的产出语言标志键：

| 键                   | 值     |
| -------------------- | ------ |
| `style.pure_spanish` | `true` |

- 该键仅供 skill 正文与人工阅读时判别产出语言，**解析层不读取**（`scripts/corner_config.py` 无需任何分支）。
- 其余 `style` 键为通用键，仅取值不同：
  - `no_hr` / `no_full_line_bold` / `meta_as_list` / `output_path_template`
  - `pos_groups[]` / `phase_labels{}` / `section_labels{}` / `i18n{}`

### 顶层键的消费方

| JSON 顶层键          | 内容                                                                      | 消费方 / 对应章节                                                      |
| -------------------- | ------------------------------------------------------------------------- | ---------------------------------------------------------------------- |
| `meta`               | 技能名、版本、简报文件名                                                  | `scripts/corner_skill.py` 落盘命名                                     |
| `constraints`        | 人数、时长、选项上限、分组大小、提示词条数                                | 校验 / SKILL.md「交互契约」的选项分组规则                              |
| `grammar_points`     | 一级章节 → 二级条目树                                                     | `grammar_primary`、`grammar_secondary`                                 |
| `participant_levels` | 水平档位（含「混合」）                                                    | `level`                                                                |
| `scales`             | 规模（人数区间 + 总时长）                                                 | `scale`、时间分配校验                                                  |
| `topic_dimensions`   | 三个通用生活维度                                                          | SKILL.md「话题生成方法」                                               |
| `topic_pool`         | 话题题库（可选题库 / 🎲 随机一个 / 自定义输入）                           | `topics`                                                               |
| `scenarios`          | 场地选项（圆桌 / 户外 / 博物馆 / 艺术馆 / 科技馆）+ 推荐语法点 / 默认话题 | `scenario`、语法点题排序、话题题跳过、简报「场景」「推荐」「话题」三行 |
| `cities`             | 城市列表（两级定位第一级）                                                | `city`、简报「城市」行、题库文件名中段                                 |
| `venues`             | 场馆列表（类型 × 城市）                                                   | `venue`、`venue_bank_slug()`、题库 `meta` 核对                         |
| `field_visit`        | 站点数、单站时长、每站题量、站内节奏、环节分配                            | 实地场景的时间表与题库校验                                             |
| `time_allocation`    | 环节占比与分钟数                                                          | 简报、SKILL.md「环节时间分配与规模备注」                               |
| `vocab_targets`      | 各水平词汇量区间                                                          | 简报、SKILL.md「生成生词表」                                           |
| `exam`               | DELE 等级、标注规则、rubric                                               | 简报、SKILL.md「30 题生成规则」                                        |
| `question_plan`      | 提问编排（顺序 / 类型 / 依赖 / 上限 / 模式）                              | intake 状态机、SKILL.md「交互契约」                                    |
| `style`              | 纯西文、无 `---`、输出路径模板、POS 分组、阶段名、i18n 文案               | 简报渲染、SKILL.md「风格约定」                                         |

## 解析层 `scripts/corner_config.py`

### 输入（Input）

`load_config(path: str | Path | None = None) -> SkillConfig`

- `path=None`：固定读取 `assets_dir() / DEFAULT_CONFIG_NAME`，即
  `<skill>/assets/es-corner-config.json`，不做任何探测或回退；
- 模块**仅依赖标准库**（`json` / `dataclasses` / `pathlib` / `typing`），无第三方依赖。

### 处理（Transform）

读文件 → `json.loads` → 结构 / 取值校验 → 归一化为 `dataclass`：

- `ConfigError`：统一包装所有结构 / 取值 / 布局错误，由 skill 主体捕获；
- `Option` / `GrammarPoint` / `Constraint` / `TimeSlot` / `QuestionSpec`：不可变值对象；
- `SkillConfig`（`frozen`）：构建时生成 `_grammar_index`（一级 id → `GrammarPoint`）供 O(1) 查询。
  `exam` 字段承载评分体系。

### 输出（Output）

返回 **`SkillConfig`** 实例，对外暴露稳定查询 API（返回值均为普通 Python 对象）：

| API                                                                       | 返回                                                                            |
|---------------------------------------------------------------------------|---------------------------------------------------------------------------------|
| `primary_grammar_options()`                                               | `list[Option]` —— 语法点选项（`grammar_primary`）                               |
| `secondary_grammar_options(primary_ids)`                                  | `list[Option]` —— 二级条目（依赖 `grammar_primary`，去重）                      |
| `level_options()` / `scale_options()` / `topic_options()`                 | `list[Option]`；`topic_options()` 亦可作为 `source: "topic_dimensions"` 使用    |
| `city_options(scenario, memory=None)` / `venue_options(..., memory=None)` | `list[Option]` —— 城市 / 场馆选项（场馆按城市过滤，无同城项时回落到该类型全部） |
| `venue_bank_slug(scenario, city, venue)`                                  | 题库文件名（类型-城市-场馆）；自填值 slug 化                                    |
| `question_applies(q, state)`                                              | `ask_if` 判据：这题在当前 state 下问不问                                        |
| `check_choices(q, choices, state)`                                        | 回填值校验：非法选项一律拒；自填题只拒「别题的选项 id」与随机哨兵               |
| `key_applies(key, state)` / `ask_if_contradicted(q, state)`               | 按语义键问「适用吗」/「前置已答且明确不适用」（简报与 `submit` 共用）           |
| `label_of_city(id)` / `label_of_venue(id)`                                | id → 展示标签                                                                   |
| `load_memory(path=None)`                                                  | 读记忆文件；缺失 / 坏 JSON / 旧版本一律返回空记忆，不抛异常                     |
| `save_memory(mem, path=None)`                                             | 原子写入 `memory_path()`；返回是否成功，失败不抛                                |
| `remember_location(mem, *, scenario, city, venue)`                        | 地点两级专用：并入一次城市 / 场馆选择（换城市清该场景旧场馆），返回新实例       |
| `remember_answers(mem, *, scenario, key, values)`                         | 通用键值：记住一次水平 / 规模选择，同样按场景分桶                               |
| `memory_path()` / `state_dir()`                                           | 记忆文件与目录（`$CORNER_STATE_DIR` 可改道）                                    |
| `auto_recommend_choices(q, state) -> list[str]`                           | 为 `ask=false` 节点生成自动推荐值（topic 源走随机推荐，其它源取前 N 个候选）    |
| `vocab_range(level) -> (min,max)`                                         | 生词量区间                                                                      |
| `time_slots() -> list[TimeSlot]`                                          | 环节时间分配                                                                    |
| `next_question(state) -> QuestionSpec \| None`                            | intake 下一题（含 auto_recommend 节点）                                         |
| `build_ask_payload(state) -> list[dict]`                                  | AskUserQuestion 兼容负载（按 `questions_max_per_call` 分组）                    |
| `payload_for(q, state) -> list[dict]`                                     | 单题的负载：拆组后的子问题列表（`ask_next()` 的每一条）                         |
| `options_ready(q, state) -> bool`                                         | 这题此刻能否与别的题同屏（依赖未满足、选项还会变就返回 False）                  |
| `topic_pool_options() -> list[Option]`                                    | `topics` 题库选项（不含随机哨兵）                                               |
| `random_topics(count=1, exclude=None) -> list[str]`                       | 从题库随机抽取话题标签（避开 exclude）                                          |
| `expand_choices(choices) -> list[str]`                                    | 哨兵→随机话题、题库 id→label、自定义文本原样保留                                |
| `build_markdown_brief(answers) -> str`                                    | **Markdown 简报（交给 skill 主体读取）**，文案全部取自 `style.i18n`             |
| `label_of_level(id)` / `label_of_scale(id)`                               | id → 展示标签                                                                   |
| `key_of_source(source)` / `scenario_of(state)`                            | 按 `source` 反查语义键 / 取当前场地 id（可选题容错，键名不可改）                |
| `scenario_topics(sid)` / `derive_scenario_answers()`                      | 场地默认话题；派生值随场地校准（空位填、换场地撤、用户自选不动）                |

> 上面是 `SkillConfig`（corner_config.py）的查询 API。
> 下方 `SkillSession`（corner_skill.py）的公开方法见「交互收集」与「导出简报」。其中 `preview_brief()` 返回与
> `export_brief()` 相同的 Markdown 简报字符串但**不落盘**，供调试预览。

`build_markdown_brief` 输出一份清晰的 Markdown 简报（含「基础约束 / 已收集参数 / 产出要求」三节）。
由 `SkillSession.export_brief()` 落盘到记忆目录（包外）的 `meta.brief_filename`，供 skill 主体读取后生成主持脚本。

## 运行期记忆（包外状态）

城市 / 场馆与「上次选的选项」记在包外的一个 JSON 里，下次把那一项置顶并标「上次」。

| 项     | 值                                                                                 |
| ------ | ---------------------------------------------------------------------------------- |
| 目录   | `$CORNER_STATE_DIR`；未设时 `~/.workbuddy/anchor-state/`                           |
| 文件   | `<SKILL_NAME>-memory.json`，一个包一份，同族语言包互不覆盖                         |
| 写入方 | `SkillSession.submit()`：来源为 `cities` / `venues` 的题，以及 `level` / `scale`   |
| 读取方 | `city_options()` / `venue_options()` / `_with_last_pick()`（`memory=None` 时读盘） |

结构（`known: false` 表示用户当时自填、配置里没有这个 id；`answers` 只存配置 id）：

```json
{
  "version": 2,
  "skill": "anchor-french",
  "last_city": { "id": "paris", "label": "…", "known": true },
  "by_scenario": {
    "museum": {
      "city": { "id": "paris", "label": "…", "known": true },
      "venue": { "id": "louvre", "label": "…", "known": true }
    }
  },
  "answers": { "museum": { "level": ["B2"], "scale": ["s_2_4"] } }
}
```

几条纪律：

- **包内只读**：`assets/` 里不出现状态文件 —— 整包会被同步到宿主技能目录，把某台机器的偏好当资产
  带走不合适。`corner_audit.py` 两头都拦：正文没写落点、包内多出 `*-location.json` / `*-memory.json` /
  `*-brief.md`。
- **只影响排序**：置顶 + 备注，不改选项集合，也不代答（与「★ 推荐」同一条纪律）。
- **换城市就作废**：旧场馆属于上一个城市，不跨城置顶。
- **只有地点按场景分桶**：城市 / 场馆绑定场地（换个馆要重问），而 `level` / `scale` 是人群属性 ——
  同一批人换到圆桌还是同一批人，所以写进「与场地无关」的空桶，换场地照样置顶。语法点已有
  「★ 推荐」占着置顶位、话题在 state 里存的是标签而不是 id，这两处刻意不记。
- **坏文件当没记**：缺失 / 截断 / 未来版本一律读成空记忆（`version` 大于 `STATE_VERSION` 就整份丢弃）；
  旧名 `-location.json` 仍会读，**读到就随下次写盘删掉旧文件**（只写不删，「删掉新文件重新开始」
  会把过期值复活）；写盘失败只返回 `False`，不打断 intake。

简报也落在同一目录：`export_brief()` 默认写到记忆目录，显式给包内路径直接抛 `ConfigError` ——
包内只读，而「在技能包根目录执行」正是最自然的 cwd。

## JSON ↔ skill 主体数据接口与调用约定

### 初始化（配置 → 对象）

```python
from corner_config import load_config

cfg = load_config()  # 读 assets/es-corner-config.json
from corner_skill import init_skill

session = init_skill()  # 等价：加载 + 构造 SkillSession
session = init_skill(config_path="…")  # 显式指定配置（测试 / 多套配置场景）
```

**契约**：skill 主体**从不直接读取 JSON**，一切访问经由 `SkillConfig` 查询 API。
JSON 格式升级（增删字段、改结构）只要 `SkillConfig` 接口不变，主体逻辑无需改动。

### 交互收集（intake，逐题一问一答）

```text
loop:
    payload = session.ask_next()       # -> list[dict]，当前问题的全部分组
    if payload == []: break            # intake 完成
    # 宿主把 payload 交给 AskUserQuestion 工具并收回 choices
    for chunk in payload:
        session.submit(chunk["id"], chosen_values)   # chosen = 选中项的 value(id)
```

- `ask_next()` 一次返回**当前问题所有分组**（如话题题超 5 选项 → `[Q7#1, Q7#2]`）。
  宿主须对**全部分组**作答后再调用下一次 `ask_next()`。
- `submit(question_ref, choices, origin="user", replace=False)`：`question_ref` 可以是语义键（`topics`）或题号（`Q7` / `Q7#2`），统一归并到父 `key`。
  `choices` 是选中项的 **`value`（id）** 列表；多分组去重合并；超 `max_choices` 抛 `ConfigError`。
  `origin` 只收 `user` / `message`：置顶的「★ 推荐」是排序提示，不能当答案来源。
  `replace=True` 是「换掉已有答案」而非追加 —— 场地派生的默认话题要靠它覆盖；
  不带它再 `submit("topics", ...)` 会追加成两个话题（`max_choices=2` 正好容得下，不报错）。
  不接受配置里没有的 id：`allow_custom=true` 的题只放**自由文本** —— 别的题的选项 id
  （把 `B1` 抄进语法点）与随机哨兵照样拒，报错会点名它属于哪一题；
  `ask_if` 已判定不适用的题（圆桌收到 `city` / `venue`）直接拒，`choices=[]` 清空仍放行。
- `allow_random` 的话题题：选项首位是「🎲 随机选一个」哨兵。
  `submit()` 调用 `expand_choices()` 把哨兵展开为题库随机话题、把题库 id 转为可读标签，
  用户自定义输入原样保留。
- `auto_recommend` 的节点（`ask=false`）：由 `ask_next()` 内部调用 `auto_recommend_choices()` 填值，不向用户提问。
  `topic_pool`/`allow_random` 来源走随机话题推荐，其它来源取解析出的前 N 个候选（单选 1 个、多选取 `max_choices`）。
  本包当前配置未启用此模式。

### 导出简报（交给 skill 主体读取，不依赖 LLM / openai）

```python
if session.is_intake_done():
    brief_path = session.export_brief()  # -> 写出 meta.brief_filename
```

`preview_brief()` 与 `export_brief()` 共用同一道前置校验：缺题、空答案、非法 id 一律抛
`ConfigError` 并点名题号 —— 不会拿 `scenarios[0]` 或 `mixed` 顶替。

> 设计要点：**完全不依赖任何 LLM / openai**。intake 只负责「参数收集」，产出的 Markdown 简报文件交给
> skill 主体读取并据此生成主持脚本，从而把「参数收集」与「内容生成」彻底解耦，也便于人工核对收集到的参数。

`SkillSession` 公共方法一览：

| 方法                                                  | 说明                                                                                                           |
|-------------------------------------------------------|----------------------------------------------------------------------------------------------------------------|
| `ask_next() -> list[dict]`                            | 返回当前问题**全部分组**负载；`[]` 表示 intake 完成                                                            |
| `submit(question_id, choices, replace=False) -> None` | 提交某分组答案（value/id 列表）；跨分组去重合并；超 `max_choices` 抛 `ConfigError`；`replace` 为换答案、非追加 |
| `is_intake_done() -> bool`                            | 全部问题已收集返回 `True`（用于 `export_brief` 守卫，与 `ask_next()==[]` 同源）                                |
| `preview_brief() -> str`                              | 返回与 `export_brief()` 相同的 Markdown 简报字符串，**不落盘**；intake 未完成时抛错                            |
| `export_brief(path=None) -> str`                      | 落盘 `meta.brief_filename`（默认写**记忆目录**，包内路径拒写）并返回路径；未完成时抛 `ConfigError`             |
| `init_skill(*, config_path=None)`                     | 构造本包 `SkillSession`（默认读 assets 内的本包配置）                                                          |

### 选项 value/label 约定（关键）

- `build_ask_payload` 每个选项带
  `{"value": <id>, "label": <展示>, "description": <备注>, "recommended": <bool>}`；
  `recommended` 只表示「该场地的推荐项被置顶」，答案仍须用户勾选。
- 宿主回传**选中的 `value`（id）** 给 `submit`；
- 若宿主（如原生 AskUserQuestion）只回传 `label`，需在桥接层做 `label→value` 映射后再 `submit`。

## 技能包文件清单

| 文件                                  | 角色                                                                                                          |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| `scripts/corner_config.py`            | 解析模块：JSON → `SkillConfig` + 查询 API；含本包身份常量（`SKILL_NAME` / `LANG` / `DEFAULT_CONFIG_NAME`）    |
| `assets/es-corner-config.json`        | 西语选择数据（唯一数据源）                                                                                    |
| `scripts/corner_skill.py`             | skill 主体：`SkillSession` 状态机 + 简报导出                                                                  |
| `scripts/corner_audit.py`             | 一致性守卫：schema 引用 + 包身份（一个配置 / 名称一致）+ 文档 ↔ 配置取值比对 + 内容纯度（不得引用他语言配置） |
| `assets/corner-config.schema.v1.json` | 配置的 JSON Schema（编辑器补全 / 校验用；解析层不读取；各包逐字节一致）                                       |
| `references/corner-architecture.md`   | 本规范                                                                                                        |
| `references/field-visit.md`           | 实地场景的取材、路线、场馆观察任务与现场清单（仅 `SKILL.md` 引用）                                            |
| `SKILL.md`                            | 工作流 / 风格散文（权威流程说明，数据外置）                                                                   |

运行自检（均用标准库，免装依赖）：

```bash
python scripts/corner_config.py                        # 加载 + 校验 assets/es-corner-config.json
python scripts/corner_config.py assets/es-corner-config.json   # 显式指定配置（等价）
python scripts/corner_skill.py                         # intake 状态机 + 简报导出
python scripts/corner_skill.py selftest                # 自动推荐配对 + 公共 API 自检
python scripts/corner_audit.py                         # 五段：schema → 身份 → 文档 ↔ 配置 → 引用 → 题库
```

`scripts/corner_audit.py` **只审计本包**，不与其他技能包交叉比对（每包自包含）。
检查按 schema → 身份 → 文档 ↔ 配置 → 引用 → 题库依次执行，**五段全部跑完才收尾**
（某段失败不截断后续段，一次报全）：

1. **schema 引用**：`$schema` 指向包内真实存在且可解析（带 `title`）的 JSON Schema，
   且配置齐备该 schema 的 `required` 顶层键。
2. **身份**：`assets/` 下恰好一个 `*-corner-config.json` 且名为 `es-corner-config.json`。
   `SKILL.md` frontmatter `name` == `SKILL_NAME` == `meta.skill_name`。
3. **文档 ↔ 配置**：逐项核对 SKILL.md 与配置是否对得上：
   - `meta.version` 自查 X.Y.Z 形态（版本号唯一真源在配置，frontmatter 不写）
   - `brief_filename`、`constraints`（人数 / 时长 / 选项上限 / 提示词条数）
   - `time_allocation` 逐行核对分钟与占比，且分钟合计须等于 `duration_minutes`、pct 合计 ≈ 1.0
   - `style.output_path_template` / `pos_groups` / `phase_labels`
   - `vocab_targets` 区间、`exam.levels` 标签
   - `scenarios` 每项文案、`field_visit` 的环节表 / 站数 / 单站时长 / 题量区间 / 站点节奏（配置缺这两个键时整段跳过）
   - `scenarios[].recommended_grammar` 的每个 `short`：「按场地推荐语法点」表按场地逐行比对
   - `scenarios[].topics` 的每个默认话题：「默认话题」表按场地逐行比对
   - SKILL.md「交互契约」表中每题的 `ask` 标注
   - 内容纯度：包内任何 `.md` / `.py` / `.json` 都不得出现别的语言配置文件名；
     包内也不许出现产出物（`docs/<lang>-*.md`）与运行期文件（记忆 / 简报）——
     整包会被同步到宿主技能目录，这些都会被当资产带走。
4. **引用**：正文里出现的 `Qn` 必须在 `question_plan` 里；`submit()` 的实参必须是语义键或
   存在的题号（题号会随加题顺延，键不会）；`field-visit.md` 必须列全配置里的每个场馆。
5. **题库**：`assets/questions/*.json` 逐份过 `corner_bank.validate_bank`（题库坏了，产出的 md 必然跟着坏）。

报出不一致时退出码 `1`；自检自身跑不下去（包布局不对、配置或正文读不了）时退出码 `2`。两者必须分得开：
`1` 要你改包，`2` 要你先修好自检的输入。输出只有两种行：`✗` 是报出的不一致（决定退出码），
`○` 是「这一段没验」的告知（不影响退出码）。
`○` 目前只有一种来源：`$schema` 写成 URL 时本包解析不了它，引用与必填键两层校验都被跳过。
**跳过不等于校验过** —— 这正是它不叫 `✓` 的原因。

## 本包实例取值

| 项                          | 本包取值                                                                                                                                  |
| --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `meta.skill_name`           | `anchor-spanish`                                                                                                                          |
| `meta.source_of_truth`      | `skills/anchor-spanish/assets/es-corner-config.json`（JSON 自身为唯一数据源）                                                             |
| `meta.brief_filename`       | `es-corner-brief.md`                                                                                                                      |
| `grammar_points`（一级 id） | `adj_adv` / `indicativo` / `pronombres` / `relativas_conj` / `modos` / `no_finitas_pasiva` / `fragmentos`（各含西语二级条目）             |
| `exam.levels`               | `DELE B1` / `DELE B2` / `DELE C1` / `DELE C2`                                                                                             |
| `question_plan`             | Q1 场地 → Q2 城市 → Q3 场馆 → Q4 一级语法点 → Q5 二级条目 → Q6 水平 → **Q7 话题 `ask:true, source:"topic_pool", allow_random`** → Q8 规模 |
| `style.pure_spanish`        | `true`（产出语言：西班牙语）                                                                                                              |
| `style.phase_labels`        | `Apertura` / `Rompehielos` / `Tema` / `Discusión` / `Cierre` / `Acogida` / `Estación`                                                     |
| `scenarios`                 | `table` 圆桌讨论（室内） / `outdoor` 户外行走 / `museum` 历史博物馆 / `gallery` 艺术博物馆 / `science` 科技博物馆                         |
| `field_visit`               | `applies_to = [outdoor, museum, gallery, science]`；5 站 / 每站 14 分钟 / 每站 2–3 题；环节 8 + 70 + 12 = 90 分钟                         |
| `cities` / `venues`         | `paris` / `beijing` / `shanghai` 三城；九馆按类型 × 城市挂在 `venues`，题库文件名 = 类型-城市-场馆                                        |
| `style.pos_groups`          | `Sustantivos` / `Verbos` / `Adjetivos` / `Adverbios` / `Preposiciones·Conjunciones` / `Pronombres` / `Otros`                              |
| `style.i18n`                | 所有简报展示文案（标题、约束、已收集参数、产出要求、rubric 行等）均为西语，由解析层统一渲染                                               |

```python
from corner_config import load_config

cfg = load_config()  # 默认路径由 assets_dir() 解析
from corner_skill import init_skill

session = init_skill()  # 等价：加载 + 构造 SkillSession
```

## 按语法点的题型骨架（由 SKILL.md 附录 A 下沉）

由 `SKILL.md` 附录 A 下沉而来：一次生成只用到其中几行，正文里不必常驻。

每条语法点给出 3 档难度骨架；使用时把 {S} 换成本次话题，并打上对应 DELE 标签：

| 语法点           | 易（B1）骨架                         | 中（B2）骨架                                | 难（C1 / C2）骨架                                |
| ---------------- | ------------------------------------ | ------------------------------------------- | ------------------------------------------------ |
| 简单过去时       | *¿Qué hiciste respecto a {S}?*       | *Cuenta una anécdota sobre {S}.*            | *¿En qué cambió {S} tu manera de ver las cosas?* |
| 未完成过去时     | *¿Qué hacías de niño con {S}?*       | *Describe cómo era {S} antes.*              | *¿Cómo ha evolucionado {S} con el tiempo?*       |
| 条件式           | *Si tuvieras…, ¿qué harías con {S}?* | *¿Qué le aconsejarías a alguien sobre {S}?* | *¿Y si {S} no existiera, cómo viviríamos?*       |
| 虚拟式           | *Es necesario que… para {S}.*        | *Dudo que {S} sea fácil.*                   | *Aunque digan que {S},…*                         |
| 比较级           | *¿Prefieres {S} o {S2}?*             | *¿En qué es {S} mejor que {S2}?*            | *¿Qué modelo de {S} se impone?*                  |
| ser vs estar     | *¿Cómo es {S}?*                      | *¿Cómo está {S} hoy?*                       | *¿En qué estado quedó {S}?*                      |
| por vs para      | *¿Para qué sirve {S}?*               | *¿Por qué importa {S}?*                     | *¿Hasta qué punto cambia {S} por/debido a algo?* |
| 疑问句           | *¿Qué opinas de {S}?*                | *¿Cómo explicas {S}?*                       | *¿Hasta dónde llegarías por {S}?*                |
| 宾语代词         | *¿Lo has hecho por {S}?*             | *Nos lo explicaron sobre {S}.*              | *Lo que se ha sacado de {S}…*                    |
| 将来时           | *¿Qué harás con {S}?*                | *¿Cuándo empezarás {S}?*                    | *¿Cómo será {S} dentro de diez años?*            |
| 人称 a           | *¿A quién admiras respecto a {S}?*   | *¿A quién le contarías {S}?*                | *¿A qué personas afecta {S}?*                    |
| 被动             | *{S} suele malinterpretarse.*        | *Se ha decidido algo sobre {S}.*            | *¿Cómo percibe la sociedad {S}?*                 |
| 连词从句         | *Porque {S}…*                        | *Aunque {S},…*                              | *A condición de que {S}, ¿qué haríamos?*         |
| 数字 / 量词      | *¿Cuántos/as {S}?*                   | *La mayoría de los {S} son…*                | *¿Cuál es el equilibrio justo de {S}?*           |
| gerundio（进行） | *Haciendo {S}, se aprende…*          | *{S} se entiende actuando.*                 | *Sigue haciendo {S}, pero…*                      |

> 骨架仅供启发；实际生成时结合话题与所选水平微调。
