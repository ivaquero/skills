# VSDX 生成契约与形状几何规则

本文件是 `drawio2vsdx.py` 的长规范，只在需要改几何、改包结构或排查 Visio 兼容性时读取。
机器可判的基线另存为 `shape-rules.json`，`verify_vsdx.py` 与 `selfcheck.py` 都读它。

## 1 OPC 包结构

`.vsdx` 是一个 ZIP（OPC）包，最小可用部件如下，缺一即打不开：

| 部件                                    | 作用                                          |
| --------------------------------------- | --------------------------------------------- |
| `[Content_Types].xml`                   | 声明各部件 ContentType，每页一条 Override     |
| `_rels/.rels`                           | 根关系，指向 `visio/document.xml` 与 docProps |
| `docProps/core.xml`、`docProps/app.xml` | 文档属性                                      |
| `visio/document.xml`                    | 文档级设置                                    |
| `visio/_rels/document.xml.rels`         | 指向 pages.xml、windows.xml                   |
| `visio/windows.xml`                     | 窗口设置                                      |
| `visio/pages/pages.xml`                 | 页表，含 `PageWidth` / `PageHeight`（英寸）   |
| `visio/pages/_rels/pages.xml.rels`      | 指向 `pageN.xml`                              |
| `visio/pages/pageN.xml`                 | 每页的 `Shapes` 集合                          |

页面尺寸取每个 diagram 的 `pageWidth/pageHeight` 按 `--ppi` 换算，不强制 A4。
多个 diagram 生成多页，`pageN.xml` 与 `rIdN` 必须一一对应。

## 2 坐标与单位

- draw.io 左上原点、y 向下、单位 px；Visio 左下原点、y 向上、单位 inch。
- 换算：`in = px / ppi`，`y_visio = (pageHeight_px - y_px - h_px) / ppi`。
- `Char.Size` 也是英寸，字号 px 同样除以 ppi。
- 形状用 `PinX/PinY`（中心）、`Width/Height`、`LocPinX/LocPinY`（局部中心）、`Angle=0` 定位。
- 连线是静态 1-D `Connector`：写齐 `BeginX/BeginY/EndX/EndY` 端点单元格，
  `Pin` 取线段中点、`Width=|End-Begin|`、`Height=0`、`Angle=atan2(dy, dx)`，
  Geometry 沿局部 X 轴由 `(0,0)` 到 `(Width,0)`；不生成 glue / `Connects`，
  移动节点时连线不会自动跟随。
- 带箭头的边在同一 `Connector` 形状上写 `EndArrow=4` + `EndArrowSize` +
  `EndArrowLength`，箭头与连线是一体的（见第 9 节）。

## 3 形状映射

所有节点统一表达为归一化折线多边形：`RelMoveTo` + `RelLineTo`，
X/Y 取 `[0,1]` 相对比例，`Y = 1 - v`（v 为左上原点的归一化纵坐标）。

| NameU       | 来源                         | 点数 | 几何                               |
| ----------- | ---------------------------- | ---- | ---------------------------------- |
| `Rect`      | 普通直角矩形                 | 5    | 四角闭合                           |
| `Label`     | 边上的关系标签（白底文本框） | 5    | 同 Rect，置于顶层盖住连线          |
| `Capsule`   | `rounded=1`                  | 31   | 四角各 7 点圆弧折线近似            |
| `Cylinder`  | `shape=cylinder3`            | 28   | 顶椭圆上半弧 + 侧线 + 底椭圆下半弧 |
| `Document`  | `shape=*document*`           | 28   | 见第 5 节                          |
| `Connector` | 边（1-D，含一体箭头）        | 2    | 局部 X 轴 `(0,0)->(Width,0)`，不参与归一化几何断言 |

刻意避开 `RelEllipticalArcTo`：该行的 A/B 若传英寸绝对值，Visio 会生成巨型弧面覆盖整页。
折线近似是确定性的，代价是圆柱体缺顶部椭圆的下沿线、曲线略带棱角。

## 4 兼容性硬约束

| 规则                                 | 原因                                                                          |
| ------------------------------------ | ----------------------------------------------------------------------------- |
| 颜色写 `#RRGGBB`，不写 `RGB(r,g,b)`  | 后者在 Visio 导出时全部变黑                                                   |
| 中文显式 `AsianFont=Microsoft YaHei` | 否则中文回退成系统字体，可能错位                                              |
| Shape 上不写 `Master="-1"`           | 会让 Visio 静默丢弃整页                                                       |
| 源文本 `<br>` 必须转成真换行 `\n`    | 原样写入会印出字面量 `<br>`                                                   |
| 1-D 连线写齐 `BeginX/BeginY/EndX/EndY` 与 `Angle` | 否则 Visio 当 2-D 形状处理，`EndArrow` 不渲染，见第 9 节 |
| 带箭头边写齐 `EndArrow=4`、`EndArrowSize`、`EndArrowLength` | 无 Master / 无样式表继承时须显式给值，避免箭头取 0 而不显示 |
| 禁止生成独立 `ArrowHead` 三角形状     | 箭头必须属于连线自身；分离三角在选中/移动连线时不会跟着走 |

`visio_text()` 是唯一的文本归一化入口：比对源 `.drawio` 与产物文本多重集之前必须过它，
否则含 `<br>` 的图会全部误报。

## 5 document 形状硬约定（本次修复的核心）

对照参考图与 mxGraph `flowchart.Document` stencil：顶 / 左 / 右三边平直，
**左右两个下角必须是直角**，竖边直落到基线；底边是一条完整的 S 形波
（从右端起先上凸、再下凹），两端落回基线。

- `base = 1 - size/2`，波形 `v = base - (size/2)·sin(2π(1-u))`，`cycles=1`。
- 波谷恰在框底 `v=1`，波峰在 `v=1-size`，全程不越出外接框。
- `size` 取自 style，既可能是 `0.16` 也可能是百分数 `16`；大于 1 时除以 100。
- **禁止**用 `1-cos` 的多周期波形：那会变成三团向下鼓包，且把左右下角削掉。

写几何断言时取底边 `pts[2:-1]`——最后的 `(0,0)` 是闭合点（v=0），
把它算进底边会让每个 document 都误报「波浪越界」。

## 6 反向渲染的边界

`vsdx_preview.py` 从 `.vsdx` 读回 `Shape / Geometry / Text` 自绘 SVG，
可验证坐标映射、四类节点形状、连线端点、一体箭头与标签位置，**但它不是 Visio 自身排版**。
预览对 1-D 连线按 `Begin/End` 端点画线段，并仅在该 `Connector` 自身存在非 0
的 `EndArrow` 单元格时按 `EndArrowSize` 画实心三角——渲染的是连线的真实属性，
不是凭空补画；无 `EndArrow` 的连线不画箭头。
SVG -> PNG 只是目视抽查手段：`svg_to_png()` 优先 `rsvg-convert`，缺失时回退
ImageMagick `magick`（由 `shutil.which` 探测，不假定某台机器一定装了哪个）。
两者都缺失时跳过 PNG 并给出提示，**不抛异常**——HTML 预览必须仍能生成。
Visio COM 在部分自动化通道会被安全策略拦截（禁止实例化 COM 对象），
此时以静态校验 + 反向渲染为准，并如实告知用户「Visio 自身打开未实测」。

## 7 产物同步判定

`zipfile.writestr` 会写入当前时间戳，同一内容每次生成的文件哈希都不同。
判断产物是否过期，必须**逐部件比 ZIP 内解压后的字节**，不能比文件哈希。
覆盖重生成前先备份现有 `.vsdx` 到带时间戳的目录。

## 8 门控内联抑制说明

包内四个脚本顶部都带一条精确的 `# ruff: noqa: ...`，少数行带 `# ty: ignore[...]`。
这是 `skill-inspect` 允许的「内联抑制并说明工具为何不适用」，不是降低门控规则：

- `S314`：解析对象是本转换器自己生成的本地 `.drawio` / `.vsdx`，不是不可信网络输入；
  包内脚本只允许标准库，不能为了 lint 去装 `defusedxml`。
- `UP031` / `PERF401` / `B023` / `PLW1510` / `S607`：风格与可选工具链建议。
  转换器与预览器是项目内已验证实现的工作副本，逐项改写会引入逐字漂移；
  校验器与自检脚本同样以「与已验证产物等价」为第一约束。
- `ty` 的 Optional 推断（`Element.get()` 返回 `str | None`、正则 `Match | None`）：
  输入 XML 的这些属性由第 1、3 节的契约保证必然存在，运行时不会为 `None`。

规则码按各文件实际命中情况精确列出；`ruff format --check`、`ruff check` 与
`ty check` 仍必须全绿，自检里的反向测试负责证明抑制没有掩盖真实缺陷。

## 9 箭头硬约定（2026-12-24 修订：一体带箭头连线）

**结论：draw.io 的 `endArrow=block` 必须转换成同一条 1-D `Connector` 上的
`EndArrow` 单元格，不得额外生成独立 `ArrowHead` 三角形状。**

历史与根因：2026-11-12 曾只写 `<Cell N="EndArrow" V="4"/>`，但当时形状缺少
`BeginX/BeginY/EndX/EndY` 端点单元格、`Angle` 与 `EndArrowSize`，Visio 将其视为
2-D 形状且尺寸取 0（Very small），实测表现为「连线在、箭头没了」，于是退回独立
三角。本次对照 Visio 自带 1-D 连接线（如 `ANNOT_M.VSSX` 的 master20）补全了
整套一维骨架，使箭头成为连线自身属性，选中/移动连线时箭头随之移动，在 Visio
与 Word OLE 中均为一体对象。

生成规则：

- 每条边产出一个 `NameU="Connector"` 的 1-D Shape：
  `BeginX/BeginY/EndX/EndY` 为裁剪后的两端点（英寸、左下原点），
  `PinX=(BeginX+EndX)/2`、`PinY=(BeginY+EndY)/2`、
  `Width=hypot(EndX-BeginX, EndY-BeginY)`、`Height=0`、
  `Angle=atan2(EndY-BeginY, EndX-BeginX)`、
  `Geometry` 为 `MoveTo(0,0)` → `LineTo(Width,0)`，并写 `NoFill=1`。
- 带箭头的边在同一 Shape 上写 `EndArrow="4"`（Visio 实心三角样式）、
  `EndArrowSize`（由 draw.io `endSize` 映射，7 px → 2 = Medium）、
  `EndArrowLength="1"`；无箭头边只写 `EndArrow="0"`。
- 形状数因此是 `节点 + 带箭头连线 + 标签`；校验器按此计数。

机器判据（`shape-rules.json` 的 `arrows` 段 + `verify_vsdx.py`）：
带 `EndArrow != 0` 的 1-D 连线数必须等于源里带箭头边数；每条 Connector 的
`Pin/Width/Angle/Geometry` 必须与 `Begin/End` 端点一致（容差 0.002 in），
`EndArrow` 必须为实心三角样式 4；`compat.forbidden_bytes` 含 `ArrowHead`，
防止回退到分离三角。`selfcheck.py` 分别做「删除全部 `EndArrow`」与
「插入独立 `ArrowHead`」两组反向测试，断言校验器都报错。
