---
name: typ-book
description: 编写与修改 Typst 课件或书稿时使用。规定代码/图片/数据三类外部文件的存放位置与引入方式，并要求在自定义函数前先检索 qooklet 的已有实现。触发词：Typst、typ、讲义、课件、书稿、qooklet、.typ、figure、tableq、read()。幻灯片请改用 typ-slides。
agent_created: true
---

# Typst 课件编写规则

**技能类型**：混合型 —— 六条硬规则管「资源放哪、怎么引、字形怎么保」（三类外部文件、相对路径、绝不内联），工序管「写前检索包、写后 typstyle 校验」的顺序。

`.typ` 分三种形态，规则不同：

| 形态         | 特征                                                                 | 典型文件                           |
| ------------ | -------------------------------------------------------------------- | ---------------------------------- |
| 幻灯片 deck  | 首行为 `#import "lib/lib.typ": *` + `#show: touying-quick.with(...)` | `v01-环境搭建.typ`、`m01-绪论.typ` |
| 章节片段     | 无文件头，直接用 `#include` 拉进来                                   | `z-Python环境搭建.typ`             |
| 书稿         | `#show: chapter-style.with(...)`（qooklet）                          | `book-*.typ`                       |

三者的**资源规则完全一致**：一切外部内容都放在仓库根的对应目录里，用相对路径引入，绝不内联进 `.typ`。
**版式与编译规则按形态分流**：deck 的骨架、分栏、字形、密表、整页图、编译校验与踩坑点已迁至 `typ-slides` 技能包；本包只管三类资源、字形通用、长句、typstyle 与书稿差异。
写 deck 时先加载 `typ-slides`，两包配合。

## 六条硬规则

「自定义函数」一条管**动手前先查什么**；「代码」「图片」「数据」三条管**资源怎么放、怎么引**；
「字形」一条管**特殊字符为什么必须自己盯**；「文字」一条管**文字怎么改**。结果的 deck 专属要求见 `typ-slides`。

### 自定义函数：先查包，再动手

**在写任何 `#let my-helper(...) = ...` 之前，必须先检索 qooklet 是否已经有实现。**
绝大多数排版需求（表格、代码块、提示框、公式编号、图表引用）qooklet 已经解决，重复造轮子会导致
版式不一致。touying-quick 的导出符号见 `typ-slides`。

检索顺序（包装在哪、怎么定位，见 `references/packages.md`）：

1. **先看 `lib/lib.typ`** —— 仓库已经把常用能力通过 `#import "lib/lib.typ": *` 全部转发进来，
   绝大多数情况下直接用即可。
2. **查 `packages/local/<pkg>/` 的 `src/utils.typ` 与 `src/lib.typ`** —— 这里能看到全部导出符号。
3. **再查 `packages/preview/<pkg>/<version>/`** —— 版本更多，`preview` 下是各版本的完整快照。
4. 只有以上都没有，才自己写，并放到**仓库的 `lib/`** 里（而不是散落在章节文件中）。

需要具体签名时才翻 `references/packages.md` —— qooklet 的完整导出符号与配置字段都在那里。
课件里最常用的只有四个：`tableq()`、`code()`、`ctext()`、提示框（`tip` / `note` / `quote` /
`warning` / `caution`）。

> `code()` / `ctext()` / `tableq()` 在 qooklet 与 touying-quick 中**各有一份同名实现**，
> 通过 `lib/lib.typ` 引入；deck 场景的具体差异见 `typ-slides`。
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
  所以文字多、图又大的页仍会溢出。deck 的基准测法与整页图 / 栏内图的分工见 `typ-slides`。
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
  Excel 列宽，整表横向顶出页边）、显式 `inset`（默认值字贴边框）、字号下限按形态定 —— deck 的
  **11pt 投影下限**与档位实测见 `typ-slides`。

> 仓库根有 `.gitignore`，`images/` 与 `output/` 不入库；数据文件在 `data/` 下正常纳入版本管理。

### 字形：特殊字符要显式换字体，别信回退

**CJK 主字体里的「形似」字形不会报错。** IPA、希腊字母、Latin Extended、卢恩字母在宋体下常被同形替换或
落回退字体：`θ` 画成无横杠的椭圆（投影时读者认作「0」）、`ǣ` 成豆腐块、构拟号 `*` 排成「×」——
实测这些**全部 0 error 0 warning**。唯一会出声的是字体名本身不存在（`warning: unknown font family`），
所以「编译干净」只证明族名可解析，**不证明字形正确**。

- 含特殊字符的 deck 要在文件级加 regex show 规则，码位区间与 `size` 补偿值见 `typ-slides`。
- 换字体前先确认族名在册：`typst fonts --font-path "C:/Windows/Fonts"`，别用「装了宋体就都有」推断。
- 英文整段（引文、词表、诗歌对照）的 `font` 与 `lang` 要**一起写**
  （`#set text(font: "Times New Roman", lang: "en")`）；只写 `lang`，`’` 与 `—` 仍取 CJK 全角字形。
- 含特殊字符的页交付前按 **220ppi** 单页放大复核（deck 的复核档位见 `typ-slides`）——
  100ppi 看不出 `θ` 与 `0` 的差别。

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

## deck 版式与编译（已迁出）

deck 骨架、分栏块、编译与校验、字形 show 规则、密表、整页图与逐页复核的实测做法，
已随幻灯片内容迁至 `typ-slides` 技能包。写 deck 前先加载该包，本包的三类资源规则继续适用。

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

生成或修改 `.typ` 后逐条核对（deck 专属项见 `typ-slides`）：

- [ ] 代码没有内联，全部落在 `python/` 或 `blender/`，用 `read("...")` 引入
- [ ] 所有 `read()` / `image()` / `csv()` 指向真实文件；路径按**写这句话的文件**解析
- [ ] xlsx：`parse-table-style: false` + `parse-stroke: false` + 显式 `inset`
- [ ] 新增函数前已检索 qooklet；重复实现的已删除，改用包的版本
- [ ] 图片放在 `images/`，用 `figure(image(...), caption: none)` 包裹，`height` / `width` 只用百分数
- [ ] 数据放在 `data/`，是 CSV；表格包在 `#figure(table(...))` 里居中，手写表列宽 `(auto,) * n`
- [ ] 中文长句保持完整，未被切分成短句
- [ ] 已跑 typstyle；**换行符与改前一致**

## 踩坑点

都是版式、工具与仓库的实际行为，不是偏好。deck 专属的 11 条见 `typ-slides`。

- **`typstyle` 已经把 CRLF 转成了 LF，`--check` 却还在报同一批文件。**
  现象：还原 CRLF 后，`typstyle --check .` 一直报这 12 个文件待格式化。
  原因：报的是换行差异，不是内容未格式化；typstyle 无条件把 CRLF 转成 LF。
  对策：判断「内容是否已格式化」的正确做法是读成文本、以 `newline="\n"` 写临时文件再 `--check`，
  返回 0 即已格式化。
- **批量改写的脚本要自己保住换行符，测试工具也要自己避开 CRLF 陷阱。**
  现象一：改完 CRLF 文件的换行全变成 LF（内容 diff 只有注释，`git diff` 却整篇飘红）。
  原因：读文本时 `replace("\r\n","\n")`，写回时直接 `"\n".join(...)`。
  对策：`nl = "\r\n" if "\r\n" in raw else "\n"`，末尾 `.replace("\n", nl)`；写回后逐文件比计数。
  现象二：`ruff format --stdin-filename x.py -` 喂 CRLF 文本，输出空行暴增，误报「format 有差异」。
  原因：ruff 对 stdin 按 `\n` 切行，行尾残留的 `\r` 被当作内容。
  对策：喂进去之前先 `.replace("\r\n","\n")`，新旧两侧同样处理再比。
- **`book/` 的脚本只能经 `code/run_example.py` 跑。**
  现象：从别的目录直接调用示例脚本，找不到图。
  原因：这些脚本自身用相对路径 `../../images/…` 取图，依赖 `code/run_example.py` 的 `os.chdir(script.parent)`。
  对策：经 `code/run_example.py` 调用，或自行切到脚本所在目录。
- **`images/` 不在 git 里，删了不可回滚。**
  现象：清掉一张图后无法从版本历史恢复。
  原因：仓库根 `.gitignore` 忽略 `images/` 与 `output/`。
  对策：删图前先确认没有 `.typ` 引用它；PNG 压缩只走 `python code/oxipng_images.py --apply`。

## 参考文件

- `references/packages.md` —— qooklet 的完整导出符号与配置项（touying-quick / theorion 见 `typ-slides`）
- `references/phonokit.md` —— phonokit 画语音图表：四张图各用哪个函数、`vot()` 的四条硬约束、
  元音图为什么必须自绘、`sound-shift()` 的三个坑、图的落位与校验手法
- `references/syntax.md` —— 通用 Typst 写法与排雷清单（deck 单页容量见 `typ-slides`）
- `scripts/comment_runs.py` —— 批量规整被 `read()` 引用代码的注释：`scan`、`apply`、`verify`
- `scripts/selfcheck.py` —— 本 skill 自检

## 篇幅说明

本文档 267 行 / 估算 ~5.2k token（口径见 `tools/tokencheck.py`）。幻灯片内容已整体迁至 `typ-slides`，本包保留通用资源规则、字形通用、长句、typstyle 与书稿差异。
**不拆的理由**：六条硬规则是动笔前的分流依据，「格式化」与「检查清单」是「做完」的判据，「踩坑点」的 4 条动版式时命中。可查表部分已下沉到 `references/`，各节留了指针。
