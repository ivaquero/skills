#!/usr/bin/env python3
"""webparse —— 从普通网页的 HTML 里尽力取出正文。

这是本包唯一「尽力而为」的部分，它不保证正文完整：没有 readability 那样的
打分模型，也不跑 JS。判据只有一条——**能定位到 `<article>` 或 `<main>` 就用它，
否则退回整页并丢掉导航、页眉、页脚、侧栏、表单**。对已知站点（X/Twitter 等）
请走各自的专用通道，不要指望这里。

整页模式有个已知残留：页脚若只是普通 `<div>`（没有 `footer` 标签、class/id 也
不带导航词），它的链接清单会被一并收进来。这类残留交给交付时口头说明，代码
里不做「砍尾巴」的猜测——砍错的代价是丢掉参考文献。

输出同样是 Doc，与 xparse 共用渲染层。
"""

import re
from html.parser import HTMLParser
from urllib.parse import urljoin

import xparse

#: 整棵子树都不要的标签。
SKIP_TAGS = frozenset(
    {
        "script",
        "style",
        "noscript",
        "svg",
        "iframe",
        "form",
        "nav",
        "footer",
        "header",
        "aside",
        "button",
        "select",
        "textarea",
        "template",
    }
)

#: 没有闭合标签的元素，遇到就返回，不能压栈。
VOID_TAGS = frozenset({"br", "img", "meta", "link", "input", "hr", "source", "wbr"})

#: 正文容器。有 `<article>` 或 `<main>` 时只留它里面的块。
CONTENT_TAGS = frozenset({"article", "main"})

#: class / id 里出现这些词的元素整棵丢掉。页脚、导航、评论区、推广位在这里被拦下。
#: 匹配的是**词**（按非字母数字切分），所以 `post-body` 不会被 `ad` 误伤。
JUNK_WORDS = frozenset(
    {
        "nav",
        "navbar",
        "navigation",
        "menu",
        "footer",
        "sidebar",
        "comment",
        "comments",
        "related",
        "share",
        "sharing",
        "social",
        "breadcrumb",
        "subscribe",
        "newsletter",
        "promo",
        "sponsor",
        "cookie",
        "banner",
        "ad",
        "ads",
        "widget",
        "pagination",
        "tags",
        "copyright",
        "outbrain",
        "taboola",
        "popup",
        "modal",
        "toolbar",
        "masthead",
    }
)

BLOCK_TAGS = {
    "p": "p",
    "h1": "h1",
    "h2": "h2",
    "h3": "h3",
    "h4": "h3",
    "li": "li",
    "blockquote": "quote",
    "pre": "code",
    "figcaption": "p",
}

BOLD_TAGS = frozenset({"strong", "b"})
ITALIC_TAGS = frozenset({"em", "i"})

#: 明显是装饰的小图。URL 里带这些词的一律不取。
DECORATIVE = ("avatar", "icon", "logo", "sprite", "emoji", "badge")

_WS = re.compile(r"[ \t\r\n\f\v]+")

#: class / id 的切分符。`post-body` 切成 `post` + `body`，`ads` 才不会被 `ad` 误伤。
_TOKENS = re.compile(r"[^a-z0-9]+")

#: `<title>` 里常见的站点后缀分隔符。
_TITLE_SEP = re.compile(r"\s+[|·•—–]\s+|\s+-\s+")


def _is_junk(attrs):
    """class / id 里有导航词就算垃圾容器。"""
    tokens = set()
    for key in ("class", "id"):
        tokens.update(t for t in _TOKENS.split((attrs.get(key) or "").lower()) if t)
    return bool(tokens & JUNK_WORDS)


def _strip_site_suffix(title):
    """`Post Title | Site Name` 这类标题取最长的一段。分不开就原样返回。"""
    parts = [part.strip() for part in _TITLE_SEP.split(title) if part.strip()]
    return max(parts, key=len) if len(parts) > 1 else title


class _Extractor(HTMLParser):
    def __init__(self, base_url):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title_tag = ""
        self.meta_title = ""
        self.blocks = []  # [(in_content, Block)]
        self.skip = 0
        self.content = 0
        self.junk = []  # 正在丢弃的容器栈，非空即整棵子树都不取
        self.stack = []
        self.open = None
        self.pending = []  # [(当前块内 run 数, img Block)]，段落收尾时按位置插入
        self.bold = 0
        self.italic = 0
        self.hrefs = []
        self.in_title = False

    # --- 块的开合 -------------------------------------------------------
    def _start_block(self, kind):
        if self.open is None:
            self.open = xparse.Block(kind)
        self.stack.append(kind)

    def _end_block(self):
        if not self.stack:
            return
        self.stack.pop()
        if self.stack or self.open is None:
            return
        block = self.open
        self.open = None
        if self.pending:
            # 段中图在 <img> 处就到了，文字要等 </p> 才收尾；按 run 位置拼回原顺序。
            pieces = []
            cursor = 0
            for pos, image in sorted(self.pending, key=lambda item: item[0]):
                head = self._finish(
                    xparse.Block(block.kind, list(block.runs[cursor:pos]))
                )
                if head is not None:
                    pieces.append((self.content > 0, head))
                pieces.append((self.content > 0, image))
                cursor = pos
            tail = self._finish(xparse.Block(block.kind, list(block.runs[cursor:])))
            if tail is not None:
                pieces.append((self.content > 0, tail))
            self.blocks.extend(pieces)
            self.pending = []
            return
        done = self._finish(block)
        if done is not None:
            self.blocks.append((self.content > 0, done))

    def _finish(self, block):
        runs = []
        for run in block.runs:
            text = _WS.sub(" ", run.text)
            if not text:
                continue
            if runs and runs[-1].signature() == run.signature():
                runs[-1].text += text
            else:
                runs.append(xparse.Run(text, run.bold, run.italic, run.href))
        if runs:
            runs[0].text = runs[0].text.lstrip()
            runs[-1].text = runs[-1].text.rstrip()
            runs = [run for run in runs if run.text]
        if not runs:
            return None
        block.runs = runs
        return block

    # --- HTMLParser 回调 ------------------------------------------------
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            self._meta(attrs)
            return
        if tag in VOID_TAGS:
            if self.skip or self.junk:
                return
            if tag == "img":
                self._image(attrs)
            elif tag == "br" and self.open is not None:
                self.open.runs.append(xparse.Run(" "))
            return
        if tag in SKIP_TAGS:
            self.skip += 1
            return
        if self.skip:
            return
        if self.junk:
            self.junk.append(tag)
            return
        if _is_junk(attrs):
            self.junk.append(tag)
            return
        if tag in CONTENT_TAGS:
            self.content += 1
            return
        if tag == "title":
            self.in_title = True
            return
        if tag in BOLD_TAGS:
            self.bold += 1
            return
        if tag in ITALIC_TAGS:
            self.italic += 1
            return
        if tag == "a":
            self.hrefs.append(urljoin(self.base_url, attrs.get("href") or ""))
            return
        if tag in BLOCK_TAGS:
            self._start_block(BLOCK_TAGS[tag])

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        if tag in SKIP_TAGS:
            self.skip = max(self.skip - 1, 0)
            return
        if self.skip:
            return
        if self.junk:
            if self.junk[-1] == tag:
                self.junk.pop()
            return
        if tag in CONTENT_TAGS:
            self.content = max(self.content - 1, 0)
            return
        if tag == "title":
            self.in_title = False
            return
        if tag in BOLD_TAGS:
            self.bold = max(self.bold - 1, 0)
            return
        if tag in ITALIC_TAGS:
            self.italic = max(self.italic - 1, 0)
            return
        if tag == "a":
            if self.hrefs:
                self.hrefs.pop()
            return
        if tag in BLOCK_TAGS:
            self._end_block()

    def _meta(self, attrs):
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        if key in {"og:title", "twitter:title"} and not self.meta_title:
            self.meta_title = _WS.sub(" ", attrs.get("content") or "").strip()

    def handle_data(self, data):
        if self.skip:
            return
        if self.in_title:
            self.title_tag += data
            return
        if self.open is None:
            return
        if not data.strip() and not self.open.runs:
            return
        self.open.runs.append(
            xparse.Run(
                data,
                bold=self.bold > 0,
                italic=self.italic > 0,
                href=self.hrefs[-1] if self.hrefs else None,
            )
        )

    def _image(self, attrs):
        src = attrs.get("src") or attrs.get("data-src") or ""
        if not src or src.startswith("data:"):
            return
        if any(word in src.lower() for word in DECORATIVE):
            return
        for attr in ("width", "height"):
            value = attrs.get(attr)
            if value and value.isdigit() and int(value) < 80:
                return
        url = urljoin(self.base_url, src)
        block = xparse.Block("img", src=url)
        if self.open is not None:
            self.pending.append((len(self.open.runs), block))
        else:
            self.blocks.append((self.content > 0, block))


def parse(markup, url):
    """HTML -> Doc。有 `<article>` / `<main>` 时只留它里面的块，否则留整页。"""
    parser = _Extractor(url)
    parser.feed(markup)
    parser.close()

    inside = [block for in_content, block in parser.blocks if in_content]
    blocks = inside or [block for _, block in parser.blocks]

    title = _pick_title(parser, blocks, inside=bool(inside))
    blocks = _drop_banner(blocks, title, inside=bool(inside))

    doc = xparse.Doc(title=title, blocks=blocks, source_url=url)
    doc.meta = [f"原文：{url}", "抓取方式：通用网页正文提取（尽力而为）"]
    return doc


def _pick_title(parser, blocks, *, inside):
    """标题优先级：内容容器里的 h1 > og/twitter 标题 > `<title>` > 任意 h1。

    顺序是踩出来的：很多博客的 `<h1>` 是站名（在 `<article>` 外面），照「第一个 h1」
    取会得到站点名而不是文章名。`<title>` 兜底时去掉 `| 站点名` 这类后缀。
    """
    heading = next(
        (block for block in blocks if block.kind == "h1" and block.plain()), None
    )
    if inside and heading is not None:
        return heading.plain()
    if parser.meta_title:
        return parser.meta_title
    if parser.title_tag.strip():
        return _strip_site_suffix(_WS.sub(" ", parser.title_tag).strip())
    if heading is not None:
        return heading.plain()
    return "untitled"


def _drop_banner(blocks, title, *, inside):
    """去掉与标题重复的 h1；整页模式下开头的站名 h1 也一并去掉。"""
    kept = [
        block for block in blocks if not (block.kind == "h1" and block.plain() == title)
    ]
    if not inside and kept and kept[0].kind == "h1" and blocks[0] is kept[0]:
        kept = kept[1:]
    return kept
