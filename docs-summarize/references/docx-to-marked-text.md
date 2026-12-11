# docx → 带结构标记文本（模板脚本）

本文件放的是**完整模板脚本**，不是片段：把下面 `python` 围栏里的代码原样存成
`docx_to_marked_text.py` 再运行。它刻意不在 `scripts/` 里——仓库硬规则要求
`scripts/*.py` 只用标准库，而这份脚本必须依赖 `python-docx`（读 Word 对象树没有
标准库替代），所以按模板交付、由调用方落地成文件。

依赖：`python -m pip install python-docx`

## 用法

```bash
python docx_to_marked_text.py a.docx b.docx c.docx --out merged.txt --index
python docx_to_marked_text.py <各docx> --peek 3
```

四个开关：`--out` 合并输出路径；`--keep-code` 保留代码段（默认压成 `<<CODE>>` 占位以省
上下文）；`--peek N` 只打印每卷首尾各 N 段、不落盘就返回，用来判分卷覆盖范围与**断档**；
`--index` 打印每卷的 H1/H2 行号区间。位置参数可给多个 docx，也接受 glob 与目录（目录取其下
`*.docx`），按给定顺序拼接。

标记约定：一级/二级标题写成 `##<H1>` / `##<H2>` 前缀行（便于 Grep 定位章界），表格压平为
`[TABLE] … [/TABLE]` 且**每张表只取前 50 行**——长表截断是为了不让一张索引表吃掉整轮上下文；
其余样式写成 `[样式名] …` 前缀。不给 `--out` 时不合并，而是在每个 docx 旁各写一个同名 `.txt`；
缺 `python-docx` 时脚本直接退出并打印安装命令，不留半成品。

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
    --index         在写出后打印每个文件的 H1/H2 标题及行号（章节边界定位）

输出标记约定：
  ##<H1> xxx        Heading 1 样式段落（章标题）；H2/H3... 同理
  [StyleName] xxx   非正文样式（如 Title、Caption）段落
  <<CODE>>          一个代码段落（Source Code 样式）被跳过；--keep-code 时输出 [CODE] 原文
  [TABLE] ... [/TABLE]  表格，行内单元格以 " | " 分隔（合并单元格已去重）
"""

import argparse
import glob
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

try:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
except ImportError:
    sys.exit("缺少 python-docx，请先: python -m pip install python-docx")

BODY_STYLES = {"Normal", "Body Text", "First Paragraph", "Compact", "Block Text"}
CODE_STYLE_HINTS = ("source code", "code block")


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
    lines = []
    for block in iter_blocks(doc):
        if isinstance(block, Table):
            lines.append("[TABLE]")
            for row in block.rows[:50]:
                cells, seen = [], set()
                for c in row.cells:
                    if id(c._tc) in seen:
                        continue
                    seen.add(id(c._tc))
                    cells.append(" ".join(c.text.split()))
                lines.append(" | ".join(cells))
            lines.append("[/TABLE]")
            continue
        text = block.text.strip()
        if not text:
            continue
        style = (block.style.name or "") if block.style else ""
        low = style.strip().lower()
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
    return lines


def expand_inputs(patterns):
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
            print("=" * 24, os.path.basename(f), f"(非空段落: {len(texts)})")
            print("HEAD:", texts[:n])
            print("TAIL:", texts[-n:])
        return

    per_file = {f: convert(f, args.keep_code) for f in files}

    if args.out:
        merged, lineno = [], 0
        marks = {}
        for f in files:
            lineno += 1
            merged.append(f"\n===== FILE: {os.path.basename(f)} =====")
            start = lineno + 1
            merged.extend(per_file[f])
            lineno = start + len(per_file[f]) - 1
            marks[f] = (start, lineno)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write("\n".join(merged))
        print(f"wrote {args.out} ({len(merged)} lines)")
        targets = [(args.out, marks)]
    else:
        targets = []
        for f in files:
            dst = os.path.splitext(f)[0] + ".txt"
            with open(dst, "w", encoding="utf-8") as fh:
                fh.write("\n".join(per_file[f]))
            print(f"wrote {dst} ({len(per_file[f])} lines)")
            targets.append((dst, {f: (1, len(per_file[f]))}))

    if args.index:
        for dst, marks in targets:
            for f in marks:
                print(f"--- index {os.path.basename(f)} -> {dst} ---")
                for i, line in enumerate(per_file[f], start=1):
                    ls = line.lstrip()
                    if ls.startswith(("##<H1>", "##<H2>")):
                        print(f"{i:6d}  {ls[:100]}")


if __name__ == "__main__":
    main()
```
