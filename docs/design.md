# 设计说明

[English](design.en.md) · [返回 README](../README.md)

这里收录每个 skill 的设计原则、实现取舍、算法细节与架构说明，以及仓库的门禁、自检与编辑约定。安装方式、触发词和调用示例都留在 [README](../README.md)。

同一套架构移植多次的分组，共有部分只画一次流程图，各成员的图只画它自己多出来的那一段。

章节：[工具](#工具) · [项目规范](#项目规范) · [Scoop bucket](#scoop-bucket) · [维护一个 skill](#维护一个-skill)

## 工具

### skill-inspect

审核已有 Skill 包，逐条给出带证据的结论；默认不改文件，只有用户点头的那一条才进入修复。

只读审核与显式修复分成两条命令：

```bash
python <this skill dir>/scripts/verify.py <package-or-file>...      # 只读审核
python <this skill dir>/scripts/verify.py --fix <approved-package>  # 只修已批准项
```

默认只跑内置检查与复核工具，不跑修复阶段。`--run-selfchecks` 才执行包内自检，因为有些自检会写文件；`--list` 列规则表与工具可用性。退出码 `0` 干净、`1` 有发现、`2` 引擎或规则表坏了。复核工具的覆盖范围：

| 类型                       | 工具                             |
| :------------------------- | :------------------------------- |
| `.py`                      | ruff + ty，外加进程内语法编译    |
| `.md`                      | rumdl                            |
| `.json` / `.jsonc`         | 解析校验                         |
| `.ts` / `.js` 系           | oxlint + oxfmt                   |
| `.css` / `.scss` / `.less` | oxfmt                            |
| `.png`                     | chunk / CRC 完整性复检，不跑压缩 |

新增文件类型通常只需改 `scripts/file-types.json`，无需改代码；进程内检查写进 `scripts/checkers.py`。整个包只用 Python 标准库，因此任何机器上都能跑。

包级检查包括 `no-local-paths`、`references-index`（`references/` 无死文件）、`no-empty-dirs`、`script-stdlib-only` 和 `package-selfcheck`。后者默认只做静态形态检查——能失败、有 `__main__` 守卫、没有语法错误；只有 `--run-selfchecks` 才用当前解释器起子进程执行它们。静态绿不等于跑过，报告里必须说清是哪一种。`SKILL.md` 的 `Gotchas` 记录了真实调试过的坑：为什么 `oxlint` 需要 `--deny-warnings`、为什么 `oxipng` 的退出码不可信、为什么折叠的 YAML 描述骗得过只看一行的检查器。

流程如下，修复只在批准之后发生：

```mermaid
flowchart TD
    A["1 定范围：包路径，默认当前仓库全部"] --> B["2 只读审核：内置检查 + 复核工具"]
    B --> C{"退出码"}
    C -->|0| D["3 人工判读脚本判不了的硬规则"]
    C -->|1| E["记录 FAIL / WARN 与证据"]
    C -->|2| F["引擎或规则表坏了，先修引擎"]
    E --> D
    D --> G["4 写报告：包 / 检查 / 结论 / 证据 / 动作"]
    G --> H{"用户逐项批准"}
    H -->|批准| I["5 仅对批准项跑 --fix"]
    H -->|不批准| J["到此结束，不动文件"]
    I --> K["6 只读复测，报告前后退出码"]
```

### media-merge

用 ffmpeg 把多段视频或音频拼成一段或几组，并把「该不该重编、重编哪几段」变成可判定的。

第一轮只探测、只出表，不碰文件。「合不合、怎么分组」留给用户——素材动辄几十段、几 GB，替他默认全并一次，跑完才发现分错了，代价是一小时。表里只放判定真正用到的列（视频：编码、分辨率、帧率、帧数、时长、音轨；音频：编码、采样率、声道、码率、时长），序号是后面指定分组的唯一依据。

探测先分类型：全是视频走视频线，全是音频走音频线，混排直接报错。两条线的判定维度不同：

| 类型 | 判定维度                                      | `copy`   | `encode-minor` | `normalize`      |
| :--- | --------------------------------------------- | -------- | -------------- | ---------------- |
| 视频 | 分辨率、帧率、像素格式、SAR、色彩、编码、音轨 | 全部一致 | 仅视频编码不同 | 几何或音轨不同   |
| 音频 | 编码、采样率、声道                            | 三项全同 | 仅编码不同     | 采样率或声道不同 |

判定的关键是把「几何」与「编码」分开看：几何决定要不要缩放补边，编码决定要不要重编。混在一起判，会把「只有编码不同」误判成全量归一化，白白重编主段。但**音轨不遵循这条**——`-c copy` 要求同一条轨道里编码相同，只差音轨时让视频段直接 copy 会产出混编码音轨，所以音轨差异一律升级到 `normalize`。

一条命令出表，`-f md` 让表格可以直接贴进对话；`--groups` 按序号区间分组，每组各自判定、各自成片：

```bash
python <this skill dir>/scripts/mmerge.py -f md a.mp4 b.mp4                    # 出表 + 整段方案
python <this skill dir>/scripts/mmerge.py --groups 1-11,12-25,26-34 a.mp4 ...  # 分组预览
python <this skill dir>/scripts/mmerge.py --groups 1-11,12-25,26-34 --run a.mp4 ...
python <this skill dir>/scripts/mmerge.py --audio-only --run a.mp4 b.mp4
```

分组默认**每组各算各的**：组内全是 1080p 就按 1080p 出，另一组全是 720p 就按 720p 出，各组画质损失最小。代价是组间参数可能不同，成片不能再直接拼起来；`--uniform` 让各组共用一套目标参数换取可拼接，而 `1080p` 组被拉到 `720p` 是真掉信息，反过来只是变大。这层取舍要讲给用户，不该由脚本替他默认。

音频的目标编码按源决定，不按「文件更大就更好」：全部无损就保持 `flac`，主编码是 mp3 就回到 mp3，其余统一 `aac`；采样率与声道取各源的最大值（升采样不丢信息，降采样会丢），码率跟住有损源并夹在 128–320 kbps。把无损源压成有损是最容易犯的错，脚本不提供这个选项。

长片一律分两阶段——逐段归一化到 `segs/`，再拼接。单条 `concat` 滤镜是「一个 N 输入的大流水线」，中断即全废；分段落盘可以随时续，这也是 34 段、2 小时 21 分那批素材唯一跑得完的方式。唯一的例外是 flac：raw `.flac` 不接受 `-c copy` 拼接（块长会写错，成品只认第一段），最后一步换成 concat 滤镜重编，而 flac 对 flac 是无损的。

`references/params.md` 记录实测的 preset/CRF 速度与码率表、画布与补边的取舍、音频码率的推算规则，以及哪些封装能 `-c copy` 拼接。`references/casebook.md` 是六次真实拼接与踩坑清单，包括 Windows 下 ffprobe 输出 CRLF 让判定静默失败、浮点帧率进整数比较、`-c copy` 把首段 `avcC` 套到全片、内嵌封面被当成视频流，以及 flac 拼接只出一半——这些问题只在真机上才会暴露。

流程如下，用户那一环画在它真正发生的位置：

```mermaid
flowchart TD
    A["1 探测：编码、分辨率、帧率、采样率、声道"] --> P["2 出参数表，由用户定：合不合、怎么分组"]
    P -->|只分析| Z["结束，不动文件"]
    P -->|整段合并| T{"输入类型"}
    P -->|分组合并| S["3 按区间切片，逐组独立判定"]
    S --> T
    T -->|全为音频| B1{"编码、采样率、声道"}
    B1 -->|全同| E
    B1 -->|仅编码不同| F
    B1 -->|采样率或声道不同| C
    T -->|全为视频| B{"几何是否一致"}
    B -->|否| C
    B -->|是| D{"编码与音轨是否一致"}
    D -->|是| E["copy：-c copy，零重编码"]
    D -->|否| F["encode-minor：只重编少数派"]
    C["normalize：逐段等比缩放 + 居中补边"] --> G["逐段落盘 segs/"]
    F --> G
    G --> H["拼接：demuxer copy，flac 走滤镜"]
    E --> I["4 校验时长与解码"]
    H --> I
    I --> J{"有偏差或解码错误"}
    J -->|有| C
    J -->|无| K["5 接缝确认后交付"]
```

### svg2drawio

把 SVG 转成 draw.io，分两条工序；先判该走哪条，再谈保真与可编辑。

`--probe` 一次给出页尺寸、文字元素数、字形引用数、字形定义数、字体子集数、path 分类和多子路径描边数。判据只有一条：**文字是不是真 `<text>`**。是，走图形内嵌——按单元裁成 SVG 图像单元，文字剥离成可编辑 cell，两者包成一个组；不是，走全可编辑重建——先把字形反推成字符表，再按语义重建框、连线、标签。

为什么不能一条路通吃：draw.io 的 `mxGraphModel` 没有贝塞尔图元，图形只能内嵌或近似；而 cairo/Pango 从 PDF 导出的图**一个 `<text>` 都没有**，13994 个 `<use>` 各自引用字体子集里的字形。按内嵌处理，转完看着成功，一个字都留不下——批量跑完才发现，代价是整批重来。所以第二条工序的第一步不是转换，是反推字形。

反推这一步要栅格化与距离变换，只能用 numpy / Pillow / scipy，**刻意不进包内脚本**（包内一律标准库，否则换机器就跑不起来）。算法与参数写进 `references/outline-pipeline.md`：64×64 单元、**居中放置**（不居中会把 `r` 判成 `P`，且错得很有规律）、IoU 粗筛 40 个候选再算 chamfer、用相邻 `<use>` 的 `x` 差反推 advance、衬线/西里尔/希腊三套字库、以及西里尔同形字按词判语言再归一。

```bash
python <this skill dir>/scripts/rebuild.py page.svg --probe          # 判工序
python <this skill dir>/scripts/svg2drawio.py a.svg -o out/          # 内嵌
python <this skill dir>/scripts/rebuild.py page.svg --glyphs g.tsv   # 重建
python <this skill dir>/scripts/selfcheck.py                         # 14 项自检
```

重建的判定阈值全是实测校准的：填充路径小于 12×12 是箭头、`fill-opacity < 0.3` 是阴影、四个 `C` 加一个 `Z` 是卡片边框、其余描边是连线；圆角按顶边直线段的起点量，不是「路径起点到左边界的距离」。

踩过的坑里最贵的三个：一个 `d` 里常有多条不相连的线（不按子路径拆，就是满页斜线）；画到框边又折返的「总线」按「一条描边 = 一条连线」合并会走两遍，实线看不出来、虚线相位交错后糊成实线；边少了 `edge="1"` 属性，draw.io 一条线都不画，而 XML 完全合法。

`references/drawio-quirks.md` 是十三条硬约束（含 `dashPattern` 以线宽为单位、单点 `<Array>` 会被丢弃、文档顺序即图层顺序）；`references/verification.md` 给出大图的 1:1 对齐、IoU 与残差连通域判定——2526×4167、1210 条连线的成图，最佳 IoU 0.74，距离变换 > 4px 的残差只剩 5×50 的细条。

流程如下：

```mermaid
flowchart TD
    A["1 probe：页尺寸、文字元素、字形引用、path 分类"] --> Q{"文字是真 text 元素"}
    Q -->|是| S["2 图形内嵌：单元→内嵌 SVG + 文字 cell + 组"]
    Q -->|否，字形上千| R["3 重建：字形表 → 框 / 连线 / 标签"]
    Q -->|两者都不是| I["整图内嵌成一张图片"]
    S --> C["4 selfcheck：14 项结构自检"]
    R --> C
    C -->|有 FAIL| Q2["按 quirk 成因表定位，不靠肉眼猜"]
    Q2 --> C
    C -->|全绿| V["5 draw.io 1:1 导出，与原 SVG 渲染比对"]
    V -->|RMSE 0.02–0.07 或 IoU 0.74| D["定点放大：线端、箭头尖、旋转文字"]
    V -->|出现实心亮块| B["结构性缺陷，退回对应阶段"]
    D --> E["6 报告：cells、单元数、文字可编辑性"]
```

原 `drawio-repair` 已并入本包，成为「转换完但几何被弄坏」的下游工序：线断成几十段、斜着穿框、框比字宽出两三倍。诊断先于动手，`diag.py` 一次给出六组指标，每项绑定一个只做一件事的脚本，"这条线该不该动"由计数归零回答，不靠肉眼：

```bash
python <this skill dir>/scripts/diag.py --src a.drawio --right 8700
python <this skill dir>/scripts/render.py --src before.drawio --compare after.drawio --out cmp.png
python <this skill dir>/scripts/selfcheck.py
```

```mermaid
flowchart TD
    A["7 diag：六组指标，先说清有哪几种病、各多少条"] --> S1["结构：fix_bare_edges 把断口串回路径"]
    S1 --> S2["锚点：fix_anchors 去 perimeter 标记、写精确分数、框内端点沿线裁边"]
    S2 --> S3["走向：fix_ortho 插拐点，短段改吸附，迭代 2~3 轮到 to rewrite 归零"]
    S3 -->|"版式必须排在走向之后"| S4["版式：fix_width 收窄，fix_height 加高，fix_labels 按 SVG 证据改居中"]
    S4 --> S5["图层：fix_zorder 只挪文档顺序，不动坐标"]
    S5 --> V2["9 render：左旧右新并排，整图缩略加两处 1.5 倍局部"]
    V2 --> C{"五查：cell 集合不变、几何数字可解释、幂等、不穿无关框、遮挡关系对得上"}
    C -->|"不过"| S1
    C -->|"过"| R["交付：改了哪几条、依据、哪些没动及原因"]
```

顺序固定为结构 → 锚点 → 走向 → 版式 → 图层，理由只有一条：**改框尺寸会移动锚点**。宽高放到最后，否则刚拉直的边会被下一次收窄重新拉斜；图层排最末，因为它一个坐标都不动，只问「到这一步为止的几何里，哪些本该被框盖住」。

三处「看着是病、其实是意图」的形态决定了全部默认参数：7 个折点、相邻只差 2–4px 的密集短段是圆角采样，不是斜段；同宽同 x 等距纵排的框是表格式图例，收窄会把它拆散；自环边常是婚姻或继承线的一段，直角化会把 V 顶点从别的边的接头上挪开，因此 `fix_ortho.py` 默认跳过。

写回一律字节级：只替换命中 cell 的那一个属性或折点数组，行尾与缩进都不动。改用 `ElementTree` 重排会让 diff 爆成整文件，universal newline 还会顺手把 CRLF 翻成 LF。修复侧的实测细节在 `references/repair-quirks.md`，验收清单与阈值在 `references/repair-verification.md`。

### typ2drawio

把一批 `vNN-*.typ` 讲义按固定版式批量生成为可编辑的 `mxGraphModel` .drawio：中心只写章名，四个扇区照 `references/layout.md` 的几何与配色排布，先修知识点只从教案 docx 取。有 docx 目录时产物编号取 docx 文件名，否则取讲义的 `NN`。

```bash
python <this skill dir>/scripts/typ2drawio.py --typ-dir LECTURES --docx-dir LESSONS --out-dir OUT --preview OUT/preview.html
python <this skill dir>/scripts/verify_drawio.py --out-dir OUT --docx-dir LESSONS
python <this skill dir>/scripts/selfcheck.py
```

生成与校验分开：校验只读，挡住公式与示例标识符噪声、节点矩形重叠、连线穿节点、标签压节点、包含关系箭头反向和编号不对齐；`selfcheck.py` 再核包内一致性、样例往返与外部规则表。

```mermaid
flowchart TD
    A["1 列讲义与 docx，定编号来源"] --> B["2 解析标题 / 公式行 / 噪声词"]
    B --> C["3 四向放射式布局，生成可编辑 mxCell"]
    C --> D["4 写 .drawio 与预览页"]
    D --> E{"5 verify_drawio 校验"}
    E -->|不合格| B
    E -->|通过| F["交付"]
```

### drawio2vsdx

把 draw.io 的 `mxCell` 图保真转成 Visio .vsdx：纯 Python 直接生成 OPC 包，不需要装 Visio；`<br>` 归一化为真换行，页面尺寸按 96 PPI 换算。形状几何、颜色写法与端点约定集中在外部规则表里，改动先过反向测试。

```bash
python <this skill dir>/scripts/drawio2vsdx.py --in-dir OUT --out-dir VSDX
python <this skill dir>/scripts/verify_vsdx.py --drawio-dir OUT --vsdx-dir VSDX
python <this skill dir>/scripts/selfcheck.py
```

静态校验与反向渲染抽查成对出现：前者挡住 document 底边被压平、形状集合与规则表不符，后者把 VSDX 读回来再渲染一次；`selfcheck.py` 还会用负样本确认校验器真的会报错。

```mermaid
flowchart TD
    A["1 读 .drawio 的 mxCell"] --> B["2 按规则表换算几何与样式"]
    B --> C["3 生成 OPC 包写出 .vsdx"]
    C --> D{"4 verify_vsdx 静态校验"}
    D -->|不合格| B
    D -->|通过| E["5 反向渲染抽查"]
    E --> F["交付"]
```

### png2julia

把盘上已有的 PNG 学术插图复刻成可复现的 Julia(Makie) 脚本，出 SVG 并接进正文。基准只有一个——那张老图：版式、刻度、配色、数值参数都向它对齐，不自创风格；验收看正文里的实际显示宽度（470 px 预览），不看原图尺寸。

判型先于动手，因为两处误判代价最高：同名旧 svg 与原 png 可能不同源（旧版画的是 3D 时序，原图其实是 2D 相平面）；原图未必是「算出来的」，可能是解析线稿或示意参数。判型决定要不要数值反推——能解析表达的直接写解析式，含可调参数的跑小扫参脚本逐项比形状与分位，对应正文某系统的直接积分（手写定步长 RK4，丢掉瞬态再记录）。

颜色不目测：`scripts/extract_colors.ps1` 出像素直方图（量化到 8 网格自动并掉抗锯齿噪声），要看清箭头指向、交叉点、标注字形就用同脚本的 `-Zoom 3` 裁剪放大。

```bash
powershell -File <this skill dir>/scripts/extract_colors.ps1 -Path images/x.png -Zoom 3
julia --project julia/chNN_x.jl
rsvg-convert -w 470 images/x.svg -o .tmp/preview.png
python <this skill dir>/scripts/selfcheck.py
```

本包自检最值钱的一条检查别处没有：`.ps1` 不在 `skill-inspect` 规则表的视野里（`file-types.json` 没有 `.ps1` 块），所以 `extract_colors.ps1` 的 `param()` 有没有覆盖正文写到的每个开关、有没有设 `$ErrorActionPreference`，只有这里会查。红线来自一次真实事故：批量替换一次性毁掉 28 行图题，此后替换串含 `$` 一律走单引号原义串、先干运行、写回后核对 diff 文件集。

```mermaid
flowchart TD
    A["1 判型：对象 / 版式 / 风格栈 / 来源系统"] --> B{"原图怎么来的"}
    B -->|解析线稿| C["2 定参：直接写解析式"]
    B -->|含可调参数| D["2 定参：小扫参逐项比对形状与分位"]
    B -->|对应正文系统| E["2 定参：手写 RK4 积分，丢弃瞬态"]
    C --> F["3 取色与版式测量（像素直方图，不目测）"]
    D --> F
    E --> F
    F --> G["4 复刻脚本（先读 Makie 坑清单）"]
    G --> H{"5 470px 预览目检"}
    H -->|不符| G
    H -->|相符| I["6 接线正文 + 三件套校验 + 交付"]
```

### py2julia

按「一章一迁」把 Python 科学计算与绘图脚本改成 Julia + CairoMakie，迁移期间用契约测试保证双轨数值一致，六步全绿才删对应的 Python 实现。禁止一次性大爆炸重写——那会把「数值对不对」变成无法定位的问题。

对齐靠基线而不是目测：`tests/export_baselines.py` 按章导出少量代表数（特征值、积分末态、RHS 取值），序列化成 Julia 字面量写进 `julia/<Pkg>/test/baselines/`；断言容差按性质分级——纯线代 1e-9、RHS 1e-12、长时积分在不稳定流形上放大后 1e-5。基线缺失时 `runtests.jl` 优雅跳过，所以逐章推进不必一次做完。一个反直觉的前提：`solve_ivp` 默认 `rtol=1e-3`，导出基线必须收紧到 `rtol=1e-10, atol=1e-12`，否则 Julia 的定步长 RK4 反而「更精确」，断言会以正确的一方失败。

源模块位于另一仓库且无正文/图片引用时走分支流程（见 `py2julia/references/cross-repo-orphan-port.md`）：先一次性确认复现落点与删除范围，再把算法下沉为包 API、章节脚本只出图；随机种子显式化，stdlib 依赖同步 Project 与两个 Manifest；源不可运行则用 Julia 固定 seed 生成单轨回归基线（不冒充双轨证据）；复现结果与正文符号约定冲突时只列入 companion、不插正文；删除前审计引用并隔离外部进程的并发改动。

```bash
python tests/export_baselines.py
julia --project=julia/<Pkg> -e 'using Pkg; Pkg.test()'
python <this skill dir>/scripts/selfcheck.py
```

删除需用户明确授权，且只删本轮已移植并验证的脚本，共享包与未迁章节不动；终验三件套（`pytest`、`Pkg.test`、全书编译）全绿才算完成，改动一律留在工作区、不代 commit，新产出的 SVG 属未跟踪文件要提醒手动 add。

本包自检多扫一层：把脚本从 `scripts/` 挪进 `references/` 的 python 围栏块，`skill-inspect` 的 `script_stdlib_only` 就完全看不见它，等于换个目录绕过标准库门禁。所以自检对 `references/*.md` 的围栏同样扫描，第三方 import 只在上文写明它是模板或示例时放行。

```mermaid
flowchart TD
    A["1 盘点与骨架：依赖映射到 Julia 模块"] --> B["2 移植约定：out-of-place、点运算、逐行对齐"]
    B --> C["3 契约基线：导出数值并分级断言"]
    C --> D["4 移植脚本 + 视觉 QA（逐张比对旧图）"]
    D --> E{"三件套是否全绿"}
    E -->|否| B
    E -->|是| F["5 更新文档引用与 CI"]
    F --> G["6 经授权删除 Python 旧实现，不代 commit"]
```

## 文档

### docs-enhance

把文档整理变成有权威来源、有守恒校验、有验收判据的工序，而不是凭语感的润色。核心矛盾是两条：文档里的数字会随代码演进失真，以及所有读者挤在同一篇里。前者用「命令现取」解决，后者用「一类读者一篇文档」解决。

流程固定为八步：摸清全貌 → 一次问清方向 → 拿代码和测试核事实 → 按读者定分层 → 程序化重组 → 修反向引用 → 三重校验 → 交付。方向性问题（语言、是否拆分、按什么拆）只在开头问一次，其余靠读文件自行解决。

```mermaid
flowchart TD
    A["1 摸清全貌：Glob + Read + wc -l"] --> B["2 一次问清方向：语言 / 拆分边界"]
    B --> C["3 核事实：测试、grep 现取权威值"]
    C --> D["4 定分层：README / design / development"]
    D --> E["5 程序化重组：split_doc.py 先 dry-run"]
    E --> F["6 修反向引用：check_docs.py 查链接锚点"]
    F --> G["7 三重校验：链接 / 测试 / lint 全绿"]
    G --> H["8 交付：present_files + 事实修正清单"]
```

两个脚本分别承担确定性与防御性工作：

| 脚本                    | 职责                                                          | 退出码                                 |
| :---------------------- | :------------------------------------------------------------ | :------------------------------------- |
| `scripts/check_docs.py` | 链接目标存在、锚点命中标题 slug、编号连续、围栏配对、锚点重复 | 0 干净 / 1 有发现 / 2 读文件失败       |
| `scripts/split_doc.py`  | 按**完整标题行**切分、重编章节与锚点、守恒校验、写重定向占位  | 0 成功 / 1 计划或校验失败 / 2 用法错误 |

守恒校验是拆分的保险丝：切分边界必须在源文件中恰好出现一次，切片必须首尾相接、不重不漏；任何空洞或重叠都在写盘前报错。因此写错一个边界不会造成静默丢内容。重编号映射同时作用于标题、Contents 标签与 `#N-...` 锚点，避免「章号改了、链接断了」。

实测踩过的三个坑写进 `references/gotchas.md`：测试数过期（118 vs 145）、`expectedFailure` 修复后仍标注、依赖断言随顶层 import 失效。它们共同支撑铁律「文档里的每个数字都要用命令现取」。

### docs-summarize

把一个几十万言、还拆成多卷的 docx 变成按章的知识点总结 md，并可选合并导出中文 PDF。两个真实矛盾决定流程形状：一是全书读进上下文必然丢细节、也必然撑爆窗口；二是分卷图书常有断档，而模型倾向把缺的章节编圆。对应解法是「一章一读一写」与「断档必须显式落字」。

流程固定六步：盘点分卷与断档 → 转带结构标记文本 → 定位章节行区间 → 逐章精读即写 md → 可选合并导 PDF → 交付核对。

```mermaid
flowchart TD
    A["1 盘点：Glob + --peek 3 看每卷首尾"] --> B["2 转换：docx 转 ##<H1> 标记文本"]
    B --> C["3 定界：--index 出 H1/H2 行区间"]
    C --> D["4 逐章：读一块不超过 200 行，写完再读下一章"]
    D --> E{"5 用户要不要 PDF"}
    E -->|要| F["md_to_pdf：两轮收敛 + 写书签"]
    E -->|不要| G["6 交付：present_files 分章 md"]
    F --> G
    G --> H["核对：断档标注在位、目录页非空、页数大于 0"]
```

| 资源                                | 职责                                                                                                   | 为什么放这里                        |
| :---------------------------------- | :----------------------------------------------------------------------------------------------------- | :---------------------------------- |
| `references/docx-to-marked-text.md` | 完整模板：docx 转带标记文本，支持 glob 与目录、表格压平、`--peek` 侦察、边栏/嵌套表/脚注/公式/批注补全 | 依赖 python-docx，不能进 `scripts/` |
| `references/md-to-pdf.md`           | 完整模板：合册出 PDF，含封面、目录、书签、字体探测，附七个坑清单                                       | 依赖 reportlab 与 fontTools，同上   |
| `references/summary-structure.md`   | 每章 md 的结构骨架、命名规则与忠实性要求                                                               | 写作规范，无需执行                  |
| `scripts/selfcheck.py`              | 静态自检：指针、围栏语言、模板可编译、CLI 契约、依赖清单                                               | 只用标准库，可以进 `scripts/`       |

模板与正文之间最容易漂移的是接口：正文写了某个开关而 argparse 里没有，照抄命令就失败。`selfcheck.py` 因此从 `references/` 的 python 围栏抽出 `add_argument(...)` 集合，与正文出现的每个长开关逐一比对；反向再查模板 import 的第三方库是否都在安装行声明过（首跑就抓出 `pymupdf` 未声明）。脚本自己还会造一个写坏的临时副本，确认这些规则真的会红。

两个模板的真实行为靠实跑校准，而不是靠读代码。首轮落地跑了 52 项断言，暴露三处缺陷：`--index` 打的是列表下标而非写出文件的物理行、输入不存在时抛裸 `PackageNotFoundError`、有序列表编号在 PDF 里整列消失。图书规模压测又逐类确认了**静默丢失**：文本框里的边栏、单元格里的嵌套表、独立 part 里的脚注尾注，再加上 `m:t` 里的公式与 `comments.xml` 里的批注——`Paragraph.text` 与 `Cell.text` 都够不到这五类，模板现在按 `[公式]` / `[框]` / `[嵌套表: …]` / `[脚注 n]` / `[批注 n]` 五种前缀补出；公式只做线性化不求排版还原，批注明确标成别人的话，两者都不许当成原文照抄。这些结论连同旧写法的反证一起进了 `selfcheck.py` 的契约表：每条既验当前写法成立，又验改回旧写法必被抓，所以围栏代码与判据串必须同步修改。

### docs-scrape

把网页文章抓成本地存档。难点不在解析，在**先搞清哪条路通**。

抓取失败几乎都不是站点挂了。真实原因分三类，处置完全不同：宿主没给抓取工具配远端后端（报 `local fallback disabled`）、域名被网络策略挡住（连接失败，curl 给 `000`）、正文压根不在 HTML 里。把 `000` 当 404 处理，就会开始重试、换 UA、装无头浏览器——三者全都无效。所以第一步是十秒探测，一条命令列出每个域名的真实状态，再按状态选通道。

```bash
python <this skill dir>/scripts/scrape.py probe https://x.com/<user>/status/<id>
python <this skill dir>/scripts/scrape.py <url>                # 落到 articles/<标题 slug>，主题自动判
python <this skill dir>/scripts/scrape.py <url> --topic AI      # 文件名前缀 `AI - 标题.md`
python <this skill dir>/scripts/scrape.py <url> --no-images    # 只要文字，图片留远端 URL
python <this skill dir>/scripts/selfcheck.py                   # 离线自检
```

X 通道的正文在 `article.content.blocks` 里，是 Draft.js 结构。这里有一处**不报错但会静默丢图**的坑：`entityMap` 被给成数组，而块里 `entityRanges[].key` 指向的是条目自带的 `key` 字段，不是数组下标。真实数据里 18 个图片块的 key 是 `0,2,3,4,…,20`，而 `key=0` 的条目排在第 15 位——按下标取，会拿一个 `LINK` 实体当图片，那张图就消失了。`assets/sample-x.json` 照这个陷阱造夹具，自检里有一条专门盯它。同类的小坑还有两个：标题自带 `Bold`（照抄会渲染成 `## **标题**`），封面常常不在 `media_entities` 里（只查表会让封面永久丢失）。

图片是第二条独立的通道问题：`pbs.twimg.com` 被挡时，搜索引擎的缩略图服务往往还通，于是直连失败自动改走 `https://www.bing.com/th?u=<urlencode>`。代价是可能只拿到压到 1600px 的缩略图，所以 `metadata.json` 给每张图记 `route`（`direct` / `proxy` / `failed`），交付时照实说。落盘后缀取自字节而不是 URL——代理会把 png 转成 jpeg，照 URL 命名会得到一个扩展名撒谎的文件。

产物按「主题 - 文章名」命名：正文三件是 `<主题> - <标题>.md`、同名 `.html`、可选 `.pdf`，`metadata.json` 与 `raw.json` 保持固定名（它们描述这次抓取，不是文章）。标题转文件名走 `render.stem(title, topic)`：先过 `render.title_case()`——只动每个词的首个字母，词内写法（`iPhone` / `OpenAI` / `macOS`）与 ≤4 字母的全大写缩写（`AI`、`HTML`）原样保留，虚词表刻意收得短（`up` / `over` / `off` 这类常当动词小品词的词不进去），连字符复合词的第一段照常大写，整篇大写的标题不猜、退回原样；然后顶上前缀、换掉文件系统不认的字符，再修 Windows 的两处硬规矩（结尾不能是句点或空格，不能是保留设备名）。长度截到 90 字，前缀占的额度从标题里扣，所以截断也不会把 `AI -` 这段前缀截掉（尾随空格跟着前缀一起留）。主题取自 `scripts/topic.py`：词表封闭在 `CANONICAL` 十四档（`AI` `Dev` `Data` `Science` `Health` `Education` `Language` `Career` `Finance` `Business` `Culture` `Travel` `Hardware` `Life`），`pick()` 按标题 3 / 小标题 2 / 正文 1 加权命中打分（同词去重），最高分不足 4、或与次高只差 2 分以内就返回空串——少一个前缀只是朴素，错一个前缀会被当成真分类，以后按主题筛就筛不动了；命令行把那行分数打出来，就是为了让误判当场可见。目录名另走 `render.slug()`（不吃前缀），折成连字符并截到 60 字符——目录要能当 URL 段，文件名要给人看。Markdown 与 HTML 都引用相对路径，因此整个目录能直接搬走；`--no-images` 破坏的正是这条性质。

`--pdf` 是可选的一步，做法值得说清：**不从 md 转**。本包的 Doc 已经能直接渲染 HTML，从 md 再转一遍等于把信息重新解析一次——pandoc 会把独占一段的图片包成 `figure` + `figcaption`（alt 是「配图」，印出来每张图下面挂一个「配图」），硬换行要再补，相对路径要再解析。所以打印版走同一个 `render.to_html()`，只追加一段 `PRINT_CSS`（A4、按 pt 的字号、图表与引用块禁止跨页、图片限高、强制浅色），再交给本机 Chrome / Edge 以 `--headless=new` 打印。版式天然与阅读版同源，代价是依赖本机有浏览器——没有就明确报错，不偷偷退回一套丑样式。PDF 里没有页码：Chrome 的 CSS 打印不支持 `@page` 计数器，它自带的页眉页脚是「标题 + 日期 + URL」，比没有更难看，于是关掉。排版约定与 `metadata.json` 的字段表在 `references/output.md`。

给**已有存档**补 PDF 是另一条路：`scrape.py pdf <目录或 .md>`。这时 Doc 已经不在了，只能读 md，于是 pandoc 重新进场，但样式仍是同一套 `render.CSS` + `PRINT_CSS`，两份 PDF 的长相一致。送进 pandoc 之前有两步预处理，都是历史存档的真实毛病：`_harden_quotes` 给引用块逐行补硬换行（否则多行提示词模板挤成一段），`_tidy_emphasis` 把 `**加粗 **` 的首尾空白挪到标记外（CommonMark 要求收尾星号紧跟文字，带空格的写法不成立，星号会原样印出来）。两步只改标记位置、不动文字，代码块整段跳过；文件名取 md 的一级标题走同一个 `render.stem()`，主题前缀先从 `metadata.json.topic` 继承、没记就沿 md 文件名里已有的那段（`render.split_prefix()`），与 md 现名只差大小写时直接沿用 md，同一目录里不留两种写法；传目录时要求里面恰好一个 `.md`，多个就报错而不是猜。

流程如下，降级发生在它真正发生的位置：

```mermaid
flowchart TD
    A["1 探测：每个域名的真实状态"] --> B{"正文在哪"}
    B -->|X 长文| C["fxtwitter 接口，退路 syndication"]
    B -->|普通网页| D["取 HTML：有 article 用它，否则整页去导航"]
    C --> E["2 解析成 Doc：块 / run / 媒体"]
    D --> E
    E --> F{"图片直连通吗"}
    F -->|通| G["direct"]
    F -->|不通| H["图片代理，魔数校验后落盘"]
    G --> I["3 落盘：md + html + metadata + raw.json"]
    H --> I
    I --> J["4 核对块数 / 词数 / 图片数，报告降级情况"]
```

## 项目规范

这三个 skill 为另一个独立仓库（lectures）编码内部约定。前两个只描述约定：动手前先问，但从不检查你写下的文件。`project-tex` 是其中的例外——它自带检查脚本，因此也有机械执行的一半。

### project-py

写 `.py` 源码的规则。Notebook 明确不在范围内。

- **包管理器是硬门禁。** 禁止 `pip install`——即使本机所有环境里都没有这个包。依赖只能通过 `micromamba` 或 `uv` 变更，且先与用户确认选哪个——用 `micromamba` 时，还要在动手前问清具体的环境名。两条路都不通就停下并汇报探测结果与缺什么，**`pip` 不是兜底**。
- **运行同样设门禁。** 只要脚本的 import 越出标准库，就不会直接跑——先探测本机的 `micromamba` / `mamba` 环境，再由你在交互提示里选定；该提示永远带一个「暂停，我自己装」的出口，选中即结束任务，而不是悄悄装点什么——选它意味着把装包交回给你，而不是解禁 `pip`。
- **风格。** 用 `enumerate()` / `zip()` 迭代，绝不用 `range(len())`；Matplotlib 走面向对象接口并设 `constrained_layout=True`；装饰批量通过 `ax.set(...)`，spines 作为单个列表传入。
- **静态检查顺序固定：format → check → ty。** 格式化不是可选项，因为 `ruff check` 过了并不代表格式没问题。`ty` 必须指向一个确实装了依赖的解释器，否则会刷出一大片假的 `unresolved-import` 告警。
- **死代码扫出来的是线索，不是结论。** `scripts/deadcode_scan.py` 按引用计数找没人用的顶层定义，但**带装饰器的函数一律按活代码处理**——`@app.get("/path")` 靠路径字符串注册，函数名不会第二次出现，这是引用计数唯一的真盲区。删完立刻跑 lint：死函数常是某条 import 的唯一消费者，交给 F401 去找。
- **任何地方都不写绝对路径、不写固定版本号**——文档、脚本、配置（含 `ty.toml`）一视同仁。两者都在运行时解析，因为硬编码的路径在机器一变的那一刻就变成错误信息。

`references/toolchain.md` 存放命令速查与隔离注意事项，`references/deadcode.md` 存放死代码清理流程与它的盲区。

三条路进入同一个 skill：变更依赖、普通改动，以及要运行的脚本：

```mermaid
flowchart TD
    A["需要变更依赖"] --> B{"先问：micromamba 还是 uv"}
    B -->|pip| X["直接拒绝，永远不是选项，走投无路时也不是"]
    B -->|micromamba| C["再问具体环境名"]
    B -->|uv| D["默认仓库内 .venv，无需再问"]
    C --> E["通过该管理器安装"]
    D --> E
    E --> W["写或改 .py 源码"]
    W --> G["1 ruff format，永远第一步"]
    G --> H["2 ruff check 加 no-fix，排除 notebook"]
    H --> I["3 ty check，指向装有依赖的环境"]
    I --> J{"三步都干净"}
    J -->|否| K["修完从第 1 步重跑"]
    K --> G
    J -->|是| L["过检查清单，然后汇报"]

    R["要运行一个脚本"] --> S{"import 是否全在标准库内"}
    S -->|是| T["直接跑，不必追问"]
    S -->|否| U["探测 micromamba 与 mamba 环境，逐个试 import"]
    U --> M{"有没有哪个环境本来就装齐了"}
    M -->|没有| N["说清缺什么并停下，pip 永远不是兜底"]
    M -->|有| V{"列出候选，由用户选一个"}
    V -->|某个环境| Y["在该环境里运行，全程不用 pip"]
    V -->|暂停，我自己装| Z["报告探测结论后停下"]
```

### project-tex

LaTeX 数学公式的内部风格。每条规则都是「不写 X，改写 Y」的形式，所以这个 skill 存在的意义就是拦住那几个反复回潮的坏习惯：

- **按语义挑环境。** 多行公式、矩阵、分段函数要用能说明自己是什么的环境——`gathered`、`gather`、`aligned`、`cases`、`vmatrix`、`bmatrix`——绝不用没有语义的 `array`。如果说不出某条公式为什么用它那个环境，那就是选错了。
- **括号尺寸显式写出。** `\left…\right` 换成固定档的 `\big` / `\Big` / `\bigg` / `\Bigg`，按内容挑一档，这样括号在反复编辑之间保持稳定，而不是默默改变大小。
- **一种记号一种写法。** 转置用 `^{\top}`，极限用 `\to`，用 `\underset{}{}` 而非 `\limits_`，用 `\mathrm` / `\mathbf` / `\mathit` 取代旧的 `{\rm }` / `{\bf }` / `{\it }`。每个 `\underset` 都写全两个参数位，不用的一侧留空花括号。
- **写完跑检查。** `scripts/check_style.py` 是规则表的机械孪生，共用同一套九个 id，只报告不改写；退出码 0 即为完成标准。

`references/examples.md` 存放每种环境可整块照抄的样例，这也是单靠规则表最难推断的部分。

四步，检查脚本就是完成标准：

```mermaid
flowchart TD
    A["写或改一条公式"] --> B["1 按语义挑外层环境"]
    B --> C["2 定括号尺寸与记号"]
    C --> D["3 定字体命令"]
    D --> E["4 对改过的文件跑 check_style.py"]
    E --> F{"有 finding 吗"}
    F -->|有| G["按提示改，改完重跑"]
    G --> E
    F -->|无，退出码 0| H["完成；--selfcheck 可证明脚本与规则表仍然一致"]
```

这个检查脚本本身值得单说一句：它既读 Markdown 也读 `.tex`，从 `$…$`、`$$…$$`、`\(…\)`、`\[…\]` 以及 `latex` 代码块里抽取公式，其余部分以不破坏字符偏移的方式置空，因此报出的位置仍能对上正确的行列。`--selfcheck`（旧名 `--list-rules`）兼作一致性审计：如果某个 id 只存在于脚本中而没写进 `SKILL.md`，它会失败。

### project-typ

编写与修改 Typst 课件的规则。

- **写辅助函数之前先查包。** 在定义任何自定义函数之前，先去 `qooklet`、`touying-quick` 和 `theorion` 里找现成实现——多数版式需求（表格、代码块、提示框、公式编号、图表引用）都已被解决，重造一遍只会带来不一致的排版。
- **所有外部内容都落在文件里，绝不内联。** 代码放到 `python/`、`blender/` 或 `exercises/`，再通过 `read()` 引入；图片放到 `images/`，并用 `figure(image(...), caption: none)` 包起来；数据放到 `data/`，尽量用 CSV，供 `tableq(data, k)` 使用。路径一律相对于仓库根目录。
- **版式。** 定高两栏用 `columns()` 并在两栏之间显式写 `#colbreak()`，每栏各自包在 `#[ … ]` 里——漏掉 `#colbreak()` 会静默改变版式，因为 `columns()` 是流式的而非定位式的。
- **散文不许切碎。** 中文长句保持完整，断句用逗号和分号，不用句号。
- **不要展示 PDF。** 编译只用于验证。报告结论——是否构建成功、哪一行失败、`slide_qa.py` 标记了哪几页——而不是把 PDF 推到用户编辑器里。

`references/packages.md` 记录三个包导出的符号；`references/syntax.md` 收集高频 Typst 写法与坑。

课件是最后才碰的东西，一切外部内容先落成文件：

```mermaid
flowchart TD
    A["改动一份 .typ 课件"] --> B{"需要新 helper 吗"}
    B -->|需要| C["依次检索 lib/lib.typ、packages/local、packages/preview"]
    C --> D{"包里有现成实现吗"}
    D -->|有| E["直接用包的版本"]
    D -->|没有| F["写进仓库的 lib/，绝不内联"]
    B -->|不需要| G
    E --> G["所有外部内容都落成文件"]
    F --> G
    G --> H["代码放 python/ blender/ exercises/，用 read() 取回"]
    G --> I["图片放 images/，用 figure(image(...), caption: none) 包住"]
    G --> J["数据放 data/，CSV 优先，喂给 tableq(data, n)"]
    H --> K["跑 typstyle；原本是 CRLF 的要还原换行"]
    I --> K
    J --> K
    K --> L["带字体路径编译，再跑 slide_qa.py"]
    L --> M["只汇报结论：是否构建成功、哪一行失败、哪几页被标记"]
```

## Scoop bucket

三个姊妹 skill，把「上游发了新包」或「上游发了新版本」变成一条命令。它们共用一套架构：配方目录、共享库、三命令 CLI、自检，以及一个在写入前校验结果的规则引擎。

它们只在各自目标仓库的强制要求下才产生差异。两个 extras 构建是同一个 skill 移植到两个 bucket，README 约定不同、主要包形态也不同；`scoop-extras-cn` 还额外地在自己 `references/lint-rules.md` 的 divergence 节与 `references/coverage.md` 开头记录了它与 `scoop-extras-plus` 的分歧。

|             | `scoop-main-plus`          | `scoop-extras-plus`          | `scoop-extras-cn`          |
| :---------- | :------------------------- | :--------------------------- | :------------------------- |
| 目标 bucket | `$Scoop/buckets/main-plus` | `$Scoop/buckets/extras-plus` | `$Scoop/buckets/extras-cn` |
| 配方数      | 18                         | 16                           | 16                         |
| 规则数      | 23                         | 23                           | 23                         |
| README 语言 | 英文                       | 英文                         | 中文                       |

**共同形态。** 三者都对外暴露同样三条触发命令：

| 命令       | 别名    | 职责                               |
| :--------- | :------ | :--------------------------------- |
| `generate` | `gen`   | 按配方构建 manifest 并填好字段     |
| `update`   | `upd`   | 改字段、升版本、重算哈希、探测上游 |
| `lint`     | `check` | 跑规则目录并修复格式               |

除 `--checkver`、`--fetch-hash` 与 `--rehash` 外全部离线。只用 Python 标准库，且仓库的 Python 目标版本为 3.14；脚本未使用任何受版本限制的语法，因此更早的 3.x 也能解析。脚本自行推导包根目录，可从任意工作目录执行。

三条命令背后是同一条管线：

```mermaid
flowchart TD
    S["解析 bucket 根目录：--repo，否则从 cwd 向上找，再否则 $Scoop/buckets/name"] --> G
    G["上游发了新包"] --> GEN["generate，别名 gen"]
    U["上游发了新版本"] --> UPD["update，别名 upd"]
    A["审计现有内容"] --> LIN["lint，别名 check"]
    GEN --> RC["配方目录 assets/recipes.jsonc"]
    RC --> RE["规则引擎，23 条规则"]
    UPD --> RE
    LIN --> RE
    RE --> D{"有错误级发现吗"}
    D -->|有| X["拦住写入，force 可覆盖"]
    D -->|无| W["写入 bucket/app.json 与 README 汇总行"]
```

### 共同保证

- **bucket 根目录在运行时解析**，绝不写死。展开顺序为 `--repo <path>`、再向上遍历当前目录、最后落到 `$Scoop` 下该 bucket 自身的安装副本。任何包里的任何文件都不存展开后的 Scoop 路径，一旦出现字面量自检就会失败。
- **规则引擎先于写入运行。** 错误级发现会拦住写入，`--force` 可覆盖。`--dry-run` 预览，`--print-json` 输出结果。
- **已有键序保持不变。** `update` 只把*新增*字段插到其规范位置；要整体重排需显式 `--reorder`。
- **哈希从不凭空捏造。** 要么 `--fetch-hash` 流式下载并计算，要么 `--hash-from-file` 用磁盘上已有的包，要么运行结束打印提示，让你后续用 `bin/checkhashes.ps1` 处理。
- **README 是受控的。** 同步只碰它认得的那几张汇总表，其余列保持逐字节不变。缺少小节时会跳过同步并给出说明，而不是把文件改坏。
- **行尾全局为 CRLF。** `.editorconfig` 对 `[*]` 设了 `end_of_line = crlf`，`.gitattributes` 让工作区与之保持一致。完整的 `lint` 会遍历目录树，报出每一个不是 CRLF 的文本文件（`W112`）；这一遍是只读的，`--fix-format` 只重写 skill 自己拥有的两样东西：`bucket/*.json` 与 `README.md`。
- **不支持 32bit。** `arch` 只接受 `64bit` 与 `arm64`，因此 `url32` / `hash32` 既不接受也不产出。

写入目标永远是 `<repo>/bucket/<app>.json` 加上 README 那一行；`bin/`、`scripts/` 与 `.github/` 属于 Scoop 及各仓库 CI，绝不写入——`W112` 那一遍会读取并报告它们，但不动它们。

### scoop-main-plus

**Main-Plus** bucket 的 manifest，以 bin 为主：40 个包里 39 个通过 `bin` 安装，且完全没有声明 `shortcuts`。出现快捷方式是例外，说明该包并非真正的 CLI 工具。未给 `--repo` 时，该 bucket 从任意工作目录都能解析到 `$Scoop/buckets/main-plus`。

`generate` 会先敲定六个问题——上游、交付内容、版本、什么进 PATH、是否真要快捷方式、README 用什么语言实现——并且是问而不是猜。这个 bucket 输出规范键序，用 `--flat-url` 折叠单架构的 `architecture` 块，并在 `references/coverage.md` 里为它的 18 个配方逐一记录入选依据。

`generate` 先问再建，哈希有三个正当来源：

```mermaid
flowchart TD
    A["generate：上游发了新包"] --> Q["六个问题先问清，绝不猜"]
    Q --> Q1["上游是谁、交付什么、版本号"]
    Q1 --> Q2["什么进 PATH、是否真要快捷方式、README 用什么语言"]
    Q2 --> R["列出配方，对照 references/recipes.md 复核"]
    R --> AR["arch 只接受 64bit 与 arm64，或用 flat-url 折叠单架构块"]
    AR --> HS{"哈希从哪来"}
    HS -->|fetch-hash| B["构建，写 bucket/app.json，同步 README 行"]
    HS -->|hash-from-file| B
    HS -->|两者都没给| HINT["命令打印 bin/checkhashes.ps1 提示"]
    HINT --> B
    B --> L["对该 app 跑一次 lint 复核"]
```

### scoop-extras-plus

**Extras-Plus** bucket 的 manifest（56 个 manifest，面向英文）。十六个配方；README 有一张 `## ⭐️ Summary` 表横跨五个 `###` 小节，三列为 `App / Auto-Update ? / Note`。

`lint` 的目标基线是**整个 bucket 零错误级发现**，包内自检却不把它当硬断言：外部 bucket 随时会因上游提交新增错误级发现，自检照常打印明细、只记警告，失败留给包自身能修的问题。`lint` 打印实时计数而非冻结数字，因为该 bucket 会随每次 autoupdate 提交而增长。`SKILL.md` 列出了迄今发现的真实问题，每条都标出是哪个规则抓到的——URL 里钉的版本已与 `version` 不符、Scoop 不接受的 `md5:` 哈希前缀，以及若干处与 manifest 名漂移了的 README 拼写。

关于这个 bucket 的多数问题，`lint` 一个命令就能答：

```mermaid
flowchart TD
    A["关于 extras-plus 的一个问题"] --> Q{"问的是什么"}
    Q -->|哪些包漂移了| L["lint，只读，W104 直接作答，不必跑升版本"]
    Q -->|加一个新包| G["gen，16 个配方，README 行写进唯一那张 Summary 表"]
    Q -->|升一个版本| U["upd，checkver、apply、rehash"]
    L --> R["规则引擎，23 条规则"]
    G --> R
    U --> R
    R --> C["汇报；基线是零错误，所以计数是实时打印的"]
```

### scoop-extras-cn

**Extras-CN** bucket 的 manifest（88 个 manifest，面向中文）。配方目录、构建器、规范键序都与 Extras-Plus 构建相同；差异只来自这个 bucket 实际施加的约束，`references/lint-rules.md` 的 divergence 节把它们全部列成表；命令行旗标与调用示例另放在 `references/cli.md`。

让它与众不同的几点：

- **双语描述。** 88 个 manifest 里有 57 个用中文，因此强制英文措辞的规则会对任何含 CJK 的字符串让位——句末句号检查也一并让位，因为中文句子以 `。` 结尾是正当的。
- **四列 README**（`中文名称` 在 `App` 之前），CJK 单元格按显示宽度补齐，分布在 `跨平台` / `Win 专属` / `开源镜像` 之下，另有一张两列的纯文本镜像表。
- **一条在别处是死代码的规则。** README 检查原先以英文字面标题 `## ⭐️ Summary` 为门，而本仓库写作 `## ⭐️ 总结`，于是它从未触发过。改成以「README 里有汇总表」为门之后，它翻出 35 处发现，干净地分成 17 条稳定约定与 18 处真实的 README 缺失——这很好地说明了为什么「谁也过不了的检查」比没有检查更糟。

两个上游规则修复被带进了这个构建，因为它们是潜在 bug 而非仓库特有选择：`jsonpath` / `xpath` 的正则要求，以及一个过度转义、永远匹配不上的递归删除模式。

差异最集中的地方是 README 那条路：

```mermaid
flowchart TD
    A["给 extras-cn 添加或同步一个包"] --> B{"描述是中文吗"}
    B -->|是，88 个里有 57 个| C["强制英文措辞的规则让位，句末句号检查一并让位"]
    B -->|不是| D["英文规则照常生效"]
    C --> E["同步 README 汇总行"]
    D --> E
    E --> F["四列，中文名称排在 App 之前，CJK 单元格按显示宽度补齐"]
    F --> G{"拼写与 manifest 名一致吗"}
    G -->|不一致| H["W105 触发，并报出它找到的那个拼写"]
    G -->|一致| I["行已写入，其余列逐字节不变"]
```

## 维护一个 skill

每个 skill 都能离线自检：

```bash
python scripts/selfcheck.py                # 多数包：身份、文档指针、样例往返
python scripts/sm_selftest.py              # Scoop 系：完整自检
python scripts/check_style.py --selfcheck  # project-tex：脚本与规则表双向核对
python skill-inspect/scripts/verify.py .   # skill-inspect：只读审核，默认不写盘
```

这些自检不是装饰。它们双向强制配方 ↔ 构建器覆盖、文档 ↔ 代码一致（`project-tex` 的规则表必须与代码逐字相符，`project-py` / `project-typ` 的清单与规则对账）、针对真实 bucket 的往返序列化、README 同步幂等，以及每个包里「`SKILL.md` 的 `name` 等于目录名、它引用的文件真实存在」这条规则。

`package-selfcheck` 在只读审核里只查这些脚本的形态；加 `--run-selfchecks` 才真正执行，且指向整包或整个仓库时才触发。`docs/*.md` 的表格列宽是唯一硬口径，包内 `references/` 只做诊断、不重排——Scoop 三包的自检要求 README 汇总表逐字节往返，盲目统一列宽会把它改坏。

想只读核对：`python skill-inspect/scripts/verify.py --list` 列审核规则表，`python tools/parity_check.py` 核对外发 fork（Scoop 三个桶）的同源脚本有没有漂移，外加一层文档层比对：同一族 `SKILL.md` 的节骨架与 `references/` 索引必须一致，只差措辞不算漂移，少一节或漏索引一段就算。审核默认只读；`--fix` 会写盘，`--run-selfchecks` 也可能写盘，两者都要用户先批准。

### 动手编辑前值得知道的三条约定

**绝不要给 Scoop 系 skill 添加 `.json` 数据文件。** bucket CI 会把仓库里每个*变更过的* `.json` 都拿去按 Scoop 的 manifest schema 校验——而且是全仓库范围的，因为变更文件列表忽略了它的路径过滤。skill 里一个非 manifest 的 `.json` 就会让 CI 变红。这就是配方目录以 `assets/recipes.jsonc` 交付的原因：`.jsonc` 后缀是刻意的规避，而其内容保持严格 JSON，不使用注释。

**绝不要把机器本地绝对路径写进 skill。** 包会被复制和移植，硬编码路径在复制的那一刻就变错。引用 skill 自身用 `<this skill dir>` 占位符，引用家目录用 `~`，工具与环境位置一律运行时解析。`skill-inspect` 的 `no-local-paths` 检查为此兜底。

**不要把多个异常交给 `ruff format` 去改写。** 在 Python 3.14 下，它会把 `except (A, B):` 变成 PEP 758 的裸形式 `except A, B:`，那只有 3.14+ 能解析；`except (A, B) as e:` 也不是退路，它会触发 F841，autofix 删掉 `as` 后格式化又改回裸形式。统一拆成独立 `except` 子句，并用 `ast.parse(src, feature_version=(3, 13))` 复核全仓可解析性。门禁的修复阶段会写盘，所以这不是理论风险。
