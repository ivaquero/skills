#!/usr/bin/env python3
"""render —— 文档模型渲染成 Markdown 与自包含 HTML，并落盘成一个目录。

两件事在这里定死：**Markdown 要能直接读**（标题不带冗余加粗、列表连续、
图片用相对路径），**HTML 要能单独打开**（样式内联、无脚本、无外链字体）。
"""

import html
import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

#: 文档模型 -> Markdown 标题级别。正文标题从二级起，一级留给文章标题。
HEADING_MD = {"h1": "##", "h2": "##", "h3": "###"}

#: HTML 标签名，与上面同源。
HEADING_HTML = {"h1": "h2", "h2": "h2", "h3": "h3"}

CSS = """
  :root { --bg:#ffffff; --fg:#1a1a1a; --muted:#6b6b6b; --line:#e6e6e6; --accent:#0b63c5; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#16181c; --fg:#e6e6e6; --muted:#9aa0a6; --line:#2c3037; --accent:#6aa9ff; }
  }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--fg);
    font:17px/1.75 "Georgia","Songti SC","Source Han Serif SC",serif; }
  .wrap { max-width:720px; margin:0 auto; padding:56px 22px 96px; }
  h1 { font-size:34px; line-height:1.25; letter-spacing:-.01em; margin:0 0 20px;
    font-family:"Segoe UI","PingFang SC",system-ui,sans-serif; }
  h2 { font-size:22px; margin:2.2em 0 .7em; letter-spacing:-.005em;
    font-family:"Segoe UI","PingFang SC",system-ui,sans-serif; }
  h3 { font-size:18px; margin:1.8em 0 .6em;
    font-family:"Segoe UI","PingFang SC",system-ui,sans-serif; }
  p { margin:0 0 1.15em; }
  ul { margin:0 0 1.15em; padding-left:1.3em; }
  li { margin:.4em 0; }
  a { color:var(--accent); text-decoration:none; border-bottom:1px solid transparent; }
  a:hover { border-bottom-color:var(--accent); }
  figure { margin:1.8em 0; }
  img { width:100%; height:auto; display:block; border-radius:8px; border:1px solid var(--line); }
  pre { overflow-x:auto; padding:14px 16px; border-radius:8px; background:var(--line);
    font:14px/1.6 "Cascadia Code",Consolas,monospace; }
  blockquote { margin:1.4em 0; padding-left:1em; border-left:3px solid var(--line);
    color:var(--muted); }
  .meta { color:var(--muted); font-size:14px; line-height:1.9; margin-bottom:26px;
    font-family:"Segoe UI","PingFang SC",system-ui,sans-serif; }
  .meta b { color:var(--fg); font-weight:600; }
  hr { border:0; border-top:1px solid var(--line); margin:2.4em 0; }
  footer { color:var(--muted); font-size:13px; }
"""


@dataclass
class Assets:
    """图片与封面在磁盘上的落点。

    `images` 的键是块下标，值是写进文档的路径——本地相对路径（`images/01.jpg`）
    或远端 URL（`--no-images` 时）。渲染层不关心图片从哪来，也不联网。
    """

    images: dict = field(default_factory=dict)
    cover: str | None = None
    manifest: list = field(default_factory=list)


def slug(title, fallback="article", limit=60):
    """标题 -> 目录名。保留中英文与数字，其余折成连字符。"""
    text = unicodedata.normalize("NFKC", title or "").strip().lower()
    text = re.sub(r"[^\w]+", "-", text).strip("-_")
    text = re.sub(r"-{2,}", "-", text)[:limit].strip("-_")
    return text or fallback


def _wrap(text, run):
    """把行内标记加在正文两侧，空白留在标记外面。

    直接写 `**{text}**` 会在文本带尾随空格时产出 `**加粗 **`，Markdown 不认，
    星号原样露出来。
    """
    if not text.strip():
        return text
    lead = text[: len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()) :]
    core = text.strip()
    if run.bold:
        core = f"**{core}**"
    if run.italic:
        core = f"*{core}*"
    if run.href:
        core = f"[{core}]({run.href})"
    return f"{lead}{core}{trail}"


def _inline_md(runs):
    return "".join(_wrap(run.text, run) for run in runs).strip()


def _inline_html(runs):
    out = []
    for run in runs:
        text = html.escape(run.text)
        if run.bold:
            text = f"<strong>{text}</strong>"
        if run.italic:
            text = f"<em>{text}</em>"
        if run.href:
            text = f'<a href="{html.escape(run.href, quote=True)}">{text}</a>'
        out.append(text)
    return "".join(out).strip()


def to_markdown(doc, images=None):
    images = images or {}
    lines = [f"# {doc.title}", ""]
    if doc.meta:
        lines.extend(f"> {line}" for line in doc.meta)
        lines.append("")
    lines.extend(["---", ""])
    previous = ""
    for index, block in enumerate(doc.blocks):
        if block.kind == "img":
            src = images.get(index) or block.src
            if src:
                lines.extend([f"![配图]({src})", ""])
            else:
                lines.extend([f"<!-- 配图缺失：{block.note or '未知原因'} -->", ""])
            previous = "img"
            continue
        if block.kind == "li":
            lines.append(f"- {_inline_md(block.runs)}")
            previous = "li"
            continue
        if previous == "li":
            lines.append("")
        if block.kind in HEADING_MD:
            lines.extend([f"{HEADING_MD[block.kind]} {block.plain()}", ""])
        elif block.kind == "quote":
            lines.extend([f"> {_inline_md(block.runs)}", ""])
        elif block.kind == "code":
            lines.extend(["```", block.plain(), "```", ""])
        else:
            lines.extend([_inline_md(block.runs), ""])
        previous = block.kind
    lines.extend(["---", ""])
    if doc.source_url:
        lines.append(f"*原文链接：{doc.source_url}*")
    return "\n".join(lines).rstrip() + "\n"


def _html_body(doc, images):
    out = []
    in_list = False
    for index, block in enumerate(doc.blocks):
        if block.kind == "li":
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline_html(block.runs)}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if block.kind == "img":
            src = images.get(index) or block.src
            if src:
                out.append(
                    f'<figure><img src="{html.escape(src)}" alt="配图" loading="lazy"></figure>'
                )
            continue
        if block.kind in HEADING_HTML:
            tag = HEADING_HTML[block.kind]
            out.append(f"<{tag}>{_inline_html(block.runs)}</{tag}>")
        elif block.kind == "quote":
            out.append(f"<blockquote>{_inline_html(block.runs)}</blockquote>")
        elif block.kind == "code":
            out.append(f"<pre><code>{html.escape(block.plain())}</code></pre>")
        else:
            out.append(f"<p>{_inline_html(block.runs)}</p>")
    if in_list:
        out.append("</ul>")
    return "\n  ".join(out)


def to_html(doc, images=None):
    images = images or {}
    cover = (
        f'<figure><img src="{html.escape(images["cover"])}" alt="cover"></figure>'
        if "cover" in images
        else ""
    )
    meta = "<br>\n    ".join(html.escape(line) for line in doc.meta)
    footer = (
        f"本文版权归原作者 {html.escape(doc.author)} 所有，仅作本地存档阅读。"
        if doc.author
        else "仅作本地存档阅读。"
    )
    return (
        '<!doctype html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>{html.escape(doc.title)}</title>\n<style>{CSS}</style>\n</head>\n<body>\n"
        '<div class="wrap">\n'
        f"  <h1>{html.escape(doc.title)}</h1>\n"
        f'  <div class="meta">\n    {meta}\n  </div>\n'
        f"  {cover}\n"
        f"  {_html_body(doc, images)}\n"
        "  <hr>\n"
        f"  <footer>{footer}</footer>\n"
        "</div>\n</body>\n</html>\n"
    )


def write_bundle(doc, out_dir, assets=None):
    """落盘 article.md / article.html / metadata.json，返回一份摘要。"""
    assets = assets or Assets()
    out = Path(out_dir)
    (out / "images").mkdir(parents=True, exist_ok=True)

    paths = dict(assets.images)
    if assets.cover:
        paths["cover"] = assets.cover

    (out / "article.md").write_text(
        to_markdown(doc, paths), encoding="utf-8", newline="\n"
    )
    (out / "article.html").write_text(
        to_html(doc, paths), encoding="utf-8", newline="\n"
    )

    metadata = {
        "title": doc.title,
        "author": doc.author,
        "source_url": doc.source_url,
        "words": doc.words,
        "blocks": len(doc.blocks),
        "cover": assets.cover,
        "images": assets.manifest,
        "unresolved_media": doc.unresolved_media,
    }
    (out / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return {
        "out_dir": out,
        "files": ["article.md", "article.html", "metadata.json"],
        "images": len(assets.manifest),
        "words": doc.words,
        "blocks": len(doc.blocks),
        "unresolved": len(doc.unresolved_media),
    }
