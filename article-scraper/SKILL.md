---
name: article-scraper
description: 把网页文章抓到本地时使用，尤其适用于 X/Twitter 长文与推文这类直连被挡、正文藏在接口 JSON 里的站点。先探测哪些域名通、哪些不通，再选通道：X 走 fxtwitter 解析接口拿完整 Draft.js 正文，普通网页取 HTML 做正文提取；图片直连失败时自动改走图片代理，并用魔数确认拿到的真是图片。产物是一个可整目录搬走的存档：article.md、自包含 article.html、images/、metadata.json 与原始 raw.json。触发词：爬取文章、抓取文章、抓取网页、保存网页、网页存档、导出文章、文章转 markdown、保存到本地、离线阅读、下载推文、保存推文、X 长文、twitter 推文、x.com 链接、正文提取、网页转 html、scrape article、save article、download tweet、web archive。
agent_created: true
---

# 抓文章：先探测，再选通道，最后落成四件东西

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
- **不伪造登录态。** 需要登录才可见的内容，说清抓不到，不要拼 Cookie。

## 步骤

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
python <this skill dir>/scripts/scrape.py <url>                     # 默认落到 articles/<标题 slug>
python <this skill dir>/scripts/scrape.py <url> --out 某个目录        # 指定输出目录
python <this skill dir>/scripts/scrape.py <url> --no-images          # 只要文字，图片保留远端 URL
```

自动判通道：`x.com` / `twitter.com` 走 fxtwitter，其余走通用 HTML 正文提取。
X 通道会依次试 `api.fxtwitter.com/<handle>/status/<id>`、`api.fxtwitter.com/i/status/<id>`、
`cdn.syndication.twimg.com/tweet-result`，命中即停；长文只在前两条里齐全。

产出结构与排版约定见 `references/output.md`。要点是四件东西 + `images/`，
Markdown 与 HTML 都用相对路径引用图片，所以整个目录能直接搬走。

### 3 核对

命令末尾会打印四行：标题、通道、`块数/词数`、`图片数`。这三项就是抓全了没有的判据：

- **块数**：几百词的短文十几块，几千词的长文上百块。个位数说明正文没取到。
- **词数**：与块数量级一致。出现 200 词配 100 块，说明块都是空的。
- **图片数**：等于 `atomic` 块数，不等于 `media_entities` 长度。

对不上时看 `metadata.json`：`unresolved_media` 列出解析不到 URL 的 mediaId，
`images[].route` 区分 `direct` / `proxy` / `failed`。

### 4 交付

用 `present_files` 打开 `article.html`（双击可读），并说明三件事：

1. 图片里有几张是走代理拿的——那是缩略图，不一定是原图；
2. 有没有 `unresolved_media`；
3. 原文有没有明显笔误（指出位置，不改写）。

## 通道判定

| 输入 | 通道 | 正文来源 |
| :--- | :--- | :--- |
| `x.com/…/status/<id>` 且带 `article` | fxtwitter | `article.content.blocks` |
| `x.com/…/status/<id>` 无 `article` | fxtwitter | `tweet.text` 单段 |
| 其他站点有 `<article>` / `<main>` | 通用提取 | 只取该容器内的块 |
| 其他站点两者都没有 | 通用提取 | 整页，丢掉导航与垃圾容器 |
| 需要登录 / 纯 JS 渲染 | 抓不到 | 说清原因，不要硬试 |

通用提取是**尽力而为**：不做 readability 打分、不跑 JS。没有 `<article>` / `<main>`
的站点按整页收，`nav` / `footer` / `header` / `aside` 以及 class 带 `share`、
`sidebar`、`promo`、`comment` 之类词的容器会被整棵丢掉；但页脚如果只是个普通
`<div>`，它的链接清单会留在文末——这种情况在报告里说明一句，别让用户以为抓错了。

## 踩坑点

真实踩过的，一条一句；结构细节与复现见 `references/x-article.md`。

- **`entityMap` 的键是条目自带的 `key` 字段，不是数组下标。** 按下标取，图片会静默消失或错位，代码不报错。`assets/sample-x.json` 就是照这个陷阱造的夹具，自检里有一条专门盯它。
- **标题自带 Bold。** 照抄 `inlineStyleRanges` 会得到 `## **标题**`，映射到标题时必须清掉。
- **封面常常不在 `media_entities` 里。** `cover_media.media_id` 查不到时，要退到 `cover_media.media_info.original_img_url`，否则封面永久丢失。
- **长推文本身没有正文。** `text` 只是一条 `x.com/i/article/<id>` 链接，必须跟到 `article`。
- **抓取工具可能整个不可用。** 宿主返回 `local fallback disabled` 时换本包的 HTTP 通道，不要反复重试同一个工具。
- **图片代理返回的是缩略图。** `w=1600` 是上限不是承诺；小于 1 KB 的响应当错误页处理。
- **`atomic` 块可能挂多个媒体。** 只取第一个会漏图，逐个解析并保留顺序。
- **列表项之间不能插空行。** 否则 Markdown 渲染成 N 个独立列表。
- **博客的 `<h1>` 常常是站名。** 照「第一个 h1」取标题，会得到站点名；优先用 `og:title` / `twitter:title`，退到 `<title>` 时去掉 `| 站点名` 后缀。
- **页脚是普通 `<div>` 时删不掉。** class/id 里没有导航词就没法识别，文末会留一串归档链接。不做「砍尾巴」的猜测——砍错的代价是丢掉参考文献。

## 自检

```bash
python <this skill dir>/scripts/selfcheck.py
```

全程离线，四类检查：包内一致性（frontmatter 与目录名、references 指针）、
夹具往返（`assets/sample-x.json` 解析 + 渲染 + 落盘，断言结构而不是文本长相）、
结构陷阱（`entityMap` 的 key 与下标不一致时图片仍要对得上）、卫生（无本机绝对路径、
无空目录）。退出码 0 为通过。
