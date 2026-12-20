# markdown 合册 → 中文 PDF（模板脚本）

同样是**完整模板脚本**：把下面 `python` 围栏里的代码存成 `md_to_pdf.py` 再运行。它落在
`references/` 而不是 `scripts/`，因为仓库硬规则要求 `scripts/*.py` 只用标准库，而这里的
排版与字体处理没有标准库替代。

依赖：`uv pip install --system reportlab fonttools`；目录书签（outline）另需 `pymupdf`，
**没装也能出 PDF**——脚本会打印一行「未安装 pymupdf，跳过书签写入」并继续，此时成品有目录页
但没有阅读器侧边书签。要让书签生效就补装：`uv pip install --system pymupdf`。

## 用法

```bash
python md_to_pdf.py "第1章*.md" "第2章*.md" ... "附录*.md" -o 总结.pdf \
    --title "《书名》知识点总结" --author "作者（出版社，年份）" \
    --note "覆盖与断档说明" --merged-md 合并版.md
```

参数：位置参数按给定顺序取 md（也可传目录，按文件名排序）；`-o/--out` 必填；
`--title/--author/--note` 进封面；`--paper a4|letter`；`--merged-md` 顺带保存合并后的 md。
**传目录时注意别把上一轮生成的合并版 md 混进去**，否则整本重复一遍。

脚本负责：合并、封面、静态目录（两轮构建迭代至页码收敛）、H1/H2 书签、页码、A4 排版、
CJK 字体探测（雅黑→SimHei→SimSun→PingFang→Noto）与缺字形替换。运行日志出现非预期的
`缺字形已替换为 ?: ...` 时，把该字符补进 `SUBS` 表重跑。

## 改脚本时勿回退的七个坑

- 读 md 一律 `utf-8-sig`：PowerShell 写出的 UTF-8 带 BOM，会让首行 H1 解析不出来。
- `ParagraphStyle` 首参必须传 name（reportlab ≥5 起），否则样式静默不生效。
- 引用块的多行要逐行转义后再以 `<br/>` 连接，整段转义会把标签吃掉。
- 表格用 `repeatRows=1`，否则跨页后表头消失。
- 不用 `multiBuild`：TOC 条目跨 pass 行为不可靠，已改成两轮收敛 + PyMuPDF 写书签。
- 有序列表的数字标记要拼回正文：只判断 `isdigit()` 却不把 `1.` 带进去，编号会在 PDF 里整体
  消失，步骤题就分不出先后；缩进档位按两个空格计一档，md 的常见写法正是两空格嵌套。
- 「目录」标题不要复用 `H1` 样式：`afterFlowable` 按样式名收集书签，复用会让目录页把自己
  也写进目录表和书签树。

## 完整脚本（模板）

```python
"""按顺序合并多个 markdown 并渲染为带封面/目录/书签/页码的 PDF（CJK 友好）。

用法：
  python md_to_pdf.py 第1章.md 第2章.md ... -o 总结.pdf
  python md_to_pdf.py "D:\\docs\\章节目录\\" -o 总结.pdf          # 目录按文件名排序
  选项：
    --title / --author / --note   封面标题、作者行、说明行
    --merged-md PATH              同时输出合并后的 md（章节间以 --- 分隔）
    --paper a4|letter

依赖：uv pip install --system reportlab fonttools
Markdown 子集：# ## ### 标题、> 引用、有序/无序列表（含缩进，编号原样保留）、| 表格、
**加粗**、`代码`；其余按普通段落。
"""

import argparse
import glob
import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

try:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4, LETTER
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.pdfmetrics import registerFontFamily
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        BaseDocTemplate,
        Frame,
        PageBreak,
        PageTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
    )
except ImportError:
    sys.exit("缺少依赖，请先: uv pip install --system reportlab fonttools")

# 目标字体缺字形时的同义替换（避免豆腐块）
SUBS = {
    "≙": "≈",
    "∩": "相交",
    "▶": ">",
    "²": "^2",
    "³": "^3",
    "−": "-",
    "′": "'",
    "⇔": "当且仅当",
    "⇒": "=>",
    "①": "(1)",
    "⚠️": "【注意】",
    "⚠": "【注意】",
    "↔": "<-",
    "●": "•",
}

FONT_CANDIDATES = [  # (regular, bold, subfontIndex)
    (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc", 0),
    (r"C:\Windows\Fonts\SIMHEI.TTF", None, 0),
    (r"C:\Windows\Fonts\simsun.ttc", None, 0),
    ("/System/Library/Fonts/PingFang.ttc", None, 2),
    (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        2,
    ),
]


def register_cjk_font():
    for reg, bold, idx in FONT_CANDIDATES:
        if os.path.exists(reg):
            pdfmetrics.registerFont(TTFont("CJK", reg, subfontIndex=idx))
            if bold and os.path.exists(bold):
                pdfmetrics.registerFont(TTFont("CJK-Bold", bold, subfontIndex=idx))
            else:
                pdfmetrics.registerFont(TTFont("CJK-Bold", reg, subfontIndex=idx))
            registerFontFamily(
                "CJK",
                normal="CJK",
                bold="CJK-Bold",
                italic="CJK",
                boldItalic="CJK-Bold",
            )
            return reg
    sys.exit(
        "未找到可用中文字体（Windows: msyh.ttc / macOS: PingFang.ttc / Linux: NotoCJK）"
    )


def check_missing_glyphs(text, font_path, subfont_index=0):
    try:
        from fontTools.ttLib import TTFont as FTFont

        ft = FTFont(font_path, fontNumber=subfont_index, lazy=True)
        cmap = ft.getBestCmap()
        return sorted({c for c in set(text) if ord(c) > 32 and ord(c) not in cmap})
    except Exception as exc:  # noqa: BLE001
        # 字形检查是加分项：fontTools 缺失或解析失败都不该挡住出图，只报告一声。
        print(f"（跳过字形检查: {exc}）")
        return []


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def inline(t):
    t = esc(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    return t


def parse_markdown(text, S, usable_width):
    """md 子集 -> story 元素列表（H1 前自动分页）。"""

    def list_style(depth):
        return ParagraphStyle(
            f"L{depth}",
            parent=S["Body"],
            leftIndent=10 + depth * 14,
            firstLineIndent=0,
            spaceAfter=3,
        )

    story = []
    lines = text.split("\n")
    i, first_h1 = 0, True
    para_buf, quote_buf = [], []

    def flush_para():
        nonlocal para_buf
        if para_buf:
            story.append(Paragraph(inline(" ".join(para_buf)), S["Body"]))
            para_buf = []

    def flush_quote():
        nonlocal quote_buf
        if quote_buf:
            story.append(
                Paragraph("<br/>".join(inline(q) for q in quote_buf), S["Quote"])
            )
            quote_buf = []

    while i < len(lines):
        ln = lines[i].rstrip()
        s = ln.strip()
        if not s or s == "---":
            flush_para()
            flush_quote()
            i += 1
            continue
        if s.startswith("# "):
            flush_para()
            flush_quote()
            if not first_h1:
                story.append(PageBreak())
            first_h1 = False
            story.append(Paragraph(inline(s[2:]), S["H1"]))
        elif s.startswith("## "):
            flush_para()
            flush_quote()
            story.append(Paragraph(inline(s[3:]), S["H2"]))
        elif s.startswith("### "):
            flush_para()
            flush_quote()
            story.append(Paragraph(inline(s[4:]), S["H3"]))
        elif s.startswith(">"):
            flush_para()
            quote_buf.append(s.lstrip("> ").strip())
        elif s.startswith("|"):
            flush_para()
            flush_quote()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not re.match(r"^[\s:\-]+$", "".join(cells)):
                    rows.append([re.sub(r"\*\*(.+?)\*\*", r"\1", c) for c in cells])
                i += 1
            if rows:
                ncol = max(len(r) for r in rows)
                rows = [r + [""] * (ncol - len(r)) for r in rows]
                tbl = Table(
                    [[Paragraph(inline(c), S["Body"]) for c in r] for r in rows],
                    colWidths=[usable_width / ncol] * ncol,
                    repeatRows=1,
                )
                tbl.setStyle(
                    TableStyle(
                        [
                            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#888888")),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dfe7f2")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("TOPPADDING", (0, 0), (-1, -1), 3),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                        ]
                    )
                )
                story.append(tbl)
                story.append(Spacer(1, 6))
            continue
        else:
            m = re.match(r"^(\s*)([-*]|\d+\.)\s+(.*)$", ln)
            if m:
                flush_para()
                flush_quote()
                depth = min(len(m.group(1)) // 2, 3)
                marker, content = m.group(2), m.group(3)
                bullet = f"{marker} {content}" if marker[0].isdigit() else "• " + content
                story.append(Paragraph(inline(bullet), list_style(depth)))
            else:
                flush_quote()
                para_buf.append(s)
        i += 1
    flush_para()
    flush_quote()
    return story


def build_pdf(files, out_pdf, title, author, note, paper="a4", merged_md=None):
    chunks = []
    for f in files:
        with open(f, encoding="utf-8-sig") as fh:  # utf-8-sig：兼容带 BOM 的文件
            chunks.append(fh.read().rstrip())
    merged = "\n\n---\n\n".join(chunks) + "\n"
    merged = merged.replace("\ufeff", "")
    if merged_md:
        with open(merged_md, "w", encoding="utf-8") as fh:
            fh.write(merged)
        print(f"wrote {merged_md} ({len(merged)} chars)")

    font_path = register_cjk_font()
    text = merged
    for k, v in SUBS.items():
        text = text.replace(k, v)
    missing = check_missing_glyphs(text, font_path)
    if missing:
        print("缺字形已替换为 ?: " + "".join(missing))
        for c in missing:
            text = text.replace(c, "?")

    S = {
        "H1": ParagraphStyle(
            "H1",
            fontName="CJK",
            fontSize=17,
            leading=24,
            spaceBefore=6,
            spaceAfter=12,
            textColor=colors.HexColor("#1a355e"),
        ),
        "H2": ParagraphStyle(
            "H2",
            fontName="CJK",
            fontSize=13,
            leading=19,
            spaceBefore=10,
            spaceAfter=6,
            textColor=colors.HexColor("#1a355e"),
        ),
        "H3": ParagraphStyle(
            "H3",
            fontName="CJK",
            fontSize=11.5,
            leading=16,
            spaceBefore=8,
            spaceAfter=4,
            textColor=colors.HexColor("#274570"),
        ),
        "Body": ParagraphStyle(
            "Body",
            fontName="CJK",
            fontSize=10,
            leading=15.5,
            spaceAfter=5,
            alignment=TA_LEFT,
        ),
        "Quote": ParagraphStyle(
            "Quote",
            fontName="CJK",
            fontSize=9,
            leading=13.5,
            leftIndent=10,
            spaceAfter=6,
            textColor=colors.HexColor("#444444"),
        ),
    }

    pagesize = A4 if paper == "a4" else LETTER
    usable = pagesize[0] - 3.8 * cm

    class BookDoc(BaseDocTemplate):
        def afterFlowable(self, flowable):
            if isinstance(flowable, Paragraph) and flowable.style.name in ("H1", "H2"):
                lvl = 0 if flowable.style.name == "H1" else 1
                self._recs.append((lvl, flowable.getPlainText(), self.page))

    def on_page(canv, doc_):
        canv.saveState()
        canv.setFont("CJK", 8.5)
        canv.setFillColor(colors.HexColor("#666666"))
        canv.drawCentredString(
            pagesize[0] / 2, 1.0 * cm, f"第 {canv.getPageNumber()} 页"
        )
        canv.restoreState()

    toc0 = ParagraphStyle(
        "toc0", fontName="CJK-Bold", fontSize=11, leading=17, spaceBefore=5
    )
    toc1 = ParagraphStyle(
        "toc1", fontName="CJK", fontSize=9.5, leading=14, leftIndent=16
    )
    tocpg = ParagraphStyle(
        "tocpg", fontName="CJK", fontSize=9.5, leading=14, alignment=2
    )

    def make_story(toc_entries):
        """每轮全新构建 flowables（跨 build 复用会残留状态）。"""
        st = [
            Spacer(1, 4.5 * cm),
            Paragraph(
                esc(title),
                ParagraphStyle(
                    "ct",
                    fontName="CJK-Bold",
                    fontSize=21,
                    leading=32,
                    alignment=TA_CENTER,
                    textColor=colors.HexColor("#1a355e"),
                ),
            ),
        ]
        if author:
            st.append(Spacer(1, 1.2 * cm))
            st.append(
                Paragraph(
                    esc(author),
                    ParagraphStyle(
                        "ca",
                        fontName="CJK",
                        fontSize=11,
                        leading=18,
                        alignment=TA_CENTER,
                    ),
                )
            )
        if note:
            st.append(Spacer(1, 0.6 * cm))
            st.append(
                Paragraph(
                    esc(note),
                    ParagraphStyle(
                        "cn",
                        fontName="CJK",
                        fontSize=9,
                        leading=15,
                        alignment=TA_CENTER,
                        textColor=colors.HexColor("#666666"),
                    ),
                )
            )
        st.append(PageBreak())
        toc_head = ParagraphStyle("TocHeading", parent=S["H1"])
        st.append(Paragraph("目录", toc_head))
        if toc_entries:
            rows = [
                [
                    Paragraph(esc(t), toc0 if lvl == 0 else toc1),
                    Paragraph(str(page), tocpg),
                ]
                for lvl, t, page in toc_entries
            ]
            tbl = Table(rows, colWidths=[usable - 1.8 * cm, 1.8 * cm], hAlign="LEFT")
            tbl.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 1),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                    ]
                )
            )
            st.append(tbl)
        st.append(PageBreak())
        st.extend(parse_markdown(text, S, usable))
        return st

    # 不用 multiBuild（reportlab 5.1.x 会跨 pass 累积页面）：
    # 静态目录表 + 迭代重排，直到 标题→页码 序列稳定。
    prev, final = None, []
    for _ in range(6):
        doc = BookDoc(
            out_pdf,
            pagesize=pagesize,
            leftMargin=1.9 * cm,
            rightMargin=1.9 * cm,
            topMargin=2.0 * cm,
            bottomMargin=2.0 * cm,
            title=title,
            author=author,
        )
        doc._recs = []
        frame = Frame(
            doc.leftMargin,
            doc.bottomMargin + 0.5 * cm,
            doc.width,
            doc.height - 0.5 * cm,
            id="main",
        )
        doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=on_page)])
        doc.build(make_story(prev))
        cur = tuple(doc._recs)
        if cur == prev:
            final = list(cur)
            break
        prev = cur
    write_outline(out_pdf, final or list(prev))
    print(f"PDF done: {out_pdf} ({os.path.getsize(out_pdf)} bytes)")


def write_outline(pdf_path, records):
    """用最后一轮 pass 收集的 (level, title, page) 由 PyMuPDF 一次性写入书签。"""
    try:
        import pymupdf
    except ImportError:
        print("（未安装 pymupdf，跳过书签写入；目录页不受影响）")
        return
    if not records:
        return
    d = pymupdf.open(pdf_path)
    n = d.page_count
    toc = [[lvl + 1, txt, min(max(int(page), 1), n)] for lvl, txt, page in records]
    d.set_toc(toc)
    tmp = pdf_path + ".outline.tmp"
    d.save(tmp, garbage=4, deflate=True)
    d.close()
    os.replace(tmp, pdf_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "inputs", nargs="+", help="md 文件（按给定顺序）或目录（按文件名排序）"
    )
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--title", default="文档总结")
    ap.add_argument("--author", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--paper", choices=["a4", "letter"], default="a4")
    ap.add_argument("--merged-md", help="同时保存合并后的 md 到此路径")
    args = ap.parse_args()

    files = []
    for p in args.inputs:
        if os.path.isdir(p):
            files.extend(sorted(glob.glob(os.path.join(p, "*.md"))))
        else:
            files.extend(sorted(glob.glob(p)) if any(c in p for c in "*?[") else [p])
    files = [f for f in files if os.path.isfile(f)]
    if not files:
        sys.exit("未找到 md 输入")
    build_pdf(
        files, args.out, args.title, args.author, args.note, args.paper, args.merged_md
    )


if __name__ == "__main__":
    main()
```
