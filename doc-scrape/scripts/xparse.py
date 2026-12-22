#!/usr/bin/env python3
"""xparse —— 把推文 JSON 解析成与渲染无关的文档模型。

模型只有三样东西：Doc、Block、Run。Markdown 与 HTML 都从它渲染，
于是「哪张图对应哪段、哪几个字加粗、链接落在哪几个字符上」只在这里判一次。

输入接受两种形态：fxtwitter 的 `{"code":…,"tweet":{…}}` 包装，以及裸 tweet 对象
（syndication 接口直接返回后者）。长文的正文在 `tweet.article.content` 里，
是 Draft.js 的 blocks + entityMap 结构。
"""

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

#: Draft.js 块类型 -> 文档模型的块类型。未列出的按段落处理。
BLOCK_KINDS = {
    "header-one": "h1",
    "header-two": "h2",
    "header-three": "h3",
    "unordered-list-item": "li",
    "ordered-list-item": "li",
    "blockquote": "quote",
    "code-block": "code",
}

HEADINGS = frozenset({"h1", "h2", "h3"})


class Run:
    """一段同格式文字。字符级合并后的产物，不是原始 JSON 的一段。"""

    __slots__ = ("bold", "href", "italic", "text")

    def __init__(self, text, bold=False, italic=False, href=None):
        self.text = text
        self.bold = bold
        self.italic = italic
        self.href = href

    def signature(self):
        return (self.bold, self.italic, self.href)

    def __repr__(self):
        return f"Run({self.text!r}, bold={self.bold}, italic={self.italic}, href={self.href!r})"


class Block:
    """一个块。`src` 只对图片有意义，`note` 记录解析失败的原因。"""

    __slots__ = ("kind", "note", "runs", "src")

    def __init__(self, kind, runs=None, src=None, note=None):
        self.kind = kind
        self.runs = runs or []
        self.src = src
        self.note = note

    def plain(self):
        return "".join(run.text for run in self.runs).strip()

    def __repr__(self):
        return f"Block({self.kind!r}, {self.plain()[:30]!r})"


class Doc:
    """一篇抓下来的文章。"""

    def __init__(
        self, title, blocks=None, meta=None, cover=None, source_url="", author=""
    ):
        self.title = title
        self.blocks = blocks or []
        self.meta = meta or []
        self.cover = cover
        self.source_url = source_url
        self.author = author
        self.unresolved_media = []

    @property
    def words(self):
        return sum(len(block.plain().split()) for block in self.blocks)

    @property
    def images(self):
        return [block for block in self.blocks if block.kind == "img"]

    def __repr__(self):
        return (
            f"Doc({self.title!r}, blocks={len(self.blocks)}, images={len(self.images)})"
        )


def unwrap(payload):
    """剥掉 fxtwitter 的包装层；裸 tweet 对象原样返回。"""
    if isinstance(payload, dict) and isinstance(payload.get("tweet"), dict):
        return payload["tweet"]
    return payload


def entity_map(raw):
    """entityMap -> {key: value}。

    **这是全包最容易错的一处**：`entityMap` 在接口里是数组，但块里的
    `entityRanges[].key` 指向的是条目自带的 `key` 字段，不是数组下标。
    按下标取，图片会整片丢失或错位，而代码看起来毫无问题。
    """
    out = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            out[str(key)] = value
        return out
    for item in raw or []:
        if isinstance(item, dict) and item.get("key") is not None:
            out[str(item["key"])] = item.get("value") or {}
    return out


def _media_url(item):
    """静态图取 original_img_url；GIF/视频退回 preview_image 的静帧。"""
    info = (item.get("media_info") or {}) if isinstance(item, dict) else {}
    return info.get("original_img_url") or (
        (info.get("preview_image") or {}).get("original_img_url")
    )


def media_index(raw):
    """media_entities -> {media_id 或 base64 id: 图片 URL}。

    视频条目只有 base64 `id`，没有数字 `media_id`，两种键都收。
    """
    out = {}
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        url = _media_url(item)
        if not url:
            continue
        for key in (item.get("media_id"), item.get("id")):
            if key:
                out[str(key)] = url
    return out


def media_sequence(raw):
    """按 media_entities 顺序取图 URL，供按 mediaId 匹配不上时回退。"""
    urls = []
    for item in raw or []:
        url = _media_url(item)
        if url:
            urls.append(url)
    return urls


def _utf16_units(text):
    """Draft.js 的 offset/length 按 UTF-16 code unit 计，返回 unit -> 码点下标。

    emoji 等增补平面字符占 2 个 unit、只有 1 个 Python 码点；两个 unit 都映射到
    同一个码点，落在其一上的区间就会覆盖整个字符，不会切出半个字符。
    """
    units = []
    for idx, char in enumerate(text):
        units.extend([idx] * (2 if ord(char) > 0xFFFF else 1))
    return units


def _span(item, units):
    """把 Draft.js 的 (offset, length) 夹进文本内，返回 Python 码点区间。"""
    start_unit = max(int(item.get("offset") or 0), 0)
    length = max(int(item.get("length") or 0), 0)
    if not units or start_unit >= len(units) or length == 0:
        return 0, 0
    start = units[start_unit]
    stop = units[min(start_unit + length, len(units)) - 1] + 1
    return start, stop


def build_runs(text, styles, ranges, entities):
    """把字符级的样式与链接摊平，再合并成连续同格式的 Run 序列。"""
    units = _utf16_units(text)
    size = len(text)
    bold = [False] * size
    italic = [False] * size
    href = [None] * size

    for item in styles or []:
        start, stop = _span(item, units)
        style = item.get("style")
        for idx in range(start, stop):
            if style == "Bold":
                bold[idx] = True
            elif style == "Italic":
                italic[idx] = True

    for item in ranges or []:
        value = entities.get(str(item.get("key")))
        if not value or value.get("type") != "LINK":
            continue
        url = (value.get("data") or {}).get("url")
        if not url:
            continue
        start, stop = _span(item, units)
        for idx in range(start, stop):
            href[idx] = url

    runs = []
    for idx, char in enumerate(text):
        flags = (bold[idx], italic[idx], href[idx])
        if runs and runs[-1].signature() == flags:
            runs[-1].text += char
        else:
            runs.append(Run(char, bold[idx], italic[idx], href[idx]))
    return [run for run in runs if run.text]


def _media_id(value):
    for item in (value.get("data") or {}).get("mediaItems") or []:
        media_id = item.get("mediaId")
        if media_id:
            return str(media_id)
    return None


def _markdown_block(value):
    """atomic 里的 MARKDOWN 实体（提示词模板、代码块）-> code 块。

    X 把这类内容挂成实体而不是 code-block 文本，外层常带一层 ``` 围栏；
    渲染端会再包一次围栏，所以先剥掉。无内容返回 None。
    """
    markdown = ((value.get("data") or {}).get("markdown") or "").replace("\r\n", "\n")
    lines = markdown.strip("\n").splitlines()
    if lines and lines[0].lstrip().startswith("```"):
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
    text = "\n".join(lines)
    if not text.strip():
        return None
    return Block("code", [Run(text)])


def _atomic_blocks(item, entities, media, doc, sequence=None, used=None):
    """一个 atomic 块可能引用多个媒体；解析不到的记进 doc.unresolved_media。

    视频条目的 mediaId（数字 snowflake）与 media_entities 的 base64 id 对不上，
    此时按出现顺序取用过的 URL 之外的下一个。sequence/used 由 parse 传入，
    跨块共享，避免同一张图被分配两次。
    """
    out = []
    sequence = sequence if sequence is not None else []
    used = used if used is not None else set()
    for ref in item.get("entityRanges") or []:
        value = entities.get(str(ref.get("key")))
        if not value:
            continue
        if value.get("type") == "MARKDOWN":
            block = _markdown_block(value)
            if block:
                out.append(block)
            continue
        if value.get("type") != "MEDIA":
            continue
        media_id = _media_id(value)
        url = media.get(media_id or "")
        if not url:
            while sequence and sequence[0] in used:
                sequence.pop(0)
            if sequence:
                url = sequence.pop(0)
        if url:
            used.add(url)
            out.append(Block("img", src=url))
            continue
        doc.unresolved_media.append(media_id or "<无 mediaId>")
        out.append(
            Block("img", note=f"mediaId {media_id} 在 media_entities 里没有 URL")
        )
    return out


def _date(tweet):
    """优先解析 created_at；退到 epoch 时间戳。都拿不到就留空。"""
    raw = tweet.get("created_at")
    if isinstance(raw, str) and raw:
        try:
            return parsedate_to_datetime(raw).date().isoformat()
        except TypeError:
            pass
        except ValueError:
            pass
    stamp = tweet.get("created_timestamp")
    if isinstance(stamp, (int, float)):
        return datetime.fromtimestamp(stamp, tz=UTC).date().isoformat()
    return ""


def _meta_lines(tweet):
    author = tweet.get("author") or {}
    name = (author.get("name") or "").strip()
    handle = (author.get("screen_name") or "").strip()
    lines = []
    if name and handle:
        lines.append(f"作者：{name}（@{handle}）")
    elif name or handle:
        lines.append(f"作者：{name or handle}")
    stamp = _date(tweet)
    if stamp:
        lines.append(f"发布：{stamp}")
    if tweet.get("url"):
        lines.append(f"原文：{tweet['url']}")
    metrics = []
    for key, label in (("views", "浏览"), ("likes", "赞"), ("bookmarks", "收藏")):
        if isinstance(tweet.get(key), int):
            metrics.append(f"{tweet[key]:,} {label}")
    if metrics:
        lines.append("互动：" + " / ".join(metrics))
    return lines


def _fallback_title(tweet, blocks):
    for item in blocks:
        text = (item.get("text") or "").strip()
        if text and item.get("type") != "atomic":
            return text[:60]
    text = (tweet.get("text") or "").strip()
    return text.splitlines()[0][:60] if text else "untitled"


def parse(payload):
    """推文 JSON -> Doc。没有 article 时退化成一条普通推文。"""
    tweet = unwrap(payload)
    article = tweet.get("article") or {}
    content = article.get("content") or {}
    raw_blocks = content.get("blocks") or []
    entities = entity_map(content.get("entityMap") or [])
    media_items = article.get("media_entities") or []
    media = media_index(media_items)
    sequence = media_sequence(media_items)
    used = set()

    doc = Doc(
        title=(article.get("title") or "").strip()
        or _fallback_title(tweet, raw_blocks),
        meta=_meta_lines(tweet),
        source_url=tweet.get("url") or "",
        author=(tweet.get("author") or {}).get("name") or "",
    )

    cover_media = article.get("cover_media") or {}
    doc.cover = media.get(str(cover_media.get("media_id"))) or (
        cover_media.get("media_info") or {}
    ).get("original_img_url")
    # 封面可能也在 media_entities 里，别让它被正文的按序回退取走。
    if doc.cover:
        used.add(doc.cover)

    for item in raw_blocks:
        kind = item.get("type")
        if kind == "atomic":
            doc.blocks.extend(
                _atomic_blocks(item, entities, media, doc, sequence, used)
            )
            continue
        text = item.get("text") or ""
        if not text.strip():
            continue
        mapped = BLOCK_KINDS.get(kind, "p")
        runs = build_runs(
            text,
            item.get("inlineStyleRanges"),
            item.get("entityRanges"),
            entities,
        )
        if mapped in HEADINGS:
            # 源文给每个标题也挂了 Bold，照抄会渲染成 `## **标题**`。
            for run in runs:
                run.bold = False
                run.italic = False
        doc.blocks.append(Block(mapped, runs))

    if not doc.blocks:
        text = (tweet.get("text") or "").strip()
        if text:
            doc.blocks.append(Block("p", [Run(text)]))
    return doc
