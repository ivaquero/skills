# docx → 带结构标记文本（模板脚本）

本文件放的是**完整模板脚本**，不是片段：把下面 `python` 围栏里的代码原样存成
`docx_to_marked_text.py` 再运行。它刻意不在 `scripts/` 里——仓库硬规则要求
`scripts/*.py` 只用标准库，而这份脚本必须依赖 `python-docx`（读 Word 对象树没有
标准库替代），所以按模板交付、由调用方落地成文件。

依赖：`uv pip install --system python-docx`

## 用法

```bash
python docx_to_marked_text.py a.docx b.docx c.docx --out merged.txt --index
python docx_to_marked_text.py <各docx> --peek 3
```

四个开关：`--out` 合并输出路径；`--keep-code` 保留代码段（默认压成 `<<CODE>>` 占位以省
上下文）；`--peek N` 只打印每卷首尾各 N 段、不落盘就返回，用来判分卷覆盖范围与**断档**；
`--index` 按**输出文件自身的行号**打印 H1/H2（合并时即 merged 文件的行号，
`===== FILE: 名 =====` 是分卷界），可直接拿去分块读。位置参数可给多个 docx，也接受 glob 与目录（目录取其下
`*.docx`），按给定顺序拼接。

标记约定：一级/二级标题写成 `##<H1>` / `##<H2>` 前缀行（便于 Grep 定位章界），表格压平为
`[TABLE] … [/TABLE]` 且**每张表只取前 50 行**——长表截断是为了不让一张索引表吃掉整轮上下文；
其余样式写成 `[样式名] …` 前缀；正文之外的内容另用 `[公式]` / `[框]` / `[嵌套表: …]` / `[脚注 n]` / `[尾注 n]` / `[批注 n]` 六种前缀补出。
不给 `--out` 时不合并，而是在每个 docx 旁各写一个同名 `.txt`；
缺 `python-docx` 时脚本直接退出并打印安装命令，不留半成品。

## 抽取边界

`python-docx` 的 `Paragraph.text` 只看段落自己的直接 run，`Cell.text` 只看单元格里自己的段落，
脚注尾注与批注又住在 `word/footnotes.xml`、`word/comments.xml` 这类独立 part 里——照字面用这两个属性抽正文，
**这五类内容会静默消失**。图书的边栏定理、表格里的答案小表、脚注中的补充证明、数学书的公式、
审稿版留下的批注恰好常是这五种，所以模板专门处理了它们（2026-12-11 用合成 docx 实跑校准，见下）：

- **OMML 公式**（`m:oMath`）：`math_text()` 线性化——分式 `(a)/(b)`、上下标 `x^(y)` / `x_(y)`、
  根号 `sqrt(...)` 与 `root[3](...)`、括号 `m:d`、函数 `m:func`、求和积分 `∑(下:上)(体)`；
  认不出的结构退化为按顺序拼 `m:t`。这是**保住结构与操作数关系**，不是排版还原，
  要精确复现公式仍得回看原件（或走 LaTeX 转换）。
- **文本框 / 浮动形状**（`w:txbxContent`）：按框内段落逐段输出 `[框] …`，紧跟其宿主段落。
- **单元格里的内层表**：以 `[嵌套表: 第r行第c列]` 起头、后跟独立 `[TABLE]` 块，递归到底。
- **脚注 / 尾注**：读对应 part，跳过 `w:type` 占位（separator 之类），按文档顺序重排编号，
  在被引用处输出 `[脚注 1] …`；`[脚注 n]` 的 n 与 Word 显示一致，因为 Word 也是按 part 内出现顺序编号。
- **批注**：读 `word/comments.xml`，按 part 内出现顺序编号，在被引用段落处输出 `[批注 n] 作者: 内容`，
  单条超过 200 字截断加省略号。**批注是别人的话、不是原文**——写总结时不得当成书中论述引用，
  只能当作"这里有争议/这里有编辑意见"的线索。

仍然抽不出来的（换工具或直接看原件，别当作原文没有）：图片里的文字、嵌入对象（Excel 图表等）、
SmartArt 与图示内部文字、页眉页脚正文。`--peek` 只采样正文段落，但它会打印
`表 / 文本框 / 注 / 公式 / 批注` 的计数并提示——计数非零就说明这卷有正文之外的内容，必须走 `--out` 全量转换再读。

## 完整脚本（模板）

```python
"""docx -> 带结构标记的纯文本，用于长篇文档的章节定位与逐章精读。

用法：
  python docx_to_marked_text.py a.docx [b.docx ...] [--out merged.txt]
  选项：
    --out PATH      所有输入合并写入一个 txt，段间插入 "===== FILE: 名 ====="
                    （默认：每个 docx 旁边生成同名 .txt）
    --keep-code     保留代码段原文（默认以 <<CODE>> 占位，正文精读更省上下文）
    --peek N        只打印每个文件首尾各 N 个非空段落（多卷衔接/断档检测），不写文件
    --index         在写出后按输出文件的真实行号打印 H1/H2（章节边界定位；
                    多卷合一时行号直接指向 merged 文件，FILE 行即分卷界）

输出标记约定：
  ##<H1> xxx        Heading 1 样式段落（章标题）；H2/H3... 同理
  [StyleName] xxx   非正文样式（如 Title、Caption）段落
  <<CODE>>          一个代码段落（Source Code 样式）被跳过；--keep-code 时输出 [CODE] 原文
  [TABLE] ... [/TABLE]  表格，行内单元格以 " | " 分隔（合并单元格已去重）
  [框] xxx          文本框/浮动形状（边栏、定理框）里的段落，紧跟它所在段落之后
  [嵌套表: 第r行第c列] + [TABLE] ...  单元格里的内层表，作为独立表块补在后面
  [脚注 n] / [尾注 n] xxx  该段落引用到的脚注/尾注正文，编号按文档顺序重排
  [公式] (a+b)/(c-d)  OMML 公式线性化（分式/上下标/根号/求和），非排版还原
  [批注 n] 作者: xxx  该段落挂的批注，单条超 200 字截断；批注是别人的话，不是原文
"""

import argparse
import glob
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

try:
    from docx import Document
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph
except ImportError:
    sys.exit("缺少 python-docx，请先: uv pip install --system python-docx")

BODY_STYLES = {"Normal", "Body Text", "First Paragraph", "Compact", "Block Text"}
CODE_STYLE_HINTS = ("source code", "code block")


def flat(el):
    """元素内所有 w:t 拼成一行——连 python-docx 读不到的文本框文字一起。"""
    return " ".join("".join(t.text or "" for t in el.iter(qn("w:t"))).split())


def box_lines(el):
    """文本框/浮动形状里的段落。段落的 .text 只认自己的直接 run，边栏会整块蒸发。"""
    out = []
    for box in el.iter(qn("w:txbxContent")):
        for p in box.iter(qn("w:p")):
            t = flat(p)
            if t:
                out.append(f"[框] {t}")
    return out


def note_map(doc):
    """脚注/尾注正文住在独立 part 里，块遍历走不到；先按文档顺序编号建表。"""
    notes = {}
    for attr, kind, label in (("FOOTNOTES", "f", "脚注"), ("ENDNOTES", "e", "尾注")):
        rel = getattr(RT, attr, None)
        if rel is None:
            continue
        try:
            part = doc.part.part_related_by(rel)
        except KeyError:
            continue
        except ValueError:
            continue
        n = 0
        for el in parse_xml(part.blob):
            if el.tag.split("}")[-1] not in ("footnote", "endnote"):
                continue
            if el.get(qn("w:type")):  # separator 一类的占位不是真注
                continue
            text = flat(el)
            if text:
                n += 1
                notes[(kind, el.get(qn("w:id")))] = (f"{label} {n}", text)
    return notes


def note_lines(el, notes):
    """段落或单元格里每个注引用回填一行；脚注与尾注的 id 会撞，故按 kind 分开查。"""
    out, seen = [], set()
    for tag, kind in (("footnoteReference", "f"), ("endnoteReference", "e")):
        for ref in el.iter(qn("w:" + tag)):
            rid = ref.get(qn("w:id"))
            if (kind, rid) in seen:
                continue
            seen.add((kind, rid))
            hit = notes.get((kind, rid))
            if hit:
                out.append(f"[{hit[0]}] {hit[1]}")
    return out


def math_text(el):
    """OMML 公式线性化：分式 (a)/(b)、上下标 x^(y) x_(y)、根号 sqrt(...)、求和 ∑(下:上)(体)。

    只保证「结构与操作数关系不丢」，不追求排版还原——真正的公式还原不在本模板范围内。
    未识别的结构退化为按文档顺序拼接 m:t，宁可糙也不要整条消失。
    """
    tag = el.tag.split("}")[-1]
    if tag == "t":
        return el.text or ""
    if tag == "f":
        num, den = el.find(qn("m:num")), el.find(qn("m:den"))
        return f"({math_text(num)})/({math_text(den)})"
    if tag in ("sSup", "sSub", "sSubSup"):
        base, sup, sub = el.find(qn("m:e")), el.find(qn("m:sup")), el.find(qn("m:sub"))
        out = math_text(base) if base is not None else ""
        if sub is not None:
            out += f"_({math_text(sub)})"
        if sup is not None:
            out += f"^({math_text(sup)})"
        return out
    if tag == "rad":
        deg, body = el.find(qn("m:deg")), el.find(qn("m:e"))
        head = "sqrt" if not (deg is not None and math_text(deg)) else f"root[{math_text(deg)}]"
        return f"{head}({math_text(body)})"
    if tag == "d":
        return "(" + " , ".join(math_text(e) for e in el.findall(qn("m:e"))) + ")"
    if tag == "nary":
        chr_el = el.find(f"{qn('m:naryPr')}/{qn('m:chr')}")
        sym = (chr_el.get(qn("m:val")) if chr_el is not None else "") or "∫"
        sub, sup = el.find(qn("m:sub")), el.find(qn("m:sup"))
        body = el.find(qn("m:e"))
        if sub is not None or sup is not None:
            return f"{sym}({math_text(sub)}:{math_text(sup)})({math_text(body)})"
        return f"{sym}({math_text(body)})"
    if tag == "func":
        name, arg = el.find(qn("m:fName")), el.find(qn("m:e"))
        return f"{math_text(name)}({math_text(arg)})"
    return "".join(math_text(c) for c in el)


def formula_lines(el):
    """正文里的 OMML 公式。python-docx 的 .text 只读 w:t，m:t 一个字都不会进输出。"""
    out = []
    for om in el.iter(qn("m:oMath")):
        t = " ".join(math_text(om).split())
        if t:
            out.append(f"[公式] {t}")
    return out


def comment_map(doc):
    """批注正文在 word/comments.xml，按 part 内出现顺序编号；单条截断防长篇闲聊挤爆上下文。"""
    rel = getattr(RT, "COMMENTS", None)
    if rel is None:
        return {}
    try:
        part = doc.part.part_related_by(rel)
    except KeyError:
        return {}
    out, n = {}, 0
    for el in parse_xml(part.blob):
        if el.tag.split("}")[-1] != "comment":
            continue
        text = flat(el)
        if not text:
            continue
        n += 1
        if len(text) > 200:
            text = text[:200] + "…"
        out[el.get(qn("w:id"))] = (f"批注 {n}", el.get(qn("w:author")) or "", text)
    return out


def comment_lines(el, cmts):
    out, seen = [], set()
    for ref in el.iter(qn("w:commentReference")):
        cid = ref.get(qn("w:id"))
        if cid in seen:
            continue
        seen.add(cid)
        hit = cmts.get(cid)
        if hit:
            who = f"{hit[1]}: " if hit[1] else ""
            out.append(f"[{hit[0]}] {who}{hit[2]}")
    return out


def cell_text(cell, notes, cmts):
    parts = [" ".join(p.text.split()) for p in cell.paragraphs if p.text.strip()]
    parts.extend(box_lines(cell._tc))
    parts.extend(note_lines(cell._tc, notes))
    parts.extend(formula_lines(cell._tc))
    parts.extend(comment_lines(cell._tc, cmts))
    return " ".join(parts)


def table_lines(tbl, notes, cmts, label="[TABLE]"):
    lines = [label]
    for row in tbl.rows[:50]:
        cells, seen = [], set()
        for c in row.cells:
            if id(c._tc) in seen:
                continue
            seen.add(id(c._tc))
            cells.append(cell_text(c, notes, cmts))
        lines.append(" | ".join(cells))
    lines.append("[/TABLE]")
    return lines


def nested_lines(tbl, notes, cmts):
    """单元格里的内层表：Cell.text 不含它们，逐格补成独立表块并标注出处。"""
    out = []
    for r, row in enumerate(tbl.rows, start=1):
        seen = set()
        for c, cell in enumerate(row.cells, start=1):
            if id(cell._tc) in seen:
                continue
            seen.add(id(cell._tc))
            for sub in cell.tables:
                out.append(f"[嵌套表: 第{r}行第{c}列]")
                out.extend(table_lines(sub, notes, cmts))
                out.extend(nested_lines(sub, notes, cmts))
    return out


def iter_blocks(doc):
    """按正文原始顺序遍历段落与表格。"""
    for child in doc.element.body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            yield Paragraph(child, doc)
        elif tag == "tbl":
            yield Table(child, doc)


def convert(path, keep_code=False):
    doc = Document(path)
    notes = note_map(doc)
    cmts = comment_map(doc)
    lines = []
    for block in iter_blocks(doc):
        if isinstance(block, Table):
            lines.extend(table_lines(block, notes, cmts))
            lines.extend(nested_lines(block, notes, cmts))
            continue
        text = block.text.strip()
        extra = (
            formula_lines(block._p)
            + box_lines(block._p)
            + note_lines(block._p, notes)
            + comment_lines(block._p, cmts)
        )
        if not text and not extra:
            continue
        style = (block.style.name or "") if block.style else ""
        low = style.strip().lower()
        if text:
            if low in CODE_STYLE_HINTS:
                lines.append(
                    f"[CODE] {' '.join(text.split())}" if keep_code else "<<CODE>>"
                )
            elif style.startswith("Heading"):
                lvl = style.replace("Heading", "").strip() or "1"
                lines.append(f"\n##<H{lvl}> {text}")
            elif style.strip() in BODY_STYLES:
                lines.append(" ".join(text.split()))
            else:
                lines.append(f"[{style}] {' '.join(text.split())}")
        lines.extend(extra)
    return lines


def expand_inputs(patterns):
    for p in patterns:
        if not any(ch in p for ch in "*?[") and not os.path.exists(p):
            sys.exit(f"找不到输入: {p}")
    files = []
    for p in patterns:
        if any(ch in p for ch in "*?["):
            files.extend(sorted(glob.glob(p)))
        elif os.path.isdir(p):
            files.extend(sorted(glob.glob(os.path.join(p, "*.docx"))))
        else:
            files.append(p)
    files = [f for f in files if f.lower().endswith(".docx")]
    for p in patterns:
        if not any(ch in p for ch in "*?[") and os.path.isfile(p) and p not in files:
            sys.exit(f"不是 .docx: {p}")
    if not files:
        sys.exit("未找到任何 .docx 输入")
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("docx", nargs="+")
    ap.add_argument("--out")
    ap.add_argument("--keep-code", action="store_true")
    ap.add_argument("--peek", type=int, default=0)
    ap.add_argument("--index", action="store_true")
    args = ap.parse_args()

    files = expand_inputs(args.docx)

    if args.peek:
        for f in files:
            doc = Document(f)
            texts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
            n = args.peek
            shapes = sum(1 for _ in doc.element.body.iter(qn("w:txbxContent")))
            maths = sum(1 for _ in doc.element.body.iter(qn("m:oMath")))
            cmts = comment_map(doc)
            notes = note_map(doc)
            print(
                "=" * 24,
                os.path.basename(f),
                f"(非空段落: {len(texts)}, 表: {len(doc.tables)}, "
                f"文本框: {shapes}, 注: {len(notes)}, 公式: {maths}, 批注: {len(cmts)})",
            )
            print("HEAD:", texts[:n])
            print("TAIL:", texts[-n:])
            if shapes or doc.tables or notes or maths or cmts:
                print("提示: 正文段落之外还有内容，--peek 只采样段落，要全文请用 --out")
        return

    per_file = {f: convert(f, args.keep_code) for f in files}

    outputs = []
    if args.out:
        merged = []
        for f in files:
            merged.append(f"\n===== FILE: {os.path.basename(f)} =====")
            merged.extend(per_file[f])
        body = "\n".join(merged)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(body)
        print(f"wrote {args.out} ({len(body.splitlines())} lines)")
        outputs.append((args.out, body))
    else:
        for f in files:
            dst = os.path.splitext(f)[0] + ".txt"
            body = "\n".join(per_file[f])
            with open(dst, "w", encoding="utf-8") as fh:
                fh.write(body)
            print(f"wrote {dst} ({len(body.splitlines())} lines)")
            outputs.append((dst, body))

    if args.index:
        for dst, body in outputs:
            print(f"--- index {dst} ---")
            for i, line in enumerate(body.splitlines(), start=1):
                if line.startswith(("##<H1>", "##<H2>", "===== FILE:")):
                    print(f"{i:6d}  {line[:100]}")


if __name__ == "__main__":
    main()
```
