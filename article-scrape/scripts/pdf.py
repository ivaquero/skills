#!/usr/bin/env python3
"""pdf —— 把刚抓好的存档打成 A4 PDF。

**为什么不走 md。** 本包的 Doc 已经能直接渲染 HTML，再从 md 转一次等于把信息
重新解析一遍：图注会多出来（pandoc 把独占一段的图片包成 figure + figcaption，
alt 是「配图」）、引用块的硬换行要再补一次、相对路径要再解析一次。直接从 Doc
渲染，`article.pdf` 与 `article.html` 出自同一个函数，版式必然一致。

**为什么用浏览器。** 「排版尽量别变」的最省做法是让 Chrome / Edge 自带的打印
引擎按 `article.html` 那套 CSS 再排一次：字体、行宽、圆角描边、深浅色变量全都
不用重写。代价是依赖本机有 Chrome，没有就明确报错，不偷偷退回一套丑样式。

PDF 里没有页码：Chrome 无头打印的页码只能靠它自带的页眉页脚，样式是
「标题 + 日期 + URL」，比没有更难看，所以关掉。
"""

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import render

#: 打印样式。只做 A4 必需的事：页边距、按 pt 的字号、禁止图表跨页。
#: 颜色变量强制浅色——深色模式是给屏幕的，纸面上不出深底。
PRINT_CSS = """
  :root { --bg:#ffffff; --fg:#1a1a1a; --muted:#5f5f5f; --line:#e2e2e2; --accent:#0b63c5; }
  @page { size: A4; margin: 17mm 18mm 16mm; }
  html, body { background:#fff; }
  body { font-size:10.4pt; line-height:1.56; }
  .wrap { max-width:none; margin:0; padding:0; }
  h1 { font-size:21pt; line-height:1.2; margin:0 0 14pt; }
  h2 { font-size:13.5pt; margin:17pt 0 6pt; break-after:avoid; break-inside:avoid; }
  h3 { font-size:11pt; margin:13pt 0 5pt; break-after:avoid; }
  p { margin:0 0 6.2pt; orphans:2; widows:2; }
  ul { margin:0 0 7pt; }
  li { margin:2.5pt 0; }
  blockquote { margin:9pt 0; padding:7pt 0 7pt 11pt; break-inside:avoid;
    border-left:2.5px solid var(--line); color:#333; font-size:9.8pt; line-height:1.55; }
  figure { margin:11pt 0; break-inside:avoid; }
  img { max-height:118mm; width:auto; max-width:100%; object-fit:contain;
    border-radius:5px; border:1px solid var(--line); }
  hr { margin:13pt 0; border-top:1px solid var(--line); }
  footer { color:var(--muted); font-size:9pt; }
  code { font-size:9.5pt; }
"""

#: 依次尝试的可执行文件名（PATH 里的）。
NAMES = ("chrome", "chrome.exe", "google-chrome", "chromium", "msedge", "msedge.exe")

#: 装完没进 PATH 的常见位置。
PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
)

#: 想让本包用别的浏览器时，把这个变量指向可执行文件即可。
ENV = "ARTICLE_SCRAPER_CHROME"

TIMEOUT = 180


class PdfError(RuntimeError):
    """打不出来。消息就是给人看的原因，不含 traceback。"""


def find_chrome() -> str | None:
    """找一个能打印 PDF 的浏览器。找不到返回 None，不抛异常。"""
    override = os.environ.get(ENV)
    if override and Path(override).exists():
        return override
    for name in NAMES:
        found = shutil.which(name)
        if found:
            return found
    for path in PATHS:
        if Path(path).exists():
            return path
    return None


def build(doc, out_dir, images=None, *, topic="", exe=None, timeout=TIMEOUT):
    """渲染并打印 PDF，返回落盘路径。失败抛 PdfError。

    `exe` 显式给了就用它（便于换浏览器、也便于自检走失败分支）；不给则自动探测。
    `topic` 是文件名前缀，与正文三件用同一个值，别让 PDF 单独换个档。
    """
    out = Path(out_dir)
    html_path = out / "_print.html"
    html_path.write_text(
        render.to_html(doc, images or {}, extra_css=PRINT_CSS),
        encoding="utf-8",
        newline="\n",
    )
    # 与正文三件同名（含主题前缀），交付时一眼知道这是哪篇
    pdf_path = out / f"{render.stem(doc.title, topic)}.pdf"
    # 先删旧 PDF：本次没打出来时，不能被上一次的文件误判成成功
    pdf_path.unlink(missing_ok=True)
    try:
        return _print(html_path, pdf_path, exe, timeout)
    finally:
        html_path.unlink(missing_ok=True)


#: 想用别的 pandoc 时，把这个变量指向可执行文件即可。
PANDOC_ENV = "ARTICLE_SCRAPER_PANDOC"

#: 一级标题行。
_H1 = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)

#: 收尾标记前多了空白的强调：`**加粗 **`、`*斜体 *`。
_BOLD_SLOP = re.compile(r"(\*\*)([^*]+?)(\*\*)")
_ITALIC_SLOP = re.compile(r"(?<!\*)(\*)([^*\n]+?)(\*)(?!\*)")


def _tighten_line(line):
    """把强调标记里的首尾空白挪到标记外面。

    CommonMark 要求收尾的 `*` 紧跟文字，`**加粗 **` 不成立，星号会原样印出来。
    旧存档里这类写法不少（渲染器早期版本留下的），改的是标记位置，不动文字。
    """

    def fix(match):
        mark, body = match.group(1), match.group(2)
        core = body.strip()
        if not core:
            return match.group(0)
        lead = body[: len(body) - len(body.lstrip())]
        trail = body[len(body.rstrip()) :]
        return f"{lead}{mark}{core}{mark}{trail}"

    line = _BOLD_SLOP.sub(fix, line)
    return _ITALIC_SLOP.sub(fix, line)


def _tidy_emphasis(text):
    """逐行收紧强调标记，代码块原样跳过。"""
    out = []
    fence = False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fence = not fence
            out.append(line)
            continue
        out.append(line if fence else _tighten_line(line))
    return "\n".join(out)


def _pandoc():
    """找一个 pandoc。找不到返回 None。"""
    override = os.environ.get(PANDOC_ENV)
    if override and Path(override).exists():
        return override
    return shutil.which("pandoc")


def _harden_quotes(text):
    """给引用块里的每一行补硬换行。

    Markdown 的 `> 第一行` / `> 第二行` 是同一段，gfm 渲染时换行被折成空格；
    提示词模板这类引用块恰恰靠换行表达结构。行尾加一个反斜杠，pandoc 会输出
    `<br>`，反斜杠本身不进正文。
    """
    lines = text.split("\n")
    out = []
    for index, line in enumerate(lines):
        stripped = line.lstrip()
        following = lines[index + 1].lstrip() if index + 1 < len(lines) else ""
        content = stripped[1:].strip() if stripped.startswith(">") else ""
        if content and following.startswith(">"):
            out.append(line.rstrip() + "\\")
        else:
            out.append(line)
    return "\n".join(out)


def _md_to_fragment(text):
    """Markdown -> HTML 片段。只用 pandoc 做解析，样式仍走本包的 CSS。"""
    exe = _pandoc()
    if not exe:
        raise PdfError(
            f"找不到 pandoc。从 md 出 PDF 需要它解析 Markdown；装一个，"
            f"或用环境变量 {PANDOC_ENV} 指向它的可执行文件"
        )
    try:
        proc = subprocess.run(
            [exe, "-f", "gfm", "-t", "html5", "--no-highlight"],
            input=text.encode("utf-8"),
            check=False,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise PdfError(f"pandoc 没跑起来（{exc}）")
    if proc.returncode != 0:
        lines = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise PdfError(f"pandoc 解析失败（{lines[-1] if lines else proc.returncode}）")
    fragment = proc.stdout.decode("utf-8", "replace")
    # 独占一段的图片会被包成 figure + figcaption，alt 当图注印出来就是一行「配图」
    return re.sub(r"<figcaption.*?</figcaption>", "", fragment, flags=re.DOTALL)


def _title_of(text, fallback):
    """取一级标题当 PDF 名；没有就用文件名。"""
    match = _H1.search(text)
    if not match:
        return fallback
    return re.sub(r"[*_`]", "", match.group(1)).strip() or fallback


def _name_of(title, md_stem="", topic=""):
    """PDF 名 = `<主题> - 标题` 的 Title Case 形态。

    Title Case 与前缀都不改字符构成，所以新存档里它必然等于 md 的文件名。补打旧存档时，
    若两者只差大小写就沿用 md 现有的名字——同一目录里不留两套写法。
    """
    name = render.stem(title, topic)
    if md_stem and name.lower() == md_stem.lower():
        return md_stem
    return name


def _meta_of(md):
    """同目录的 `metadata.json`。读不到、不是对象就返回空 dict，不打断打印。"""
    meta_path = Path(md).parent / "metadata.json"
    if not meta_path.is_file():
        return {}
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except OSError:  # 元数据读不到就当没有，不阻塞出图
        return {}
    except ValueError:  # JSON 坏了同理（json.JSONDecodeError 是它的子类）
        return {}
    return data if isinstance(data, dict) else {}


def _cover_of(md, meta=None):
    """从同目录 metadata.json 里取封面路径。没有就返回空串。"""
    cover = (meta if meta is not None else _meta_of(md)).get("cover")
    return cover if isinstance(cover, str) else ""


def _topic_of(md, meta=None):
    """补打 PDF 时该沿用的主题前缀：先看 `metadata.json.topic`，再看文件名里已有的前缀。

    前一条是准的；后一条是给旧存档兜底的——没有 metadata 时，md 叫 `AI - xxx.md`
    就说明这篇已经归在 AI 下，PDF 不该另起一个不带前缀的名字。
    """
    topic = (meta if meta is not None else _meta_of(md)).get("topic")
    if isinstance(topic, str) and topic.strip():
        return topic.strip()
    return render.split_prefix(Path(md).stem)


def _insert_cover(fragment, cover):
    """封面插在 h1 之后，与 `render.to_html()` 的位置一致。"""
    if not cover:
        return fragment
    tag = f'<figure><img src="{html.escape(cover, quote=True)}" alt="cover"></figure>'
    marker = "</h1>"
    pos = fragment.find(marker)
    if pos < 0:
        return tag + fragment
    return fragment[: pos + len(marker)] + tag + fragment[pos + len(marker) :]


def build_from_markdown(md_path, out_pdf=None, *, exe=None, timeout=TIMEOUT):
    """把已有存档里的 md 打成 PDF，返回落盘路径。

    与 `build()` 只差正文来源：那个从 Doc 渲染，这个读现成的 md。样式是同一套
    （`render.CSS` + `PRINT_CSS`），所以两份 PDF 的长相一致。传目录时找里面唯一的
    `.md`；`_print.html` 写在 md 旁边，相对路径的图片才能解析到。主题前缀从
    `metadata.json.topic` 取，没记就沿 md 文件名里已有的那段，三件套不能各起一名。
    """
    md = Path(md_path)
    if md.is_dir():
        found = sorted(md.glob("*.md"))
        if len(found) != 1:
            raise PdfError(f"{md} 里应当恰好有一个 .md，实际 {len(found)} 个")
        md = found[0]
    if not md.is_file():
        raise PdfError(f"找不到 Markdown：{md}")

    text = md.read_text(encoding="utf-8")
    title = _title_of(text, md.stem)
    meta = _meta_of(md)
    html_path = md.parent / "_print.html"
    html_path.write_text(
        '<!doctype html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{html.escape(title)}</title>\n"
        f"<style>{render.CSS}{PRINT_CSS}</style>\n</head>\n<body>\n"
        '<div class="wrap">\n'
        f"{_insert_cover(_md_to_fragment(_tidy_emphasis(_harden_quotes(text))), _cover_of(md, meta))}\n"
        "</div>\n"
        "</body>\n</html>\n",
        encoding="utf-8",
        newline="\n",
    )
    name = _name_of(title, md.stem, _topic_of(md, meta))
    pdf_path = Path(out_pdf) if out_pdf else md.parent / f"{name}.pdf"
    pdf_path.unlink(missing_ok=True)
    try:
        return _print(html_path, pdf_path, exe, timeout)
    finally:
        html_path.unlink(missing_ok=True)


def _print(html_path, pdf_path, exe, timeout):
    """调浏览器把 html 打成 pdf。失败抛 PdfError。"""
    # Chrome 不按调用进程的 cwd 解释相对路径：默认输出目录 articles/<slug> 是相对的，
    # 直接传过去会得到「系统找不到指定的路径」。这里统一转绝对路径。
    pdf_path = Path(pdf_path).resolve()
    exe = exe or find_chrome()
    if not exe or not Path(exe).exists():
        raise PdfError(
            f"找不到可用的 Chrome / Edge（试过 {exe or 'PATH 与常见安装位置'}）。"
            f"装一个浏览器，或用环境变量 {ENV} 指向它的可执行文件"
        )

    # 独立的 profile 目录：本机 Chrome 正在跑时，无头实例不能去抢默认 profile
    with tempfile.TemporaryDirectory(prefix="article-scrape-") as profile:
        base = [
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--no-pdf-header-footer",
            "--virtual-time-budget=10000",
            f"--user-data-dir={profile}",
            f"--print-to-pdf={pdf_path}",
            html_path.resolve().as_uri(),
        ]
        last = None
        for mode in ("--headless=new", "--headless"):
            try:
                proc = subprocess.run(
                    [exe, mode, *base],
                    check=False,
                    capture_output=True,
                    timeout=timeout,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                last = str(exc)
                continue
            if pdf_path.exists() and pdf_path.stat().st_size > 0:
                return pdf_path
            stderr = proc.stderr.decode("utf-8", "replace").strip().splitlines()
            last = stderr[-1] if stderr else f"退出码 {proc.returncode}"

    raise PdfError(f"浏览器没有产出 PDF（{last}）")
