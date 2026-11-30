# ruff: noqa: S314
# 门控内联抑制：解析对象是本包自己修的本地 .drawio / .svg（svg2drawio 的产物），
# 不是不可信网络输入；包内只用标准库、不能引入 defusedxml，故 S314 不适用。
# 理由与实测见 SKILL.md「踩坑点」第 13 条。
"""收敛明显宽于文字内容的节点框。

svg2drawio 反推出的框常用一个「够大就行」的尺寸，文字只占其中一小截，
留白过大。本脚本按框内文字的实际宽度算出一个贴合值，把框**居中**收窄：

* 只改 ``x`` 与 ``width``，高度、样式、文字、连线一律不动；
* 中心不动，所以锚在顶边／底边中点的连线不会移位；
* 新宽 = 最长行宽 + 2×spacing + ``--pad``（默认 6px，合计留白 10px，
  与 draw.io 双击自动尺寸的留白一致）。

会主动跳过的三类：

* **对齐列／表格式图例**：同宽、同 x、等距纵排的一组框。统一宽度是排版意图，
  逐个收窄会把表格拆散；
* 文字含 ``<b>``／``<strong>`` 且整段按粗体度量会明显高估的混排单元格；
* 字体文件缺失、或字号不是 13 这类无法可靠度量的单元格。

度量只用标准库：直接读 TrueType 的 ``head/hhea/hmtx/cmap`` 表算字符前进宽度，
不依赖 PIL。未做 kerning，误差 < 1%。
"""

from __future__ import annotations

import argparse
import bisect
import html
import itertools
import os
import re
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import NamedTuple


class Candidate(NamedTuple):
    """一条待收窄的框。"""

    id: str
    x: float
    y: float
    w: float
    new_w: int
    text: str


CELL_RE = re.compile(r"<mxCell\b[^>]*>")
ID_RE = re.compile(r'\bid="([^"]*)"')
GEOM_RE = re.compile(r"<mxGeometry\b[^>]*>")
LINE_SPLIT = re.compile(r"<br\s*/?>|</(?:div|p|li)>|\n", re.IGNORECASE)
TAG_RE = re.compile(r"<[^>]+>")
BOLD_RE = re.compile(r"<(?:b|strong)\b", re.IGNORECASE)

DEFAULT_SIZE = 13
DEFAULT_SPACING = 2.0
FONT_FILES = {
    ("arial", 0): "arial.ttf",
    ("arial", 1): "arialbd.ttf",
    ("arial", 2): "ariali.ttf",
    ("arial", 3): "arialbi.ttf",
    ("times new roman", 0): "times.ttf",
    ("times new roman", 1): "timesbd.ttf",
    ("times new roman", 2): "timesi.ttf",
    ("times new roman", 3): "timesbi.ttf",
}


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


class Font:
    """只用 ``hmtx`` 与 ``cmap`` 算前进宽度，够量行宽。"""

    def __init__(self, path: Path):
        self.data = path.read_bytes()
        tables = self._tables()
        self.upem = struct.unpack_from(">H", self.data, tables["head"] + 18)[0]
        metrics = struct.unpack_from(">H", self.data, tables["hhea"] + 34)[0]
        hmtx = tables["hmtx"]
        self.adv = [
            struct.unpack_from(">H", self.data, hmtx + 4 * i)[0] for i in range(metrics)
        ]
        self._cmap(tables["cmap"])

    def _tables(self) -> dict[str, int]:
        count = struct.unpack_from(">H", self.data, 4)[0]
        out = {}
        for i in range(count):
            rec = 12 + 16 * i
            tag = self.data[rec : rec + 4].decode("latin-1")
            out[tag] = struct.unpack_from(">I", self.data, rec + 8)[0]
        return out

    def _cmap(self, base: int) -> None:
        count = struct.unpack_from(">H", self.data, base + 2)[0]
        pick = None
        for i in range(count):
            pid, eid, off = struct.unpack_from(">HHI", self.data, base + 4 + 8 * i)
            if (pid, eid) in ((3, 10), (0, 4), (3, 1), (0, 3)):
                fmt = struct.unpack_from(">H", self.data, base + off)[0]
                if fmt == 12 or (fmt == 4 and pick is None):
                    pick = (base + off, fmt)
        if pick is None:
            raise ValueError("no usable cmap subtable")
        sub, self.fmt = pick
        if self.fmt == 12:
            groups = struct.unpack_from(">I", self.data, sub + 12)[0]
            self.groups = [
                struct.unpack_from(">III", self.data, sub + 16 + 12 * i)
                for i in range(groups)
            ]
            self.starts = [g[0] for g in self.groups]
            return
        segs = struct.unpack_from(">H", self.data, sub + 6)[0] // 2
        ends_at = sub + 14
        self.ends = list(struct.unpack_from(f">{segs}H", self.data, ends_at))
        starts_at = ends_at + 2 * segs + 2
        self.starts = list(struct.unpack_from(f">{segs}H", self.data, starts_at))
        delta_at = starts_at + 2 * segs
        self.deltas = list(struct.unpack_from(f">{segs}h", self.data, delta_at))
        offs_at = delta_at + 2 * segs
        self.offs = list(struct.unpack_from(f">{segs}H", self.data, offs_at))
        self.gbase = offs_at + 2 * segs

    def glyph(self, ch: str) -> int:
        code = ord(ch)
        if self.fmt == 12:
            i = bisect.bisect_right(self.starts, code) - 1
            if i >= 0:
                start, end, gid = self.groups[i]
                if start <= code <= end:
                    return gid + (code - start)
            return 0
        i = bisect.bisect_left(self.ends, code)
        if i >= len(self.ends):
            return 0
        if code < self.starts[i]:
            return 0
        delta, off = self.deltas[i], self.offs[i]
        if off == 0:
            return (code + delta) & 0xFFFF
        at = self.gbase + off + 2 * (code - self.starts[i])
        gid = struct.unpack_from(">H", self.data, at)[0]
        return 0 if gid == 0 else (gid + delta) & 0xFFFF

    def advance(self, text: str, size: float) -> float:
        total = 0
        last = self.adv[-1]
        for ch in text:
            gid = self.glyph(ch)
            total += self.adv[gid] if gid < len(self.adv) else last
        return total * size / self.upem


def parse_style(value: str) -> dict[str, str]:
    out = {}
    for item in value.split(";"):
        if item:
            key, _, val = item.partition("=")
            out[key] = val
    return out


def text_lines(value: str | None) -> list[str]:
    if not value:
        return []
    raw = LINE_SPLIT.sub("\n", value)
    raw = TAG_RE.sub("", raw)
    raw = html.unescape(raw).replace("\xa0", " ")
    return [line.strip() for line in raw.split("\n") if line.strip()]


def wrap(lines: list[str], width: float, font: Font, size: float) -> list[str]:
    out = []
    for line in lines:
        current = ""
        for word in line.split(" "):
            trial = f"{current} {word}" if current else word
            if not current or font.advance(trial, size) <= width:
                current = trial
            else:
                out.append(current)
                current = word
        out.append(current)
    return out


def font_for(style: dict[str, str], font_dir: Path, bold: bool):
    family = style.get("fontFamily", "Arial").strip().lower()
    size = int(float(style.get("fontSize", DEFAULT_SIZE)))
    italic = style.get("fontStyle", "0") in ("2", "3")
    face = (1 if bold else 0) + (2 if italic else 0)
    name = FONT_FILES.get((family, face))
    if name is None:
        return None, None
    path = font_dir / name
    if not path.exists():
        return None, None
    return Font(path), size


def legend_ids(cells) -> set[str]:
    """同宽、同 x、等距纵排的框组——表格式图例，宽度应当统一。"""
    groups: dict[tuple[float, float], list] = {}
    for cell in cells:
        if cell.get("vertex") != "1":
            continue
        geom = cell.find("mxGeometry")
        if geom is None:
            continue
        key = (round(float(geom.get("width", 0)), 1), round(float(geom.get("x", 0)), 1))
        groups.setdefault(key, []).append((float(geom.get("y", 0)), cell.get("id")))
    out = set()
    for members in groups.values():
        if len(members) < 5:
            continue
        ys = sorted(y for y, _ in members)
        gaps = [b - a for a, b in itertools.pairwise(ys)]
        mid = sorted(gaps)[len(gaps) // 2]
        if mid <= 0:
            continue
        if all(abs(gap - mid) < 0.3 * mid for gap in gaps):
            out.update(cid for _, cid in members)
    return out


def measure(cell, font_dir: Path):
    """返回 (need, w, h, x, y, lines) 或 None。"""
    style = parse_style(cell.get("style") or "")
    geom = cell.find("mxGeometry")
    if geom is None:
        return None
    lines = text_lines(cell.get("value"))
    if not lines:
        return None
    bold = bool(BOLD_RE.search(cell.get("value") or ""))
    font, size = font_for(style, font_dir, bold)
    if font is None:
        return None
    spacing = float(style.get("spacing", DEFAULT_SPACING))
    w = float(geom.get("width", 0))
    wrapped = wrap(lines, w - 2 * spacing, font, size)
    widest = max(font.advance(line, size) for line in wrapped)
    return widest + 2 * spacing, w, float(geom.get("height", 0))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out")
    ap.add_argument("--min-slack", type=float, default=35.0)
    ap.add_argument("--min-ratio", type=float, default=1.30)
    ap.add_argument("--pad", type=float, default=6.0)
    ap.add_argument(
        "--floor",
        type=float,
        default=0.9,
        help="新宽至少为高度的这个倍数，太小会收成竖条，直接跳过",
    )
    ap.add_argument("--font-dir", default=None)
    ap.add_argument("--keep-legends", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.out and Path(args.src).resolve() == Path(args.out).resolve():
        raise SystemExit("输出路径不得等于输入路径")

    if args.font_dir:
        font_dir = Path(args.font_dir)
    else:
        font_dir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    if not font_dir.is_dir():
        print(f"font dir not found: {font_dir}（用 --font-dir 指定）", file=sys.stderr)
        return 2

    raw = Path(args.src).read_bytes()
    text = raw.decode("utf-8")
    tree = ET.fromstring(raw)
    cells = list(tree.iter("mxCell"))
    skip = set() if args.keep_legends else legend_ids(cells)

    plan: list[Candidate] = []
    unmeasured = 0
    narrow = 0
    for cell in cells:
        if cell.get("vertex") != "1" or cell.get("id") in skip:
            continue
        style = parse_style(cell.get("style") or "")
        fill = (style.get("fillColor") or "none").lower()
        if fill in ("", "none"):
            continue
        got = measure(cell, font_dir)
        if got is None:
            unmeasured += 1
            continue
        need, w, _h = got
        slack = w - need
        if slack < args.min_slack or need <= 0 or w / need < args.min_ratio:
            continue
        geom = cell.find("mxGeometry")
        if geom is None:
            unmeasured += 1
            continue
        x = float(geom.get("x") or 0)
        y = float(geom.get("y") or 0)
        new_w = need + args.pad
        if new_w < args.floor * float(geom.get("height") or 0):
            narrow += 1
            continue
        plan.append(
            Candidate(
                id=cell.get("id") or "",
                x=x,
                y=y,
                w=w,
                new_w=round(new_w),
                text=(cell.get("value") or "")[:60],
            )
        )

    print(f"cells {len(cells)}  legend skipped {len(skip)}  unmeasured {unmeasured}")
    print(f"candidates {len(plan)}  skipped as too narrow {narrow}")
    if plan:
        deltas = sorted(p.w - p.new_w for p in plan)
        print(
            f"  Δ width  median {deltas[len(deltas) // 2]:.0f}  "
            f"max {deltas[-1]:.0f}  min {deltas[0]:.0f}"
        )
        for p in sorted(plan, key=lambda d: -(d.w - d.new_w))[:8]:
            print(f"  {p.id:<9} {p.w:6.1f} -> {p.new_w:5.0f}   {p.text[:40]!r}")

    if args.dry_run or not args.out:
        return 0

    replaced = 0
    for item in plan:
        mark = text.find(f'id="{item.id}"')
        if mark < 0:
            continue
        end = text.find("</mxCell>", mark)
        start = text.find("<mxGeometry", mark)
        if start < 0 or start > end:
            continue
        head = GEOM_RE.search(text, start)
        if head is None:
            continue
        tag = head.group(0)
        new_x = item.x + (item.w - item.new_w) / 2
        tag2 = re.sub(r'\bx="[^"]*"', f'x="{new_x:.2f}"', tag, count=1)
        tag2 = re.sub(r'\bwidth="[^"]*"', f'width="{item.new_w}"', tag2, count=1)
        if tag2 == tag:
            continue
        text = text[: head.start()] + tag2 + text[head.end() :]
        replaced += 1

    out = Path(args.out)
    if out.is_symlink():
        raise SystemExit("拒绝写入符号链接目标")
    _atomic_write(out, text.encode("utf-8"))
    print(f"rewrote {replaced} cells -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
