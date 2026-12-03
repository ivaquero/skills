---
name: svg2drawio
description: 把 SVG 转成 draw.io 的 .drawio 并修复反推图的几何缺陷：有真 <text> 时按单元内嵌图形、文字剥离成可编辑 cell；字形已轮廓化时反推字形、重建为全可编辑的框、连线与标签；画得出来但几何不对的图按「诊断→锚点→走向→版式→图层」修，转换与修复都附结构自检与真机渲染校验。触发词：SVG 转 draw.io、转成 drawio、.drawio 格式、drawio 文件、亿图转 drawio、eddx 转 drawio、批量转换 svg、PDF 转 svg 再转 drawio、字形反推、svg2drawio、修复 drawio、drawio 连线不对、连线不是直角、斜着穿框、节点太宽、节点过窄、文字溢出、文字出框、文字没居中、线插进框里、线压在框上、drawio 排版、svg2drawio 后遗症。
agent_created: true
---

# SVG → draw.io：转换与反推图修复

**技能类型**：混合型 —— 转换两工序与修复七法都是「按什么顺序做、做完怎么验」的流程，共用同一份产物 `.drawio`。

## 先接受一个约束，再谈方案

draw.io 的 `mxGraphModel` 没有「任意贝塞尔路径」这种基础图元，只有矩形、椭圆、标签和贴纸。所以把每条 `path` 还原成可编辑 mxCell 这条路是不通的，只剩三条：

| 方案 | 图形保真 | 可编辑性 | 什么时候用 |
| :--- | :--- | :--- | :--- |
| 按单元内嵌 SVG + 文字独立成 cell | 像素级 | 文字可改、图形可拖动分组 | 有真 `<text>` 的图，默认 |
| 整幅页内嵌为单张图像 | 像素级 | 无 | 只做归档、只需在 draw.io 里看得清 |
| 按语义重建（框 / 连线 / 标签） | 近似到像素级 | 全部可编辑 | 源图本身是「框 + 折线 + 标签」的结构图 |

别把第二、三种混着用：第三种要能认出「什么是框、什么是线、什么是字」，认不出来就是一页错位图形。判据在下一步的探针里。

转换出来的图可能出现「画得出来但不对」的几何病——线断成几十段、斜着穿框、框比字宽出两三倍、文字上下顶出框外。这类不是创作，是转换过程弄坏的，走第二部分「修复」。

## 第一部分 · 转换

### 1 先判工序

一次问清三件事：页面尺寸、图形单元是 `g` 还是裸 `path`、文字是真 `<text>` 还是已经 outlining 成 `<use xlink:href="#glyph-…">`。

```bash
python <this skill dir>/scripts/rebuild.py <svg> --probe
```

它输出页尺寸、`<text>` 数、`<use>` 数、字形定义数、字体子集数、path 分类、多子路径描边数、虚线数，并直接给出该走哪条工序。

| 探针结果 | 工序 | 产物 |
| :--- | :--- | :--- |
| `<text>` 不为 0 | 图形内嵌（第 2 步） | 图形嵌图 + 文字可编辑 |
| `<text>` 为 0 且字形上千 | 全可编辑重建（第 3 步） | 框、连线、文字全原生 |
| 两者都不是 | 整图内嵌 | 一张图，仅归档 |

判据：能说出「N 个单元、页面是否有 translate、文字属于哪一种」。页面自身带 `transform` 的图，每个单元都要补这层变换（见 `references/drawio-quirks.md` 第 4 条）。

### 2 图形内嵌（有真 `<text>`）

```bash
python <this skill dir>/scripts/svg2drawio.py <svg 或目录> -o <输出目录>
```

默认 `--mode shapes`；只要整图就 `--mode image`。子目录加 `--recursive`；曲线采样精度用 `--steps`（默认 16，放大后仍毛糙再调高）；不要页面底色加 `--no-bg`。

判据：命令输出表里每个文件的 `shapes` 与源图单元数量级一致，`texts` 不为 0。若某个文件报 `no <text>, N glyph references`，说明它其实是轮廓化输入，停手换第 3 步——这条提示存在的原因就是「转完看着成功、实际上一个字都没留下」。

### 3 全可编辑重建（无 `<text>`，字形轮廓化）

先备一张字形表（`glyph-id → 字符`，格式见 `assets/outline-glyphs.tsv`）。这一步要栅格化与距离变换，只能用 numpy / Pillow / scipy，**不在本包脚本里**；算法、参数与踩过的坑全部写在 `references/outline-pipeline.md`，照它做一份表出来。

```bash
python <this skill dir>/scripts/rebuild.py <svg> --glyphs <表.tsv> -o <out.drawio>
```

**依赖与降级。** 三库缺一就跑不动：`numpy`（栅格化）、`Pillow`（读写位图）、`scipy`（距离变换与连通域）。装法不进本包，用你自己环境里的包管理器装。开工前探一次：

```bash
python -c "import numpy, PIL, scipy; print(numpy.__version__, PIL.__version__, scipy.__version__)"
```

缺库时不硬走：有真 `<text>` 的图仍按第 2 步做完，轮廓化的图在报告里写「重建工序未执行：缺 <库名>」并给出安装命令。**不要**偷偷退化成整图内嵌——那样交付的是「看起来像成功、其实一个字都改不了」的文件。

判据：输出的 `unmapped` 为 0（缺字形的会被静默渲染成空格，脚本会警告），`boxes` / `edges` / `lines` 与探针给出的量级相符，`arrows` 接近源图箭头数。字体族猜错的表现是标签整体偏宽或偏窄，用 `--font-family` 与 `--cap-ratio` 校正。

### 4 结构自检

```bash
python <this skill dir>/scripts/selfcheck.py
```

它跑二十余项：包一致性（两条工序加修复七法的脚本、参考都被点名）、两条工序的往返转换、style 里有没有分号、分组子坐标、页面变换是否补进 mini-SVG、文字是否齐全、`edge="1"` 与显式箭头、单点 `<Array>`、虚线换算、图层顺序、空白字形是否被当成空格、计数是否与基线一致、两次转换是否只差时间戳，以及修复七法在样本上的往返与幂等。

判据：`all checks passed`。有 FAIL 先按 `references/drawio-quirks.md` 的成因表定位，不要靠肉眼猜。

### 5 真机渲染校验（不可跳过）

结构自检只能证明 XML 合法，证明不了 draw.io 会把它画对。必须用本机 draw.io 导出一次 PNG，再与原 SVG 的浏览器渲染对比。完整命令与阈值见 `references/verification.md`。

判据：`RMSE` 落在 0.02–0.07 是**含文字图表的正常值**（实测正确结果就是 0.035–0.046），超过 0.12 或差值图里出现实心亮块才算缺陷。上千 cell 的大图改用 1:1 导出的 IoU + 残差连通域（参照值 0.74，最大残差块 < 150px）。但真正的判定在放大核对：**线端、箭头尖、旋转单元的文字**三处必须逐点看过——它们丢了，指标几乎不动。

## 第二部分 · 修复反推图

### 6 先确认适用

适用：文件是从 SVG/PDF 反推来的（`svg2drawio`、亿图导出、旧图迁移），症状是**画得出来但不对**——线断成几十段、斜着穿框、该拐直角的地方是斜线、框比字宽出两三倍、文字挤在框左边、文字上下顶出框外。

不适用：要新增/删除节点、改配色、重排版式。那是创作，不是修复。也不要拿它去「美化」一个本来就手绘得很随意的图——下面每条修法都假定原图有明确的几何意图，只是被转换过程弄坏了。

判据：文件里存在 `edgeStyle=none`、`exitPerimeter=1`、或大量 7 个折点的边（圆角采样），基本可确诊。

**`scripts/` 是本包自有的唯一副本**，别在被修的工程目录里再放一份 `fix_*.py`。这些脚本最初散落在修图项目的 `scripts/` 下，边修边长出参数，后来整体收进本包、原副本已删；以后只改这里的。脚本之间互相 `import`（`diag.py` 依赖 `fix_ortho` / `fix_width` / `fix_zorder`），所以要在 `scripts/` 目录内运行、或把该目录放进 `sys.path`，不要单拎一个文件出去。

### 7 先诊断

```bash
python <this skill dir>/scripts/diag.py --src <file.drawio> --right 8700
```

一次输出六组指标，对应六种修法：

| 指标 | 含义 | 修法 |
| :--- | :--- | :--- |
| `bare edges` | 没有 `source`/`target` 的悬空折线 | `fix_bare_edges.py` |
| `perimeter flags` | 残留的 `exitPerimeter` / `entryPerimeter` | `fix_anchors.py` |
| `slanted edges` | 斜段超过 20px 的边 | `fix_ortho.py` |
| `edges over boxes` | 锚点在填充框内、或路径穿过填充框，且边压在框上面 | `fix_zorder.py` |
| `oversize boxes` | 比文字宽 35px 且超 1.3 倍的框 | `fix_width.py` |
| `align=left labels` | 继承自 svg2drawio 的左对齐标签 | `fix_labels.py` |

完成标志：能说出「这个文件有哪几种病、各多少条、最坏的一条是哪条」。

`--right <x>` 只影响统计口径（右半区单独计数），不改修法范围。用户说「右边部分不对」时，先用它确认问题是否真的集中在右侧，再决定修全图还是一段。

### 8 修的顺序

**结构 → 锚点 → 走向 → 版式 → 图层**。前四步的顺序不能换，原因只有一个：**改框尺寸会移动锚点**，所以宽高放到最后，否则刚修好的直角会被下一次收窄重新拉斜。图层放最末，因为它不改几何，只看「这一步之前的几何，哪些本该被框盖住」。

版式分两件独立的事：**太宽的收窄**（8.4）、**装不下文字的加高**（8.5）。先做哪件都行，但都要在 8.6 改对齐之前——改对齐会用 SVG 量文字位置，框尺寸变了它会跟着抖。

每步都是 `--src` 进、`--out` 出（`--dry-run` 只看不写），修完立刻用下一步的输入接上。

#### 8.1 悬空折线

```bash
python <this skill dir>/scripts/fix_bare_edges.py --src a.drawio --out b.drawio
```

把互不相接的短段按几何串回路径：端点 4px 内聚成 junction，度数 ≥3 处建 1×1 透明顶点，12px 内最近的节点吸成 `source`/`target` 并写锚点分数。

完成标志：`端点归属` 里 `free` 为 0，或剩下的 free 端点确实不该连任何框（装饰线）。输出里 `端点漂移上界` 应为 0——本步只合并断口，不移动任何原始点。

#### 8.2 锚点投影

```bash
python <this skill dir>/scripts/fix_anchors.py --src b.drawio --out c.drawio
```

去掉 `exitPerimeter`/`entryPerimeter`，把端点钉成精确分数；端点若落在实心框**内部**，沿线段自身方向裁到框边。这是「线斜穿框」「框里多出一根刺」的唯一成因，细节见 `references/repair-quirks.md` 第 1 条。

完成标志：`perimeter flags` 归零，再跑一次 `styles rewritten 0`。

#### 8.3 走向改直角

```bash
python <this skill dir>/scripts/fix_ortho.py --src c.drawio --out d.drawio --xmin 8700
```

只处理**真斜段**（短边 > `--min-diag`，默认 20px）。短边 ≤6px 的段不插拐点，改把相邻折点吸附对齐——插一个 5px 台阶比原来的微斜更丑。原有折返一律保留，只保证直角。**自环边默认跳过**（见 `references/repair-quirks.md` 第 13 条），几何里已有 `sourcePoint/targetPoint` 但没有 `<Array>` 的边会把 `<Array>` 插到 `</mxGeometry>` 之前。

完成标志：`to rewrite` 归零。**要迭代**——单轮只会解除相邻两段之一的斜（`references/repair-quirks.md` 第 19 条），把输出接回 `--src` 再跑，通常 2~3 轮；`residual slanted` 只剩「无折点可调、偏差 1~5px」的直连边与自环钩。

范围参数 `--xmin/--xmax/--ymin/--ymax` 按**两端点中点的位置**筛选。用户只抱怨某一片时，先小范围修、渲染确认，再决定要不要扩。

#### 8.4 框宽收敛

```bash
python <this skill dir>/scripts/fix_width.py --src d.drawio --out e.drawio
```

按框内文字的实际渲染宽度算贴合值，**居中**收窄（中心不动，所以顶/底边中点的连线不移位）。

三个必须保留的默认值：

- `--pad 6`：新宽 = 最长行宽 + 2×spacing + 6 = 文字宽 + 10。这个 10 不是拍脑袋，是全图 `w − 文字宽` 的中位数（draw.io 双击自动尺寸就留这么多）；
- `--min-slack 35` 与 `--min-ratio 1.30`：只动明显过宽的，放过正常留白；
- `--floor 0.9`：新宽至少为高度的 0.9 倍，否则会收成竖条，直接跳过。

表格式图例（同宽同 x 等距纵排）自动跳过——那里的统一宽度是排版意图。

完成标志：`candidates` 归零（幂等）；抽查 `Δ width` 的中位数与最大值，确认没有把框压到贴字。

#### 8.5 文字装不下 → 加高

```bash
python <this skill dir>/scripts/fix_height.py --src d.drawio --out e.drawio
```

svg2drawio 抄的是原 SVG 里**逐行摆好**的文字，行距写死 1.2×字号，而框高常常只够两行：三行的「House of …/dynasty」标签于是上下各溢出七八像素。文字断开点来自原图的 `<br>`，**改宽不会减少行数**，所以横向怎么调都救不了——只能加高。

本步只改 `y` 与 `height`：先试居中长高（文字留在原位），被上/下挡住就退成贴边长高（底边或顶边不动）。长高前查两个障碍：别的框、以及**过路的连线**（非本框 source/target 的边）——宁可少长，也不让线穿进框。

完成标志：`growable` 归零；`blocked` 里剩下的是真的没空隙（上下都被框或线卡住），那些改用加宽重排（删多余 `<br>`、`whiteSpace` 改 wrap）另案处理，不要硬加。

顺带一个反证：**竖向溢出不是「框太窄」造成的**。`Occident` 的 128 个收窄框改前改后行数一个都没变，说明收窄不会诱发溢出；反过来，把窄框加宽同样不会减少行数——`<br>` 在那里，两行永远是两行。

#### 8.6 标签居中

```bash
python <this skill dir>/scripts/fix_labels.py --src e.drawio --out f.drawio --svg <原图.svg>
```

`--svg` 用原 SVG 做证据：某块每行 tspan 的 x 相同才是真的左对齐，否则改 `align=center` 并删掉 `spacingLeft`/`spacingRight`。没有 SVG 时只能 `--all` 盲改，风险自负。

完成标志：`centred` 有值、`genuinely-left` 里留下的确实该左对齐。

#### 8.7 图层顺序

```bash
python <this skill dir>/scripts/fix_zorder.py --src f.drawio --out g.drawio
```

draw.io 按**文档顺序**上色：排在后面的 cell 盖住前面的。svg2drawio 把所有边堆在文件末尾，于是边恒在所有框之上，而源 SVG 里框往往在线上方——症状是「锚点明明在框里，框内却露出一截线头」或「长连线明目张胆穿过一个框」。

这一步**不动任何坐标**，只把这类边移到「本该盖住它的框」之前。两个条件同时成立才动：端点严格落在**有填充**的框内（或路径穿过该框），且该框在文档里排在边前面。

`fillColor=none` 的框只画描边、盖不住任何东西，那类「框内可见的线」是原图本来的样子，不要动（`references/repair-quirks.md` 第 12 条）。同理，先别急着把框内锚点吸到框边：如果线段的首/末折点也在框内，吸附会把线头往回拉出一段 5~10px 回折（第 15 条）。

完成标志：再跑一次 `moved 0`；`diag.py` 的 `edges over boxes (anchor)` 回到 0，`(crossing)` 只剩「源图本来就可见」的那几条。

### 9 修复验收

```bash
python <this skill dir>/scripts/render.py --src before.drawio --compare after.drawio \
    --region 9700,900,10630,1460 --scale 1.5 --out cmp.png
```

左旧右新并排。灰色虚线小框是「文字实际占的宽度」，框与它的差就是过宽的判据；斜段和断头在放大图上直接能看出来。

五查，缺一不可：

1. **结构**：cell 数与 id 集合不变，除目标属性外无差异（脚本内置的写回都是字节级的，只改命中 cell 的那一个属性或折点数组；`fix_zorder.py` 只挪整块 `<mxCell>`，内容零改动）；
2. **几何守恒**：`端点漂移上界`、`residual slanted`、`candidates` 三个数都要能解释；
3. **幂等**：同一脚本对输出再跑一次，应为 0 改动；
4. **穿框**：新路径不得穿过无关框（`references/repair-verification.md` 有采样检测的写法）；
5. **图层**：`edges over boxes (anchor)` 归零；`(crossing)` 只留源图本来就可见的，且被框遮掉的那几段，在放大图里必须和原 SVG 的遮挡关系对得上。

人工检查点：整图缩略 + 至少两处 1.5 倍局部。用户抱怨的位置必须包含在内。

## 依赖与降级

转换与修复的全部脚本只用 Python 标准库，离线可跑。全可编辑重建需额外的 numpy / Pillow / scipy（见第 3 节，不在包内）。唯一的外部依赖在验收环节：

| 功能 | 失败条件 | 降级方式 | 限制标注 | 恢复 | 停止条件 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 真机渲染对照（`references/verification.md`） | 无 draw.io Desktop/CLI | 只做结构、几何、幂等三项机器校验，跳过渲染图 | 报告写「未做真机渲染验收」 | 装好 draw.io CLI 后重跑第 5 / 9 节 | 用户要求目视验收且无替代渲染器 |
| 并排渲染对照（`render.py`） | 无 draw.io Desktop/CLI | 只做结构、几何、幂等三项机器校验，跳过渲染图 | 报告写「未做真机渲染验收」 | 装好 draw.io CLI 后重跑第 9 节 | 用户要求目视验收且无替代渲染器 |
| 标签居中（`fix_labels.py`） | 没有原 SVG | 只能 `--all` 盲改，风险自负 | 报告列出被盲改的 cell 数 | 拿到原 SVG 后重跑并复核 | 原 SVG 是判定是否真左对齐的唯一证据且用户要求精确 |
| 文字宽度度量 | draw.io 不可用、无字体 | 跳过 8.4 的收窄与 8.5 的加高，其余修法照常 | 报告写「版式未修：文字宽度不可测」 | 补齐度量环境后重跑这两步 | 用户只要求结构 / 锚点 / 走向 / 图层修复 |

降级后仍可交付 `.drawio` 源文件；不得因为渲染器缺失就跳过机器可判的四项验收，也不得把自绘预览说成 draw.io 的真实渲染。

## 踩坑点

每条都是「现象 → 原因 → 对策」，全部来自实机返工。新增发现直接往这里加。详版证据与实测数字见 `references/drawio-quirks.md`（转换）、`references/repair-quirks.md`（修复）。

### 转换

引用文件名省略了 `references/` 前缀。

| 看到的现象 | 真正的原因 | 处理 |
| :--- | :--- | :--- |
| 图像单元全变破图 | style 里 `image=` 的值含分号（`;base64`） | 改百分号编码，见 quirk 1 |
| 图形整体偏移一倍 | 分组子单元按绝对坐标写了 | 子坐标减去组原点，见 quirk 3 |
| 箭头、线端缺失，框和文字都在 | mini-SVG 没补页面变换，内容被 viewBox 裁掉 | 见 quirk 4 |
| 连接线整条不见（内嵌工序） | 页面级的裸 `path` 被当成容器跳过 | 见 quirk 5 |
| 连接线整条不见（重建工序） | 边少了 `edge="1"` | 见 quirk 8 |
| 转换后 XML 解析失败、draw.io 打不开 | `xmlns` 被声明两次 | 见 quirk 6 |
| 文字位置差半行、上下浮 | 基线换算是按字号估的 | 内嵌调 `0.34 * fs`；重建调 `1.31 * size` |
| 文件体积是源图三四倍 | 百分号编码对中文/符号的膨胀 | 正常，别改回 base64 |
| 一页满是横穿全图的长斜线 | 单点 `<Array>` 被丢，或一个 `d` 里的多条线没拆开 | 见 quirk 9 与 `outline-pipeline.md` 3.1 |
| 虚线渲染成实线 | 折返的「总线」被走两遍，相位交错 | 线段级建图，见 `outline-pipeline.md` 3.2 |
| 每个箭头都指向反方向 | 箭头尖端取成了底边中点 | 用路径第一个点，见 `outline-pipeline.md` 3.6 |
| 空格变成句点 | 空白字形跟任何字符都形似 | bbox < 0.05px 一律当空格 |
| 细线从文字中间穿过 | 图层顺序反了 | 文档顺序 = 图层顺序，见 quirk 12 |
| 卡片胖成胶囊 | `arcSize` 当成了百分比 | 加 `absoluteArcSize=1` |
| 单行标签被断成两行 | 没写 `whiteSpace=nowrap` | 单行 nowrap，多行 `<br>` |

### 修复

1. **线斜穿一个框，框里还多出一根刺** → `exitPerimeter=1` 时 draw.io 把端点沿「形状中心→锚点分数」的射线投到 bbox 边界，锚点靠近中心就会投到**对侧边**。对策：去掉标记、写精确分数；落在框内的端点沿线自身方向裁边。
2. **解析出的折点总是空的** → `<Array as="points">` 里的 `<mxPoint>` **没有 `as` 属性**，用 `[as='points']` 过滤点会全部漏掉。对策：`arr.findall("mxPoint")` 全取。
3. **改 A 的折点却改坏了 B** → 用 `id="X"` 定位后，`<mxGeometry>`/`<Array>` 的搜索会越过 `</mxCell>` 落到下一个 cell。对策：所有定位都先取 `text.find("</mxCell>", mark)` 当右界。
4. **一条边 7 个折点、相邻只差 2~4px** → 原图是圆角折线，导出时被采样成密集短段。这不是病，不要当斜段拆，也别当噪声删。对策：只处理短边 >20px 的段。
5. **收窄后文字突然换行变三行** → 新宽压到了折行临界点。对策：新宽至少留 `文字宽 + 10`，并在写回后用同样度量复算折行数，应和原来一致。
6. **图例被逐个收窄，表格散架** → 图例是「同宽 + 同 x + 等距纵排」，有排版意图。对策：按 `(width, x)` 分组、组内 ≥5 个且 y 间距稳定就整组跳过。
7. **`align=center` 后文字还是偏右** → `spacingLeft` 在居中模式下照样生效。对策：改居中时一并删 `spacingLeft`/`spacingRight`。
8. **无填充的单行 text cell 被居中后整体右移** → 那种 cell 的框就是文字本身，居中等于加缩进。对策：只有**有填充**的单行标签才居中。
9. **居中收窄把水平连线拉歪** → 左对齐收窄会整体偏移；居中收窄时顶/底边中点不动，左右边中点只缩短不歪斜。对策：`x` 与 `width` 一起改，中心保持。
10. **改完 diff 爆成整文件** → `ElementTree` 重排 + universal newline 把 CRLF 变 LF。对策：字节读入、只替换目标片段、原样写回；行尾与缩进都别动。
11. **短斜段插拐点后出现 5px 的小台阶** → 比原来的微斜更难看。对策：短边 ≤6px 改吸附（把相邻折点的对应坐标对齐），不插点。
12. **`edgeStyle=none` 的边加上 `orthogonalEdgeStyle` 后走向全变** → draw.io 会重排整条路径，且没有本机 CLI 可以预览。对策：不换 style，只改折点，结果完全可控。
13. **门禁报 `S314`，说 XML 解析可能被攻击** → 本包解析的是用户自己的 `.drawio` 与本包转换出的 SVG，不是网络输入；包内只用标准库，装不了 `defusedxml`。对策：文件头写一处 `# ruff: noqa: S314` 并附理由；不要往 `pyproject.toml` 的 `ignore` 里加，那会让别的包也丢掉这条提醒。
14. **线头戳在框里，调 `entryX` 怎么都不顺** → 边排在文档末尾，z 序高于所有框；源 SVG 里却是框压线。对策：不改几何，把边移到那个框之前（`fix_zorder.py`）。先确认框**有填充**——没填充的框遮不住线。
15. **锚点吸到框边后多出一段 5~10px 回折** → 该边的首/末折点也在框内，比锚点更靠里；把端点吸到边上是把线头往外拉、折点还在里面，于是往回折一下。对策：这类别改分数，交给 `fix_zorder.py`。
16. **「自环」边不能删，也不能直角化** → 7 个折点、`endArrow=none`、从框内出发、框外只露十几 px 拐角的边，看着像垃圾，其实是婚姻/继承线的一段；删掉两头就断了。对策：同样只调 z 序。另一类更小：`source == target`、两端都落在同一个框底边、只有一个 V 形折点（框下挂一个小钩）。这种钩的 V 顶点常常正是**另一条边的接头**（Scandinavia 实测 33 条里 15 条与别的边共点），直角化会把顶点挪开十几到二十几像素，接头就断。`fix_ortho.py` 因此**默认跳过自环**，确需处理加 `--include-selfloop`。
17. **`fix_zorder.py` 只认有填充的框** → 判据是 `fillColor` 非空且非 `none`、非 `#rrggbb00`。`.drawio` 里大量框是「白纸 + 描边」，其实 `fillColor=none`，把它们当成遮挡物移来移去不会改变任何像素，只会白改 diff。
18. **单行压缩文件里按「行内偏移」算缩进会写出几万空格** → `indent = " " * (pos - line_start)` 在没有换行的文件上 `line_start = 0`，缩进等于整行前缀长度，Scandinavia 一个文件就从 777 KB 涨到 9.95 MB（6 处、最长 378 万字符）。对策：只有「行首到 pos」确实全是空白才算缩进，否则空串（`fix_ortho.py` 的 `line_indent()`）；写完比对体积，异常增长立刻回查。
19. **`fix_ortho.py` 单轮只解除「相邻两段之一」的斜** → 一条 `起点 → 折点 → 终点` 的边，若斜的是首段，插完拐点后第二段可能还是斜的（把斜从第一段挪到第二段）。按本包完成条件跑到 `to rewrite 0` 为止（通常 2~3 轮），不要只跑一次就收工。

## 交付

改完把「改了哪几条、依据是什么、验了什么、哪些没动及原因」写清楚。没动的那部分要能说出判据（比如「偏差 1~5px 且无折点可调，强行拉直会偏离锚点中心」），不要只说「剩下的没问题」。修复类任务的报告模板见 `references/repair-verification.md`。

## 参考

- `references/drawio-quirks.md`：十三条实测出来的硬约束，附证据与最小复现。动手改脚本前先读它，这十三条里任意一条没满足，图就是错的。
- `references/outline-pipeline.md`：轮廓化 SVG 的完整工序——字形反推的算法与参数、结构重建的判定阈值、十三条静默出错的坑，以及实测数量级。
- `references/verification.md`：draw.io CLI 与无头浏览器对比的具体命令、裁剪对齐、RMSE 阈值、大图的 1:1 对齐与残差判定，以及哪些差异属于可接受（转换验收）。
- `references/repair-quirks.md`：修复侧 draw.io 行为细节与实测数字（锚点投影、圆角采样、z 序、加高障碍等），按条编号，正文引用其条号。
- `references/repair-verification.md`：修复验收清单——结构与改动范围、每个脚本的自证指标与合格线、几何守恒与穿框采样、目视放大，以及四句话的交付模板。
- `assets/sample.svg` + `assets/baseline.json`：内嵌工序的自检样本与期望计数。样本刻意覆盖了「页面 translate、裸 path 连接线、旋转单元、双 tspan」四种情况。
- `assets/outline-sample.svg` + `assets/outline-glyphs.tsv`：重建工序的自检样本。刻意覆盖「填充框、卡片 + 光晕去重、4 段贝塞尔闭合轮廓、单/双拐点连线、虚线、独立箭头、自由文字、空白字形」八种情况。改转换逻辑后基线要跟着更新，并说明为什么变。
- `assets/sample.drawio`：修复工序的自检样本，七个修法在它上面跑往返与幂等。

## 篇幅说明

本包正文约 430 行 / 25 KB，超 5000 token 软门槛，原因是不拆：转换两工序与修复七法共用同一份 `.drawio` 产物，诊断判据（`edgeStyle=none`、锚点投影、圆角采样）只有连着看转换与修复才能判「这是病还是意图」；拆成两包会让「转完怎么修」的闭环断裂，正是本次整合要消除的问题。可查表的内容（实测数字、命令阈值、逐条证据）已分别搬进五份 `references/`，正文只留流程、判据与指针。
