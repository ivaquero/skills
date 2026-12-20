---
name: typ-slides
description: 编写或修改 touying-quick 幻灯片（deck）时使用。规定 deck 骨架、分栏块、字形、密表、整页图与逐页复核的实测做法，并给出检查清单与踩坑点。触发词：touying、touying-quick、幻灯片、deck、slide、Typst 课件、骨架、分栏、colbreak、密表、字形、投影。
---

# touying 幻灯片编写规则

**技能类型**：流程型 —— 判定「是不是 deck」之后，按骨架 → 分栏 → 字形 → 密表 → 复核的顺序施工，每步都有能核对的判据。

通用资源规则（代码 / 图片 / 数据三类外部文件、`read()` / `image()` / `csv()` 相对路径、长句不切分、phonokit 语音图表、书稿 qooklet 排版）不在本包，见 `typ-book` 技能包。

## 形态判定

先分清三种 `.typ` 形态，规则不同：

| 形态         | 特征                                                                 | 本包是否适用                           |
| ------------ | -------------------------------------------------------------------- | -------------------------------------- |
| 整册 deck    | 首行 `#import "lib/lib.typ": *` + `#show: touying-quick.with(...)`   | 全部规则适用                           |
| 章节片段     | 无文件头，被父 deck 用 `#include` 拉进来                             | 继承父 deck 样式；验证须在父 deck 里做 |
| 书稿         | `#show: chapter-style.with(...)`（qooklet）                          | 不用本包，见 `typ-book`                |

动作：**打开文件先看有没有 `#show: touying-quick`**；没有就停，按上表分流。

片段单独编译出的是 A4 普通文档，页面几何、`#columns()` 的可用高度、`height: N%` 的基准全都不是 deck 的值 —— 拿片段的单测结果判断 deck 版面一定会得出错误结论。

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

`info` 由 `lib/info.toml` 提供，已定义：`info-intro`、`info-cv`、`info-ml`、`info-biomed`、
`info-algo`、`info-extra`、`info-extrax`、`info-philos`、`info-shakesp`、`info-public`、`info-dialog`。

- `= / ==` 各自自动成页，**不需要写 `#pagebreak()`**。需要显式拆页的只有两类：一个 `==` 装不下、要拆成多个 `===`；整页图后面紧跟大段正文，中间插 `#pagebreak(weak: true)`。
- **变体：deck 收在子目录**（`langs` 是 `slides/`，正文 `.typ` 留在仓库根）。头两行写成
  `#import "../lib/lib.typ": *` + `#import "@preview/touying-quick:0.5.0": *`，`info` 就地写
  `#let info-slide = (title:, author:, institution:, footer:, ending:, lang:)`，素材一律
  `../images/…` / `../data/…`，且**编译必须从仓库根跑并带 `--root .`**（`slide_qa.py` 一类脚本同理）。
  另两条硬约束：**`subtitle` 留空时模板取 `info.series`**，手写 dict 缺这个键直接
  `error: dictionary does not contain key "series"`；**页数账 = 封面 1 + 目录 1 + 章节扉页 n + 内容页 m + 结束 1**，
  touying-quick 自己补这三类页，对不上就是某页被自动拆开。骨架全文与页数账见 `references/deck-layout.md`。
- **一句式的教学提示用 `note[...]`**，危险 / 易错点用 `warning[...]` / `caution[...]`。
- **`#tip[...]` 默认外面包一层 `#[ … ]`，块首写 `#set text(size: 14pt)`**，不要裸写 `#tip[...]`。

## 分栏块：裸 `columns()` + `#colbreak()`；块内有有序列表的例外

分栏块默认写成这样。**唯一的例外是块里带有序列表（`+` / `1.`）—— 这类块保留外壳不摘**：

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

**结论：不摘外壳、不插 `#colbreak()`，高度维持原值（常见 `18em`）。** 两条形态分开处理的原因见「踩坑点」。

写法要点六条：

1. **不要套 `#block(height: …)`（块内有有序列表时除外），也不要用 `#grid(columns: (a, b), column-gutter: …)`。**
   `columns()` 两侧等宽、**没有列宽比参数** —— 写 `#columns(columns: (1fr, 2fr))` 在 Typst 报
   `error: unexpected argument: columns`，deck 同样报错。确实要不等宽时才退回 `#grid`（它不认 `#colbreak()`），
   见 `references/deck-layout.md`「不等宽分栏」。
2. **每栏之间必须写 `#colbreak()`** —— 只针对**摘掉外壳、高度 auto** 的块；保留 `block(height: …)`
   的块一个都不写。用默认的弱分栏（`#colbreak()` 而非 `#colbreak(weak: false)`）：前一栏恰好满栏时
   不会多切出一个空栏。**多栏块要写 n−1 个**——`columns(3)` 两个、`columns(4)` 三个，改写时按栏数逐个补。
3. **每栏用 `#[ … ]` 包住。** `columns()` 只接受**一个**内容块（写 `columns()[a][b]` 是语法错误），
   且块内 `#set` 会一直向后生效；包一层才能让左栏的字号 / 行距不串到右栏。
4. **`height` / `width` 只写百分数，但摘壳后数值要重新标定。** 想让图占满一栏，直接给**栏宽**比例最省事：
   `image(…, width: 90%)` —— 宽度比例只随栏宽走，不随页面剩余高度漂移，比 `height: N%` 稳。
   保留外壳的块不受这条影响，百分比基准仍是块高 `18em`。
5. **块的最后一栏放图，最容易触发续页。** 把 `#colbreak()` 挪到图前面、让图独占一栏。
6. **这一行是 deck 的档位，书稿不写。** 同模板的 `book-*` 系列是 qooklet 书稿，正文字号由
   `styles.sizes.context` 统一下发，摘壳时**不要补 `#set text`**；书稿另有两处不同（无 `code/` 脚本、
   分栏点手工定），见 `typ-book` 技能包里 syntax.md 的「书稿」节。

存量课件从旧写法批量摘壳的脚本、分栏点算法，以及「比像素确认没改坏」的流程，见
`references/slides-syntax.md`「批量摘壳」与「控制单页容量」。两条判据这里也照用：**块内有 `+` / `1.` 有序列表的一律跳过**；
不给 `--splits` 时，**没有 `#colbreak()` 的块一律跳过**（固定高度是它唯一的分栏依据）。

## 字形：特殊字符要显式换字体，别信回退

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

## 密表：从 xlsx 来的表最容易压成不可读

**从 xlsx 来的密表三件事必须自己做**：`parse-table-style: false` + `parse-stroke: false`（不关就继承
Excel 列宽，整表横向顶出页边）、显式 `inset`（默认值字贴边框）、`#set text(size: 11pt)` 包住 ——
**11pt 是投影可读下限**，压到 8.5–10pt 的表在评审里一律判硬伤；要低于 11pt 说明该删行或拆页。
档位与实测记录见 `references/deck-layout.md`「密表」。

## 整页图与图文同页

- **整页图取 `height`，栏内图取 `width`。** 高度比例随页面剩余空间漂移，宽度比例只随栏宽走。
  图 helper（`tall` / `pic` / `art`）见 `references/deck-layout.md`。
- 整页图后紧跟大段正文时中间插 `#pagebreak(weak: true)`，否则图占上半、文字挤下半，两头留白。
- 窄栏里的 `caption` 会比图宽、甩出页边：图注字号单独收到 12pt，或让图整页全宽放。

## 编译与校验

```bash
# 编译（Windows 必须带字体路径，否则中文缺字）
typst compile --font-path "C:/Windows/Fonts" v01-环境搭建.typ

# deck 收在子目录时：从仓库根编译并放开读盘边界（缺 --root . 会被沙箱挡掉 ../images/…）
typst compile --root . --font-path "C:/Windows/Fonts" slides/slide-en-05-grimm-law.typ

# 换字体前先确认族名在册（写错族名只有 warning，缺字形连 warning 都没有）
typst fonts --font-path "C:/Windows/Fonts"     # 在清单里找目标族名

# 渲染 + 版式体检（页脚侵入、空白残页、固定高度块超容）
python code/slide_qa.py v05-几何变换.typ
python code/slide_qa.py --all

# 示例页专检：单页版式（左代码 + 右结果图）的左栏代码是否超出分栏区
python code/check_example_fit.py
python code/check_example_fit.py --margin 60      # 只列余量 < 60pt 的
```

**stderr 必须收进管道再看**（PowerShell：`typst compile … 2>&1 | Out-String`）—— 只看 exit code 会漏掉
`warning: unknown font family`。渲染复核的三档 ppi（100 全量 / 120 密表 / 220 特殊字符）分工见
`references/deck-layout.md`「复核档位与施工纪律」。

> `code/asset_check.py`（资源引用断链检查）**当前不存在** —— 别按旧文档调用它。

- **编译只是为了验证能否通过，不要用 `present_files` 把产出的 PDF 推给用户，也不要在回复里附图。**
  汇报只给结论：编译是否通过、报错在第几行、`slide_qa.py` 报了哪些页。
- 批量改一批 `.typ` 的验证配方（渲染基线、逐页 md5、触边检测、页数比对）见
  `references/slides-syntax.md`「批量改一批 `.typ` 时的验证配方」。
- 改完 `.typ` 要跑 typstyle 并还原换行符；命令与陷阱见 `typ-book` 的 SKILL.md「格式化：typstyle」。

## 检查清单

生成或修改 deck 后逐条核对：

- [ ] 形态判定已做：整册 deck 有 `#show: touying-quick`；片段的结论是在父 deck 里得出的
- [ ] 路径按**写这句话的文件**解析 —— deck 在子目录（`slides/`）时要写 `../` 并从根带 `--root .` 编译，
      且 `subtitle` 与 `info.series` 至少有一个
- [ ] 页数与改写前逐份比对过；多出来的页是「续页」且原页确实在丢内容，不是改坏版面
- [ ] 含 IPA / Greek / Latin-Ext / 古文字的页：已加字形 show 规则，族名经 `typst fonts` 确认在册，
      并按 **220ppi** 复核（0 warning 不代表字形正确）
- [ ] xlsx 密表：`parse-table-style: false` + `parse-stroke: false` + 显式 `inset`，字号 **≥ 11pt**
- [ ] 分栏块二选一：**摘壳的**用裸 `columns()`（不套 `block(height:)`）且**每栏之间都有 `#colbreak()`**（n 栏块 n−1 个）；**块内有有序列表的**保留 `#block(height: ..., …)` 且**一个 `#colbreak()` 都不加**。两种都每栏用 `#[ … ]` 包住
- [ ] `#columns()[]` 的内容块首行有 `#set text(size: 18pt)`（书稿仓库、以及正文档就是默认字号的 deck 都不写）
- [ ] 摘壳后图片百分比已按新基准重新标定；整页图用 `height`、栏内图用 `width`
- [ ] 每个 `#tip[...]` 都外包 `#[ … ]`，且里面写了 `#set text(size: 14pt)`
- [ ] 改了**被 `read()` 引用**的 `.py`（哪怕只动注释）后，已重编译该 deck 并逐份比对页数 ——
      代码块按**列宽**折行，英文注释同义改写后常比中文更长（CJK 占 2 列），会撑高代码块并触发拆页
- [ ] 同一文件的多页改动是**顺序编辑或整文件重写**（并行 Edit 会静默丢页）
- [ ] 已跑 typstyle；换行符与改前一致
- [ ] 用 `--font-path "C:/Windows/Fonts"` 编译通过，且 `code/slide_qa.py` 无超容告警
- [ ] **没有**用 `present_files` 展示编译产出的 PDF / PNG

## 踩坑点

都是版式、工具与仓库的实际行为，不是偏好。按「现象 → 原因 → 对策」写。

- **章节片段单独编译 ≠ 真实渲染，批量验证时会得出错误结论。**
  现象：改一批 `.typ` 后逐册比对页数，几个 `z-*` 一类文件「页数从 3 涨到 4、9 涨到 11」，看着像改坏了；
  放进父 deck 却分毫未变。
  原因：**章节片段没有 `#show: touying-quick`**，是被父 deck `#include` 进来的；单独 `typst compile`
  出的是 A4 普通文档，页面几何、`#columns()` 的可用高度、`height: N%` 的基准全都不是 deck 的值。
  对策：先按有没有 `#show: touying-quick` 把文件分成整册与片段；片段一律在**父 deck** 里验证 ——
  把片段 `HEAD` 版另存为仓库根的 `zzh-<片段名>`（相对路径不变），复制父 deck 并把 `#include "<片段>"`
  换成 `zzh-<片段>`，两份都渲染后逐页比。

- **`#colbreak()` 会把有序列表拦腰截断。**
  现象：右栏的编号从 `1.` 重新开始，而原版是 `3.`。
  原因：`#colbreak()` 是**块级元素**，插在列表中间就把列表切成两个。
  对策：块内有 `+` / `1.` 时保留 `#block(height: ..., columns()[…])` 外壳，既不摘壳也不插
  `#colbreak()`，分栏交给块高。硬摘外壳的代价量过：得在断点后补 `#set enum(start: N)` 续号，
  试过的两条变体编号虽然连续，但右栏整体低一行。

- **摘掉限高又不写 `#colbreak()`，内容会全堆在第一栏。**
  现象：右栏空着，后续内容全部挤在左栏里。
  原因：高度变成 auto 之后 `columns()` 是**流式分栏**，不显式分栏就根本不会流向下一栏——静默改版面。
  对策：摘壳的块每栏之间写 `#colbreak()`，n 栏写 n−1 个；保留外壳的块一个都不写。

- **摘壳会挪动栏内文字，页数却不变。**
  现象：`block(height: N, columns())` 改成裸 `columns()` 后，同页左栏文字整体上移（实测 −8 ~ −67px @96ppi），
  右栏的图与紧邻块的文字也各挪数 px；页数与内容一字未动。
  原因：固定高度下栏内容相对块框有垂直偏移，转 auto 后又换成**顶对齐** + 自然块高。
  对策：预期位移。判据用「页数不变 + 墨迹区段一一对应 + 页脚不侵入」，别拿逐字节相同当标准。

- **摘壳后照抄旧的百分比，图会撑破版面。**
  现象：原样搬过来的 `height: 40%` 在新写法下溢出或变形。
  原因：百分比基准从块高 H 变成**页面（栏）内可用高度**，照抄旧值通常偏大。
  对策：按渲染结果重新标定到不溢出、不变形为止；想占满一栏就改给栏宽比例（`width: 90%`）。

- **页数变多不一定是改坏了。**
  现象：摘壳后多出一页，页眉标题与上一页相同，看着像多出一张空页。
  原因：auto 高度受当页剩余空间限制，装不下就另起一页；而旧写法本来就在**丢内容**
  （`#block(height: 17em)` 装不下 21 行代码，尾部 4 行被裁在页外）。
  对策：跟旧版逐页比像素，确认多出来的那页是「内容回来了」的续页。
  **判据可以量化**：扫渲染图的墨水密度，低墨水页的个数应当正好等于「章节扉页数 + 结束页数」，
  多出来的就是残页。扫法见 `references/slides-syntax.md`「用墨水密度定位残页」。

- **比对渲染 PDF 会因时间戳误报差异。**
  现象：内容没变，两份 PDF 比不一致。
  原因：`/CreationDate`、`/ModDate`、`D:...` 日期字面量、`<xmp:*Date>`、`xmpMM:InstanceID` /
  `DocumentID` 每次构建都变（Typst 随机生成）。
  对策：比对前先剔除这些字段，否则一定误报。

- **把被 `read()` 引用代码里的中文注释换成英文，代码块会「变长」并自动拆页。**
  现象：只动注释、一行代码没改，一册页数却从 41 涨到 44。
  原因：代码块按**列宽**折行，CJK 占 2 列 —— 中文注释按 1 列算的英文同义句超宽后折成两行，代码块整体变高。
  对策：改完用 `unicodedata.east_asian_width(ch) in "WF"` 给每行算显示宽度，逐行比改前 / 改后，
  把变长的行压回原宽度以内。顺带：整行注释改写时要保留 `#` 前的缩进，否则函数体内的注释会掉到第 0 列。

- **页脚写着「当前页 / 总页数」，页数一变，逐页比对会全红。**
  现象：把连续注释并成一行后一册从 52 页降到 51 页，逐页 md5 显示除封面外每一页都不同。
  原因：页脚是 `n / 总页数`（总页数不含封面），少一页则每页像素都变。
  对策：先裁底部再哈希，再按「改后第 i 页命中改前第几页」对齐：内容被吸收处会**整体平移 1**。

- **Windows 编译不带字体路径，中文会缺字。**
  现象：编译通过，中文却显示成方框或缺字。
  原因：Typst 默认字体集不含中文字体。
  对策：`typst compile --font-path "C:/Windows/Fonts" <file>.typ`。

- **对同一个 `.typ` 并行发起多次 Edit，会静默丢整页。**
  现象：一轮并行编辑后「本章的走法」整页消失，总页数 56 → 55，而编译照过、页码照连。
  原因：并行写同一个文件时后写者覆盖前写者的整段结果，冲突不报错。
  对策：同一文件**顺序编辑**，或改多页时一次写整文件；改完**必比页数**。

## 参考文件

- `references/deck-layout.md` —— touying 幻灯片的实测经验：子目录 deck 骨架与页数账、CJK 字体下的
  字形同形替换与 show 规则、xlsx 密表的字号 / inset / 溢出档位、整页图与图文同页、不等宽分栏只能走 `grid`、
  年份区间 / 断词的全角余量、三档 ppi 复核与施工纪律
- `references/slides-packages.md` —— touying-quick 的入口与配置项、info.toml 字段、bgimg 常量、
  utils.typ 导出、公式编号；theorion 提示框本体
- `references/slides-syntax.md` —— deck 高频写法：骨架、单页容量、墨水密度定位残页、批量摘壳、
  批量改一批 `.typ` 的验证配方、超高 slide 自动拆页
- `scripts/selfcheck.py` —— 本 skill 自检

## 篇幅说明

本文档 293 行 / 估算 ~5.8k token（口径见 `tools/tokencheck.py`），越过「5000 token」软门槛；行数未超 500。
**不拆的理由**：从 typ-book 剥离后，这四组内容（骨架、分栏、字形 / 密表、踩坑点）在改 deck 的每一页都要成套取用，
中间拆开等于每次多开一个文件；踩坑点的 11 条都是「现象 → 原因 → 对策」的完整判据，拆走就失去上下文。
可查表与一次性的部分已经下沉到 `references/`（子目录骨架与页数账、字形码位、密表档位、图 helper、
不等宽分栏、复核档位、包能力清单、批量脚本），正文只留指针。**再增内容时优先下沉到 `references/`。**
