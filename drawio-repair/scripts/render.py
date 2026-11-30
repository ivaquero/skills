# ruff: noqa: S314
# 门控内联抑制：解析对象是本包自己修的本地 .drawio / .svg（svg2drawio 的产物），
# 不是不可信网络输入；包内只用标准库、不能引入 defusedxml，故 S314 不适用。
# 理由与实测见 SKILL.md「踩坑点」第 13 条。
"""把 .drawio 的一个区域画成 PNG，用来目视核对连线形态与框宽。

只用标准库（``zlib`` 手写 PNG），不依赖 PIL 或 draw.io 本体：

* 实心框按 ``fillColor`` 填充并描边；
* 文字不画字形，画成一个浅灰虚线框，宽度取字体度量出的最长行宽——
  框与文字条的留白就是「框是不是过宽」的判据；
* 连线按 source/exit 分数 + 折点 + target/entry 分数逐段画，斜段一眼可辨。

``--compare`` 再读一份改后的文件，输出左右并排图（左旧右新），并排图上标了色带。
"""

from __future__ import annotations

import argparse
import itertools
import os
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from fix_width import Font, parse_style, text_lines

EDGE = (120, 120, 120)
BORDER = (85, 85, 85)
MARK = (170, 170, 170)
FONT_WARNINGS: list[str] = []


def report_font_warnings() -> None:
    """统一输出字体解析失败，避免静默丢掉文字宽度自适应。"""
    if not FONT_WARNINGS:
        return
    print(
        f"warning: {len(FONT_WARNINGS)} 处字体解析失败，已按原始框宽绘制：",
        file=sys.stderr,
    )
    for msg in FONT_WARNINGS[:10]:
        print(f"  - {msg}", file=sys.stderr)
    if len(FONT_WARNINGS) > 10:
        print(f"  ... 另有 {len(FONT_WARNINGS) - 10} 处", file=sys.stderr)
    FONT_WARNINGS.clear()


def colour(value: str | None, fallback=(255, 255, 255)):
    if not value or value.lower() in ("none", ""):
        return fallback
    text = value.lstrip("#")
    if len(text) == 8:
        text = text[2:]
    if len(text) != 6:
        return fallback
    try:
        return tuple(int(text[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return fallback


class Canvas:
    def __init__(self, width: int, height: int, thick: int = 1):
        self.w, self.h = width, height
        self.thick = max(1, thick)
        self.buf = bytearray(b"\xff" * (width * height * 3))

    def rect(self, x0, y0, x1, y1, fill=None, stroke=None):
        x0, x1 = sorted((int(x0), int(x1)))
        y0, y1 = sorted((int(y0), int(y1)))
        x0, y0 = max(x0, 0), max(y0, 0)
        x1, y1 = min(x1, self.w - 1), min(y1, self.h - 1)
        if x0 > x1 or y0 > y1:
            return
        if fill:
            row = bytes(fill) * (x1 - x0 + 1)
            for y in range(y0, y1 + 1):
                at = (y * self.w + x0) * 3
                self.buf[at : at + len(row)] = row
        if stroke:
            self.line(x0, y0, x1, y0, stroke)
            self.line(x0, y1, x1, y1, stroke)
            self.line(x0, y0, x0, y1, stroke)
            self.line(x1, y0, x1, y1, stroke)

    def dash_rect(self, x0, y0, x1, y1, stroke, on=4, off=3):
        for x in range(int(x0), int(x1) + 1):
            if (x - int(x0)) % (on + off) < on:
                self.line(x, y0, x, y0, stroke)
                self.line(x, y1, x, y1, stroke)
        for y in range(int(y0), int(y1) + 1):
            if (y - int(y0)) % (on + off) < on:
                self.line(x0, y, x0, y, stroke)
                self.line(x1, y, x1, y, stroke)

    def dot(self, x, y, fill):
        x, y = int(x), int(y)
        block = bytes(fill) * self.thick
        for dy in range(self.thick):
            row = y + dy
            if not 0 <= row < self.h:
                continue
            at = (row * self.w + x) * 3
            if 0 <= x <= self.w - self.thick:
                self.buf[at : at + len(block)] = block

    def line(self, x0, y0, x1, y1, fill):
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        steps = max(dx, dy, 1)
        for i in range(steps + 1):
            self.dot(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps, fill)

    def png(self, path: Path):
        raw = bytearray()
        stride = self.w * 3
        for y in range(self.h):
            raw.append(0)
            raw += self.buf[y * stride : (y + 1) * stride]

        def chunk(tag: bytes, data: bytes) -> bytes:
            return (
                struct.pack(">I", len(data))
                + tag
                + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            )

        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        path.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b"")
        )


def load(path: Path):
    tree = ET.parse(path)
    cells = list(tree.iter("mxCell"))
    boxes, edges = {}, []
    for cell in cells:
        geom = cell.find("mxGeometry")
        if cell.get("vertex") == "1" and geom is not None:
            boxes[cell.get("id")] = (
                float(geom.get("x", 0)),
                float(geom.get("y", 0)),
                float(geom.get("width", 0)),
                float(geom.get("height", 0)),
            )
        elif cell.get("edge") == "1":
            edges.append(cell)
    return boxes, edges, {c.get("id"): c for c in cells}


def draw(src: Path, canvas: Canvas, region, scale, font_dir: Path, marks: bool):
    rx, ry = region[0], region[1]
    boxes, edges, by_id = load(src)

    def tr(x, y):
        return (x - rx) * scale, (y - ry) * scale

    for cell in edges:
        style = parse_style(cell.get("style") or "")
        geom = cell.find("mxGeometry")
        points = []
        for kind, cell_id in (
            ("exit", cell.get("source")),
            ("entry", cell.get("target")),
        ):
            if cell_id in boxes:
                x, y, w, h = boxes[cell_id]
                points.append(
                    (
                        x + w * float(style.get(f"{kind}X", 0.5)),
                        y + h * float(style.get(f"{kind}Y", 0.5)),
                    )
                )
            elif geom is not None:
                point = geom.find(f"mxPoint[@as='{kind}Point']")
                if point is not None:
                    points.append((float(point.get("x", 0)), float(point.get("y", 0))))
        if len(points) < 2:
            continue
        start, end = points[0], points[-1]
        middle = []
        if geom is not None:
            arr = geom.find("Array[@as='points']")
            if arr is not None:
                middle = [
                    (float(p.get("x", 0)), float(p.get("y", 0)))
                    for p in arr.findall("mxPoint")
                ]
        path = [start, *middle, end]
        for a, b in itertools.pairwise(path):
            canvas.line(*tr(*a), *tr(*b), EDGE)

    for cell_id, (x, y, w, h) in boxes.items():
        cell = by_id[cell_id]
        style = parse_style(cell.get("style") or "")
        fill = colour(style.get("fillColor"))
        x0, y0 = tr(x, y)
        x1, y1 = tr(x + w, y + h)
        if x1 < 0 or y1 < 0 or x0 > canvas.w or y0 > canvas.h:
            continue
        canvas.rect(x0, y0, x1, y1, fill=fill, stroke=BORDER)
        lines = text_lines(cell.get("value"))
        if not marks or not lines:
            continue
        size = float(style.get("fontSize", 13))
        family = style.get("fontFamily", "Arial").strip().lower()
        name = {"arial": "arial.ttf", "times new roman": "times.ttf"}.get(family)
        box_w = w * scale
        if name:
            font_path = font_dir / name
            if font_path.exists():
                try:
                    font = Font(font_path)
                    widest = max(font.advance(line, size) for line in lines)
                    box_w = min(box_w, (widest + 4) * scale)
                except ValueError as exc:
                    FONT_WARNINGS.append(f"{font_path.name}: 字体表解析失败（{exc}）")
                except struct.error as exc:
                    FONT_WARNINGS.append(f"{font_path.name}: 字体表数据不完整（{exc}）")
        block_h = min(h * scale, len(lines) * size * 1.25 * scale)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        canvas.dash_rect(
            cx - box_w / 2, cy - block_h / 2, cx + box_w / 2, cy + block_h / 2, MARK
        )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--region", required=True, help="x0,y0,x1,y1（draw.io 坐标）")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--font-dir", default=None)
    ap.add_argument("--compare", help="再读一份改后的文件，输出左旧右新并排图")
    ap.add_argument("--no-marks", action="store_true", help="不画文字条示意框")
    args = ap.parse_args()

    region = [float(v) for v in args.region.split(",")]
    if len(region) != 4:
        print("--region 需要 x0,y0,x1,y1", file=sys.stderr)
        return 2
    width = int((region[2] - region[0]) * args.scale)
    height = int((region[3] - region[1]) * args.scale)
    if width <= 0 or height <= 0:
        print("region 或 scale 太小", file=sys.stderr)
        return 2
    font_dir = (
        Path(args.font_dir)
        if args.font_dir
        else Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    )

    left = Canvas(width, height, round(args.scale))
    draw(Path(args.src), left, region, args.scale, font_dir, not args.no_marks)
    if not args.compare:
        left.png(Path(args.out))
        print(f"{width}x{height} -> {args.out}")
        report_font_warnings()
        return 0

    right = Canvas(width, height, round(args.scale))
    draw(Path(args.compare), right, region, args.scale, font_dir, not args.no_marks)
    both = Canvas(width * 2 + 12, height, round(args.scale))
    for y in range(height):
        at = y * both.w * 3
        both.buf[at : at + width * 3] = left.buf[y * width * 3 : (y + 1) * width * 3]
        src_at = y * width * 3
        dst_at = (y * both.w + width + 12) * 3
        both.buf[dst_at : dst_at + width * 3] = right.buf[src_at : src_at + width * 3]
    both.png(Path(args.out))
    print(f"2 x {width}x{height}（左旧右新）-> {args.out}")
    report_font_warnings()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
