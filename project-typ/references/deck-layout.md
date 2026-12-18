# touying 幻灯片：字形、密表、整页图与逐页复核

来源是 `D:\GitHub\langs\slides\slide-en-*.typ`（8 份 deck，24–58 页，含 IPA / 希腊字母 / 古文字与大量
Excel 转来的词表）的施工与评审记录，环境 typst 0.15.1 + touying-quick 0.5.0。
标「实测」的条目要么在本仓库复现过报错，要么在真 deck 的渲染图上看过。

## deck 收在子目录里（langs 形态）

课件仓库的 deck 在**根目录**；`langs` 把幻灯片收进 `slides/`，正文 `.typ` 留在根目录，两套并存：

```typst
#import "../lib/lib.typ": *
#import "@preview/touying-quick:0.5.0": *

#let info-slide = (
  title: "重拾英语",
  author: "主讲：杨鑫斌",
  institution: "重拾英语",
  footer: "Yāng Xīnbīn",
  ending: "谢谢大家",
  lang: "zh",
)

#show: touying-quick.with(
  title: "格林定律与语族分化",
  subtitle: "Grimm's Law and the Split of the Germanic Family",
  info: info-slide,
)
```

- **编译要从仓库根跑，并放开读盘边界**：
  `typst compile --root . --font-path "C:/Windows/Fonts" slides/slide-en-05-grimm-law.typ`。
  不带 `--root .`，`../images/…` 会被沙箱挡掉；从 `slides/` 里跑，`../` 又指错地方。
- **页数账**：touying-quick 自己补封面页、目录页、结束页（`lib.typ` 里的 `title-slide()` /
  `outline()` / 末尾 `== <touying:hidden>` 收尾块），所以
  **总页 = 封面 1 + 目录 1 + 章节扉页 n + 内容页 m + 结束 1**。对不上就是某页被自动拆开了。
- **`subtitle` 不能留空，除非 `info` 里有 `series`**：模板取
  `if subtitle == "" { info.series }`，手写的 `info-slide` 没有这个键，
  直接 `error: dictionary does not contain key "series"`（实测）。
- 章节扉页的留白是模板行为，填不掉（实测：为它加内容反而会多一页），验收时不算硬伤。

## 字形：CJK 主字体里的同形替换不报错

这是最贵的一类硬伤，因为**编译器一声不响**。deck5 实测：SimSun 下 `θ` 画成**无横杠的椭圆**
（投影时读者认作「0」）、`ǣ`（Latin Extended-B）落回退字体成豆腐块、构拟号 `*` 渲染成「×」；
deck3 的 `ᚼ` 同样取回退字形，deck4 的 `/ɪn/` 被读作 `m`。这些全部 0 error 0 warning。

唯一会有声音的是**字体名本身不存在**：`warning: unknown font family: <名字>`（实测）。
也就是说「0 warning」只证明族名可解析，**不证明字形正确**。

对策三件套：

```typst
// 文件级，放在 #show: touying-quick 之前 —— 图注、表格、章标题一起覆盖
#show regex("[\u{0250}-\u{02FF}\u{0370}-\u{03FF}\u{0180}-\u{024F}\u{1E00}-\u{1EFF}\u{2080}-\u{209F}]"):
  it => text(font: "Libertinus Serif", size: 1.06em, it)
```

1. **码位区间**要一次盖全：IPA 扩展 `0250–02FF`、希腊 `0370–03FF`、Latin Ext-B `0180–024F`、
   Latin Ext 附加 `1E00–1EFF`、下标字母 `2080–209F`。漏一段就是一页豆腐块。
   `size: 1.06em` 补回两种字体之间的视觉字高差，不补会看出换字体。
2. **动手前确认字体在册**：`typst fonts --font-path "C:/Windows/Fonts" | Select-String Libertinus`。
   本机 `typst fonts` 列 214 个族，`Libertinus Serif` / `SimSun` / `SimSun-ExtB` / `Noto Serif SC` /
   `Source Han Serif SC` 在册。`SimSun-ExtB`、`SimsunExtG` 这类扩展体决定生僻字符是否可得，
   别用「装了宋体就都有」推断。
3. **交付前逐页复核**：含特殊字符的页按 **220ppi** 单页放大看（见下「复核档位」）。

英文整段（引文、词表、诗歌对照）另设一层：
`#set text(size: 15pt, font: "Times New Roman", lang: "en")` —— **font 与 lang 要一起写**（deck3 实测）。
只写 `lang` 不写 `font`，`’`「—」这类共用标点的字形仍可能取自 CJK 字体、占全角宽。

`lang: "zh"` 下的 smartquote 会改写引号（实测：`don't` → `don’t`，`"hi"` → `“hi”`，
`'single'` → `‘single’`，码位 U+2018/2019/201C/201D），要查实际排出的字符可以导一份 HTML 出来数码位：

```bash
typst compile --features html x.typ x.html   # 剥掉标签即是排出来的字
```

## 密表：从 xlsx 来的表最容易压成不可读

八份 deck 的评审里，「表字号 8.5 / 9 / 10pt」反复被判为硬伤，**实际收口位置是 11pt**：

- 11pt 是各 deck 最终停下来的下限（deck4/5/6/7 现存值都是 11pt）。
  需要压到 11pt 以下，说明该**删行、拆页或改双列**，而不是继续缩字号。

- `xlsx-parser` 默认继承 Excel 的列宽与边框，列宽之和超过正文宽就**横向顶出页边**（实测：
  deck1 的希腊字母表、凯尔特姓氏表补上下面两项即不溢出）：

  ```typst
  #[
    #set text(size: 11pt)
    #figure(
      xlsx-parser(
        read("../data/lang-stats.xlsx", encoding: none),
        sheet-index: 0,
        parse-table-style: false,
        parse-stroke: false,
        stroke: table-three-line(rgb("000")),
        inset: (x: 5pt, y: 2.2pt),
      ),
      caption: "2023 年世界上主要母语人群（百万）\nMajor Languages by Population in 2023",
    )
  ]
  ```

- `inset` 必须自己给，默认值下字贴边框。现存 deck 的档位集中在 `x: 5–7pt` / `y: 2.2–5pt`；
  行多到极限时再往下压 `y`，压到贴线就换拆页方案。图注/表注双语直接换行写进 `caption`。

- **能脱离 xlsx 就脱离**：一份 xlsx 被两张 deck 引用时（实测 deck5 与 deck6 共用
  `en-05-changes-of-roots.xlsx` 的三张表），改一处串两处。deck5 A 案把三张表改写成手写三线表后
  编译期即解耦。手写表在 deck 里可以用 fr 定宽（`columns: (auto, 2.1fr, 2.1fr, 1.7fr)`），
  与「数据」条里 `(auto,) * n` 的约定不冲突 —— 那条反对的是从 Excel 换算来的 `pt` 定宽。

## 整页图与图文同页

- **整页图取 `height`，栏内图取 `width`**（langs 定论，SKILL.md「图片」同旨）：
  高度比例随页面剩余空间漂移，宽度比例只随栏宽走。

- 图 helper 三件套，deck1/2/3/5/8 里同构，只差默认档（`tall` 72–74%、`art` 80%）：

  ```typst
  #let tall(path, cap, note: none, h: 72%) = align(center)[
    #block[
      #set text(size: 12pt)
      #figure(image(path, height: h), caption: cap)
      #if note != none {
        v(-0.3em)
        text(size: 12pt)[讲图 · #note]
      }
    ]
  ]
  #let pic(path, cap, note: none, w: 100%) = align(center)[ /* 同上，image(path, width: w) */ ]
  ```

  这里的 `#block` **不限高**，只用来把「图 + 讲图一行」绑成一个块；写 `height:` 就又回到藏内容的老坑。
  「讲图 · 」一行是给主讲人的一句解读，不是图注的重复。

- 整页图后面紧跟一大段正文时，中间插 `#pagebreak(weak: true)`（deck8 实测）——
  否则图占上半、文字挤下半，两头都留白。`weak: true` 在页面本来就空时不再切一刀。

- 窄栏里的 `caption` 会比图宽、甩出页边（实测 deck1）：图注字号单独收到 12pt，或让图整页全宽放。

## 不等宽分栏

`#columns(columns: (1fr, 2fr))` **写法不存在**：Typst 0.15.1 报
`error: unexpected argument: columns`（实测，裸文档与 touying deck 里同样报错）。
 touying-quick 0.5.0 没有遮蔽这个内建函数，`columns()` 只有等宽栏数与 `gutter`。

要不等宽只能走 `grid`：

```typst
#grid(
  columns: (1.15fr, 0.85fr),
  column-gutter: 14pt,
  align: (left + horizon, center + horizon),
  [左栏],
  [右栏],
)
```

`grid` 不做流式续栏（不认 `#colbreak()`），块高由内容决定，所以只在**确实需要栏宽比**时用；
等宽两栏仍按 SKILL.md「分栏块」走 `#columns()` + `#colbreak()`。

并列的短文本（诗歌两个版本、术语中英对照）用**无框表**比 columns() 好对齐，天然行对行（deck3 实测）：

```typst
#figure(table(columns: (auto,)*2, align: (left, left), inset: (x: 14pt, y: 3pt), stroke: none, …), caption: none)
```

## 中文版式会撑出空隙的两处

**年份区间**。CJK 字体里的 `–` / `—` 是全角宽，`1066–1500` 两侧撑出虚白。deck3 的收口写法（实测）：

```typst
// 只认 – 与 —，不碰计算机可读日期里的半角连字符；放在模板 show 规则之前，目录页与章首页一并生效
#show regex("\d+\s*[–—]\s*\d+"): it => text(font: "Times New Roman")[
  #h(-0.24em)#it.text.replace(regex("\s*[–—]\s*"), "–")#h(-0.24em)
]
```

要点三条：**放在 `#show: touying-quick` 之前**（写在后面就盖不住目录与章首页标题）；
只匹配 `–`/`—`，半角 `-` 留给计算机可读日期；两侧各 `#h(-0.24em)` 把全角余量挤掉。
开放区间不要写 `1700–`（正则不认、视觉上像断字），直接写「1700 年至今」。

**断词**。`-ish` 会在连字符处被拆到两行（实测 deck3）。对策是把后缀移出正文行（单独成格、或进表格列），
而不是关掉整页连字。

## 复核档位与施工纪律

**三档 ppi 各有分工**，一档都不能省：

| 档位   | 覆盖范围                | 看什么                              |
| ------ | ----------------------- | ----------------------------------- |
| 100ppi | 全量逐页                | 断页、留白、触边、图注甩出页        |
| 120ppi | 密表页                  | 压字、贴边、列宽溢出                |
| 220ppi | 含 IPA/Greek/古文字的页 | 字形是否被同形替换（θ 与 0 的差别） |

留白用墨水密度判（SKILL.md 指针 → `references/syntax.md`）：低墨水页数应等于「章节扉页数 + 结束页数」，
多出来的要么是残页，要么是「只有三五行字」的空页 —— 后者要补内容或并页，调行距救不了。

施工纪律三条：

1. **同一个 `.typ` 不要并行 Edit**。实测代价：deck7 一轮并行编辑竞态把「本章的走法」整页覆盖丢失
   （56 页 → 55 页），编译照样通过、页码照样连续，只能整文件重写才找回。改多页要么顺序编辑，
   要么一次写完整文件。
2. **改前先留回滚点**：`git log --oneline -1` 记下 HEAD（deck1 靠旧 commit 回滚过），
   或另存一份 `slide-en-05-before-A.typ` 在工作区。大改结构（并页、换序）必须留。
3. **改完比页数 + 逐页像素**，判据见 SKILL.md「踩坑点」；`typst compile` 的 stderr 要收进管道
   （PowerShell：`typst compile … 2>&1 | Out-String`），**只看 exit code 会漏掉 unknown font family**。
