# ruff: noqa: S314
# 门控内联抑制：解析对象是本包自己修的本地 .drawio / .svg（svg2drawio 的产物），
# 不是不可信网络输入；包内只用标准库、不能引入 defusedxml，故 S314 不适用。
# 理由与实测见 SKILL.md「踩坑点」第 13 条。
"""Centre labels that svg2drawio left-aligned.

svg2drawio writes ``align=left`` plus a ``spacingLeft`` equal to the x of the
left-most tspan.  In the source figures almost every label is centred line by
line (each line carries its own x), so draw.io ends up showing the text hugging
the left edge of its box.

This script flips those cells to ``align=center`` and drops ``spacingLeft`` /
``spacingRight`` (with ``align=center`` they would bias the text to the right).

It refuses to touch cells whose source block really is left-aligned -- detected
by every line sharing the same x in the SVG -- and cells that look like a
paragraph (any line longer than ``--max-line`` characters).

Only the ``style="..."`` attribute is rewritten; the rest of the file is left
byte for byte alone.
"""

from __future__ import annotations

import argparse
import collections
import os
import re
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

CELL_RE = re.compile(r"<mxCell\b[^>]*>")
ID_RE = re.compile(r'\bid="([^"]*)"')
STYLE_RE = re.compile(r'\bstyle="([^"]*)"')
LINESPLIT = re.compile(r"<br\s*/?>|\n", re.IGNORECASE)
TAGS = re.compile(r"<[^>]+>")
NS = "{http://www.w3.org/2000/svg}"


def _atomic_write(path: Path, data: bytes) -> None:
    """原子写字节：同目录临时文件 → flush/fsync → os.replace，失败清理。"""
    tmp_name = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_name = tmp.name
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_name, path)
    finally:
        if tmp_name:
            Path(tmp_name).unlink(missing_ok=True)


def parse_style(s: str) -> dict[str, str]:
    out = {}
    for kv in s.split(";"):
        if kv:
            k, _, v = kv.partition("=")
            out[k] = v
    return out


def style_str(d: dict[str, str]) -> str:
    return ";".join(f"{k}={v}" if v != "" else k for k, v in d.items()) + ";"


def norm(s):
    s = TAGS.sub("", s or "").replace("\u00a0", " ")
    s = s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return " ".join(unicodedata.normalize("NFC", s).split())


def label_lines(value):
    return [norm(p) for p in LINESPLIT.split(value or "") if norm(p)]


def svg_blocks(path):
    root = ET.parse(path).getroot()
    out = []

    def walk(e, tx=0.0, ty=0.0):
        for c in e:
            if c.tag == NS + "g":
                m = re.match(
                    r"translate\(([-\d.]+),\s*([-\d.]+)\)", c.get("transform") or ""
                )
                nx, ny = (
                    (tx + float(m.group(1)), ty + float(m.group(2))) if m else (tx, ty)
                )
                walk(c, nx, ny)
            elif c.tag == NS + "text":
                rows: list[tuple[float, str | None, str]] = []
                for sp in c.iter():
                    if sp.tag != NS + "tspan":
                        continue
                    y, txt = sp.get("y"), norm(sp.text)
                    if y is not None:
                        rows.append((round(float(y), 1), sp.get("x"), txt))
                    elif rows and txt:
                        y0, x0, t0 = rows[-1]
                        rows[-1] = (y0, x0, (t0 + txt).strip())
                if rows:
                    out.append({"x": tx, "y": ty, "lines": rows})

    walk(root)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out")
    ap.add_argument(
        "--svg", help="source SVG used to tell real left-aligned blocks apart"
    )
    ap.add_argument(
        "--max-line", type=int, default=70, help="skip cells with a longer line"
    )
    ap.add_argument(
        "--all",
        action="store_true",
        help="ignore the SVG evidence and centre every label that can show it",
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.out and Path(args.src).resolve() == Path(args.out).resolve():
        raise SystemExit("输出路径不得等于输入路径")

    raw = Path(args.src).read_bytes()
    text = raw.decode("utf-8")
    tree = ET.fromstring(raw)
    root = tree.find("diagram/mxGraphModel/root")
    if root is None:
        print("no mxGraphModel/root", file=sys.stderr)
        return 2
    cells = list(root.findall("mxCell"))

    index = collections.defaultdict(list)
    blocks = svg_blocks(args.svg) if args.svg else []
    for b in blocks:
        index[tuple(ln[2] for ln in b["lines"])].append(b)

    changed: dict[str, str] = {}
    stats = collections.Counter()
    skipped_left = []

    for c in cells:
        if c.get("vertex") != "1":
            continue
        st = parse_style(c.get("style") or "")
        if st.get("align") != "left":
            stats["not-left"] += 1
            continue
        lines = label_lines(c.get("value"))
        filled = (st.get("fillColor") or "none").lower() not in ("", "none")
        # a single line only shows its alignment when it sits in a filled shape;
        # in a bare text cell the box *is* the text, so centring would just add
        # an indent.
        if len(lines) < 2 and not (args.all and filled):
            stats["single-line"] += 1
            continue
        if any(len(ln) > args.max_line for ln in lines):
            stats["paragraph"] += 1
            continue
        g = c.find("mxGeometry")
        cx = float(g.get("x", 0)) if g is not None else 0.0
        cy = float(g.get("y", 0)) if g is not None else 0.0
        hits = [] if args.all else (index.get(tuple(lines)) or [])
        if hits:
            b = min(hits, key=lambda b: (b["x"] - cx) ** 2 + (b["y"] - cy) ** 2)
            xs = [ln[1] for ln in b["lines"] if ln[1] is not None]
            if len(xs) >= 2 and max(map(float, xs)) - min(map(float, xs)) < 1.0:
                stats["genuinely-left"] += 1
                skipped_left.append((c.get("id") or "", lines[:2]))
                continue
        new_st = dict(st)
        new_st["align"] = "center"
        new_st.pop("spacingLeft", None)
        new_st.pop("spacingRight", None)
        new_st.setdefault("verticalAlign", "middle")
        cid = c.get("id")
        if cid is not None:
            changed[cid] = style_str(new_st)
        stats["centred"] += 1

    print(
        f"cells {len(cells)}  vertices {sum(1 for c in cells if c.get('vertex') == '1')}"
    )
    print(f"styles rewritten {len(changed)}")
    for k, v in stats.most_common():
        print(f"  {k:16s} {v}")
    if skipped_left:
        print("  kept left:", ", ".join(i for i, _ in skipped_left[:12]))

    if args.dry_run or not args.out:
        return 0

    out, pos, n = [], 0, 0
    for m in CELL_RE.finditer(text):
        cid = ID_RE.search(m.group(0))
        if not cid or cid.group(1) not in changed:
            continue
        sm = STYLE_RE.search(m.group(0))
        if not sm:
            continue
        head = text[pos : m.start()]
        mid = m.group(0)
        mid = mid[: sm.start(1)] + changed[cid.group(1)] + mid[sm.end(1) :]
        out += [head, mid]
        pos = m.end()
        n += 1
    out.append(text[pos:])
    result = "".join(out)
    target = Path(args.out)
    if target.is_symlink():
        raise SystemExit("拒绝写入符号链接目标")
    _atomic_write(target, result.encode("utf-8"))
    print(f"rewrote {n} cells -> {args.out} ({len(result.encode('utf-8'))} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
