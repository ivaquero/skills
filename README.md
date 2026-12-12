# skills

[English](README.en.md) · [设计说明](docs/design.md)

一组我的日常 Agent Skill 的集合。

设计原则、实现取舍、算法细节与流程图收在 [docs/design.md](docs/design.md)，目录表末列可逐个直达对应小节。

每个 skill 都是一个自包含的包：一份由模型按需加载的 `SKILL.md`，外加 `scripts/`（确定性的代码）、`references/`（长文档，按需读取）和 `assets/`（模板与数据，永不进入上下文）。skill 的 frontmatter 里 `name` 必须等于其目录名，否则不会被加载。

本仓库是主要工作副本。一个 skill 只要落在 WorkBuddy 会扫描的 skills 目录里，就对应用可用，而两个候选位置的作用范围不同：

| 层级   | 路径                                  | 可用范围                         |
| :----- | :------------------------------------ | :------------------------------- |
| 用户级 | `~/.workbuddy/skills/<name>/`         | 本机所有项目                     |
| 项目级 | `<project>/.workbuddy/skills/<name>/` | 仅该项目，且随项目一起分享给他人 |

skill 的目录名必须与 frontmatter 里的 `name` 一致，否则不会被加载。

## 安装 skill

### 把包放到应用会扫描的位置

最简做法是复制——WorkBuddy 在每次启动时扫描目录树，因此单纯复制即可生效，无需其他步骤：

```bash
cp -r <skill> ~/.workbuddy/skills/<skill>            # 用户级，所有项目可用
cp -r <skill> <project>/.workbuddy/skills/<skill>    # 项目级，仅该仓库可用
```

若想只保留一份可编辑的副本，用链接指向它而不是复制：

```powershell
# Windows：目录 junction 不需要管理员权限
New-Item -ItemType Junction -Path "$env:USERPROFILE\.workbuddy\skills\<skill>" -Target "<repo>\<skill>"
```

```bash
# macOS / Linux
ln -s "<repo>/<skill>" ~/.workbuddy/skills/<skill>
```

### 用 npx 安装

若目标 skill 已存在于公开的 Git 仓库或市场，`skills` CLI 可以一步完成抓取与放置，无需手工复制：

```bash
npx skills find "关键词"                          # 交互式搜索
npx skills add <owner>/<repo> -g -y              # 装仓库内全部 skill，用户级
npx skills add <owner>/<repo>@<skill-name> -g -y # 只装指定的一个
npx skills add <owner>/<repo> -y                 # 项目级（默认行为）
```

## 调用 skill

这些 skill 都不需要显式命令来触发，是拿你的措辞去匹配 `description` 及其触发词，从而决定加载哪一个。由此推出两件事：**用 skill 已经列出的词汇来表述需求**，是让它被加载的关键；而当一句话可能落在多个 skill 上时，**直接点名**才是强制指定它的手段。

下面的例子都用各 skill 自己的触发词。凡是封装了 CLI 的 skill，也会给出它将要构造的调用形式——很多时候，知道一个精确调用的形状比知道触发词更有用。

### skill-inspect

触发词：*audit skill、inspect skill、review a skill package、check SKILL.md、skill compliance、审核 skill、检查 skill、校验 skill 包、审查 SKILL.md、skill 合规。*

```text
审核一下 media-merge 这个 skill，把不合格的地方列出来。
```

```text
把 skills 仓库里所有 skill 都查一遍，先别改文件。
```

```text
我批准了 references 死链那一条，按这项修一下再复测。
```

第三条是修复路径：默认只读，只有明确指出要修的那一条才会带 `--fix` 执行，修完再跑一遍只读审核。

### docs-enhance

触发词：*优化文档、整理文档、文档重构、详略得当、用户友好、拆分文档、拆分 README、文档分层、docs enhance、docs restructure、文档校验、文档事实核查、README 优化。*

```text
优化这份 README 和所有文档，做到详略得当、用户友好。
```

```text
按内容把 technical.md 拆成 design.md 和 development.md。
```

```text
核一下文档里的测试数字和代码对不对，然后修掉不一致的地方。
```

不是润色助手：铁律是「文档里每个数字都要用命令现取」「大段正文零手敲」「改完三重校验」。第一条会先问语言方向（保持原语言 / 全量中文化 / 混合），再按读者分层——README 只留用户向内容，工程细节下沉。第二条用 `split_doc.py` 按标题边界切分、重编章节与锚点，先做守恒校验再落盘，原文件名保留为重定向占位。第三条会实际跑测试和 `grep` 取权威值；实测抓出过「文档写 118、实际 145」和「称六套件无需 Qt、实际 clipboard 导入 PySide6」。

### docs-summarize

触发词：*论文总结、章节总结、知识点总结、读书笔记、按章节整理、文档精读、docx 总结、分章 md、合并 markdown、导出 PDF、总结转pdf、learning notes、summarize chapters。*

```text
把这几卷 docx 按章做成知识点总结，缺的部分如实标注不要编。
```

```text
把已经写好的分章 md 按顺序合并，导出带封面和目录书签的 PDF。
```

先侦察再读：`--peek 3` 打印每卷首尾三段，用来确认分卷覆盖范围和**断档**——相邻卷不在同一章衔接时，对应总结必须在开头写明缺失范围，重建内容要注明依据。核心节奏是「读完一章立刻写一章 md」，全书读完再写必然丢细节。两个重活脚本依赖 python-docx / reportlab / fonttools，按仓库「`scripts/*.py` 只用标准库」的规矩以完整模板形式放在 `references/`，落地成 .py 才能跑；PDF 的侧边书签另需 pymupdf，没装会照常出文件并打印一行提示。

### media-merge

触发词：*合并视频、拼接视频、合并音频、拼接音频、音乐合并、转mp3合并、分组合并、按区间合并、ffmpeg 合并、concat、merge video、merge audio、join、帧率不一致、分辨率不一致、采样率不一致、音轨合并、提取音轨合并。*

```text
把 conquer-1 和 conquer-2 合成一个视频。
```

```text
先分析帧率和分辨率，再按区间把 video-01 到 video-11 拼起来。
```

```text
这 34 段先给我看参数，我决定要不要分三组。
```

```text
把这几段 m4a 合成一个 mp3，码率别降。
```

```text
把 family.mp4 追加到 family-merged.mp4 后面。
```

第三条是交互那条路：先出表、再问分组，用户点头才执行。第五条落在最省的那一档：两段几何参数相同、只有编码不同，于是只重编 4 分半的新片段，24 分半的主段原样保留。第四条同理——四段 m4a 采样率一致，只有一段是 48 kHz，重编那一段即可，其余三段原样拷贝。

### docs-scrape

触发词：*爬取文章、抓取文章、抓取网页、保存网页、网页存档、导出文章、文章转 markdown、文章转 pdf、保存到本地、离线阅读、下载推文、保存推文、X 长文、twitter 推文、x.com 链接、正文提取、网页转 html、scrape article、save article、download tweet、web archive。*

```text
把这篇 X 长文抓到本地，正文和配图都要。
```

```text
这个网页存一份 markdown，图片下不下来就算了。
```

```text
先看看这几个域名哪些能连，再决定怎么抓。
```

```text
抓下来顺手打一份 PDF，我要发给同事看。
```

```text
存档的文件名按主题加个前缀，AI 的、旅行的分得清。
```

第一条走 X 通道：长文正文在接口 JSON 的 `article.content.blocks` 里，直接抓页面只会拿到一层空壳。第二条加 `--no-images`，文档里的图片保留远端 URL，因此这个目录不能整目录搬走。第三条是探测模式——`000` 是连不上，不是 404；换接口比换工具管用。第四条加 `--pdf`，产物按「主题 - 文章名」命名（`<主题> - <标题>.md` / `.html` / `.pdf`，标题统一 Title Case），主题取自 `AI`、`Life`、`Travel` 这十几档封闭词表，`--topic auto`（默认）按内容打分判定，判不出就不加前缀；PDF 让本机 Chrome 按同一套 CSS 再排一次，版式与阅读版一致。已有存档要补 PDF 走 `pdf` 子命令：只读 md，不重新抓，文件名取一级标题、前缀从 `metadata.json.topic` 或 md 文件名继承。

### project-py

触发词：*Python、py、ruff、ty、lint、类型检查、包管理、micromamba、mamba、conda、uv、matplotlib、subplots、运行脚本、虚拟环境、死代码、删除死代码、清理未使用代码。*

```text
给这些图加上误差棒，顺便把绘图代码收拾干净。
```

```text
下一节要用 scipy，装一下。
```

```text
对 python/ 目录跑一遍 lint 和类型检查。
```

```text
跑一下 code/fit_model.py。
```

第二条值得单独说明：这个 skill 在问清楚你要 `micromamba` 还是 `uv`、以及具体环境名之前，不会安装任何东西——`pip install` 会被直接拒绝，而且「这个包哪个环境都没有」是停下汇报的理由，不是动用 pip 的许可。第四条是同一道门禁的运行侧：只要脚本的 import 越出标准库就不会直接跑，而是先探测本机环境、再由你在交互提示里选定；那个提示永远留一个「暂停，我自己装」的出口，选它是把装包交回给你，而不是打开 pip 这道门。

### project-tex

触发词：*LaTeX、latex、tex、公式、数学公式、矩阵、行列式、方程组、分段函数、begin、aligned、bmatrix、vmatrix、mathrm、atop。*

```text
把这段推导整理成多行公式，按语义挑环境。
```

```text
写一下这个分段函数，再配一个矩阵。
```

```text
这段公式检查一下写法。
```

第三条是它的机械那一半：会执行 `python <this skill dir>/scripts/check_style.py <文件>`，该脚本只报告不改写，干净时退出码为 0。它既认 Markdown 也认 `.tex`——能从 `$…$`、`$$…$$`、`\(…\)`、`\[…\]` 以及 `latex` 围栏代码块里取出公式，所以讲义笔记和源文件受到的审查是同一套。

### project-typ

触发词：*Typst、typ、讲义、课件、幻灯片、touying、qooklet、.typ、figure、tableq、read()。*

```text
给图像处理那份课件加一节直方图均衡化。
```

```text
这一页溢出了，检查一下版式并修好。
```

```text
把这段代码做成两栏幻灯片，右边配输出图。
```

这里最要紧的两条提示正好对应两条规则：任何"新定义一个 helper"的请求都应该先走一遍查包；第三个例子必须落成一个 `python/` 下的真实文件、通过 `read()` 引入，绝不能内联进 `.typ`。

### scoop-main-plus

触发词：*scoop manifest、generate / update / lint manifest、checkver、autoupdate、hash、version bump、Excavator、main-plus、scoop-main-plus。*

```text
给 main-plus 加上新版 ripgrep 的 manifest。
```

```text
把 main-plus 里所有包都升一遍版本并重算 hash。
```

```text
检查一下 main-plus bucket。
```

底层对应的是 `gen --name <app> --recipe <recipe>`、`upd --all --checkver --apply --rehash` 和 `lint`；不传 `--repo` 时 bucket 从 `$Scoop` 解析。

### scoop-extras-plus

触发词：与 main-plus 同一组，把 *main-plus* 换成 *scoop-extras-plus*。

```text
给新版 IsoBuster 加一个 manifest。
```

```text
extras-plus 里哪些包的版本和 URL 已经对不上了？
```

```text
把我刚加的那几个包同步进 README 总结表。
```

第二条是 lint 规则能直接回答的只读问题（`W104`），比跑一次版本升格审计更省事。

### scoop-extras-cn

触发词：与上面同一组，再加 *extras-cn* 与 *scoop-extras-cn*，以及中文形式 *生成 / 更新 / 检查 manifest。*

```text
给 extras-cn 加一个新包，中文名是「飞书」。
```

```text
检查一下 extras-cn 的 README 总结表，哪些包没列进去？
```

```text
把 extras-cn 里所有包检查一遍，并把格式问题修掉。
```

第一条会用到这个 bucket 独有的四列 README 与 `中文名称` 单元格；第二条会命中 `W105`，它的提示会报出实际找到的拼写，这正是让"展示名与 manifest 名不一致"这类问题无需手工翻 README 就能定位的原因。

### svg2drawio

触发词：*SVG 转 draw.io、转成 drawio、.drawio 格式、drawio 文件、亿图转 drawio、eddx 转 drawio、批量转换 svg、PDF 转 svg 再转 drawio、字形反推、svg2drawio、修复 drawio、drawio 连线不对、连线不是直角、斜着穿框、节点太宽、文字没居中、文字出框、线插进框里、drawio 排版、svg2drawio 后遗症。*

```text
把这张亿图导出的 svg 转成 drawio，文字还要能编辑。
```

```text
这批 svg 是从 PDF 转出来的，先探一遍再决定走哪条工序。
```

```text
这个 drawio 右边一截的线都是斜的，不是直角弯，帮我修一下。
```

两条工序的分水岭只有一个：图里有没有真 `<text>` 元素。有，就按单元内嵌图形、把文字剥成可编辑 cell；没有，就先反推字形，再重建为全可编辑的框、连线与标签。转完画得出来但几何不对的图，按「诊断→锚点→走向→版式→图层」修，验收靠自渲染并排图与幂等跑法。

### typ2drawio

触发词：*typ 转 drawio、typ2drawio、讲义生成思维导图、按讲义生成 .drawio、知识建模图、思维导图批量生成、vNN 讲义导图、drawio 批量生成。*

```text
把这批 vNN 讲义做成四向放射式 .drawio 思维导图。
```

```text
按教案 docx 编号对齐产物，再跑一遍校验。
```

四向放射式版式、几何与配色一律照 `references/layout.md`；校验只读，挡住公式噪声、节点重叠和编号不对齐。

### drawio2vsdx

触发词：*drawio 转 vsdx、drawio2vsdx、批量转 vsdx、思维导图转 Visio、vsdx 形状不对、document 节点形状不对、vsdx 校验、形状保真回归、vsdx 产物过期。*

```text
把这批 .drawio 转成 Visio .vsdx，不装 Visio。
```

```text
vsdx 里某个形状不对，定位到规则表再修。
```

纯 Python 生成 OPC 包，静态校验与反向渲染抽查成对出现，形状几何回归把「改一处、坏一片」挡在交付前。

### png2julia

触发词：*复现图片、对照原图、遗留图、无源图、png 重绘、原图风格、取色、Makie 复刻、GR 风格、图不带箭头、场线太密、按原图重画、images 里的 png。*

```text
把 images/ 里没有脚本源文件的 PNG 按原图复刻成 Julia(Makie) 脚本，出 SVG 并接进正文。
```

```text
这张相平面图轨线太密又没有箭头，照原图的画法改进可读性。
```

先判原图怎么画的，再决定取数方式：线稿、散点、风格复刻、相平面四类走四条路，色值一律从原图取（`scripts/extract_colors.ps1`），不靠目测。交付前必看像素级差异，渲染成功不等于复刻成立。

### py2julia

触发词：*迁移到 Julia、python 转 julia、逐章移植、双轨仓库、julia 侧契约测试、数值基线对齐、CairoMakie 复刻。*

```text
把这本教材的 Python 章节逐章迁到 Julia，两侧结果必须对得上。
```

```text
给 julia 侧加数值基线契约测试，让 CI 每次都跑。
```

六步一迁：搭共享包 → 移植脚本 → 数值基线契约 → 视觉 QA → 更新文档引用 → 删旧实现。基线导出脚本的骨架留在 `references/contract-testing.md`，第三方依赖只出现在文档示例里，包内 `scripts/` 仍是纯标准库。跨仓库且无正文引用的孤儿模块另走一条分支：算法下沉为包 API、固定 seed 单轨基线、删除前先确认范围，详见技能内 `references/cross-repo-orphan-port.md`。

## 目录

| 分组         | Skill                                     | 一句话                                     | 设计                                     |
| :----------- | :---------------------------------------- | :----------------------------------------- | :--------------------------------------- |
| 工具         | [`skill-inspect`](#skill-inspect)         | 构建 skill 包，并为其中每个文件设门禁      | [设计](docs/design.md#skill-inspect)     |
| 工具         | [`media-merge`](#media-merge)             | 音视频拼接：先出表再问，按组最省地合并     | [设计](docs/design.md#media-merge)       |
| 工具         | [`svg2drawio`](#svg2drawio)               | SVG 转 draw.io，并修反推图的连线与版式     | [设计](docs/design.md#svg2drawio)        |
| 工具         | [`typ2drawio`](#typ2drawio)               | Typst 讲义批量生成 draw.io 思维导图        | [设计](docs/design.md#typ2drawio)        |
| 工具         | [`drawio2vsdx`](#drawio2vsdx)             | draw.io 导图保真转 Visio .vsdx             | [设计](docs/design.md#drawio2vsdx)       |
| 工具         | [`png2julia`](#png2julia)                 | 对照原图把遗留 PNG 复刻成 Makie 脚本       | [设计](docs/design.md#png2julia)         |
| 工具         | [`py2julia`](#py2julia)                   | Python 科学计算逐章迁到 Julia 并加契约测试 | [设计](docs/design.md#py2julia)          |
| 文档         | [`docs-enhance`](#docs-enhance)           | 文档核事实、按读者分层、程序化拆分重组     | [设计](docs/design.md#docs-enhance)      |
| 文档         | [`docs-summarize`](#docs-summarize)       | 长文档按章总结成 md，合并导出中文 PDF      | [设计](docs/design.md#docs-summarize)    |
| 文档         | [`docs-scrape`](#docs-scrape)             | 网页文章抓成本地存档，先探测再选通道       | [设计](docs/design.md#docs-scrape)       |
| 项目规范     | [`project-py`](#project-py)               | Python：环境、包管理、风格、ruff + ty      | [设计](docs/design.md#project-py)        |
| 项目规范     | [`project-tex`](#project-tex)             | LaTeX 数学公式：环境、括号、记号           | [设计](docs/design.md#project-tex)       |
| 项目规范     | [`project-typ`](#project-typ)             | Typst 课件：资源、版式、编译               | [设计](docs/design.md#project-typ)       |
| Scoop bucket | [`scoop-main-plus`](#scoop-main-plus)     | Main-Plus bucket 的 manifest               | [设计](docs/design.md#scoop-main-plus)   |
| Scoop bucket | [`scoop-extras-plus`](#scoop-extras-plus) | Extras-Plus bucket 的 manifest             | [设计](docs/design.md#scoop-extras-plus) |
| Scoop bucket | [`scoop-extras-cn`](#scoop-extras-cn)     | Extras-CN bucket 的 manifest               | [设计](docs/design.md#scoop-extras-cn)   |

上面每个 skill 的触发词与调用示例都在「调用 skill」。
