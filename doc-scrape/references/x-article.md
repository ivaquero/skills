# X 推文与长文：JSON 结构

一条 X 帖子的正文有三种形态，解析前先认清是哪一种，否则会对着空字符串调试半天：

| 形态            | 判据                                   | 正文在哪                               |
| :-------------- | :------------------------------------- | :------------------------------------- |
| 长文（Article） | `tweet.article` 存在                   | `article.content.blocks`               |
| 带链接的短推文  | `text` 里是一条 `x.com/i/article/<id>` | 短推文本身没有正文，必须跟到 `article` |
| 纯文字推文      | 只有 `text`                            | 整条 `text` 就是正文                   |

第三种不要漏：`article` 缺席时，把 `text` 当作唯一段落，产物仍然可用。

## 顶层字段

```text
tweet.url             原帖地址
tweet.text            推文文本（长文形态下通常只是一个链接）
tweet.author.name / screen_name / url
tweet.created_at      "Wed Dec 02 07:19:48 +0000 2026"（RFC 822，可直接 parsedate）
tweet.created_timestamp  同上的 epoch 秒，作为退路
tweet.views / likes / retweets / bookmarks / replies / quotes
tweet.article         长文对象，见下
```

`created_at` 用 `email.utils.parsedate_to_datetime` 解析，比手写格式串稳；
时区带 `+0000`，取 `.date()` 就是发布日期。

## article 对象

```text
article.title           文章标题
article.cover_media     封面（media_id + media_info.original_img_url）
article.content.blocks  Draft.js 块数组，正文
article.content.entityMap  实体表（链接、图片）
article.media_entities  媒体表（media_id -> original_img_url）
```

## blocks 的块类型

| `type`                        | 含义                       | 映射        |
| :---------------------------- | :------------------------- | :---------- |
| `unstyled`                    | 普通段落                   | `p`         |
| `header-two`                  | 二级标题（长文的主力标题） | `h2`        |
| `header-one` / `header-three` | 少见                       | `h1` / `h3` |
| `unordered-list-item`         | 无序列表项                 | `li`        |
| `ordered-list-item`           | 有序列表项                 | `li`        |
| `blockquote`                  | 引用                       | `quote`     |
| `code-block`                  | 代码块                     | `code`      |
| `atomic`                      | 占位块，实体指向一张图     | `img`       |

每个块都带 `text`、`inlineStyleRanges`、`entityRanges`。`text` 为空白串的块
（除 `atomic` 外）直接跳过。

## 两个最容易错的地方

### 一、`entityMap` 的键是 `key` 字段，不是数组下标

接口把 `entityMap` 给成数组，但块里的 `entityRanges[].key` 指向的是**条目自带的
`key` 字段**。两者经常不一致——真实数据里 18 个图片块的 key 是
`0,2,3,4,5,6,7,8,9,10,13,14,15,16,17,18,19,20`，而数组里 `key=0` 的条目排在第 15 位。

按下标取会得到什么：一个 `LINK` 实体被当成图片（于是这张图静默消失），或者图片
整体错位。**代码不会报错，产物只是少几张图。**

正确做法是先建 `{key: value}` 字典，再用 `str(ref["key"])` 查：

```python
entities = {str(item["key"]): item["value"] for item in entity_map}
value = entities.get(str(ref["key"]))
```

`assets/sample-x.json` 就是照这个陷阱造的：数组第 0 位是 `key="3"` 的链接，
图片块引用的是 `key=0`。自检里有一条专门盯它。

### 二、标题自带 Bold，别照抄

`header-two` 的 `inlineStyleRanges` 里通常有一条覆盖全长的 `Bold`。直接转
Markdown 会得到 `## **标题**`——渲染出来是粗体加粗标题，而且目录里全是星号。
映射到标题时把 `bold` / `italic` 清掉。

## 行内样式与链接

- `inlineStyleRanges` 只有 `Bold` 与 `Italic` 两种（长文里没有 `Code`）。
- `entityRanges` 里 `LINK` 类型带 `data.url`，`offset` / `length` 是 **UTF-16 code unit**
  （不是 Python 码点）。emoji 占 2 个 unit、只有 1 个码点，直接切片会错位；
  解析时先经 `xparse._utf16_units()` 换成码点下标再套区间。
- 两个区间都可能越界，取交集再写。
- 合并策略：逐字符记下 `(bold, italic, href)`，相邻同签名的合并成一个 run。
  先合并再套标记，否则会产出 `**a****b**` 这种碎片。

## 媒体

- `atomic` 块的 `entityRanges[0].key` 指向一个 `MEDIA` 实体，
  `data.mediaItems[0].mediaId` 才是 `media_entities` 的键。一个块可能挂多个媒体。
- `media_entities[i].media_info.original_img_url` 是原图地址。
- **视频/GIF 没有 `media_id`，只有 base64 `id`，静帧也不在顶层。** 这类条目的
  `media_info.__typename` 是视频，图在 `media_info.preview_image.original_img_url`，
  而 `atomic` 实体里的 `mediaId` 是数字 snowflake，与 base64 id 对不上。解析器要
  先把顶层 `original_img_url` 回退到 `preview_image`，再按 `media_entities` 出现顺序
  分配（跳过已被 ID 命中或已当封面用掉的 URL）。拿到的是静帧，不是视频本身。
- **封面常常不在 `media_entities` 里。** `cover_media.media_id` 在表中查不到时，
  退到 `cover_media.media_info.original_img_url`——只查表会让封面永久丢失。
  封面若也在表里，要先标记已用，免得被正文的按序回退取走。
- 查不到 URL 的媒体不要静默丢：记进 `unresolved_media`，在报告里说清有几个。

## 自检口径

解析完至少核这四项，任何一项对不上都说明结构理解错了：

1. 标题非空，且不等于 URL；
2. 块数接近原文段落数（几十到一百多）；
3. 图片数等于 `atomic` 块数（不是等于 `media_entities` 长度）；
4. 词数与块内文字量同量级（几千词的长文不该算出 200 词）。
