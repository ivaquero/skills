# 高频 Typst 写法与排雷

## 文件形态

### 幻灯片 deck

形态与骨架已迁至 `typ-slides` 技能包（见该包的 `slides-syntax.md`）。
片段与书稿仍按本节下文执行。

### 章节片段

无任何文件头，首行直接是 `= 标题`。被 deck 用 `#include` 拉入，继承 deck 的样式。
`z-` 前缀的文件都是这种片段（`z-Python环境搭建.typ`、`z-个人介绍.typ`、`z-Python学习.typ`）。

### 书稿（qooklet `chapter-style`）

同模板体系的 `book-*` 系列是**书稿**：每章一个 `.typ`，入口用 `#cover` / `#contents` /
`#chapter` 串起来，章首换样式：

```typst
#import "lib/lib.typ": *
#show: chapter-style.with(title: "概率与计数", info: info)   // 附录改 appendix-style
```

资源五条硬规则、两种分栏块的判据、`#colbreak()` 的用法**全部照用**。三处与 deck 不同：

- **字号不写。** 正文由 qooklet 的 `styles.sizes.context` 统一下发，`#columns()[]` 块首**一律不写**
  `#set text(size: …)` —— **任何数值都不写**，不只是 deck 的 `18pt`。补 `18pt` 会把正文放大一圈、
  串到同页其他内容；补一个「和正文一样」的字面值（书稿实测 `10.5pt`）同样是错的：`styles.toml`
  一改字号，写死的块就不跟。要每栏不同字号时才在**那一栏的 `#[ … ]` 里**覆盖。
- **分栏点手工定。** 书稿里没有「先跑脚本实测分栏点」这条路，「批量摘壳」的两条跳过判据只服务于
  课件仓库的批处理。手工摘壳时按语义把同级列表项对半分，n 栏补 n−1 个 `#colbreak()`；
  两种分法一样匀时**照原版的分栏点**。

量化位移影响面有个省事的办法：前后两版都渲染成 PNG 序列，**逐页比文件字节**。第 k 页起字节完全相同，
说明摘壳造成的位移只影响块所在的那一两页。

## 单页容量（deck 专用）

分栏块、墨水密度、批量摘壳与验证配方已迁至 `typ-slides` 技能包
（见该包的 `slides-syntax.md`）。书稿的分栏点仍手工定，见上「书稿」节。

## 表格

**所有表格一律用 `#figure(table(...))` 包住，不裸写 `table(...)`** —— touying deck 里 figure 默认把 body 居中，
裸 table 靠左。下面三种写法（CSV→`tableq()`、手写 `table()`、xlsx→`xlsx-parser()`）都是 figure 的 body；
qooklet 书稿的 figure 被模板改成左对齐，那里要让表居中得在 figure 内部套 block
（见 `phonokit.md`「落位与校验」）。

```typst
// 1) 外部 CSV + 三线表（首选）
#let data = csv("data/algo-expr.csv")
#figure(
  tableq(data, 3),
  caption: "运算表达式",
)

// 2) 手写三线表
#figure(
  table(
    columns: (auto,) * 3,
    inset: 0.3em,
    align: center + horizon,
    stroke: table-three-line(rgb("000")),
    [触发键], [功能键], [作用],
    [中键], [], [旋转视图 Orbit],
  ),
  caption: none,
)

// 3) xlsx（仅多 sheet / 公式时）
#figure(
  xlsx-parser(
    read("data/ml-melon-hypo.xlsx", encoding: none),
    parse-table-style: false,
    parse-stroke: false,
    stroke: table-three-line(rgb("000")),
  ),
  caption: "",
)
```

`encoding: none` 是必需的 —— 否则二进制会被当文本解码。

**xlsx 表默认不关样式就会横向顶出页边**（rexllent 把 Excel 列宽与边框原样搬来）：deck 里一律配
`parse-table-style: false` + `parse-stroke: false` + 自给 `inset`，外面再包一层 `#set text(size: 11pt)`
（11pt 是投影可读下限）。档位与溢出实测见 `typ-slides` 的 `deck-layout.md`「密表」。

`csv()` 返回「行数组」，每个元素是「列数组」，与 `tableq` 的 `data` 参数形状一致，
用 `..data.flatten()` 展开成 table 的位置参数。

**列宽一律 `columns: (auto,) * n`，n 取实际列数。** 三种写法里只有这一种同时满足两条要求：
`(1fr,) * n` 把表拉满正文宽（短表变空荡，长列被硬撑、词距被拉开），`pt` 定宽是从 Excel 列宽换算来的
魔数、换字号即失准；`auto` 让每列按内容收缩、整表居中，与 `xlsx-parser` 出来的窄表视觉一致。
`columns: n`（int 形式）在 typst 里与 `(auto,) * n` 完全等价，但按约定仍写数组形式 —— 一眼看得见列数。

**n 必须是实际列数。** 轨数少于单元格数时 typst 按轨数循环折行且**不报错**：五列表写成 `* 4`，
10 个单元格会被折成「4 + 4 + 2」三行，只能靠肉眼发现。五列就写 `* 5`。

单元格内容走 markup 解析，`*` 与 `'` 要转义（`/g/\*`、`I\'ll`）；`table.cell(colspan: 2)[…]` 可跨列。

## 代码块

````typst
// 外部文件（首选）
#code(read("blender/v04_blender_morphology.py"))

// 短片段直接写围栏
```python
img = cv2.morphologyEx(img, cv2.MORPH_OPEN, kernel)
```
````

围栏代码块由 codly 接管，**自带行号**。局部关掉行号：

````typst
#no-codly[
```python
x = 1
```
]
````

deck 里出现 `raw` 块时，`code-block-style` 已经把它调成灰底圆角。

## 数学

```typst
$ y = w^T x + b $

$
  V(s) = max_a sum_(s') P(s' | s, a) (R(s, a, s') + gamma V(s'))
$ <bellman>

见 @bellman
```

- **CJK 进公式**用 `ctext("...")`：`(ctext("色泽")=? ) ∩ (ctext("根蒂")=? )`。
- 带 label 的公式自动获得 `(章节号.序号)` 编号。
- 多行/分段用 `cases`、`&` 对齐。

## 键位与提示框

```typst
#kbd("Ctrl")            // 来自 keyle

#note[一句话提示]
#warning[危险]
#caution[注意]
#quote[...]
```

`#tip[...]` **默认这样写**——外包 `#[ … ]`、块首 `#set text(size: 14pt)`，不要裸写 `#tip[...]`：

```typst
#[
  #set text(size: 14pt)
  #tip[
    ...
  ]
]
```

`note[...]` 常用于页面底部给一句总结，外面可再包一层字号设置：

```typst
#[
  #set text(size: 15pt)
  #note[
    一句话：`ops` 是「用户动作」，`data` 是「文件内容」，`context` 是「你此刻站在哪儿」。
  ]
]
```

## 图片

```typst
#figure(
  image("images/blender-ui.png", height: 50%),
  caption: none,
)
```

- 一律 `figure` 包 `image`，默认 `caption: none`。
- **`height` / `width` 只写百分数**，不写 `pt` / `em` / `cm` / `mm` / `in` / `auto`。
- 百分比相对**所在容器**解析：分栏块高度是 auto，基准变成页面（栏）内可用高度，
  数值要按新基准重新标定，别照抄旧百分比；想让图占满一栏就给 `width: N%`（见 `typ-slides` 的 `slides-syntax.md`「控制单页容量」）。
- 需要并排两张图时用 `columns()` 或 `subpar` 的 `sgrid`。

---

## 排雷清单（踩过的坑）

### 幽灵逗号

内容块 `[...]` 内的**可见逗号**会被解析成参数分隔符：

```typst
// ✗ 错
#note[第一句，第二句。],
// ✓ 对
#note[第一句，第二句。]
```

### 双反引号 raw

`` `` ` `` `` 这种双反引号 raw 极易造成定界符错配，**吞掉后续整段文本和标题**。
需要展示反引号时用单反引号或纯文字描述。

### raw 围栏必须配对

``` 与 ```` 嵌套要成对，否则级联破坏整个文件的解析。
在 Typst 里演示 Markdown 代码块时，内层用 `` ```text `` 而不是 `` ```markdown ``（避免 `**` 被染色）。

### 超高 slide 被自动拆页

已迁至 `typ-slides` 技能包（见该包的 `slides-syntax.md`）。

### 路径基准是「写这句话的文件」

`read()` / `image()` / `csv()` 的相对路径按**包含这句话的那个文件**解析，不是按仓库根、也不是按入口 deck。
实测：片段 `sub/b.typ` 里写 `#read("root-marker.txt")`，`sub/` 下没有该文件就报
`file not found (searched at <…>\sub\root-marker.txt)` —— 编译器找的是片段自己所在的目录。

- deck 与片段都在仓库根（课件仓库的现状）时，文件相对 = 仓库根相对，两种说法等价，所以约定写「相对仓库根」。
- deck 挪进子目录（`langs` 的 `slides/`）就必须整套改成 `../images/…`、`../data/…`，
  并从仓库根编译带 `--root .`（`--root` 只决定**允许读到哪儿**，不改变解析基准）。见
  `references/deck-layout.md`「deck 收在子目录里」。

### 编译必须带字体路径

```bash
typst compile --font-path "C:/Windows/Fonts" v01-环境搭建.typ
```

否则中文缺字（显示为空白或豆腐块）。`code/slide_qa.py` 已经把 `--font-path` 内置了。

### 本机 shell 工具注意

- `find` / `grep` 是 scoop shim 版（BusyBox），行为与 GNU 不同：
  `grep` **不支持 `--include`**，`find -name` 报参数格式错误。
  → 搜文件/内容一律用编辑器的 Glob / Grep 工具。
- 不要用 shell `diff` 比对含中文的混合编码文件：遇到 GBK 字节会抛
  `UnicodeDecodeError` 并**静默返回 "(no diff)"**（假阴性）。
  → 用 Python `difflib` + 编码回退（`utf-8-sig` → `utf-8` → `gbk` → `latin-1`）。

### Git Bash 的 `/tmp` 与 Windows Python 对不上

现象：`typst compile … "/tmp/r/{0p}.png"` 编译成功，shell 里 `ls /tmp/r` 也能列出一堆 PNG，
可 Python 的 `glob.glob('/tmp/r/*.png')` 返回**空列表**。

原因：Git Bash 把 `/tmp` 映射到 `C:/Users/<user>/AppData/Local/Temp`（`cd /tmp/r && pwd -W` 可验证），
而 Windows 原生 Python 把 `/tmp/r` 当成「当前盘符根目录下的 `tmp\r`」，自然找不到。
typst 是原生程序，但它收的是 Git Bash 转换后的路径，所以能写进去。

→ 渲染目录直接写 Windows 路径（`C:/Users/<user>/AppData/Local/Temp/r`），
或先 `pwd -W` 拿到真实路径再交给 Python。

### 导出的 PNG 序列

`typst compile` 要导出多页图时必须带页码模板：

```bash
typst compile --font-path "C:/Windows/Fonts" --ppi 100 v05-几何变换.typ "output/{0p}.png"
```

缺 `{0p}` 会报 *cannot export multiple images without a page number template*。

### 配置字典里的函数不能用方法语法调用

`#let m = (f: (x) => x * 2)` 之后写 `#m.f(3)` 报 `error: cannot directly call dictionary keys as functions`
（实测）—— 加括号把取值和调用分开：`#(m.f)(3)`。

**键名带连字符是合法的**，别改 camelCase：Typst 的标识符允许 `-`，`parse-table-style: false`、
`first-line-indent:` 这些具名参数走的正是同一套词法（实测 `(body-size: 10pt)` 直接编译通过）。

### 包目录与命名空间

`lib/lib.typ` 里的 `#import "@preview/qooklet:0.7.2": *` 这类引用，按
`{数据目录}/typst/packages/{命名空间}/{包名}/{版本}` 逐级解析，**本地有就不走网络**。
Windows 上两个根不是同一个：

| 命名空间   | 位置（Windows）                                 | 来历                      |
| ---------- | ----------------------------------------------- | ------------------------- |
| `@preview` | `%LOCALAPPDATA%\typst\packages\preview\`        | 首次用到时自动下载的缓存  |
| `@local`   | `%APPDATA%\typst\packages\local\<名字>\<版本>\` | 手放或 git clone 的开发版 |

要改包源码来调试，就把仓库 clone 进 `local` 下的 `<名字>\`，版本号那一层留作包体，
用 `@local/<名字>:<版本>` 引入——改完即生效，不必等发布。
「找不到包」「改了半天没生效」先看这两处，而不是翻 `lib.typ`。
