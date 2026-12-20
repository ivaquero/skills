# touying deck 的高频写法与排雷

来源是课件仓库的 `references/syntax.md`，只保留 deck 专用段落
（章节片段、书稿、表格、数学、提示框等通用节仍留在 typ-book）。

## 幻灯片 deck

```typst
#import "lib/lib.typ": *

#show: touying-quick.with(
  title: "环境搭建",
  info: info-cv,
  bgimg: bghexagon,
)

# 可选：把无关章节片段拉进来
#include "z-Python环境搭建.typ"

= OpenCV            // 一级标题 → 章节扉页（自动成页）
== 简介             // 二级标题 → 内容页（自动成页）
=== 中缀到后缀      // 三级标题 → 拆页
```

`= / ==` 各自自动成页，**不需要写 `#pagebreak()`**。
需要显式拆页的只有两类：一个 `==` 装不下、要拆成多个 `===`；整页图后面紧跟大段正文，中间插
`#pagebreak(weak: true)` 把文字推到下一页（实测用法见 `references/deck-layout.md`「整页图与图文同页」）。

## 控制单页容量

decks 里最常出问题的是**内容撑破 16:9 单页**。惯用手法：

```typst
// 分栏（columns() 默认两栏）—— 块首默认 18pt，栏与栏之间必须显式 #colbreak()
#columns()[
  #set text(size: 18pt)
  左栏内容
  #colbreak()
  右栏内容
]

// 单栏限高
#block(height: 15em)[
  #set text(size: 18pt)
  ...
]
```

- 分栏块**不套 `block(height: …)`**：高度由内容决定，换栏靠 `#colbreak()`；
  `columns(n)` 就要 n−1 个 `#colbreak()`。
- **例外**：块里有有序列表（`+` / `1.`）时，保留 `#block(height: 18em, columns()[…])`，
  且块内**不写 `#colbreak()`** —— 分栏交给块高，两者混用断点会有两个来源。
  `#colbreak()` 还会截断有序列表、右栏编号从 `1.` 重来；靠块高隐式分栏则编号连续（见 SKILL.md「分栏块」）。
- 移除固定高度后每页不再预留那段空白，版面会变紧凑、分页点前移，页数可能变化 ——
  用 `code/deck_pages.py render` / `diff` 前后逐页比像素确认。
- 字号在块内**显式**`#set text(size: ...)`，**分栏块首行默认 `18pt`**（正文档）。常用档位：
  18pt（正文）、16–17pt（较密）、12–15pt（含代码）、10–11pt（长代码）；某栏要别的字号，
  就写在该栏的 `#[ … ]` 里，别改块首那一行。
- `columns()` 不带参数即两栏；栏宽按 `columns(n, gutter: g)` 现算，别拿两栏的宽度去量三栏块。
  **没有列宽比参数** —— `#columns(columns: (1fr, 2fr))` 实测 Typst 报
  `error: unexpected argument: columns`（实测），要不等宽只能退回 `#grid`，见 `deck-layout.md`「不等宽分栏」。

容量实测（16:9 deck，正文区约 19–20em，半栏宽约 300pt）：

- `#set text(size: 16pt)` 的半栏，装得下 **8–10 行正文 + 一条提示框**；
  想再塞一张 `height: 40%` 的图，正文要收到 5–6 行，且图只能独占一栏。
- `#set text(size: 11–12pt)` 包住的代码块，半栏能放 **20–26 行**；10pt 可到 30 行上下。
  配置类 JSON 一律按这个档位包一层 `#[ #set text(size: 11pt) … ]`，否则二十几行必然拆页。
- `tableq(data, 3)` 放进**半栏**时，若有一列是 `publisher.extension-id` 这种长 ID：
  等宽字宽约 0.6em，半栏 300pt 换算下来**字号必须压到 12–13pt** 才不折行；
  长 ID 列更建议整页全宽放。

### 用墨水密度定位残页

页数比预期多，说明有页被自动拆开；而拆出来的那页常常只有两三行，翻缩略图容易看漏。
按「墨水密度」（正文区暗像素占比）扫一遍，一眼就能找出来：

```python
from PIL import Image
import glob, numpy as np
for f in sorted(glob.glob('C:/Users/me/AppData/Local/Temp/render/*.png')):
    a = np.asarray(Image.open(f).convert('L')); h, w = a.shape
    ink = (a[70:h-40, :] < 170).mean()          # 掐掉页眉与页脚
    if ink < 0.013:
        print(f[-6:-4], round(ink, 4))
```

判读：正常内容页 0.03–0.07，章节扉页与结束页约 0.008，**拆出来的残页落在 0.002–0.012**
——所以「低墨水页的个数」应当正好等于「章节扉页数 + 结束页数」，多出来的就是残页。
（含大图的页会到 0.2 以上，不干扰判断。）

### 批量摘壳（旧写法 → 裸 `columns()`）

存量课件从 `#block(height: …, columns()[…])` 摘掉外层，工具在 `code/`：

```bash
python code/measure_columns_split.py                                         # 实测各块分栏点 -> .tmp/columns-split.json
python code/unwrap_columns_block.py --splits .tmp/columns-split.json         # 干跑
python code/unwrap_columns_block.py --splits .tmp/columns-split.json --apply # 落盘
```

- **含有序列表的块一律跳过**（判据：块内出现 `+` / `1.` 开头的列表项）—— 见上面的「例外」。
- 不给 `--splits` 时，**没有 `#colbreak()` 的块一律跳过**：固定高度是它唯一的分栏依据，
  摘壳会整块塌进第一栏，比不改更糟。
- 分栏点不是猜的：按「可分页单元」切分正文（空行分段、段落若为列表再按同级列表项拆细），
  量每个前缀在**该块自己的单栏宽**下的自然高度，取第一个装不下的单元。
- 这套脚本只存在于课件仓库。书稿（`book-*`）没有它们，摘壳是手工的 —— 见上「书稿（qooklet `chapter-style`）」。

### 批量改一批 `.typ` 时的验证配方

1. **改之前先渲染基线。** 输出名用 **ASCII 序号**（`f01-3.png`），不要用中文名 ——
   shell 循环里的中文路径会被 Windows 编码搞坏（`os error 123`）；而且 Windows 上 Python 打印的
   文件清单行尾是 CRLF，`read -r` 会把 `\r` 带进文件名，症状同样是「文件找不到」。
   **用 Python `subprocess` 调 `typst`** 最稳。
2. **逐页 md5 比对**：只有「确实改了的那几页」应当不同，其余逐字节一致，才说明改动是局部的。
3. **触边检测**（不需要 numpy/Pillow，用 ImageMagick 复刻 `slide_qa.py` 的渲染级判据）：
   `magick <pages...> -colorspace Gray -scale 1xH! -depth 8 gray:-` 把每页纵向压成一列，
   每个字节就是该行的平均灰度；基线取同 deck「带页脚页」的逐行 min，再看底部 2.5% / 顶部 3%
   带内的超出量是否 > 0.02。
4. **页数**逐册比对；**片段别照单全收**，见 `SKILL.md` 的「踩坑点」第一条。

### 超高 slide 被自动拆页

Touying 检测到内容超过一页会**自动拆成两页**，留下半页空白。
解法：精简内容、拆成多个 `===`，或者改成分栏版式（`columns()` + `#colbreak()`）。
**不要再靠 `block(height: …)` 把内容硬压进一页** —— 固定高度只是把溢出的部分藏起来。
（唯一的正当用法是分栏块里带有序列表，见「控制单页容量」。）
