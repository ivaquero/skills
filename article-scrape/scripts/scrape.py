#!/usr/bin/env python3
"""scrape —— 把一篇文章抓到本地：Markdown + 自包含 HTML + 图片 + 元数据。

一条命令，自动判通道：

    X / Twitter  -> fxtwitter 接口拿完整 JSON（长文正文在 article 里），
                    退路是 syndication 接口
    其他站点      -> 取 HTML 做正文提取（尽力而为）

正文三件以文章标题命名、统一 Title Case，并按主题加前缀（`<主题> - <标题>.md` /
`.html` / `.pdf`），主题用 `--topic` 指定或按内容自动判；
`metadata.json` 与 `raw.json` 用固定名——它们描述的是这次抓取，不是文章。
图片落在 images/ 下，Markdown 与 HTML 都引用相对路径，所以整个目录可以直接搬走。

用法：
    python scrape.py <url> [--out DIR] [--no-images] [--pdf] [--force]
    python scrape.py pdf <存档目录或 .md>     # 把已有存档的 md 补打一份 PDF
    python scrape.py probe <url>...
"""

import argparse
import json
import re
import sys
import urllib.error
from pathlib import Path
from urllib.parse import urlparse

import net
import pdf
import render
import topic as topic_mod
import webparse
import xparse
from render import _atomic_write

#: 走 X 通道的主机。
X_HOSTS = frozenset(
    {
        "x.com",
        "www.x.com",
        "mobile.x.com",
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
    }
)

STATUS_RE = re.compile(r"/status(?:es)?/(\d+)")

#: 默认输出根目录。与仓库 .gitignore 里的 `articles` 对齐。
DEFAULT_ROOT = "articles"


def is_x(url):
    host = urlparse(url).netloc.lower().split(":")[0]
    return host in X_HOSTS or host.endswith((".x.com", ".twitter.com"))


def x_sources(url):
    """按成功率排列的候选接口。全都只需要一个推文 ID。"""
    match = STATUS_RE.search(url)
    if not match:
        return []
    tweet_id = match.group(1)
    parts = [part for part in urlparse(url).path.split("/") if part]
    handle = (
        parts[0] if len(parts) >= 2 and parts[0] not in {"i", "web", "intent"} else ""
    )
    out = []
    if handle:
        out.append(f"https://api.fxtwitter.com/{handle}/status/{tweet_id}")
    out.append(f"https://api.fxtwitter.com/i/status/{tweet_id}")
    out.append(
        f"https://cdn.syndication.twimg.com/tweet-result?id={tweet_id}&lang=en&token=a"
    )
    return out


#: article 解析失败时 tweet.text 只是一条指向长文的链接，不能算正文。
_ARTICLE_LINK_RE = re.compile(
    r"^\s*https?://(?:www\.)?(?:x|twitter)\.com/i/(?:article|status)/\d+\s*$",
    re.IGNORECASE,
)


def _has_body(doc):
    """排除「article 解析失败、只剩一条长文链接」的假正文。"""
    for block in doc.blocks:
        if block.kind == "img":
            continue
        text = block.plain()
        if text and not _ARTICLE_LINK_RE.match(text):
            return True
    return False


def fetch_x(url, ua):
    """依次试候选接口，返回 (doc, payload, 命中的接口, 失败记录)。"""
    sources = x_sources(url)
    if not sources:
        raise SystemExit(f"URL 里找不到 /status/<id>：{url}")
    failures = []
    for source in sources:
        try:
            payload = net.fetch_json(source, ua=ua)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            failures.append(f"{source}\n    {exc}")
            continue
        doc = xparse.parse(payload)
        if _has_body(doc):
            return doc, payload, source, failures
        failures.append(f"{source}\n    解析出的正文为空")
    raise SystemExit("X 通道全部失败：\n  " + "\n  ".join(failures))


def topic_signals(doc):
    """Doc -> (标题, 小标题列表, 正文串)。判定只吃文本，不吃通道。"""
    headings = [b.plain() for b in doc.blocks if b.kind in render.HEADING_MD]
    body = " ".join(
        b.plain() for b in doc.blocks if b.kind not in set(render.HEADING_MD) | {"img"}
    )
    return doc.title, headings, body


def resolve_topic(doc, wanted):
    """`--topic` 的三种写法落成实际前缀，第二个返回值是判定来源。

    `auto`（默认）按关键词判，判不出返回空串——文件名宁可不带前缀，也不要一个
    看着像真分类的错标签；`none` 明确不加；其余当作用户给定的主题名，归一到词表。
    """
    raw = (wanted or "auto").strip()
    if raw.lower() in {"", "auto"}:
        name, why = topic_mod.explain(*topic_signals(doc))
        return name, f"自动判定：{why}"
    if raw.lower() in {"none", "no", "off"}:
        return "", "按要求不加"
    return topic_mod.normalize(raw), "按 --topic 指定"


def download_assets(doc, out_dir, ua, no_images, *, force=False):
    """下载封面与配图。`--no-images` 时返回空 Assets，文档里保留远端 URL。"""
    assets = render.Assets()
    if no_images:
        return assets
    images_dir = Path(out_dir) / "images"

    if doc.cover:
        result = net.fetch_image(doc.cover, images_dir, "cover", ua=ua, force=force)
        if result.ok:
            assets.cover = f"images/{result.path.name}"
            assets.manifest.append(
                {
                    "role": "cover",
                    "file": assets.cover,
                    "source": doc.cover,
                    "route": result.route,
                }
            )
        else:
            assets.manifest.append(
                {
                    "role": "cover",
                    "file": None,
                    "source": doc.cover,
                    "route": "failed",
                    "detail": result.detail,
                }
            )

    counter = 0
    for index, block in enumerate(doc.blocks):
        if block.kind != "img" or not block.src:
            continue
        counter += 1
        result = net.fetch_image(
            block.src, images_dir, f"{counter:02d}", ua=ua, force=force
        )
        if result.ok:
            rel = f"images/{result.path.name}"
            assets.images[index] = rel
            assets.manifest.append(
                {
                    "role": f"block-{index}",
                    "file": rel,
                    "source": block.src,
                    "route": result.route,
                }
            )
        else:
            assets.manifest.append(
                {
                    "role": f"block-{index}",
                    "file": None,
                    "source": block.src,
                    "route": "failed",
                    "detail": result.detail,
                }
            )
    return assets


def do_probe(urls, ua):
    """探测表：每个目标一行。通不通、通到哪一步，一眼看完。"""
    print(f"{'状态':<34} 目标")
    print("-" * 72)
    for url in urls:
        print(net.probe(url, ua=ua))
    return 0


def do_scrape(url, args):
    ua = args.ua
    if is_x(url):
        doc, payload, source, failures = fetch_x(url, ua)
        channel = "x"
    else:
        doc = webparse.parse(net.fetch_text(url, ua=ua), url)
        payload = None
        source = url
        failures = []
        channel = "web"

    out_dir = (
        Path(args.out) if args.out else Path(DEFAULT_ROOT) / render.slug(doc.title)
    )
    assets = download_assets(doc, out_dir, ua, args.no_images, force=args.force)
    prefix, why = resolve_topic(doc, args.topic)
    summary = render.write_bundle(doc, out_dir, assets, topic=prefix, force=args.force)

    if payload is not None:
        _atomic_write(
            out_dir / "raw.json",
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            force=args.force,
        )

    print(f"标题    {doc.title}")
    print(f"通道    {channel} -> {source}")
    print(f"主题    {prefix or '（无）'}｜{why}")
    print(f"正文    {summary['blocks']} 块 / {summary['words']} 词")
    total = len(doc.images)
    print(f"图片    {summary['images']}/{total + (1 if doc.cover else 0)} 张已落盘")
    if summary["unresolved"]:
        print(f"未解析  {summary['unresolved']} 个媒体实体（见 metadata.json）")
    if failures:
        print(f"降级    先试的 {len(failures)} 个通道失败，已回退")
    print(f"输出    {out_dir.resolve()}")
    for name in summary["files"]:
        print(f"        {name}")

    if args.pdf:
        if args.no_images:
            print(
                "PDF     注意：--no-images 时文档里的图是远端地址，打印时可能加载不出来"
            )
        try:
            built = pdf.build(
                doc, out_dir, render.asset_paths(assets), topic=summary["topic"]
            )
        except pdf.PdfError as exc:
            print(f"PDF     失败：{exc}")
            return 1
        print(f"PDF     {built.name}")
    return 0


def do_pdf(target):
    """把已有存档的 md 补打一份 PDF。只读 md，不重新抓。"""
    try:
        built = pdf.build_from_markdown(target)
    except pdf.PdfError as exc:
        print(f"PDF     失败：{exc}")
        return 1
    print(f"PDF     {built.name}（{built.stat().st_size // 1024} KB）")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="scrape.py",
        description="把一篇文章抓到本地：Markdown + 自包含 HTML + 图片 + 元数据。",
    )
    parser.add_argument("target", help="文章 URL；写 probe / pdf 则进入对应子模式")
    parser.add_argument("more", nargs="*", help="probe 的额外 URL；pdf 的存档路径")
    parser.add_argument("--out", help=f"输出目录，默认 {DEFAULT_ROOT}/<标题 slug>")
    parser.add_argument(
        "--topic",
        default="auto",
        help=(
            "文件名主题前缀（`AI - 标题.md`）。auto=按内容判（默认），"
            "none=不加，其余如 `AI` / `Life` / `旅行` 按词表归一"
        ),
    )
    parser.add_argument(
        "--no-images", action="store_true", help="不下载图片，保留远端 URL"
    )
    parser.add_argument(
        "--pdf",
        action="store_true",
        help="顺带打一份 A4 PDF（需要本机有 Chrome / Edge）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="允许覆盖已存在的产物（默认拒绝，保护手工改过的存档）",
    )
    parser.add_argument("--ua", default=net.DEFAULT_UA, help="覆盖 User-Agent")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.target == "probe":
        if not args.more:
            raise SystemExit("probe 后面要跟至少一个 URL")
        return do_probe(args.more, args.ua)
    if args.target == "pdf":
        if not args.more:
            raise SystemExit("pdf 后面要跟一个存档目录或 .md 文件")
        return do_pdf(args.more[0])
    return do_scrape(args.target, args)


if __name__ == "__main__":
    sys.exit(main())
