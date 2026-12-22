#!/usr/bin/env python3
"""doc-scrape 包自检：一条命令跑完，只用标准库，全程离线。

五类检查：

    1. 包内一致性 —— frontmatter 与目录名、references 指针、assets 存在
    2. 夹具往返 —— 用 assets/sample-x.json 跑解析与渲染，断言结构而非文本长相
    3. 结构陷阱 —— entityMap 的 key 与数组下标不一致时，图片必须仍然对得上
    4. 修复回归 —— UTF-16 偏移、X 回退判据、段中图顺序、封面回退的负样本
    5. 卫生 —— 包内没有本机绝对路径，没有空目录

用法：
    python scripts/selfcheck.py [-v]

退出码：0 全过；1 有失败。
"""

import json
import os
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pdf
import render
import scrape
import topic
import webparse
import xparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SKILL = ROOT / "SKILL.md"
FIXTURE = ROOT / "assets" / "sample-x.json"
VERBOSE = "-v" in sys.argv

FAILS = []


def check(ok, label, detail=""):
    """一条断言。失败只记录不抛，跑完统一报，一次看到所有问题。"""
    if ok:
        print(f"  PASS  {label}")
        return True
    FAILS.append(label if not detail else f"{label} —— {detail}")
    print(f"  FAIL  {label}" + (f" —— {detail}" if detail else ""))
    return False


def frontmatter(text):
    """只认文件开头那一段 `---` 之间的内容，不做完整 YAML 解析。"""
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        return {}
    out = {}
    for line in match.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            key, _, value = line.partition(":")
            out[key.strip()] = value.strip()
    return out


def check_identity():
    print("包内一致性")
    check(SKILL.is_file(), "SKILL.md 存在")
    text = SKILL.read_text(encoding="utf-8")
    meta = frontmatter(text)
    check(
        meta.get("name") == ROOT.name,
        "frontmatter 的 name 等于目录名",
        meta.get("name", "<缺失>"),
    )
    check(meta.get("agent_created") == "true", "frontmatter 带 agent_created: true")
    description = meta.get("description", "")
    check(
        len(description) > 120,
        "description 够长（含触发词）",
        f"{len(description)} 字符",
    )

    for name in sorted(meta):
        if name in {"name", "description", "agent_created"}:
            continue
        check(False, "frontmatter 只有约定字段", f"多出 {name}")

    referenced = set(re.findall(r"(?:references|scripts|assets)/[\w.-]+", text))
    for rel in sorted(referenced):
        check((ROOT / rel).is_file(), f"SKILL.md 指向的文件存在：{rel}")

    for path in sorted((ROOT / "references").glob("*.md")):
        check(path.name in text, f"references/{path.name} 被 SKILL.md 引用")
    check(FIXTURE.is_file(), "夹具 assets/sample-x.json 存在")


def check_fixture_parse():
    print("夹具往返：解析")
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    doc = xparse.parse(payload)
    check(doc.title == "Sample Article", "标题取自 article.title", doc.title)
    check(len(doc.images) == 2, "两个 atomic 块各出一张图", str(len(doc.images)))
    check(
        doc.images[0].src.endswith("seven-hundred.jpg"),
        "第一张图是 key=0 的媒体",
        str(doc.images[0].src),
    )
    check(
        doc.images[1].src.endswith("seven-oh-one.png"),
        "第二张图是 key=1 的媒体",
        str(doc.images[1].src),
    )
    check(
        (doc.cover or "").endswith("cover-only.jpg"),
        "封面退到 cover_media.media_info（media_id 不在 media_entities 里）",
        str(doc.cover),
    )

    headings = [block for block in doc.blocks if block.kind == "h2"]
    check(len(headings) == 1, "一个二级标题", str(len(headings)))
    if headings:
        check(headings[0].plain() == "Section one", "标题文字正确", headings[0].plain())
        check(
            not any(run.bold for run in headings[0].runs),
            "标题上的 Bold 已剥掉（否则会渲染成 ## **标题**）",
        )

    items = [block for block in doc.blocks if block.kind == "li"]
    check(len(items) == 2, "两个列表项", str(len(items)))

    links = [run for block in doc.blocks for run in block.runs if run.href]
    check(len(links) == 1, "一个链接片段", str(len(links)))
    if links:
        check(links[0].href == "https://example.com/a", "链接地址正确", links[0].href)
        check(
            links[0].text == "here",
            "链接文字只覆盖 offset/length 命中的字符",
            links[0].text,
        )

    check(any("2026-12-02" in line for line in doc.meta), "发布日期解析为 ISO 日期")
    check(doc.words > 0, "词数非零", str(doc.words))


def check_fixture_render():
    print("夹具往返：渲染")
    doc = xparse.parse(json.loads(FIXTURE.read_text(encoding="utf-8")))
    md = render.to_markdown(doc)

    check(md.startswith("# Sample Article\n"), "Markdown 以一级标题开头")
    check("## Section one" in md, "二级标题不带多余加粗")
    check("## **" not in md, "没有 `## **标题**` 这种形态")
    check("**Bold lead**" in md, "加粗只包住命中的字符")
    check("[here](https://example.com/a)" in md, "行内链接渲染成 Markdown 链接")
    check(md.count("\n- ") == 2, "两个列表项连成一段列表", str(md.count("\n- ")))
    check(
        "- Second item\n\n![配图]" in md,
        "列表结束后空行再起图片（否则图被当成 li 续行）",
        md[-160:],
    )
    check(
        "![配图](https://pbs.twimg.com/media/seven-hundred.jpg)" in md,
        "未下载时图片用远端 URL",
    )
    # 页面元信息（作者 / 发布 / 互动 / 原文地址）一律不进 Markdown，只留标题与正文
    check("> 作者" not in md, "作者不进 Markdown")
    check("互动：" not in md, "互动数不进 Markdown")
    check("原文链接" not in md, "文末不附原文链接")

    page = render.to_html(doc)
    check("<!doctype html>" in page, "HTML 有 doctype")
    check("<strong>Bold lead</strong>" in page, "HTML 加粗正确")
    check('<a href="https://example.com/a">here</a>' in page, "HTML 链接正确")
    check("<script" not in page, "HTML 不含脚本（可离线打开）")
    check('class="meta"' not in page, "HTML 不带元信息块")
    check("Example Author" not in page, "HTML 里不出现作者名")

    # 多行引用块：提示词模板整块靠换行分行，Markdown 要逐行带 `>`，HTML 要落成 <br>
    prompt = xparse.Doc(
        title="Prompt",
        blocks=[
            xparse.Block("quote", runs=[xparse.Run("Goal: x\nContext: y\nAvoid: z")])
        ],
    )
    md = render.to_markdown(prompt)
    check(
        "> Goal: x\n> Context: y\n> Avoid: z" in md,
        "多行引用块逐行带 >（否则引用在第一行就结束）",
        md[:60],
    )
    page = render.to_html(prompt)
    check(
        "<blockquote>Goal: x<br>Context: y<br>Avoid: z</blockquote>" in page,
        "多行引用块在 HTML 里落成 <br>（否则被折叠成空格）",
    )


def check_topic():
    print("主题前缀")
    check(
        topic.pick(
            "How to build an AI agent with prompts",
            [],
            "LLM inference and RAG retrieval",
        )
        == "AI",
        "英文 AI 文能判出来",
        topic.explain(
            "How to build an AI agent with prompts",
            [],
            "LLM inference and RAG retrieval",
        ),
    )
    check(
        topic.pick("国庆从郑州出发的自驾行程", [], "机票 + 酒店 + 景点攻略")
        == "Travel",
        "中文旅游攻略能判出来",
        topic.pick("国庆从郑州出发的自驾行程", [], "机票 + 酒店 + 景点攻略"),
    )
    check(
        topic.pick("Weekly update", [], "nothing that matches a bucket") == "",
        "判不出就不加前缀",
        topic.pick("Weekly update", [], "nothing that matches a bucket"),
    )
    check(
        topic.pick("Health and Finance in the news", [], "hospital inflation") == "",
        "两档同分太近时不硬猜",
        topic.score("Health and Finance in the news", [], "hospital inflation"),
    )
    check(
        topic.pick(
            "Why the local model runs", [], "python code, api, git and a javascript sdk"
        )
        == "Dev",
        "正文里一片开发词就判 Dev，泛词 `model` 不入库",
        topic.score(
            "Why the local model runs", [], "python code, api, git and a javascript sdk"
        ),
    )

    check(
        topic.normalize("人工智能") == "AI",
        "中文别名归到词表",
        topic.normalize("人工智能"),
    )
    check(topic.normalize("ai") == "AI", "大小写不敏感")
    check(topic.normalize("life") == "Life", "常见档原样")
    check(
        topic.normalize("IoT") == "IoT",
        "自创档保留作者的大小写写法",
        topic.normalize("IoT"),
    )
    check(
        topic.normalize("career advice") == "Career",
        "带后缀的写法收回封闭词表（`--topic 旅行笔记` 也一样）",
        topic.normalize("career advice"),
    )
    check(
        topic.normalize("design patterns") == "Design Patterns",
        "词表外的自创档走 Title Case",
    )
    check(topic.normalize("  -- ") == "", "纯符号不算前缀")
    check(set(topic.CANONICAL) == set(topic.KEYWORDS), "词表与关键词表同一批档")
    check(
        all(name in topic.CANONICAL for name in topic.ALIASES.values()),
        "别名只会落到封闭词表里的档",
    )

    travel = xparse.Doc(
        title="旅行清单：从郑州出发的三日行程",
        blocks=[xparse.Block("p", [xparse.Run("机票、酒店、景点攻略")])],
    )
    check(
        scrape.resolve_topic(travel, "auto")[0] == "Travel",
        "CLI 默认按内容自动判定",
        scrape.resolve_topic(travel, "auto"),
    )
    check(scrape.resolve_topic(travel, "none")[0] == "", "--topic none 不加前缀")
    check(scrape.resolve_topic(travel, "ai")[0] == "AI", "--topic 指定优先于自动判定")
    check(
        scrape.resolve_topic(travel, "travel tips")[0] == "Travel",
        "--topic 的写法要归一，`travel tips` 落到 `Travel`",
        scrape.resolve_topic(travel, "travel tips"),
    )
    mixed = xparse.Doc(
        title="t",
        blocks=[
            xparse.Block("h2", [xparse.Run("sleep and health")]),
            xparse.Block("p", [xparse.Run("hospital diet")]),
            xparse.Block("img"),
        ],
    )
    got = scrape.topic_signals(mixed)
    check(
        got[1] == ["sleep and health"] and got[2] == "hospital diet" and got[0] == "t",
        "小标题与正文分路取词，图片块不参与",
        repr(got),
    )


def check_bundle():
    print("落盘")
    doc = xparse.parse(json.loads(FIXTURE.read_text(encoding="utf-8")))
    assets = render.Assets(
        images={5: "images/01.jpg"},
        cover="images/cover.jpg",
        manifest=[
            {
                "role": "block-5",
                "file": "images/01.jpg",
                "source": "x",
                "route": "proxy",
            }
        ],
    )
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "bundle"
        summary = render.write_bundle(doc, out, assets)
        for name in ("Sample Article.md", "Sample Article.html", "metadata.json"):
            check((out / name).is_file(), f"写出 {name}")
        check((out / "images").is_dir(), "创建 images/ 目录")
        md = (out / "Sample Article.md").read_text(encoding="utf-8")
        page = (out / "Sample Article.html").read_text(encoding="utf-8")
        check("![配图](images/01.jpg)" in md, "Markdown 用相对路径引用本地图片")
        check('src="images/01.jpg"' in page, "HTML 用相对路径引用本地图片")
        check('src="images/cover.jpg"' in page, "封面写进 HTML")
        meta = json.loads((out / "metadata.json").read_text(encoding="utf-8"))
        check(meta["title"] == "Sample Article", "metadata 的标题正确")
        check(meta["blocks"] == len(doc.blocks), "metadata 的块数正确")
        check(
            any("作者" in line for line in meta.get("meta") or []),
            "metadata.json 保留从 Markdown 摘出的元信息",
            str(meta.get("meta")),
        )
        check("> 作者" not in md, "落盘的正文 md 只有正文")
        check(
            summary["files"][0] == "Sample Article.md",
            "摘要里的文件名与文章名一致",
            str(summary["files"]),
        )
        check(
            summary["images"] == 1,
            "摘要里的图片数与 manifest 一致",
            str(summary["images"]),
        )
        check(summary["topic"] == "", "没给主题时前缀为空")

        prefixed = render.write_bundle(doc, Path(tmp) / "prefixed", assets, topic="AI")
        check(
            prefixed["name"] == "AI - Sample Article",
            "给了主题，md/html 一起带上前缀",
            prefixed["name"],
        )
        check(
            (Path(tmp) / "prefixed" / "AI - Sample Article.html").is_file(),
            "三件套共用同一个带前缀的名字",
        )
        body = (Path(tmp) / "prefixed" / "AI - Sample Article.md").read_text(
            encoding="utf-8"
        )
        check(
            body.startswith("# Sample Article\n"),
            "前缀只进文件名，正文一级标题还是原文",
            body[:40],
        )
        meta2 = json.loads(
            (Path(tmp) / "prefixed" / "metadata.json").read_text(encoding="utf-8")
        )
        check(
            meta2.get("topic") == "AI",
            "metadata.json 记下前缀",
            str(meta2.get("topic")),
        )
        check(
            meta2["title"] == "Sample Article",
            "metadata 的 title 仍是原文，没被前缀污染",
            meta2["title"],
        )


def check_slug():
    print("目录名")
    check(
        render.slug("Your Ambition is your Agent's Bottleneck.")
        == "your-ambition-is-your-agent-s-bottleneck",
        "英文标题折成连字符",
    )
    check(
        render.slug("中文标题：测试") == "中文标题-测试",
        "中文保留，标点折成连字符",
        render.slug("中文标题：测试"),
    )
    check(render.slug("") == "article", "空标题退到 article")
    check(render.slug("///") == "article", "全是标点的标题也退到 article")


def check_title_case():
    print("文件名大小写")
    check(
        render.title_case("how to build an agent for your team")
        == "How to Build an Agent for Your Team",
        "实词首字母大写、虚词小写",
        render.title_case("how to build an agent for your team"),
    )
    check(
        render.title_case("the quick brown fox jumps over the lazy dog")
        == "The Quick Brown Fox Jumps Over the Lazy Dog",
        "首尾词即使是虚词也要大写",
    )
    check(
        render.title_case("architecture notes: how we ship")
        == "Architecture Notes: How We Ship",
        "冒号后的第一个词当作句首大写",
        render.title_case("architecture notes: how we ship"),
    )
    check(
        render.title_case("how to build an over-engineered agent")
        == "How to Build an Over-Engineered Agent",
        "连字符复合词的第一段照常大写（`over-Engineered` 是错的）",
        render.title_case("how to build an over-engineered agent"),
    )
    check(
        render.title_case("how to cut off a dependency")
        == "How to Cut Off a Dependency",
        "小品词不在虚词表里（`Cut off a` 会把动词读歪）",
        render.title_case("how to cut off a dependency"),
    )
    check(
        render.title_case("RUNNING LOCAL MODELS ON A LAPTOP")
        == "RUNNING LOCAL MODELS ON A LAPTOP",
        "整篇大写的标题原样保留，不猜哪词是缩写",
        render.title_case("RUNNING LOCAL MODELS ON A LAPTOP"),
    )
    check(
        render.title_case("Apple's iPhone 15 and OpenAI's macOS review")
        == "Apple's iPhone 15 and OpenAI's macOS Review",
        "作者自己的大小写写法不被打散（iPhone / OpenAI / macOS）",
        render.title_case("Apple's iPhone 15 and OpenAI's macOS review"),
    )
    check(
        render.title_case("the State of AI in 2026") == "The State of AI in 2026",
        "全大写短词当作缩写留着，数字不受影响",
        render.title_case("the State of AI in 2026"),
    )
    check(
        render.title_case("state-of-the-art agents") == "State-of-the-Art Agents",
        "连字符复合词逐段判定",
        render.title_case("state-of-the-art agents"),
    )
    check(
        render.title_case("如何写好 prompt？") == "如何写好 Prompt？",
        "中英混排只动英文，中文与标点原样",
        render.title_case("如何写好 prompt？"),
    )
    check(render.title_case("") == "", "空标题不报错")


def check_stem():
    print("文件名")
    title = "How to get dangerously good with AI agents (Claude, Grok Bot, Gemini etc)"
    check(
        render.stem(title)
        == "How to Get Dangerously Good with AI Agents (Claude, Grok Bot, Gemini Etc)",
        "文件名统一 Title Case，空格、括号、大小写混合词都保留",
        render.stem(title),
    )
    check(
        render.stem("the art of reading") == "The Art of Reading",
        "正文三件的名字按标题改大小写",
        render.stem("the art of reading"),
    )
    check(
        render.stem('A/B: "C"?') == "A B C",
        "文件系统不认的字符换成空格",
        render.stem('A/B: "C"?'),
    )
    check(
        render.stem("Ends with a dot.") == "Ends with a Dot",
        "去掉结尾的句点（末词仍要大写）",
        render.stem("Ends with a dot."),
    )
    check(render.stem("   ") == "article", "空白标题退到 article")
    check(render.stem("CON") == "article", "Windows 保留设备名退到 article")
    check(len(render.stem("x" * 200)) == 90, "过长标题截到 90 字")
    check(render.stem("中文标题") == "中文标题", "中文原样保留")
    # 文件名只改大小写，标题原文另有家（metadata.json 与正文一级标题）
    check(
        render.stem(title).lower() == title.lower(),
        "Title Case 不增删字符，与标题只差大小写",
    )
    check(
        render.stem(title, "AI").startswith("AI - How to Get "),
        "主题前缀顶在最前，标题部分仍是 Title Case",
        render.stem(title, "AI"),
    )
    check(
        render.stem("why small models win on a phone", "Life")
        == "Life - Why Small Models Win on a Phone",
        "前缀 + Title Case 一起生效（前缀由调用方归一，见 scrape.resolve_topic）",
        render.stem("why small models win on a phone", "Life"),
    )
    check(
        len(render.stem("x" * 200, "AI")) == 90,
        "加了前缀总长仍受 90 字约束，前缀不被截掉",
        render.stem("x" * 200, "AI"),
    )
    check(render.stem("x" * 200, "AI").startswith("AI - "), "截断后前缀还在")
    check(render.stem("why agents fail", "  ") == "Why Agents Fail", "空前缀不加 ` - `")
    check(
        render.split_prefix("AI - Why Agents Fail") == "AI"
        and render.split_prefix("Why Agents Fail") == ""
        and render.split_prefix("King - Crimson - Notes") == "King"
        and render.split_prefix("") == "",
        "split_prefix 只认第一段 ` - `",
        render.split_prefix("King - Crimson - Notes"),
    )


def check_pdf():
    print("PDF")
    check("@page" in pdf.PRINT_CSS and "A4" in pdf.PRINT_CSS, "打印样式里写了 A4 页面")
    check("break-inside:avoid" in pdf.PRINT_CSS, "图表与引用块禁止跨页拆分")

    doc = xparse.parse(json.loads(FIXTURE.read_text(encoding="utf-8")))
    page = render.to_html(doc, {}, extra_css="/*MARK*/")
    check("/*MARK*/" in page, "extra_css 追加在正文样式之后")
    check(page.index("/*MARK*/") > page.index("@media"), "追加位置在原有 CSS 之后")
    check("Sample Article" in page, "打印版与阅读版同源，标题一致")

    # 没有可用浏览器时必须给一句人话，而不是抛 traceback
    with tempfile.TemporaryDirectory() as tmp:
        try:
            pdf.build(doc, Path(tmp), exe=str(Path(tmp) / "nope" / "chrome.exe"))
        except pdf.PdfError as exc:
            check("Chrome" in str(exc), "浏览器缺失时报 PdfError 并说明原因", str(exc))
        else:
            check(False, "浏览器缺失时报 PdfError 并说明原因", "没有抛异常")
        check(
            not (Path(tmp) / "_print.html").exists(),
            "失败时不留下 _print.html",
        )


def check_pdf_relative_path():
    print("PDF 相对输出目录")
    doc = xparse.parse(json.loads(FIXTURE.read_text(encoding="utf-8")))
    # 临时目录要建在 cwd 所在盘：Windows 上跨盘算不出相对路径
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        root = Path(tmp).resolve()
        chrome = root / "fake-chrome.exe"
        chrome.write_bytes(b"")
        rel = Path(os.path.relpath(root, Path.cwd()))
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv)
            for arg in argv:
                if arg.startswith("--print-to-pdf="):
                    Path(arg.split("=", 1)[1]).write_bytes(b"%PDF-1.4 fake\n")
            return SimpleNamespace(returncode=0, stderr=b"")

        saved = pdf.subprocess.run
        pdf.subprocess.run = cast("Any", fake_run)
        try:
            built = pdf.build(doc, rel, {}, exe=str(chrome))
        finally:
            pdf.subprocess.run = saved
        check(built.is_absolute(), "相对目录的 PDF 路径转成绝对", str(built))
        check(built.exists() and built.parent == root, "PDF 落在指定目录", str(built))
        check(
            any(
                arg.startswith("--print-to-pdf=")
                and arg.split("=", 1)[1].startswith(str(root))
                for arg in calls[0]
            ),
            "传给浏览器的输出路径是绝对地址",
        )
        check(not (root / "_print.html").exists(), "成功时不留下 _print.html")


def check_md_pdf():
    print("已有 md 出 PDF")
    check(pdf._tighten_line("**加粗 **") == "**加粗** ", "收尾星号前的空白挪到标记外")
    check(pdf._tighten_line("*斜体 *") == "*斜体* ", "斜体同理")
    check(
        pdf._tighten_line("* 列表项 **重点** 后面") == "* 列表项 **重点** 后面",
        "列表符号与正常强调不被误伤",
    )
    check(
        pdf._harden_quotes("> 一\n> 二\n\n正文") == "> 一\\\n> 二\n\n正文",
        "引用块内的换行补成硬换行",
    )
    check(pdf._title_of("# 标题\n\n正文", "fallback") == "标题", "取一级标题当文件名")
    check(pdf._title_of("没有标题", "fallback") == "fallback", "没有标题时退到文件名")
    check(pdf._name_of("how to build", "") == "How to Build", "PDF 名也走 Title Case")
    check(
        pdf._name_of("how to build", "", "AI") == "AI - How to Build",
        "PDF 名带上主题前缀",
        pdf._name_of("how to build", "", "AI"),
    )
    check(
        pdf._name_of("How to Build", "AI - how to build", "AI") == "AI - how to build",
        "旧存档补 PDF 时，只差大小写就沿用 md 现有的文件名",
        pdf._name_of("How to Build", "AI - how to build", "AI"),
    )
    check(
        pdf._name_of("how to build", "另一篇存档") == "How to Build",
        "md 名与标题不同源时按标题取名",
    )
    check(
        pdf._name_of("随笔", "Life - 随笔", "Life") == "Life - 随笔",
        "中文标题也能与前缀对齐",
    )

    with tempfile.TemporaryDirectory() as tmp:
        md = Path(tmp) / "AI - how to build.md"
        md.write_text("# How to Build\n\n正文\n", encoding="utf-8")
        check(pdf._meta_of(md) == {}, "没有 metadata.json 时元信息为空")
        check(
            pdf._topic_of(md) == "AI",
            "没记 metadata 时从 md 文件名继承前缀",
            pdf._topic_of(md),
        )
        (Path(tmp) / "metadata.json").write_text(
            '{"topic":"Travel","cover":"images/cover.jpg"}\n', encoding="utf-8"
        )
        check(
            pdf._topic_of(md) == "Travel",
            "metadata 记了 topic 就以它为准",
            pdf._topic_of(md),
        )
        check(pdf._cover_of(md) == "images/cover.jpg", "同一份 metadata 也供封面")
        (Path(tmp) / "metadata.json").write_text('{"topic":null}\n', encoding="utf-8")
        check(pdf._topic_of(md) == "AI", "topic 为 null 时退回文件名前缀")
        plain = Path(tmp) / "plain.md"
        plain.write_text("# plain\n", encoding="utf-8")
        check(pdf._cover_of(plain) == "", "封面字段缺失时为空")
        check(pdf._topic_of(plain) == "", "文件名没有前缀时不加前缀")
    check(
        pdf._insert_cover("<h1>T</h1><p>x</p>", "images/cover.jpg")
        == '<h1>T</h1><figure><img src="images/cover.jpg" alt="cover"></figure><p>x</p>',
        "封面插在一级标题之后",
    )
    check(pdf._insert_cover("<p>x</p>", "") == "<p>x</p>", "没有封面时原样返回")

    if pdf._pandoc():
        fragment = pdf._md_to_fragment("**粗** 与 *斜*\n\n![配图](images/01.jpg)\n")
        check("<strong>粗</strong>" in fragment, "pandoc 把加粗解析成 strong")
        check("figcaption" not in fragment, "图注被去掉，不会印出「配图」")

    with tempfile.TemporaryDirectory() as tmp:
        md = Path(tmp) / "存档.md"
        md.write_text("# 标题\n\n正文\n", encoding="utf-8")
        check(pdf._cover_of(md) == "", "没有 metadata 时封面为空")
        (Path(tmp) / "metadata.json").write_text(
            '{"cover":"images/cover.jpg"}\n', encoding="utf-8"
        )
        check(pdf._cover_of(md) == "images/cover.jpg", "从 metadata 取封面路径")

        saved = pdf._pandoc
        pdf._pandoc = cast("Any", lambda: None)
        try:
            pdf.build_from_markdown(md)
        except pdf.PdfError as exc:
            check(
                "pandoc" in str(exc), "没有 pandoc 时报 PdfError 并说明原因", str(exc)
            )
        else:
            check(False, "没有 pandoc 时报 PdfError 并说明原因", "没有抛异常")
        finally:
            pdf._pandoc = saved

        try:
            pdf.build_from_markdown(md, exe=str(Path(tmp) / "nope" / "chrome.exe"))
        except pdf.PdfError as exc:
            check("Chrome" in str(exc), "md 出 PDF 也检查浏览器", str(exc))
        else:
            check(False, "md 出 PDF 也检查浏览器", "没有抛异常")
        check(not (Path(tmp) / "_print.html").exists(), "失败时不留下 _print.html")

        (Path(tmp) / "第二篇.md").write_text("# 另一篇\n", encoding="utf-8")
        try:
            pdf.build_from_markdown(Path(tmp))
        except pdf.PdfError as exc:
            check("恰好有一个" in str(exc), "目录里多个 md 时报错而不是猜", str(exc))
        else:
            check(False, "目录里多个 md 时报错而不是猜", "没有抛异常")


def check_webparse():
    print("通用网页提取")
    markup = (
        "<html><head><title>Page Title</title></head><body>"
        "<nav>Menu Link</nav>"
        "<article><h1>Real Title</h1>"
        "<p>First <b>bold</b> para with <a href='/x'>link</a>.</p>"
        "<ul><li>One</li><li>Two</li></ul>"
        "<img src='/img/pic.jpg' width='800'>"
        "</article><footer>Footer junk</footer></body></html>"
    )
    doc = webparse.parse(markup, "https://site.test/post")
    check(doc.title == "Real Title", "标题取 article 里的 h1", doc.title)
    text = " ".join(block.plain() for block in doc.blocks)
    check("Menu Link" not in text, "丢掉 nav")
    check("Footer junk" not in text, "丢掉 footer")
    check("One" in text and "Two" in text, "保留列表项")
    check(len(doc.images) == 1, "保留正文图片", str(len(doc.images)))
    if doc.images:
        check(
            doc.images[0].src == "https://site.test/img/pic.jpg",
            "相对图片地址补全为绝对地址",
            doc.images[0].src,
        )
    bold = [run for block in doc.blocks for run in block.runs if run.bold]
    check(bool(bold), "行内加粗被保留")

    # 没有 <article> 的博客：h1 是站名，文章名在 og:title 里
    page = (
        "<html><head><title>Post Name | Site Name</title>"
        "<meta property='og:title' content='Post Name'></head><body>"
        "<div id='banner'><h1>Site Name</h1></div>"
        "<div class='entry'><p>Body text here.</p></div>"
        "<div class='share-bar'>Share on X</div>"
        "<div class='sidebar'>Archive</div>"
        "</body></html>"
    )
    doc = webparse.parse(page, "https://site.test/post")
    check(doc.title == "Post Name", "标题优先取 og:title 而不是站名 h1", doc.title)
    text = " ".join(block.plain() for block in doc.blocks)
    check("Site Name" not in text, "整页模式下开头的站名 h1 被丢掉")
    check("Body text here." in text, "正文段落保留")
    check("Share on X" not in text, "class 带 share 的容器整棵丢掉")
    check("Archive" not in text, "class 带 sidebar 的容器整棵丢掉")

    # 只有 <title> 时按最长段去站点后缀；main 也当正文容器
    page = (
        "<html><head><title>Real Headline - Site Name</title></head><body>"
        "<main><h1>Real Headline</h1><p>Main body.</p></main>"
        "<div class='promo'>Buy now</div></body></html>"
    )
    doc = webparse.parse(page, "https://site.test/post")
    check(doc.title == "Real Headline", "只有 title 时去掉站点后缀", doc.title)
    text = " ".join(block.plain() for block in doc.blocks)
    check("Buy now" not in text, "有 main 时只留 main 里的块")
    check("Main body." in text, "main 里的正文保留")


def check_hygiene():
    print("卫生")
    home = Path.home()
    needles = {str(home), home.as_posix()}
    offenders = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.suffix not in {".md", ".py", ".json"}:
            continue
        body = path.read_text(encoding="utf-8", errors="replace")
        if any(needle in body for needle in needles if needle):
            offenders.append(str(path.relative_to(ROOT)))
    check(not offenders, "包内没有本机绝对路径", ", ".join(offenders))

    empty = [
        str(path.relative_to(ROOT))
        for path in sorted(ROOT.rglob("*"))
        if path.is_dir() and not any(path.iterdir())
    ]
    check(not empty, "没有空目录", ", ".join(empty))

    check(
        all(
            path.suffix == ".py"
            for path in (ROOT / "scripts").iterdir()
            if path.is_file()
        ),
        "scripts/ 下只有 .py",
    )


def check_regressions():
    """四条规定性修复的负样本：改回旧写法就会红。"""
    # Draft.js 的 offset/length 是 UTF-16 code unit：emoji 占 2 unit、1 个码点。
    text = "a😀bc"
    runs = xparse.build_runs(
        text, [{"offset": 3, "length": 2, "style": "Bold"}], [], {}
    )
    check(
        [(run.text, run.bold) for run in runs] == [("a😀", False), ("bc", True)],
        "UTF-16 偏移：emoji 之后加粗落点正确",
        repr(runs),
    )
    # article 解析失败时只剩一条长文链接，不能当正文交给下游。
    stub = xparse.Doc(
        title="t",
        blocks=[xparse.Block("p", [xparse.Run("https://x.com/i/article/123")])],
    )
    check(not scrape._has_body(stub), "X 回退：长文链接占位不算正文")
    real = xparse.Doc(title="t", blocks=[xparse.Block("p", [xparse.Run("正文")])])
    check(scrape._has_body(real), "X 回退：真正文被接受")
    # 段中图在 <img> 处先到，收尾时要按 run 位置插回文字之间。
    doc = webparse.parse(
        "<article><p>前<img src='https://img.test/a.png'>后</p></article>",
        "https://site.test/",
    )
    kinds = [(block.kind, block.plain()) for block in doc.blocks]
    check(
        kinds == [("p", "前"), ("img", ""), ("p", "后")],
        "图文顺序：段中图夹在前后文字之间",
        repr(kinds),
    )
    # 封面：media_id 能查到时优先，media_info 只是回退。
    payload = {
        "tweet": {
            "article": {
                "title": "t",
                "cover_media": {
                    "media_id": "7",
                    "media_info": {"original_img_url": "https://img.test/stall.jpg"},
                },
                "media_entities": [
                    {
                        "media_id": "7",
                        "media_info": {
                            "original_img_url": "https://img.test/cover.jpg"
                        },
                    }
                ],
                "content": {"blocks": [], "entityMap": {}},
            }
        }
    }
    cover = xparse.parse(payload).cover
    check(
        cover == "https://img.test/cover.jpg",
        "封面回退：media_id 命中优先于 media_info",
        str(cover),
    )

    # 视频（DraftTweetGif）：mediaId 是数字 snowflake，media_entities 只有 base64
    # id，对不上；静帧藏在 preview_image；封面可能也混在 media_entities 里。
    video_payload = {
        "tweet": {
            "article": {
                "title": "v",
                "cover_media": {
                    "media_id": "9",
                    "media_info": {"original_img_url": "https://img.test/cover.jpg"},
                },
                "media_entities": [
                    {
                        "id": "base64-cover",
                        "media_id": "9",
                        "media_info": {
                            "original_img_url": "https://img.test/cover.jpg"
                        },
                    },
                    {
                        "id": "base64-gif-1",
                        "media_info": {
                            "preview_image": {
                                "original_img_url": "https://img.test/gif1.jpg"
                            },
                            "variants": [{"content_type": "video/mp4"}],
                        },
                    },
                    {
                        "id": "base64-gif-2",
                        "media_info": {
                            "preview_image": {
                                "original_img_url": "https://img.test/gif2.jpg"
                            }
                        },
                    },
                ],
                "content": {
                    "blocks": [
                        {
                            "type": "atomic",
                            "text": " ",
                            "entityRanges": [{"key": 0, "offset": 0, "length": 1}],
                        },
                        {
                            "type": "atomic",
                            "text": " ",
                            "entityRanges": [{"key": 1, "offset": 0, "length": 1}],
                        },
                    ],
                    "entityMap": [
                        {
                            "key": 0,
                            "value": {
                                "type": "MEDIA",
                                "data": {
                                    "mediaItems": [{"mediaId": "2127137231911415809"}]
                                },
                            },
                        },
                        {
                            "key": 1,
                            "value": {
                                "type": "MEDIA",
                                "data": {
                                    "mediaItems": [{"mediaId": "2127138418505244672"}]
                                },
                            },
                        },
                    ],
                },
            }
        }
    }
    vdoc = xparse.parse(video_payload)
    got = [block.src for block in vdoc.blocks if block.kind == "img"]
    check(
        got == ["https://img.test/gif1.jpg", "https://img.test/gif2.jpg"],
        "视频回退：按序取 preview_image 静帧，跳过封面",
        repr(got),
    )
    check(not vdoc.unresolved_media, "视频回退：不留 unresolved_media")

    # atomic 不只挂媒体：提示词/代码是 MARKDOWN 实体，外层围栏要剥掉后落成 code 块。
    md_payload = {
        "tweet": {
            "article": {
                "title": "m",
                "content": {
                    "blocks": [
                        {
                            "type": "unstyled",
                            "text": "paste this:",
                            "inlineStyleRanges": [],
                            "entityRanges": [],
                        },
                        {
                            "type": "atomic",
                            "text": " ",
                            "entityRanges": [{"key": 0, "offset": 0, "length": 1}],
                        },
                    ],
                    "entityMap": [
                        {
                            "key": 0,
                            "value": {
                                "type": "MARKDOWN",
                                "data": {"markdown": "```\nline one\nline two\n```"},
                            },
                        }
                    ],
                },
            }
        }
    }
    mdoc = xparse.parse(md_payload)
    got = [(block.kind, block.plain()) for block in mdoc.blocks]
    check(
        got == [("p", "paste this:"), ("code", "line one\nline two")],
        "MARKDOWN 实体：atomic 落成 code 块并剥掉外层围栏",
        repr(got),
    )


def main():
    print(f"doc-scrape 自检 @ {ROOT.name}\n")
    check_identity()
    check_fixture_parse()
    check_fixture_render()
    check_bundle()
    check_slug()
    check_topic()
    check_title_case()
    check_stem()
    check_pdf()
    check_pdf_relative_path()
    check_md_pdf()
    check_webparse()
    check_regressions()
    check_hygiene()
    print()
    if FAILS:
        print(f"{len(FAILS)} 项失败：")
        for item in FAILS:
            print(f"  - {item}")
        return 1
    print("全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
