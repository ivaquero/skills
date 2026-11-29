---
name: drawio-repair
description: 修 svg2drawio 反推出的 .drawio 文件——连线断开或斜穿框、折线不是直角弯、节点框比文字宽太多、标签贴在左边看得见留白、线头戳进框里或压在框上、文字上下顶出框外。先诊断有哪几种病，再按「结构→锚点→走向→版式→图层」修，最后用自渲染图与幂等跑法验收。触发词：修复 drawio、drawio 连线不对、连线不是直角、斜着穿框、节点太宽、节点过窄、文字溢出、文字出框、文字没居中、线插进框里、线压在框上、drawio 排版、svg2drawio 后遗症。
agent_created: true
---

# draw.io 文件修复

**技能类型**：流程型 —— 管「按什么顺序修、怎么验」，不管画什么。

## 先确认适用

适用：文件是从 SVG/PDF 反推来的（`svg2drawio`、亿图导出、旧图迁移），症状是**画得出来但不对**——
线断成几十段、斜着穿框、该拐直角的地方是斜线、框比字宽出两三倍、文字挤在框左边、
文字上下顶出框外。

不适用：要新增/删除节点、改配色、重排版式。那是创作，不是修复。也不要拿它去「美化」一个本来就
手绘得很随意的图——下面每条修法都假定原图有明确的几何意图，只是被转换过程弄坏了。

判据：文件里存在 `edgeStyle=none`、`exitPerimeter=1`、或大量 7 个折点的边（圆角采样），基本可确诊。

**`scripts/` 是本包自有的唯一副本**，别在被修的工程目录里再放一份 `fix_*.py`。这些脚本最初
散落在修图项目的 `scripts/` 下，边修边长出参数，后来整体收进本包、原副本已删；以后只改这里的。
脚本之间互相 `import`（`diag.py` 依赖 `fix_ortho` / `fix_width` / `fix_zorder`），所以要在
`scripts/` 目录内运行、或把该目录放进 `sys.path`，不要单拎一个文件出去。

## 1 先诊断

```bash
python <skill>/scripts/diag.py --src <file.drawio> --right 8700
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

`--right <x>` 只影响统计口径（右半区单独计数），不改修法范围。用户说「右边部分不对」时，
先用它确认问题是否真的集中在右侧，再决定修全图还是一段。

## 2 修的顺序

**结构 → 锚点 → 走向 → 版式 → 图层**。前四步的顺序不能换，原因只有一个：**改框尺寸会移动锚点**，
所以宽高放到最后，否则刚修好的直角会被下一次收窄重新拉斜。图层放最末，因为它不改几何，
只看「这一步之前的几何，哪些本该被框盖住」。

版式分两件独立的事：**太宽的收窄**（2.4）、**装不下文字的加高**（2.5）。先做哪件都行，
但都要在 2.6 改对齐之前——改对齐会用 SVG 量文字位置，框尺寸变了它会跟着抖。

每步都是 `--src` 进、`--out` 出（`--dry-run` 只看不写），修完立刻用下一步的输入接上。

### 2.1 悬空折线

```bash
python <skill>/scripts/fix_bare_edges.py --src a.drawio --out b.drawio
```

把互不相接的短段按几何串回路径：端点 4px 内聚成 junction，度数 ≥3 处建 1×1 透明顶点，
12px 内最近的节点吸成 `source`/`target` 并写锚点分数。

完成标志：`端点归属` 里 `free` 为 0，或剩下的 free 端点确实不该连任何框（装饰线）。
输出里 `端点漂移上界` 应为 0——本步只合并断口，不移动任何原始点。

### 2.2 锚点投影

```bash
python <skill>/scripts/fix_anchors.py --src b.drawio --out c.drawio
```

去掉 `exitPerimeter`/`entryPerimeter`，把端点钉成精确分数；端点若落在实心框**内部**，
沿线段自身方向裁到框边。这是「线斜穿框」「框里多出一根刺」的唯一成因，细节见
`references/quirks.md` 第 1 条。

完成标志：`perimeter flags` 归零，再跑一次 `styles rewritten 0`。

### 2.3 走向改直角

```bash
python <skill>/scripts/fix_ortho.py --src c.drawio --out d.drawio --xmin 8700
```

只处理**真斜段**（短边 > `--min-diag`，默认 20px）。短边 ≤6px 的段不插拐点，改把相邻折点
吸附对齐——插一个 5px 台阶比原来的微斜更丑。原有折返一律保留，只保证直角。**自环边默认跳过**
（见 quirks §16），几何里已有 `sourcePoint/targetPoint` 但没有 `<Array>` 的边会把 `<Array>`
插到 `</mxGeometry>` 之前。

完成标志：`to rewrite` 归零。**要迭代**——单轮只会解除相邻两段之一的斜（quirks §19），
把输出接回 `--src` 再跑，通常 2~3 轮；`residual slanted` 只剩「无折点可调、偏差 1~5px」的直连边
与自环钩。

范围参数 `--xmin/--xmax/--ymin/--ymax` 按**两端点中点的位置**筛选。用户只抱怨某一片时，
先小范围修、渲染确认，再决定要不要扩。

### 2.4 框宽收敛

```bash
python <skill>/scripts/fix_width.py --src d.drawio --out e.drawio
```

按框内文字的实际渲染宽度算贴合值，**居中**收窄（中心不动，所以顶/底边中点的连线不移位）。

三个必须保留的默认值：

- `--pad 6`：新宽 = 最长行宽 + 2×spacing + 6 = 文字宽 + 10。这个 10 不是拍脑袋，
  是全图 `w − 文字宽` 的中位数（draw.io 双击自动尺寸就留这么多）；
- `--min-slack 35` 与 `--min-ratio 1.30`：只动明显过宽的，放过正常留白；
- `--floor 0.9`：新宽至少为高度的 0.9 倍，否则会收成竖条，直接跳过。

表格式图例（同宽同 x 等距纵排）自动跳过——那里的统一宽度是排版意图。

完成标志：`candidates` 归零（幂等）；抽查 `Δ width` 的中位数与最大值，确认没有把框压到贴字。

### 2.5 文字装不下 → 加高

```bash
python <skill>/scripts/fix_height.py --src d.drawio --out e.drawio
```

svg2drawio 抄的是原 SVG 里**逐行摆好**的文字，行距写死 1.2×字号，而框高常常只够两行：
三行的「House of …/dynasty」标签于是上下各溢出七八像素。文字断开点来自原图的 `<br>`，
**改宽不会减少行数**，所以横向怎么调都救不了——只能加高。

本步只改 `y` 与 `height`：先试居中长高（文字留在原位），被上/下挡住就退成贴边长高（底边或顶边不动）。
长高前查两个障碍：别的框、以及**过路的连线**（非本框 source/target 的边）——宁可少长，也不让线穿进框。

完成标志：`growable` 归零；`blocked` 里剩下的是真的没空隙（上下都被框或线卡住），
那些改用加宽重排（删多余 `<br>`、`whiteSpace` 改 wrap）另案处理，不要硬加。


顺带一个反证：**竖向溢出不是「框太窄」造成的**。`Occident` 的 128 个收窄框改前改后行数一个都没变，
说明收窄不会诱发溢出；反过来，把窄框加宽同样不会减少行数——`<br>` 在那里，两行永远是两行。

### 2.6 标签居中

```bash
python <skill>/scripts/fix_labels.py --src e.drawio --out f.drawio --svg <原图.svg>
```

`--svg` 用原 SVG 做证据：某块每行 tspan 的 x 相同才是真的左对齐，否则改 `align=center`
并删掉 `spacingLeft`/`spacingRight`。没有 SVG 时只能 `--all` 盲改，风险自负。

完成标志：`centred` 有值、`genuinely-left` 里留下的确实该左对齐。

### 2.7 图层顺序

```bash
python <skill>/scripts/fix_zorder.py --src f.drawio --out g.drawio
```

draw.io 按**文档顺序**上色：排在后面的 cell 盖住前面的。svg2drawio 把所有边堆在文件末尾，
于是边恒在所有框之上，而源 SVG 里框往往在线上方——症状是「锚点明明在框里，框内却露出一截线头」
或「长连线明目张胆穿过一个框」。

这一步**不动任何坐标**，只把这类边移到「本该盖住它的框」之前。两个条件同时成立才动：
端点严格落在**有填充**的框内（或路径穿过该框），且该框在文档里排在边前面。

`fillColor=none` 的框只画描边、盖不住任何东西，那类「框内可见的线」是原图本来的样子，
不要动（`references/quirks.md` 第 12 条）。同理，先别急着把框内锚点吸到框边：如果线段的首/末
折点也在框内，吸附会把线头往回拉出一段 5~10px 回折（第 15 条）。

完成标志：再跑一次 `moved 0`；`diag.py` 的 `edges over boxes (anchor)` 回到 0，
`(crossing)` 只剩「源图本来就可见」的那几条。

## 3 验收

```bash
python <skill>/scripts/render.py --src before.drawio --compare after.drawio \
    --region 9700,900,10630,1460 --scale 1.5 --out cmp.png
```

左旧右新并排。灰色虚线小框是「文字实际占的宽度」，框与它的差就是过宽的判据；
斜段和断头在放大图上直接能看出来。

五查，缺一不可：

1. **结构**：cell 数与 id 集合不变，除目标属性外无差异（脚本内置的写回都是字节级的，
   只改命中 cell 的那一个属性或折点数组；`fix_zorder.py` 只挪整块 `<mxCell>`，内容零改动）；
2. **几何守恒**：`端点漂移上界`、`residual slanted`、`candidates` 三个数都要能解释；
3. **幂等**：同一脚本对输出再跑一次，应为 0 改动；
4. **穿框**：新路径不得穿过无关框（`references/verification.md` 有采样检测的写法）；
5. **图层**：`edges over boxes (anchor)` 归零；`(crossing)` 只留源图本来就可见的，
   且被框遮掉的那几段，在放大图里必须和原 SVG 的遮挡关系对得上。

人工检查点：整图缩略 + 至少两处 1.5 倍局部。用户抱怨的位置必须包含在内。

改完本包（脚本或文档）后跑一次包自检：

```bash
python <skill>/scripts/selfcheck.py
```

它核对 `name` 与目录名、frontmatter 白名单、`scripts/` 与 `references/` 是否都被正文点名，
并把六个修法在 `assets/sample.drawio` 上跑一遍往返与幂等。全绿才算包没坏。

## 踩坑点

每条都是「现象 → 原因 → 对策」，全部来自实机返工。新增发现直接往这里加。

1. **线斜穿一个框，框里还多出一根刺** → `exitPerimeter=1` 时 draw.io 把端点沿「形状中心→
   锚点分数」的射线投到 bbox 边界，锚点靠近中心就会投到**对侧边**。对策：去掉标记、
   写精确分数；落在框内的端点沿线自身方向裁边。
2. **解析出的折点总是空的** → `<Array as="points">` 里的 `<mxPoint>` **没有 `as` 属性**，
   用 `[as='points']` 过滤点会全部漏掉。对策：`arr.findall("mxPoint")` 全取。
3. **改 A 的折点却改坏了 B** → 用 `id="X"` 定位后，`<mxGeometry>`/`<Array>` 的搜索会越过
   `</mxCell>` 落到下一个 cell。对策：所有定位都先取 `text.find("</mxCell>", mark)` 当右界。
4. **一条边 7 个折点、相邻只差 2~4px** → 原图是圆角折线，导出时被采样成密集短段。
   这不是病，不要当斜段拆，也别当噪声删。对策：只处理短边 >20px 的段。
5. **收窄后文字突然换行变三行** → 新宽压到了折行临界点。对策：新宽至少留 `文字宽 + 10`，
   并在写回后用同样度量复算折行数，应和原来一致。
6. **图例被逐个收窄，表格散架** → 图例是「同宽 + 同 x + 等距纵排」，有排版意图。
   对策：按 `(width, x)` 分组、组内 ≥5 个且 y 间距稳定就整组跳过。
7. **`align=center` 后文字还是偏右** → `spacingLeft` 在居中模式下照样生效。对策：改居中时
   一并删 `spacingLeft`/`spacingRight`。
8. **无填充的单行 text cell 被居中后整体右移** → 那种 cell 的框就是文字本身，居中等于加缩进。
   对策：只有**有填充**的单行标签才居中。
9. **居中收窄把水平连线拉歪** → 左对齐收窄会整体偏移；居中收窄时顶/底边中点不动，
   左右边中点只缩短不歪斜。对策：`x` 与 `width` 一起改，中心保持。
10. **改完 diff 爆成整文件** → `ElementTree` 重排 + universal newline 把 CRLF 变 LF。
    对策：字节读入、只替换目标片段、原样写回；行尾与缩进都别动。
11. **短斜段插拐点后出现 5px 的小台阶** → 比原来的微斜更难看。对策：短边 ≤6px 改吸附
    （把相邻折点的对应坐标对齐），不插点。
12. **`edgeStyle=none` 的边加上 `orthogonalEdgeStyle` 后走向全变** → draw.io 会重排整条路径，
    且没有本机 CLI 可以预览。对策：不换 style，只改折点，结果完全可控。
13. **门禁报 `S314`，说 XML 解析可能被攻击** → 本包解析的是用户自己的 `.drawio` 与 svg2drawio 产出的
    SVG，不是网络输入；包内只用标准库，装不了 `defusedxml`。对策：文件头写一处 `# ruff: noqa: S314`
    并附理由；不要往 `pyproject.toml` 的 `ignore` 里加，那会让别的包也丢掉这条提醒。
14. **线头戳在框里，调 `entryX` 怎么都不顺** → 边排在文档末尾，z 序高于所有框；源 SVG 里却是框压线。
    对策：不改几何，把边移到那个框之前（`fix_zorder.py`）。先确认框**有填充**——没填充的框遮不住线。
15. **锚点吸到框边后多出一段 5~10px 回折** → 该边的首/末折点也在框内，比锚点更靠里；把端点吸到
    边上是把线头往外拉、折点还在里面，于是往回折一下。对策：这类别改分数，交给 `fix_zorder.py`。
16. **「自环」边不能删，也不能直角化** → 7 个折点、`endArrow=none`、从框内出发、框外只露十几 px 拐角的边，看着像
    垃圾，其实是婚姻/继承线的一段；删掉两头就断了。对策：同样只调 z 序。另一类更小：`source == target`、
    两端都落在同一个框底边、只有一个 V 形折点（框下挂一个小钩）。这种钩的 V 顶点常常正是**另一条边的接头**
    （Scandinavia 实测 33 条里 15 条与别的边共点），直角化会把顶点挪开十几到二十几像素，接头就断。
    `fix_ortho.py` 因此**默认跳过自环**，确需处理加 `--include-selfloop`。
17. **`fix_zorder.py` 只认有填充的框** → 判据是 `fillColor` 非空且非 `none`、非 `#rrggbb00`。
    `.drawio` 里大量框是「白纸 + 描边」，其实 `fillColor=none`，把它们当成遮挡物移来移去不会改变
    任何像素，只会白改 diff。
18. **单行压缩文件里按「行内偏移」算缩进会写出几万空格** → `indent = " " * (pos - line_start)` 在
    没有换行的文件上 `line_start = 0`，缩进等于整行前缀长度，Scandinavia 一个文件就从 777 KB 涨到
    9.95 MB（6 处、最长 378 万字符）。对策：只有「行首到 pos」确实全是空白才算缩进，否则空串
    （`fix_ortho.py` 的 `line_indent()`）；写完比对体积，异常增长立刻回查。
19. **`fix_ortho.py` 单轮只解除「相邻两段之一」的斜** → 一条 `起点 → 折点 → 终点` 的边，若斜的是首段，
    插完拐点后第二段可能还是斜的（把斜从第一段挪到第二段）。按本包完成条件跑到 `to rewrite 0`
    为止（通常 2~3 轮），不要只跑一次就收工。

## 交付

改完把「改了哪几条、依据是什么、验了什么、哪些没动及原因」写清楚。没动的那部分要能说出
判据（比如「偏差 1~5px 且无折点可调，强行拉直会偏离锚点中心」），不要只说「剩下的没问题」。

references：行为细节与实测数字见 `references/quirks.md`，验收命令与阈值见
`references/verification.md`。
