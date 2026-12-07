#!/usr/bin/env python3
"""render —— 文档模型渲染成 Markdown 与自包含 HTML，并落盘成一个目录。

两件事在这里定死：**Markdown 要能直接读**（标题不带冗余加粗、列表连续、
图片用相对路径），**HTML 要能单独打开**（样式内联、无脚本、无外链字体）。
"""

import html
import json
import os
import re
import tempfile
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


#: 文件系统不认的字符。Windows 最严，按它来，其余平台照样能存。
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

#: Windows 保留设备名，撞上了要改名。
_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


def stem(title, fallback="article", limit=90):
    """标题 -> 文件名（不含扩展名），与文章名逐字一致。

    与 `slug()` 分工不同：目录名要短、要能当 URL 段，所以折成连字符；文件名是
    给人看的，保留原样的大小写、空格与标点，只把文件系统不认的字符换成空格，
    再修掉 Windows 的两个硬规矩——结尾不能是句点或空格，不能是保留设备名。
    """
    text = unicodedata.normalize("NFKC", title or "")
    text = _ILLEGAL.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text[:limit].strip(" .")
    if not text or text.upper().split(".")[0] in _RESERVED:
        return fallback
    return text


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


def _hard_breaks(markup):
    """块内换行落成 `<br>`。

    Draft.js 里 shift+enter 产生的 `\\n` 是硬换行，提示词模板整块靠它分行；
    浏览器会把裸换行折叠成空格，不转 `<br>` 的话多行模板会挤成一整段。
    """
    return markup.replace("\n", "<br>")


def _quote_lines(block):
    """引用块的每一行都要带 `>`，否则 Markdown 在第一行就结束了引用。"""
    return [f"> {line}".rstrip() for line in _inline_md(block.runs).split("\n")]


def to_markdown(doc, images=None):
    """正文 Markdown：只有标题与正文块，不掺任何页面元信息。

    作者、发布时间、互动数、原文地址这些是「页面」的属性，不是文章的内容。
    `article.md` 通常被拿去喂工具或模型，多一行 `> 作者：…` 就是多一行噪声，
    还可能被当成正文引用。元信息全部留在 `metadata.json` 与 `article.html` 里。
    """
    images = images or {}
    lines = [f"# {doc.title}", ""]
    previous = ""
    for index, block in enumerate(doc.blocks):
        # 列表结束后必须空一行再起别的块。紧跟列表项的图片不空行，会被当成
        # 最后一个 `li` 的续行，渲染时整张图缩进进列表里。
        if previous == "li" and block.kind != "li":
            lines.append("")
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
        if block.kind in HEADING_MD:
            lines.extend([f"{HEADING_MD[block.kind]} {block.plain()}", ""])
        elif block.kind == "quote":
            lines.extend([*_quote_lines(block), ""])
        elif block.kind == "code":
            lines.extend(["```", block.plain(), "```", ""])
        else:
            lines.extend([_inline_md(block.runs), ""])
        previous = block.kind
    return "\n".join(lines).rstrip() + "\n"


def _html_body(doc, images):
    out = []
    in_list = False
    for index, block in enumerate(doc.blocks):
        if block.kind == "li":
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_hard_breaks(_inline_html(block.runs))}</li>")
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
            out.append(
                f"<blockquote>{_hard_breaks(_inline_html(block.runs))}</blockquote>"
            )
        elif block.kind == "code":
            out.append(f"<pre><code>{html.escape(block.plain())}</code></pre>")
        else:
            out.append(f"<p>{_hard_breaks(_inline_html(block.runs))}</p>")
    if in_list:
        out.append("</ul>")
    return "\n  ".join(out)


def to_html(doc, images=None, extra_css=""):
    """自包含单页。`extra_css` 追加在正文样式之后，供打印版覆盖（见 pdf.py）。"""
    images = images or {}
    cover = (
        f'<figure><img src="{html.escape(images["cover"])}" alt="cover"></figure>'
        if "cover" in images
        else ""
    )
    footer = "仅作本地存档阅读。"
    return (
        '<!doctype html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>{html.escape(doc.title)}</title>\n"
        f"<style>{CSS}{extra_css}</style>\n</head>\n<body>\n"
        '<div class="wrap">\n'
        f"  <h1>{html.escape(doc.title)}</h1>\n"
        f"  {cover}\n"
        f"  {_html_body(doc, images)}\n"
        "  <hr>\n"
        f"  <footer>{footer}</footer>\n"
        "</div>\n</body>\n</html>\n"
    )


def asset_paths(assets):
    """块下标 -> 写进文档的图片路径，外加 `cover`。

    Markdown、HTML、PDF 三处引用的是同一张表，谁都不许自己拼路径——拼错的表现
    是文档能生成、图却是空的。
    """
    paths = dict(assets.images)
    if assets.cover:
        paths["cover"] = assets.cover
    return paths


def _atomic_write(path, data, *, force=False):
    """同目录临时文件 + fsync + os.replace；默认拒绝覆盖已存在的文件。"""
    path = Path(path)
    if path.exists() and not force:
        raise SystemExit(f"目标已存在，拒绝覆盖：{path}")
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as handle:
            tmp = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
        tmp = None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return path


def write_bundle(doc, out_dir, assets=None, *, force=False):
    """落盘正文三件：`<标题>.md`、`<标题>.html`、`metadata.json`。

    默认拒绝覆盖已存在的文件；显式 `force=True` 才覆盖（对应 CLI 的 --force）。
    """
    assets = assets or Assets()
    out = Path(out_dir)
    (out / "images").mkdir(parents=True, exist_ok=True)

    paths = asset_paths(assets)
    name = stem(doc.title)

    _atomic_write(out / f"{name}.md", to_markdown(doc, paths), force=force)
    _atomic_write(out / f"{name}.html", to_html(doc, paths), force=force)

    metadata = {
        "title": doc.title,
        "author": doc.author,
        "source_url": doc.source_url,
        # 从 article.md 里摘出来的页面元信息（作者/发布时间/互动数/原文地址）。
        # Markdown 只放正文，这些字段在这里留个底，别的地方再也找不到。
        "meta": doc.meta,
        "words": doc.words,
        "blocks": len(doc.blocks),
        "cover": assets.cover,
        "images": assets.manifest,
        "unresolved_media": doc.unresolved_media,
    }
    _atomic_write(
        out / "metadata.json",
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        force=force,
    )
    return {
        "out_dir": out,
        "name": name,
        "files": [f"{name}.md", f"{name}.html", "metadata.json"],
        "images": len(assets.manifest),
        "words": doc.words,
        "blocks": len(doc.blocks),
        "unresolved": len(doc.unresolved_media),
    }
