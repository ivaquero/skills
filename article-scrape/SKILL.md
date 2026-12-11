---
name: article-scrape
description: 把网页文章抓到本地，尤其 X/Twitter 这类直连被挡、正文在接口 JSON 里的站点：先探测域名通不通再选通道，图片失败改走代理并用魔数验真，产出可整目录搬走的存档（md、自包含 html、images/、metadata.json、raw.json，文件名「主题 - 标题」统一 Title Case，需要时补 A4 PDF）。触发词：爬取文章、抓取网页、保存网页、网页存档、导出文章、文章转 markdown、文章转 pdf、保存到本地、离线阅读、保存推文、X 长文、x.com 链接、正文提取、scrape article、save article。
agent_created: true
---

# 抓文章：先探测，再选通道，最后落成一份能搬走的存档

**技能类型**：混合型 —— 硬约束管「通道怎么选、图怎么验、原文怎么算忠实」，
工序管「先探测、再抓、最后把降级情况说清楚」。

抓取失败几乎都不是「网站挂了」。真实原因是三类：宿主没给抓取工具配后端、
域名被网络策略挡住、正文根本不在 HTML 里。三者处置完全不同，所以第一步永远是
**十秒探测**，而不是重试、换 UA、装无头浏览器。

## 铁律

- **先探测再抓。** `000` 是「连不上」，不是 404；策略拒绝是确定性的，重试只是把十秒拖成两分钟。
- **正文在接口里就别抓 HTML。** X 长文的正文在 `article.content.blocks`，抓 `x.com` 页面只会拿到一层空壳。
- **图片后缀取自字节，不取自 URL。** 代理会把 png 统一转成 jpeg，照 URL 命名会得到扩展名撒谎的文件。
- **逐字保留原文。** 原文笔误照抄，在报告里单独指出来；擅自校对会让引用的人拿到一份对不上的文本。
- **Markdown 与 HTML 都只放正文。** 作者、发布时间、互动数、原文地址都是页面的属性而不是文章的内容，一律不进正文 md 与 html，文末也不附「原文链接」；md 多半被拿去喂工具或模型，这些行会被当成正文读进去。元信息不丢——它们留在 `metadata.json` 的 `meta` 字段里。
- **文件按「主题 - 文章名」命名，且统一 Title Case。** 正文三件用 `render.stem()` 处理过的标题（实词首字母大写、虚词小写，只把文件系统不认的字符换成空格），最前面顶一段主题前缀（`AI - `、`Life - `）。前缀取自 `scripts/topic.py` 的封闭词表，默认按内容自动判；判不出就不加，别硬凑一个像真分类的错标签。`metadata.json` 与 `raw.json` 用固定名——它们描述的是这次抓取，不是文章。标题原文一个字都不改，它留在 `metadata.json.title` 与正文的一级标题里。
- **不伪造登录态。** 需要登录才可见的内容，说清抓不到，不要拼 Cookie。

## 步骤

入口只有一个：`scripts/scrape.py`。其余六个文件是它的内部模块——`net.py`（通道、
重试与代理）、`xparse.py`（X 长文接口解析）、`webparse.py`（通用网页提取）、
`render.py`（落 md / html / Doc、Title Case 与文件名前缀）、`topic.py`（主题词表与
自动判定）、`pdf.py`（存档补 PDF）——只被 `scrape.py`
import，不单独调用；`selfcheck.py` 也照这条边界逐模块测。

### 1 探测

```bash
python <this skill dir>/scripts/scrape.py probe https://x.com/<user>/status/<id>
```

每个目标一行，状态形如 `ok 200`、`http 403`、`unreachable (...)`。判断方式与
各通道的优先级见 `references/network.md`：核心结论是「X 的域名被挡，但解析它的
第三方接口可能通」，于是换接口而不是换工具。

探测只在心里有疑问时做；直接抓也行——`scrape.py` 在通道失败时会把失败原因打出来。

### 2 抓

```bash
python <this skill dir>/scripts/scrape.py <url>                     # 默认落到 articles/<标题 slug>，主题自动判
python <this skill dir>/scripts/scrape.py <url> --topic AI           # 指定主题前缀 -> `AI - 标题.md`
python <this skill dir>/scripts/scrape.py <url> --topic none         # 不要前缀
python <this skill dir>/scripts/scrape.py <url> --out 某个目录        # 指定输出目录
python <this skill dir>/scripts/scrape.py <url> --no-images          # 只要文字，图片保留远端 URL
python <this skill dir>/scripts/scrape.py <url> --pdf                # 顺带打一份 A4 PDF
```

**主题前缀怎么定。** 词表是 `topic.py` 里的 14 档：`AI` `Dev` `Data` `Science` `Health`
`Education` `Language` `Career` `Finance` `Business` `Culture` `Travel` `Hardware` `Life`。
你（助手）比关键词表看得准：从用户给的链接与上下文就能判断主题时，**直接 `--topic` 传**；
拿不准才留空让它自动判。前缀要一致才有用——同一批文章别一会儿 `AI`、一会儿 `人工智能`，
`--topic 人工智能` 会被归一成 `AI`，词表外的写法（`Design Patterns`）才原样保留。

自动判通道：`x.com` / `twitter.com` 走 fxtwitter，其余走通用 HTML 正文提取。
X 通道会依次试 `api.fxtwitter.com/<handle>/status/<id>`、`api.fxtwitter.com/i/status/<id>`、
`cdn.syndication.twimg.com/tweet-result`，命中即停；长文只在前两条里齐全。

产出结构与排版约定见 `references/output.md`。要点是正文三件（md、html、可选 pdf）
都叫 `<主题> - <标题>`、标题部分统一 Title Case，`metadata.json` 与 `raw.json` 用固定名；Markdown
与 HTML 都用相对路径引用图片，所以整个目录能直接搬走。

`--pdf` 依赖本机有 Chrome 或 Edge：它让浏览器按那套 `<主题> - <标题>.html` 的 CSS 再排一次，
版式与阅读版同源。没有浏览器时命令会明说「找不到 Chrome / Edge」并返回非零，
不会退化成一套丑样式。

已有的存档要补 PDF（或用户改过 md 之后重出），不要再写一次性脚本：

```bash
python <this skill dir>/scripts/scrape.py pdf <存档目录或 .md>
```

它只读 md，不重新抓：`pandoc` 解析 Markdown，套 `render.CSS` + `pdf.PRINT_CSS`，
交浏览器打印。文件名取 md 一级标题的 Title Case 形态，主题前缀先从 `metadata.json.topic`
继承、没记就沿 md 文件名里已有的那段；与 md 现名只差大小写时直接沿用 md，同一目录里
不留两种写法。传目录时要求里面**恰好一个** `.md`——多个就报错，
不替你猜哪篇是正文。

### 3 核对

命令末尾会打印五行：标题、通道、主题、`块数/词数`、`图片数`。后三项就是抓全了没有的判据：

- **主题**：形如 `AI｜自动判定：AI 12 分，次高 Dev 4 分`。写成「不加前缀」有两条原因——分数不到下限，或两档咬得太近；你知道这篇在讲什么，就带 `--topic` 重跑一次。
- **块数**：几百词的短文十几块，几千词的长文上百块。个位数说明正文没取到。
- **词数**：与块数量级一致。出现 200 词配 100 块，说明块都是空的。
- **图片数**：等于 `atomic` 块数（视频按静帧算），不等于 `media_entities` 长度。

对不上时看 `metadata.json`：`unresolved_media` 列出解析不到 URL 的 mediaId，
`images[].route` 区分 `direct` / `proxy` / `failed`。

### 4 交付

用 `present_files` 打开 `<主题> - <标题>.html`（双击可读；打了 PDF 就连同名的 `.pdf`
一起给），并说明四件事：

1. 图片里有几张是走代理拿的——那是缩略图，不一定是原图；
2. 有没有 `unresolved_media`；
3. 原文有没有明显笔误（指出位置，不改写）；
4. 主题前缀是哪档、怎么来的（自动判定还是你指定）——前缀是文件名的一部分，
   事后改它等于改文件名，交付时说清比事后发现整齐度被打破好。

## 通道判定

| 输入                                 | 通道      | 正文来源                 |
| :----------------------------------- | :-------- | :----------------------- |
| `x.com/…/status/<id>` 且带 `article` | fxtwitter | `article.content.blocks` |
| `x.com/…/status/<id>` 无 `article`   | fxtwitter | `tweet.text` 单段        |
| 其他站点有 `<article>` / `<main>`    | 通用提取  | 只取该容器内的块         |
| 其他站点两者都没有                   | 通用提取  | 整页，丢掉导航与垃圾容器 |
| 需要登录 / 纯 JS 渲染                | 抓不到    | 说清原因，不要硬试       |

通用提取是**尽力而为**：不做 readability 打分、不跑 JS。没有 `<article>` / `<main>`
的站点按整页收，`nav` / `footer` / `header` / `aside` 以及 class 带 `share`、
`sidebar`、`promo`、`comment` 之类词的容器会被整棵丢掉；但页脚如果只是个普通
`<div>`，它的链接清单会留在文末——这种情况在报告里说明一句，别让用户以为抓错了。

## 踩坑点

真实踩过的，一条一句；结构细节与复现见 `references/x-article.md`。

- **`entityMap` 的键是条目自带的 `key` 字段，不是数组下标。** 按下标取，图片会静默消失或错位，代码不报错。`assets/sample-x.json` 就是照这个陷阱造的夹具，自检里有一条专门盯它。
- **标题自带 Bold。** 照抄 `inlineStyleRanges` 会得到 `## **标题**`，映射到标题时必须清掉。
- **封面常常不在 `media_entities` 里。** `cover_media.media_id` 查不到时，要退到 `cover_media.media_info.original_img_url`，否则封面永久丢失。
- **视频/GIF 的静帧藏在 `preview_image` 里。** 它没有 `media_id`（只有 base64 `id`），`atomic` 里的数字 `mediaId` 对不上；先回退到 `media_info.preview_image.original_img_url`，再按出现顺序分配并跳过封面。拿到的是静帧，报告里要说清是视频而非原图。
- **长推文本身没有正文。** `text` 只是一条 `x.com/i/article/<id>` 链接，必须跟到 `article`。
- **抓取工具可能整个不可用。** 宿主返回 `local fallback disabled` 时换本包的 HTTP 通道，不要反复重试同一个工具。
- **图片代理返回的是缩略图。** `w=1600` 是上限不是承诺；小于 1 KB 的响应当错误页处理。
- **`atomic` 块可能挂多个媒体。** 只取第一个会漏图，逐个解析并保留顺序。
- **列表项之间不插空行，列表之后必须空行。** 前者会让 Markdown 渲染成 N 个独立列表；后者漏了，紧跟列表的那张图会被当成最后一个 `li` 的续行，整张图缩进进列表里。
- **多行引用块要逐行加 `>`。** 提示词模板整块靠 shift+enter 分行，只给首行加 `>`，引用在第一行就断了；HTML 里裸换行会被折叠成空格，得落成 `<br>`。
- **博客的 `<h1>` 常常是站名。** 照「第一个 h1」取标题，会得到站点名；优先用 `og:title` / `twitter:title`，退到 `<title>` 时去掉 `| 站点名` 后缀。
- **页脚是普通 `<div>` 时删不掉。** class/id 里没有导航词就没法识别，文末会留一串归档链接。不做「砍尾巴」的猜测——砍错的代价是丢掉参考文献。
- **抓取时打 PDF 别从 md 转。** pandoc 会把独占一段的图片包成 `figure` + `figcaption`，alt 是「配图」，印出来每张图下面挂一个「配图」；硬换行、相对路径也得再补一遍。直接从 Doc 渲染 HTML 再打印，html 与 pdf 出自同一个函数。只有**已有存档补 PDF** 才读 md（那时 Doc 已经没了），`pdf` 子命令顺手把图注与下面两条清掉。
- **旧存档的 md 里可能有 `**加粗 **`。** 收尾星号前多一个空格，CommonMark 就判它不成立，星号原样印进 PDF。`pdf` 子命令在送 pandoc 前把首尾空白挪到标记外面；这改的是标记位置，不动文字。
- **Chrome 不认相对的输出路径。** 默认输出目录 `articles/<slug>` 是相对的，直接把 `--print-to-pdf=articles/...` 交给浏览器会报「系统找不到指定的路径」；`_print()` 先 `.resolve()`。
- **md 里没有封面。** 已有存档补 PDF 时，封面只存在于 `metadata.json` 的 `cover` 字段，要插回一级标题之后，否则比 `--pdf` 出的那份少一张图。
- **Chrome 的页眉页脚比没有更难看。** 默认印「标题 + 日期 + URL」，必须带 `--no-pdf-header-footer`。顺带：无头实例要给独立 `--user-data-dir`，否则会和本机正在跑的 Chrome 抢 profile。
- **PDF 里没有页码，是有意的。** Chrome 的 CSS 打印不支持 `@page` 计数器，要页码就得换 WeasyPrint/Typst，版式会跟着变——不值得。
- **标题当文件名要过两关：大小写与文件系统。** 大小写走 `render.title_case()`——**不能用 `str.title()`**，它会把 `iPhone` 写成 `Iphone`、`AI` 写成 `Ai`、`don't` 写成 `Don'T`；`title_case()` 只动每个词的首字母，词内的大写写法（iPhone / OpenAI / macOS）、全大写缩写（AI、HTML）与整篇大写的标题一律原样保留。文件系统那关只换掉 `<>:"/\|?*`，保留空格与标点；另修两处 Windows 硬规矩：结尾不能是句点或空格，不能叫 `CON`/`NUL`/`COM1` 这类保留名。
- **虚词表要短。** 只压小写冠词、并列连词和 `of`/`in`/`to` 这类短介词；`up`/`over`/`off`/`after` 常当动词小品词用（`Cut Off`、`Hands Up`），进来就会写出 `cut off`。连字符复合词的第一段也照常大写：`Over-Engineered`，不是 `over-Engineered`。
- **主题前缀宁缺毋滥。** `topic.pick()` 要求最高分 ≥ 4 且比次高多 2 分，否则返回空串：少一个前缀只是朴素，错一个前缀以后按主题筛就筛不动了。关键词只吃标题 / 小标题 / 正文三路文本，`market`、`model` 这种满屏都能撞见的泛词刻意不收。
- **换主题重跑会留下两套文件。** 前缀是文件名的一部分，改完重跑（哪怕带 `--force`）写的是**新名字**，旧那三件不会被覆盖——先删掉旧名，或直接改名（md/html/pdf 三件 + `metadata.json.topic` 一起改，别只动一处）。
- **目录名不吃前缀。** 默认输出目录仍是 `articles/<标题 slug>`（小写连字符），前缀只进文件名。想按主题分堆是自己另建 `articles/AI/` 再指 `--out`，不是指望 slug。

## 自检

```bash
python <this skill dir>/scripts/selfcheck.py
```

全程离线，九类检查：包内一致性（frontmatter 与目录名、references 指针）、
夹具往返（`assets/sample-x.json` 解析 + 渲染 + 落盘，断言结构而不是文本长相）、
结构陷阱（`entityMap` 的 key 与下标不一致时图片仍要对得上）、命名（Title Case 的虚词表、
连字符复合词首段、整篇大写的标题、标题里的非法字符、结尾句点、保留设备名）、
主题前缀（`scripts/topic.py` 的词表与别名归一、三路文本加权、判不出返回空串、
`--topic` 与自动判定的优先级）、PDF（打印样式与缺浏览器时的报错路径，不真打文件）、
已有 md 出 PDF（强调收紧、引用块硬换行、标题取名、前缀继承、缺 pandoc / 多份 md 的报错）、
通用网页提取（`article` 容器优先、标题不被站名顶掉、导航与页脚不进正文）、
卫生（无本机绝对路径、无空目录）。退出码 0 为通过。
