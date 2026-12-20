---
name: project-typ
description: 编写与修改 Typst 课件时使用。规定代码/图片/数据三类外部文件的存放位置与引入方式，并要求在自定义函数前先检索 qooklet 与 touying-quick 的已有实现。触发词：Typst、typ、讲义、课件、幻灯片、touying、qooklet、.typ、figure、tableq、read()。
agent_created: true
---

# Typst 课件编写规则

**技能类型**：混合型 —— 七条硬规则管「资源放哪、怎么引、字形怎么保」（三类外部文件、相对路径、绝不内联），工序管骨架照抄与编译校验的顺序。

所有仓库的 `.typ` 文件分两种形态，规则不同：

| 形态         | 特征                                                                 | 典型文件                           |
| ------------ | -------------------------------------------------------------------- | ---------------------------------- |
| **幻灯片**   | 首行为 `#import "lib/lib.typ": *` + `#show: touying-quick.with(...)` | `v01-环境搭建.typ`、`m01-绪论.typ` |
| **章节片段** | 无文件头，直接用 `#include` 拉进来                                   | `z-Python环境搭建.typ`             |

两者的资源规则完全一致：**一切外部内容都放在仓库根的对应目录里，用相对路径引入，绝不内联进 `.typ`。**
（deck 收在子目录时路径要改写 `../`，机制与代价见「deck 骨架」。）

## 七条硬规则

「自定义函数」一条管**动手前先查什么**；「代码」「图片」「数据」三条管**资源怎么放、怎么引**；
「字形」一条管**特殊字符为什么必须自己盯**；「文字」一条管**文字怎么改**；「结果」一条管**结果怎么汇报**。

### 自定义函数：先查包，再动手

**在写任何 `#let my-helper(...) = ...` 之前，必须先检索 qooklet 与 touying-quick 是否已经有实现。**
绝大多数排版需求（表格、代码块、提示框、公式编号、图表引用）这两个包都已经解决，重复造轮子会导致
版式不一致。

检索顺序（包装在哪、怎么定位，见 `references/packages.md`）：

1. **先看 `lib/lib.typ`** —— 仓库已经把常用能力通过 `#import "lib/lib.typ": *` 全部转发进来，
   绝大多数情况下直接用即可。
2. **查 `packages/local/<pkg>/` 的 `src/utils.typ` 与 `src/lib.typ`** —— 这里能看到全部导出符号。
3. **再查 `packages/preview/<pkg>/<version>/`** —— 版本更多，`preview` 下是各版本的完整快照。
4. 只有以上都没有，才自己写，并放到**仓库的 `lib/`** 里（而不是散落在章节文件中）。

需要具体签名时才翻 `references/packages.md` —— qooklet / touying-quick / theorion 三个包的完整导出符号
与配置字段都在那里。课件里最常用的只有五个：`tableq()`、`code()`、`ctext()`、
提示框（`tip` / `note` / `quote` / `warning` / `caution`）、`touying-quick.with(...)`。

> 注意 `code()`、`ctext()`、`tableq()` 在 qooklet 与 touying-quick 中**各有一份同名实现**，
> 课件里通过 `lib/lib.typ` 引入，deck 场景生效的是 touying-quick 版本，无需关心来源。
> 但 `ctext()` 更推荐直接写 `ctext("色泽")`（数学模式里用 CJK 的惯用写法）。

语音类图表（音位表、元音舌位、历时声变、VOT 时间线）不属于上面几个包，走 phonokit：
配方、四张图的分工与全部踩坑见 `references/phonokit.md` —— **元音舌位图不要用 `vowels()`**，
它会把同点异圆唇的对立音画成一个黑点、且不认长音 `ː`。

### 代码：存文件，用 `read()` 取回

写代码示例时，**不要把代码内联在 `.typ` 里**。先把代码落成真实文件，再用 `read()` 引入。

| 内容                         | 存放目录            | 引入方式                          |
| ---------------------------- | ------------------- | --------------------------------- |
| 课件演示用的 Python 脚本     | `python/`           | `read("python/xxx.py")`           |
| 教材配套示例脚本             | `book/<主题>/`      | `read("book/<主题>/xxx.py")`      |
| Blender 脚本（bpy 合成数据） | `blender/`          | `read("blender/xxx.py")`          |
| 工具/维护脚本（非课件内容）  | `code/`             | 一般不在课件里展示                |

`python/` 与 `blender/` 的文件按 `vNN_主题.py` 命名（如 `v01_3_pixel.py`、`v04_blender_morphology.py`），
与对应章节号对齐。

`book/` 是教材配套示例，**只保留「主题目录一层」**（`book/<主题>/<文件>`，不再有更深的嵌套）；
新增示例脚本时按此层级放，不要再建节目录。这些脚本换个目录就取不到图，原因与调用方式见「踩坑点」。

三种写法，按场合选：

```typst
// 最简：一行直接出代码块
#code(read("blender/v01_blender_object.py"))

// 常用：先绑定变量，便于一个页面复用或做字号控制
#[
  #set text(size: 12pt)
  #let codepy = read("python/v01_3_pixel.py")
  #code(codepy)
]

// 需要换语言高亮时显式指定（默认就是 python）
#code(read("blender/bpy_spiral.py"), lang: "python", width: 92%)
```

`code()` 由 touying-quick 提供（灰底、圆角、可断页），等价于 `block() + raw(block: true)`。

> ⚠️ **约定是相对仓库根**，但 Typst 实际按**写这句话的文件**解析路径 —— 实测：子目录里的片段写
> `read("root-marker.txt")`，报错找的是 `<片段目录>\root-marker.txt`。deck 与片段都在仓库根时两者等价，
> `v01-环境搭建.typ` 里就该写 `read("blender/v01_blender_object.py")` 而不是 `../blender/...`；
> deck 一旦挪进子目录，整套路径要改成 `../` 并从仓库根带 `--root .` 编译。不要用 `@filename:line` 或绝对路径。

代码量较大时（超过约 20 行）改用两栏版式，左栏放代码、右栏放结果图；模板直接照抄「分栏块」。

**被 `read()` 引用的代码里，不出现连续的单行注释** —— 一行只留一条 `#`，相邻两行不叠注释。
这些注释会原样贴在幻灯片上，连续 `#` 白占版面、把代码挤到下一页。压成一行的三种写法：

| 原样                                                  | 改后                                                                   |
| ----------------------------------------------------- | ---------------------------------------------------------------------- |
| 文件头「用途」+「Run 命令」两行 banner                | 改 **module docstring**（`"""…"""`，后接一空行 —— `ruff format` 要求） |
| 分节标记 + 紧随的步骤说明                             | 合成一行：`# --- embed --- step 1: array filled with 254`              |
| `# print(x)` / `# cv2.imshow(...)` 整行注释掉的死代码 | **直接删**（旁边通常已有真正的调用）                                   |

合并时保留带信息的那个词（步骤编号、`no-op`、阈值范围），不要只是拼接原文。
批量处理用 `scripts/comment_runs.py`（`scan` → 填 map → `apply` → `verify`），不要手改：
它按**块内容**查表而不是按行号，写回是字节级的，能保住 CRLF/LF。

### 图片：存 `images/`，`figure` 包 `image`

```typst
#figure(
  image("images/logo-opencv.png", height: 40%),
  caption: none,
)
```

- 图片一律放 `images/`，引用 `image("images/xxx.png", ...)`。
- **默认 `caption: none`** —— 课件图片通常不需要图注；确需图注时才写 `caption: "..."`。
- **`height` / `width` 只写百分数。** 量级如 `40%` / `50%` / `80%` / `100%`，取值以 **5 的倍数**为准，
  **不写 `pt` / `em` / `cm` / `mm` / `in` / `auto`** —— 图片尺寸一律随容器伸缩，基准由版式决定；
  写死绝对计量后，换模板、改字号、改栏数都会立刻失真。宽度同理（`width: 60%`）。
- **基准是「容器高」，不是「剩余空间」，也不是页高。** 图排在文字之后不会自动缩小，
  所以文字多、图又大的页仍会溢出。要换算 pt → % 必须先实测该模板的基准：
  测法是在真 deck 里把待测图临时换成一张纯色探针图、写 `height: 100%`，编译后量它的像素高。
- **整页图取 `height`，栏内图取 `width`。** 高度比例随页面剩余空间漂移，宽度比例只随栏宽走，
  栏里放图给 `width: N%` 最稳。整页图后紧跟大段正文时中间插 `#pagebreak(weak: true)`，
  否则图占上半、文字挤下半，两头留白。图 helper（`tall` / `pic` / `art`）见 `references/deck-layout.md`。
- **不要单独写 `#image(...)`** —— 一律用 `#figure(...)` 包住，以保持版式与计数行为一致。
- 常用素材命名：`ai-*`、`bm-*`（生物医学）、`blender-*`、`app-cv-*`。新增前先确认 `images/` 里没有可复用的。
- **有些仓库把截图按主题收在子目录**（camp 是 `vscode/images/`，与 `vscode/*.md` 共用同一批素材），
  动笔前先看仓库现状，别在 `images/` 下另建一份副本。
- `images/` 被 `.gitignore` 忽略（**不在 git 里**），删图前先看「踩坑点」。PNG 已用 oxipng 无损压过，
  重新生成或新增大量 PNG 后可以再压一遍：`python code/oxipng_images.py --days 7`（干跑），
  加 `--apply` 落盘（会先备份到 `.tmp/backup-images-oxipng/`，压完逐张比像素）。

### 数据：存 `data/`，优先 CSV

```typst
#let data = csv("data/algo-expr.csv")
#figure(
  tableq(data, 3),
  caption: "运算表达式",
)
```

- 数据一律放 `data/`，**优先 CSV**。
- **所有表格一律用 `#figure(table(...))` 包住，不裸写 `table(...)`** —— figure 把表格当作 body 并居中，
  裸 table 靠左。CSV 的 `tableq()`、手写 `table()`、xlsx 的 `xlsx-parser()` 三种都是 figure 的 body，
  写法见 `references/syntax.md`「表格」；qooklet 书稿里 figure 被模板改成左对齐，居中另按
  `references/phonokit.md`「落位与校验」在 figure 内部处理。
- CSV **第一行是表头**，`csv()` 读回来即可直接喂给 `tableq(data, 列数)`。
- 需要表格编号/引用时用 `figure(tableq(...), caption: "标题", supplement: "Table", kind: table)`；
  课件里更常见的是 `figure(tableq(...), caption: "...")`。
- 手写表格（少量、无外部数据）写 `#figure(table(columns: (auto,) * n, stroke: table-three-line(rgb("000")), ...), caption: none)`。
  **列宽一律 `(auto,) * n`，n 取实际列数**（五列表写 `* 5`）。不写简写 `columns: n`，也不用 `(1fr,) * n`
  或从 Excel 换算来的 `pt` 定宽 —— `1fr` 把表拉满正文宽、`pt` 是魔数，而 `auto` 让表按内容收缩居中，
  与仍留在 xlsx 的表视觉一致。代价是表间同名列宽不齐，接受。
- 只有确实需要多工作表或单元格公式时才用 `xlsx`；`encoding: none` 是必需的（否则二进制被当文本解码）。
  写法见 `references/syntax.md` 的「表格」节。
- **从 xlsx 来的密表三件事必须自己做**：`parse-table-style: false` + `parse-stroke: false`（不关就继承
  Excel 列宽，整表横向顶出页边）、显式 `inset`（默认值字贴边框）、`#set text(size: 11pt)` 包住 ——
  **11pt 是投影可读下限**，压到 8.5–10pt 的表在评审里一律判硬伤；要低于 11pt 说明该删行或拆页。
  档位与实测记录见 `references/deck-layout.md`「密表」。

> 仓库根有 `.gitignore`，`images/` 与 `output/` 不入库；数据文件在 `data/` 下正常纳入版本管理。

### 字形：特殊字符要显式换字体，别信回退

**CJK 主字体里的「形似」字形不会报错。** IPA、希腊字母、Latin Extended、卢恩字母在宋体下常被同形替换或
落回退字体：`θ` 画成无横杠的椭圆（投影时读者认作「0」）、`ǣ` 成豆腐块、构拟号 `*` 排成「×」——
实测这些**全部 0 error 0 warning**。唯一会出声的是字体名本身不存在（`warning: unknown font family`），
所以「编译干净」只证明族名可解析，**不证明字形正确**。

- 含特殊字符的 deck 在文件级加一条 regex show 规则，把 IPA / Greek / Latin Ext 几段码位交给西文字体，
  且**放在 `#show: touying-quick` 之前**（码位区间、`size` 补偿值见 `references/deck-layout.md`「字形」）。
- 换字体前先确认族名在册：`typst fonts --font-path "C:/Windows/Fonts"`，别用「装了宋体就都有」推断。
- 英文整段（引文、词表、诗歌对照）的 `font` 与 `lang` 要**一起写**
  （`#set text(font: "Times New Roman", lang: "en")`）；只写 `lang`，`’` 与 `—` 仍取 CJK 全角字形。
- 含特殊字符的页交付前按 **220ppi** 单页放大复核 —— 100ppi 看不出 `θ` 与 `0` 的差别。

### 文字：不要切分长句

**不要把长句拆成短句。** 保持原有的句子结构与表达节奏，一个完整语义就是一个句子。

```typst
// ✗ 错：把一个长句切碎
本方法先对图像做高斯滤波。然后计算梯度。再抑制非极大值。最后双阈值连接边缘。

// ✓ 对：保持一个完整长句
本方法先对图像做高斯滤波，然后计算梯度并抑制非极大值，最后通过双阈值连接得到边缘。
```

- 存量的 `.typ` 与 `python/`、`blender/` 源码里的中文语句**一律保持原样**，不做「短句化」改写。
- 涉及代码时同理：只改代码本身需要的部分，不顺手重排注释与文档字符串的句读。
- 需要断句时用**逗号、顿号或分号**维持单句，而不是用句号拆成多句。

### 结果：编译后不要展示 PDF

**编译只是为了验证能否通过，不要用 `present_files` 把产出的 PDF 推给用户，也不要在回复里附图。**
用户在自己的 IDE / 阅读器里看稿，助手弹出 PDF 只会打断工作流。

- 编译产物写到临时路径即可（如 `output/` 或 `/tmp/`），不必留在仓库根。
- 汇报时**只给结论**：编译是否通过、报错在第几行、`slide_qa.py` 报了哪些页。
- 需要用户确认版式时，描述清楚问题所在（页码 + 现象），让用户自己打开看，而不是把文件塞过去。
- 同理，`typst compile` 导出的 PNG 序列也只作为 `slide_qa.py` 的中间产物，不单独展示。

## deck 骨架（照抄）

```typst
#import "lib/lib.typ": *

#show: touying-quick.with(
  title: "章节标题",
  info: info-cv,          // 见 lib/info.toml，决定页脚/作者/系列名/语言
  bgimg: bghexagon,           // bgsky | bghexagon | bgbook | bgyellowish
)

== 教学目标 <touying:hidden>

= 一级标题（自动成章节扉页）
== 二级标题（自动成内容页）
=== 三级标题（拆页）
```

- `info` 由 `lib/info.toml` 提供，已定义：`info-intro`、`info-cv`、`info-ml`、`info-biomed`、
  `info-algo`、`info-extra`、`info-extrax`、`info-philos`、`info-shakesp`、`info-public`、`info-dialog`。

- **变体：deck 收在子目录**（`langs` 是 `slides/`，正文 `.typ` 留在仓库根）。头两行写成
  `#import "../lib/lib.typ": *` + `#import "@preview/touying-quick:0.5.0": *`，`info` 就地写
  `#let info-slide = (title:, author:, institution:, footer:, ending:, lang:)`，素材一律
  `../images/…` / `../data/…`，且**编译必须从仓库根跑并带 `--root .`**（`slide_qa.py` 一类脚本同理）。
  另两条硬约束：**`subtitle` 留空时模板取 `info.series`**，手写 dict 缺这个键直接
  `error: dictionary does not contain key "series"`；**页数账 = 封面 1 + 目录 1 + 章节扉页 n + 内容页 m +
  结束 1**，touying-quick 自己补这三类页，对不上就是某页被自动拆开。骨架全文见 `references/deck-layout.md`。

- **一句式的教学提示用 `note[...]`**，危险/易错点用 `warning[...]` / `caution[...]`。

- **`#tip[...]` 默认外面包一层 `#[ … ]`，块首写 `#set text(size: 14pt)`**（2026-09-25 定），
  不要裸写 `#tip[...]`：

  ```typst
  #[
    #set text(size: 14pt)
    #tip[
      ...
    ]
  ]
  ```

- 分栏页用 `#columns()[...]`：摘掉外壳（高度 auto）的块**栏与栏之间必须加 `#colbreak()`**；
  保留 `#block(height: …)` 外壳的块则**一个都不加**，分栏交给块高，见下节。

### 分栏块：裸 `columns()` + `#colbreak()`；块内有有序列表的例外

分栏块默认写成这样（2026-09-24 起；旧的 `#block(height: ..., columns()[…])` 由下面的脚本全数摘掉外层）。
**唯一的例外是块里带有序列表（`+` / `1.`）—— 这类块保留外壳不摘（2026-09-25 补），见下**：

```typst
#columns()[
  #set text(size: 18pt)

  #[
    #set text(size: 12pt)
    #set par(leading: 0.62em)
    #code(read("book/06_object_counting/ex6.7_threshold_binary.py"))
  ]
  #colbreak()

  #[
    #align(center + horizon)[
      #figure(image("images/v03-ex6.7-threshold-binary.png", width: 100%), caption: none)
    ]
  ]
]
```

**例外：块里有有序列表（`+` / `1.`）时，保留外壳 `#block(height: ..., columns()[…])`，不要摘掉；
块内也不写 `#colbreak()`，分栏完全交给块高。**

```typst
#block(height: ..., columns()[
  #set text(size: 18pt)

  + 半监督学习
  + 无监督学习
  + 强化学习


  右栏内容
])
```

**结论：不摘外壳、不插 `#colbreak()`，高度维持原值（常见 `18em`）。** 两条都是老写法（2026-09-24
之前就是这样）；为什么这类块必须与普通块分开处理，见「踩坑点」。

写法要点六条，背后的实测记录都在「踩坑点」：

1. **不要套 `#block(height: …)`（块内有有序列表时除外，见上），也不要用 `#grid(columns: (a, b), column-gutter: …)`。**
   高度交给内容自己决定；`columns()` 两侧等宽、**没有列宽比参数** —— 写 `#columns(columns: (1fr, 2fr))`
   在 Typst 0.15.1 直接报 `error: unexpected argument: columns`（实测，裸文档与 touying deck 同样报错），
   touying-quick 也没有另外封一层。确实要不等宽时才退回 `#grid`（它不认 `#colbreak()`），见
   `references/deck-layout.md`「不等宽分栏」。
   （`#block(height: …)` 仍可给**单栏**内容限高，见 `references/syntax.md`。）
2. **每栏之间必须写 `#colbreak()`** —— 只针对**摘掉外壳、高度 auto** 的块；保留 `block(height: …)`
   的块一个都不写。用默认的弱分栏（`#colbreak()` 而非 `#colbreak(weak: false)`）：前一栏恰好满栏时
   不会多切出一个空栏。**多栏块要写 n−1 个**——`columns(3)` 两个、`columns(4)` 三个，改写时按栏数逐个补。
3. **每栏用 `#[ … ]` 包住。** `columns()` 只接受**一个**内容块（写 `columns()[a][b]` 是语法错误），
   且块内 `#set` 会一直向后生效；包一层才能让左栏的字号 / 行距不串到右栏。
4. **`height` / `width` 依旧只写百分数（「图片」），但摘壳后数值要重新标定。**
   想让图占满一栏，直接给**栏宽**比例最省事：`image(…, width: 90%)` —— 宽度比例只随栏宽走，
   不随页面剩余高度漂移，比 `height: N%` 稳。
   （**保留外壳的块不受这条影响**：百分比基准仍是块高 `18em`，原样写百分比即可。）
5. **块的最后一栏放图，最容易触发续页。** 图比文字高，接在文字后面就顶破当页；把 `#colbreak()`
   挪到图前面、让图独占一栏（示例页「左代码 + 右结果图」本来就是这个排法）。
6. **这一行是 deck 的档位，书稿不写。** 同模板的 `book-*` 系列是 qooklet 书稿（`chapter-style` /
   `appendix-style`），正文字号由 `styles.sizes.context` 统一下发，摘壳时**不要补 `#set text`**。
   书稿另有两处不同（无 `code/` 脚本、分栏点手工定），见 `references/syntax.md`「书稿」节。

存量课件从旧写法批量摘壳的脚本、分栏点算法，以及「比像素确认没改坏」的流程，见
`references/syntax.md` 的「控制单页容量」节。两条判据这里也照用：**块内有 `+` / `1.` 有序列表的一律跳过**；
不给 `--splits` 时，**没有 `#colbreak()` 的块一律跳过**（固定高度是它唯一的分栏依据，摘壳会整块塌进第一栏）。

## 编译与校验

```bash
# 编译（Windows 必须带字体路径，否则中文缺字）
typst compile --font-path "C:/Windows/Fonts" v01-环境搭建.typ

# deck 收在子目录时：从仓库根编译并放开读盘边界（缺 --root . 会被沙箱挡掉 ../images/…）
typst compile --root . --font-path "C:/Windows/Fonts" slides/slide-en-05-grimm-law.typ

# 换字体前先确认族名在册（写错族名只有 warning，缺字形连 warning 都没有）
typst fonts --font-path "C:/Windows/Fonts"     # 在清单里找目标族名，本机共 214 个族

# 渲染 + 版式体检（页脚侵入、空白残页、固定高度块超容）
python code/slide_qa.py v05-几何变换.typ
python code/slide_qa.py --all

# 示例页专检：单页版式（左代码 + 右结果图）的左栏代码是否超出分栏区（Typst 实测行高）
python code/check_example_fit.py
python code/check_example_fit.py --margin 60      # 只列余量 < 60pt 的
```

**stderr 必须收进管道再看**（PowerShell：`typst compile … 2>&1 | Out-String`）—— 只看 exit code 会漏掉
`warning: unknown font family`。渲染复核的三档 ppi（100 全量 / 120 密表 / 220 特殊字符）分工见
`references/deck-layout.md`「复核档位与施工纪律」。

> `code/asset_check.py`（资源引用断链检查）**当前不存在** —— 别按旧文档调用它。

**批量改一批 `.typ` 时的验证配方**（渲染基线、逐页 md5、触边检测、页数比对）见 `references/syntax.md`。

## 格式化：typstyle

**改完 `.typ` 要跑 typstyle。** 命令：`typstyle --check .`（只读）、`typstyle --diff <f>`（只读预览）、
`typstyle -i <f>`（落盘）。

**名单会随文件改名、拆分而漂移，别照抄。** 动手前现查一次：读字节，看 `\r\n` 个数是否等于 `\n` 个数
（相等才是纯 CRLF）。

```python
# 格式化后把 CRLF 文件的换行还原
p.write_text(p.read_text(encoding="utf-8"), encoding="utf-8", newline="\r\n")
```

还原之后还有两个会骗人的判断，见「踩坑点」。其他要点：

- 默认会**按字母重排 import 项目**；需保持原顺序时加 `--no-reorder-import-items`。
- 格式化是**渲染中性**的：本仓库 54 个可编译文件格式化前后渲染 PDF 内容逐字节一致。

## 检查清单

生成或修改 `.typ` 后逐条核对：

- [ ] 代码没有内联，全部落在 `python/` 或 `blender/`，用 `read("...")` 引入
- [ ] 所有 `read()` / `image()` / `csv()` 指向真实文件；路径按**写这句话的文件**解析 —— deck 在根目录时等于
      仓库根相对，deck 在子目录（`slides/`）时要写 `../` 并从根带 `--root .` 编译，
      且 `subtitle` 与 `info.series` 至少有一个
- [ ] 含 IPA / Greek / Latin-Ext / 古文字的页：已加字形 show 规则，族名经 `typst fonts` 确认在册，
      并按 **220ppi** 复核（0 warning 不代表字形正确）
- [ ] xlsx 密表：`parse-table-style: false` + `parse-stroke: false` + 显式 `inset`，字号 **≥ 11pt**
- [ ] 新增函数前已检索 qooklet / touying-quick；重复实现的已删除，改用包的版本
- [ ] 图片放在 `images/`，用 `figure(image(...), caption: none)` 包裹，`height` / `width` 只用百分数
      且以 **5 的倍数**为准（40%~100%），没有 `pt` / `em` / `auto`
- [ ] 数据放在 `data/`，是 CSV；**所有表格（含 `tableq()`、手写表、xlsx）都包在 `#figure(table(...))` 里居中**，
      没有裸写的 `table(...)`（`tableq(data, 列数)`，手写表列宽一律 `(auto,) * n`）
- [ ] 中文长句保持完整，未被切分成短句
- [ ] 分栏块二选一：**摘壳的**用裸 `columns()`（不套 `block(height:)`）且**每栏之间都有 `#colbreak()`**（n 栏块 n−1 个）；**块内有有序列表的**保留 `#block(height: ..., …)` 且**一个 `#colbreak()` 都不加**。两种都每栏用 `#[ … ]` 包住
- [ ] 分栏块里图片的 `height` / `width` 只用百分数（无绝对 `pt` / `em`）；摘过外壳的块，数值已按新基准重新标定
- [ ] `#columns()[]` 的内容块首行有 `#set text(size: …)`，值等于本仓正文档字号（camp 是 `18pt`，**先核过再填**；
      某栏要别的字号时在该栏的 `#[ … ]` 里覆盖；**书稿仓库、以及正文档就是默认 10.5pt 的 deck，都不写这一行**）
- [ ] 每个 `#tip[...]` 都外包 `#[ … ]`，且里面写了 `#set text(size: 14pt)`
- [ ] 改了**被 `read()` 引用**的 `.py`（哪怕只动注释）后，已重编译该 deck 并逐份比对页数 ——
      代码块按**列宽**折行，英文注释同义改写后常比中文更长（CJK 占 2 列），会撑高代码块并触发
      Typst 自动拆页（实测 v05 一册 41 页涨到 44 页）；注释变短则带动同页内容上移。页数必须比，
      且要确认真变的只是含该代码块的页
- [ ] 页数与改写前逐份比对过；**多出来的页都是「续页」**，且原版那一页确实在丢内容（不是改坏版面）；
      同一文件的多页改动是**顺序编辑或整文件重写**（并行 Edit 会静默丢页）
- [ ] 改了**片段**文件时，结论是在**父 deck** 里得出的（片段单独编译出的是 A4 文档，页数结论无效）
- [ ] 已跑 typstyle；**换行符与改前一致**：原本 CRLF 的还原 CRLF（typstyle 会转成 LF），原本 LF 的还原 LF
      （编辑工具会把 LF 写成 CRLF）
- [ ] 用 `--font-path "C:/Windows/Fonts"` 编译通过，且 `code/slide_qa.py` 无超容告警
- [ ] **没有**用 `present_files` 展示编译产出的 PDF / PNG

## 踩坑点

都是版式、工具与仓库的实际行为，不是偏好。信息密度最高的部分就在这里，发现一个加一个，
写成「现象 → 原因 → 对策」。

- **章节片段单独编译 ≠ 真实渲染，批量验证时会得出错误结论。**
  现象：改一批 `.typ` 后逐册比对页数，几个 `z-*` / `a02-知识表示` 一类文件「页数从 3 涨到 4、9 涨到 11」，
  看着像改坏了；放进父 deck 却分毫未变。
  原因：**章节片段没有 `#show: touying-quick`**，是被父 deck `#include` 进来的；单独 `typst compile`
  出的是 A4 普通文档，页面几何、`#columns()` 的可用高度、`height: N%` 的基准全都不是 deck 的值。
  对策：先按「有没有 `#show: touying-quick`」把文件分成**整册**与**片段**；片段一律在**父 deck** 里验证 ——
  把片段 `HEAD` 版另存为仓库根的 `zzh-<片段名>`（相对路径不变），复制父 deck 并把 `#include "<片段>"`
  换成 `zzh-<片段>`，两份都渲染后逐页比。
- **`#colbreak()` 会把有序列表拦腰截断。**
  现象：右栏的编号从 `1.` 重新开始，而原版是 `3.`（`zz-t1`、右栏 `1. 半监督`）。
  原因：`#colbreak()` 是**块级元素**，插在列表中间就把列表切成两个。
  对策：块内有 `+` / `1.` 时保留 `#block(height: ..., columns()[…])` 外壳，既不摘壳也不插
  `#colbreak()`，分栏交给块高（「分栏块」）。硬摘外壳的代价量过：得在断点后补 `#set enum(start: N)` 续号，
  试过的两条变体（`#colbreak()` 粘在行尾、缩进到项内容列）编号虽然连续，但右栏整体低一行。
- **摘掉限高又不写 `#colbreak()`，内容会全堆在第一栏。**
  现象：右栏空着，后续内容全部挤在左栏里。
  原因：高度变成 auto 之后 `columns()` 是**流式分栏**，不显式分栏就根本不会流向下一栏——静默改版面。
  对策：摘壳的块每栏之间写 `#colbreak()`，n 栏写 n−1 个；保留外壳的块一个都不写。
- **摘壳会挪动栏内文字，页数却不变。**
  现象：`block(height: N, columns())` 改成裸 `columns()` 后，同页左栏文字整体上移（实测 −8 ~ −67px @96ppi），
  右栏的图与紧邻块的文字也各挪数 px；页数与内容一字未动。
  原因：固定高度下栏内容相对块框有垂直偏移（内容高于块高时最明显），转 auto 后又换成**顶对齐** + 自然块高。
  对策：预期位移。判据用「页数不变 + 墨迹区段一一对应 + 页脚不侵入」，别拿逐字节相同当标准
  （实测 25 页里 21 页逐字节一致，差异全落在被改的 4 页上）。
- **摘壳后照抄旧的百分比，图会撑破版面。**
  现象：原样搬过来的 `height: 40%` 在新写法下溢出或变形。
  原因：百分比基准从块高 H 变成**页面（栏）内可用高度**，照抄旧值通常偏大。
  对策：按渲染结果重新标定到不溢出、不变形为止；想占满一栏就改给栏宽比例（`width: 90%`）。
- **页数变多不一定是改坏了。**
  现象：摘壳后多出一页，页眉标题与上一页相同，看着像多出一张空页。
  原因：auto 高度受当页剩余空间限制，装不下就另起一页；而旧写法本来就在**丢内容**
  （`#block(height: 17em)` 装不下 21 行代码，尾部 4 行被裁在页外）。
  对策：跟旧版逐页比像素，确认多出来的那页是「内容回来了」的续页。camp 的 `技能-编程环境.typ`
  有两页正是如此——内容回来了，代价是多一张续页。
  **判据可以量化**：扫一遍渲染图的墨水密度，低墨水页的个数应当正好等于「章节扉页数 + 结束页数」，
  多出来的就是残页。扫法见 `references/syntax.md` 的「用墨水密度定位残页」。
- **`typstyle` 已经把 CRLF 转成了 LF，`--check` 却还在报同一批文件。**
  现象：还原 CRLF 后，`typstyle --check .` 一直报这 12 个文件待格式化。
  原因：报的是换行差异，不是内容未格式化；typstyle 无条件把 CRLF 转成 LF。
  对策：判断「内容是否已格式化」的正确做法是读成文本、以 `newline="\n"` 写临时文件再 `--check`，
  返回 0 即已格式化。
- **比对渲染 PDF 会因时间戳误报差异。**
  现象：内容没变，两份 PDF 比不一致。
  原因：`/CreationDate`、`/ModDate`、`D:...` 日期字面量、`<xmp:*Date>`、`xmpMM:InstanceID` /
  `DocumentID` 每次构建都变（Typst 随机生成）。
  对策：比对前先剔除这些字段，否则一定误报。
- **把被 `read()` 引用代码里的中文注释换成英文，代码块会「变长」并自动拆页。**
  现象：只动注释、一行代码没改，`v05` 一册页数却从 41 涨到 44。
  原因：代码块按**列宽**折行，CJK 占 2 列 —— 中文 `# 黑色目标所在平面` 是 9 个汉字宽，
  同义英文 `# plane of the black target` 按 1 列算却是 27 列，超宽后折成两行，代码块整体变高。
  对策：改完用 `unicodedata.east_asian_width(ch) in "WF"` 给每行算显示宽度，逐行比改前/改后，
  把变长的行压回原宽度以内（`main target: a horizontal bar` → `target bar`），页数即恢复。
  **顺带**：整行注释改写时要保留 `#` 前的缩进（`out.append(code + "# " + new)`），
  否则函数体内的注释会掉到第 0 列、被 formatter 判成整文件改动。
  **反向陷阱**：注释变短会让原本被长注释顶出 88 列的**多行调用**落回限内，`ruff format` 于是要求
  合并成一行（实测 `ex17.1_sudoku_cells.py` 的 `boxHierarchy.append(...)`）。改前该文件是 format 干净的，
  不合并就是格式回归 —— 缩短注释后必须再跑一次「复制到临时文件跑 format 再逐行比」的检查。
- **页脚写着「当前页 / 总页数」，页数一变，逐页比对会全红。**
  现象：把连续注释并成一行后 `v06` 从 52 页降到 51 页，`pdftoppm` 逐页 md5 显示**除封面外每一页都不同**，定位不到改动点。
  原因：metropolis 页脚是 `n / 总页数`（总页数**不含封面**），少一页则每页像素都变。
  对策：先裁底部再哈希 —— `magick p.png -gravity north -crop 100%x88%+0+0 +repage -strip`（`-strip` 去掉时间戳，否则裁完仍然全不同），
  再按「改后第 i 页命中改前第几页」对齐：内容被吸收处会**整体平移 1**，平移起点前的页才是个位数变化。
- **批量改写的脚本要自己保住换行符，测试工具也要自己避开 CRLF 陷阱。**
  现象一：改完 12 个 CRLF 文件的换行全变成 LF（内容 diff 只有注释，`git diff` 却整篇飘红）。
  原因：读文本时 `replace("\r\n","\n")`，写回时直接 `"\n".join(...)`。
  对策：`nl = "\r\n" if "\r\n" in raw else "\n"`，末尾 `.replace("\n", nl)`；**写回后逐文件比 `\r\n` 与 `\n` 计数**。
  现象二：`ruff format --stdin-filename x.py -` 喂 CRLF 文本，输出行数从 40 涨到 70，全是插进来的空行，误报「format 有差异」。
  原因：ruff 对 stdin 按 `\n` 切行，行尾残留的 `\r` 被当作内容。
  对策：喂进去之前先 `.replace("\r\n","\n")`，新旧两侧同样处理再比。
- **`book/` 的脚本只能经 `code/run_example.py` 跑。**
  现象：从别的目录直接调用示例脚本，找不到图。
  原因：这些脚本自身用相对路径 `../../images/…` 取图，依赖 `code/run_example.py` 的
  `os.chdir(script.parent)`。
  对策：经 `code/run_example.py` 调用，或自行切到脚本所在目录。
- **`images/` 不在 git 里，删了不可回滚。**
  现象：清掉一张图后无法从版本历史恢复。
  原因：仓库根 `.gitignore` 忽略 `images/` 与 `output/`。
  对策：删图前先确认没有 `.typ` 引用它；PNG 压缩只走 `python code/oxipng_images.py --apply`
  （会先备份到 `.tmp/backup-images-oxipng/`，压完逐张比像素）。`oxipng` 只吃 PNG/APNG，
  批量转 `bmp` / `jpg` 会打断 `image()` 引用，别做。
- **Windows 编译不带字体路径，中文会缺字。**
  现象：编译通过，中文却显示成方框或缺字。
  原因：Typst 默认字体集不含中文字体。
  对策：`typst compile --font-path "C:/Windows/Fonts" <file>.typ`。
- **对同一个 `.typ` 并行发起多次 Edit，会静默丢整页。**
  现象：deck7 一轮并行编辑后「本章的走法」整页消失，总页数 56 → 55，而编译照过、页码照连。
  原因：并行写同一个文件时后写者覆盖前写者的整段结果，冲突不报错。
  对策：同一文件**顺序编辑**，或改多页时一次写整文件；改完**必比页数**（「检查清单」）。

## 参考文件

- `references/packages.md` —— qooklet / touying-quick / theorion 的完整导出符号与配置项
- `references/phonokit.md` —— phonokit 画语音图表：四张图各用哪个函数、`vot()` 的四条硬约束、
  元音图为什么必须自绘、`sound-shift()` 的三个坑、图的落位与校验手法
- `references/syntax.md` —— 高频 Typst 写法、单页容量控制与排雷清单
- `references/deck-layout.md` —— touying 幻灯片的实测经验：子目录 deck 骨架与页数账、CJK 字体下的
  字形同形替换与 show 规则、xlsx 密表的字号/inset/溢出档位、整页图与图文同页、不等宽分栏只能走 `grid`、
  年份区间/断词的全角余量、三档 ppi 复核与施工纪律
- `scripts/comment_runs.py` —— 批量规整被 `read()` 引用代码的注释：`scan`（找连续单行注释块并出 map 骨架）、
  `apply`（按块内容查表，字节级写回、保住 CRLF/LF、写前重读防并发）、`verify`（七项终检）
- `scripts/selfcheck.py` —— 本 skill 自检

## 篇幅说明

本文档 513 行 / 估算 ~10.6k token（口径见 `tools/tokencheck.py`），已同时越过「5000 token / 500 行」的软门槛。**不拆的理由：剩下的每一节都在写 `.typ` 的当下被读到，拆出去等于每次多开一个文件。**七条硬规则是动笔前的分流依据；「deck 骨架」与「分栏块」模板每页都要套；「编译与校验」的命令与「检查清单」是「做完」的判据；「踩坑点」的 15 条动版面时几乎必然命中。查表与一次性的部分已经下沉（「自定义函数」的包清单、「代码」的两栏示例、「数据」的 xlsx 示例、「分栏块」的迁移脚本，以及幻灯片字形、密表、整页图、复核档位的全部实测细节 —— 见 `references/deck-layout.md`），各节留了指针。**再增内容时优先下沉到 `references/`，不要抬高这一节记下的水位。**
