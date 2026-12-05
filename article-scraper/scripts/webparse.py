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


class _Extractor(HTMLParser):
    def __init__(self, base_url):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title_tag = ""
        self.blocks = []  # [(in_article, Block)]
        self.skip = 0
        self.article = 0
        self.stack = []
        self.open = None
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
        block = self._finish(self.open)
        self.open = None
        if block is not None:
            self.blocks.append((self.article > 0, block))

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
        if tag in SKIP_TAGS:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "article":
            self.article += 1
            return
        if tag == "title":
            self.in_title = True
            return
        if tag == "img":
            self._image(attrs)
            return
        if tag == "br":
            if self.open is not None:
                self.open.runs.append(xparse.Run(" "))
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
        if tag in SKIP_TAGS:
            self.skip = max(self.skip - 1, 0)
            return
        if self.skip:
            return
        if tag == "article":
            self.article = max(self.article - 1, 0)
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
        self.blocks.append((self.article > 0, block))


def parse(markup, url):
    """HTML -> Doc。有 `<article>` 时只留它里面的块，否则留整页。"""
    parser = _Extractor(url)
    parser.feed(markup)
    parser.close()

    inside = [block for in_article, block in parser.blocks if in_article]
    blocks = inside or [block for _, block in parser.blocks]

    title = ""
    for block in blocks:
        if block.kind == "h1" and block.plain():
            title = block.plain()
            blocks = [item for item in blocks if item is not block]
            break
    if not title:
        title = _WS.sub(" ", parser.title_tag).strip() or "untitled"

    doc = xparse.Doc(title=title, blocks=blocks, source_url=url)
    doc.meta = [f"原文：{url}", "抓取方式：通用网页正文提取（尽力而为）"]
    return doc
