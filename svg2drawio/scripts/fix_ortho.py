# ruff: noqa: S314
# 门控内联抑制：解析对象是本包自己修的本地 .drawio / .svg（svg2drawio 的产物），
# 不是不可信网络输入；包内只用标准库、不能引入 defusedxml，故 S314 不适用。
# 理由与实测见 SKILL.md「踩坑点」第 13 条。
"""把连线里的斜段改成直角折线。

svg2drawio 反推出的边 ``edgeStyle=none``，路径全靠折点硬编码，斜段就这么留了下来：
一条线斜穿 200px 再折回来，看着不像世系图该有的「竖下—横走—竖下」。

本脚本只处理**真正的斜段**（短边超过 ``--min-diag``），逐段拆成两段直角：

* 首段先竖还是先横，由 ``exitX/exitY`` 落在哪条边决定（顶／底 → 先竖，左／右 → 先横）；
* 末段按 ``entryX/entryY`` 反向推出，保证最后一段正对着进入的边；
* 中间段与前一段交替，避免连着两段同向；
* 短边 ≤6px 的段不插拐点，改把相邻折点**吸附**对齐——插一个 5px 的台阶反而更丑。

原有的折返（向右 223 再左回 45）一律保留，本脚本只保证「直角」，不改走向。
**自环边默认跳过**（``--include-selfloop`` 可强制）：它们是「框下一个小钩」的碎片，
V 形顶点常是另一条边的接头，直角化会把顶点挪开而断掉接头（见 quirks §16）。
没有折点容器的边会把自闭合的 ``<mxGeometry/>`` 展开成带 ``<Array>`` 的形式。

只改命中边的折点坐标，其余 cell 逐字节不动。
"""

from __future__ import annotations

import argparse
import itertools
import math
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import NamedTuple


class Plan(NamedTuple):
    """一条待改写的边：id、原折线、改后折线。"""

    id: str
    old: list[tuple[float, float]]
    new: list[tuple[float, float]]


SNAP = 6.0
EPS = 0.5
HORIZONTAL = ("left", "right")
VERTICAL = ("top", "bottom")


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


def parse_style(value: str) -> dict[str, str]:
    out = {}
    for item in value.split(";"):
        if item:
            key, _, val = item.partition("=")
            out[key] = val
    return out


def anchor_side(style: dict[str, str], kind: str) -> str | None:
    """``kind`` 取 ``exit``／``entry``，返回锚点所在的边。"""
    fx, fy = style.get(f"{kind}X"), style.get(f"{kind}Y")
    if fx is None or fy is None:
        return None
    cands = [
        ("top", abs(float(fy))),
        ("bottom", abs(float(fy) - 1)),
        ("left", abs(float(fx))),
        ("right", abs(float(fx) - 1)),
    ]
    side, dist = min(cands, key=lambda kv: kv[1])
    return side if dist <= 0.06 else None


def box_points(cell, boxes):
    style = parse_style(cell.get("style") or "")
    geom = cell.find("mxGeometry")

    def endpoint(cell_id, kind):
        if cell_id in boxes:
            x, y, w, h = boxes[cell_id]
            fx = float(style.get(f"{kind}X", 0.5))
            fy = float(style.get(f"{kind}Y", 0.5))
            return (x + w * fx, y + h * fy)
        if geom is None:
            return None
        point = geom.find(f"mxPoint[@as='{kind}Point']")
        if point is None:
            return None
        return (float(point.get("x", 0)), float(point.get("y", 0)))

    waypoints = []
    if geom is not None:
        arr = geom.find("Array[@as='points']")
        if arr is not None:
            waypoints.extend(
                (float(point.get("x", 0)), float(point.get("y", 0)))
                for point in arr.findall("mxPoint")
            )
    return (
        endpoint(cell.get("source"), "exit"),
        endpoint(cell.get("target"), "entry"),
        waypoints,
    )


def longest_slanted(path) -> float:
    best = 0.0
    for a, b in itertools.pairwise(path):
        dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
        if dx > EPS and dy > EPS:
            best = max(best, math.hypot(dx, dy))
    return best


def ortho(path, exit_side, entry_side):
    out = [path[0]]
    for i in range(len(path) - 1):
        a, b = path[i], path[i + 1]
        dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
        if dx <= EPS or dy <= EPS or min(dx, dy) <= SNAP:
            out.append(b)
            continue
        first, last = i == 0, i == len(path) - 2
        previous = out[-2] if len(out) >= 2 else None
        if first and exit_side in VERTICAL:
            vertical_first = True
        elif first and exit_side in HORIZONTAL:
            vertical_first = False
        elif last and entry_side in VERTICAL:
            # the *last* leg has to be perpendicular to the edge it enters, so
            # go horizontal first: corner at (b[0], a[1]).  (``snap`` below reads
            # the same side the same way -- these two used to disagree.)
            vertical_first = False
        elif last and entry_side in HORIZONTAL:
            vertical_first = True
        elif previous is not None and abs(previous[0] - a[0]) <= EPS:
            vertical_first = False
        elif previous is not None and abs(previous[1] - a[1]) <= EPS:
            vertical_first = True
        else:
            vertical_first = True
        out.append((a[0], b[1]) if vertical_first else (b[0], a[1]))
        out.append(b)
    return out


def snap(path, exit_side, entry_side):
    """短边 ≤SNAP 的段：把相邻折点对齐，使该段完全正交。"""
    for i in range(len(path) - 1):
        a, b = path[i], path[i + 1]
        dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
        if dx <= EPS or dy <= EPS or min(dx, dy) > SNAP:
            continue
        last = i + 1 == len(path) - 1
        if last and i >= 1:
            side = entry_side
            vertical = (side in VERTICAL) if side else dy > dx
            path[i] = (b[0], a[1]) if vertical else (a[0], b[1])
        elif i == 0 and not last:
            side = exit_side
            vertical = (side in VERTICAL) if side else dy > dx
            path[i + 1] = (a[0], b[1]) if vertical else (b[0], a[1])
    return path


def clean(path):
    out = []
    for point in path:
        if (
            out
            and abs(out[-1][0] - point[0]) <= EPS
            and abs(out[-1][1] - point[1]) <= EPS
        ):
            continue
        out.append(point)
    shrinking = True
    while shrinking and len(out) > 2:
        shrinking = False
        for i in range(1, len(out) - 1):
            a, b, c = out[i - 1], out[i], out[i + 1]
            same_x = abs(a[0] - b[0]) <= EPS and abs(b[0] - c[0]) <= EPS
            same_y = abs(a[1] - b[1]) <= EPS and abs(b[1] - c[1]) <= EPS
            if same_x or same_y:
                out.pop(i)
                shrinking = True
                break
    return out


def line_indent(text: str, pos: int) -> str:
    """``pos`` 所在行的缩进。

    单行文件（draw.io 压缩导出常见）里没有换行，``rfind`` 返回 −1，
    按「行首到 pos 的距离」算会把整行前缀当成缩进，写出几万个空格
    （实测 777 KB 涨到 9.95 MB）。只有这段间隙确实是空白才算缩进。
    """
    lead = text.rfind("\n", 0, pos) + 1
    gap = text[lead:pos]
    return gap if not gap.strip() else ""


def in_region(path, args) -> bool:
    mid_x = (path[0][0] + path[-1][0]) / 2
    mid_y = (path[0][1] + path[-1][1]) / 2
    return args.xmin <= mid_x <= args.xmax and args.ymin <= mid_y <= args.ymax


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out")
    ap.add_argument("--min-diag", type=float, default=20.0)
    ap.add_argument("--xmin", type=float, default=-math.inf)
    ap.add_argument("--xmax", type=float, default=math.inf)
    ap.add_argument("--ymin", type=float, default=-math.inf)
    ap.add_argument("--ymax", type=float, default=math.inf)
    ap.add_argument(
        "--include-selfloop",
        action="store_true",
        help="也把自环边改成直角（默认跳过：自环顶点常与别的边共点，移开就断接头）",
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.out and Path(args.src).resolve() == Path(args.out).resolve():
        raise SystemExit("输出路径不得等于输入路径")

    raw = Path(args.src).read_bytes()
    text = raw.decode("utf-8")
    tree = ET.fromstring(raw)
    cells = list(tree.iter("mxCell"))
    boxes = {}
    for cell in cells:
        if cell.get("vertex") != "1":
            continue
        geom = cell.find("mxGeometry")
        if geom is None:
            continue
        boxes[cell.get("id")] = tuple(
            float(geom.get(key, 0)) for key in ("x", "y", "width", "height")
        )

    plan: list[Plan] = []
    for cell in cells:
        if cell.get("edge") != "1":
            continue
        start, end, waypoints = box_points(cell, boxes)
        if start is None or end is None:
            continue
        # 自环（source == target）默认不动：它们是原图里「框下一个小钩」的碎片，V 形的顶点
        # 常常正好是另一条边的接头（实测 33 条里 15 条顶点与别的边共点），直角化会把顶点
        # 挪开十几到二十几像素，接头就断了。确需处理时加 --include-selfloop。
        src, tgt = cell.get("source"), cell.get("target")
        if not args.include_selfloop and src is not None and src == tgt:
            continue
        path = [start, *waypoints, end]
        if not in_region(path, args):
            continue
        if longest_slanted(path) <= args.min_diag:
            continue
        style = parse_style(cell.get("style") or "")
        fixed = ortho(path, anchor_side(style, "exit"), anchor_side(style, "entry"))
        fixed = snap(fixed, anchor_side(style, "exit"), anchor_side(style, "entry"))
        plan.append(Plan(cell.get("id") or "", path, clean(fixed)))

    residual = 0
    for item in plan:
        for a, b in itertools.pairwise(item.new):
            if abs(a[0] - b[0]) > EPS and abs(a[1] - b[1]) > EPS:
                residual += 1
    moved = [
        i
        for i in plan
        if any(
            abs(p[0] - q[0]) > 0.01 or abs(p[1] - q[1]) > 0.01
            for p, q in zip(i.old, i.new)
        )
        or len(i.old) != len(i.new)
    ]
    print(f"cells {len(cells)}  edges {sum(1 for c in cells if c.get('edge') == '1')}")
    print(
        f"candidates {len(plan)}  to rewrite {len(moved)}  residual slanted {residual}"
    )
    for item in moved[:6]:
        old = " ".join(f"({p[0]:.0f},{p[1]:.0f})" for p in item.old)
        new = " ".join(f"({p[0]:.0f},{p[1]:.0f})" for p in item.new)
        print(f"  {item.id}\n    old {old}\n    new {new}")

    if args.dry_run or not args.out:
        return 0

    geom_re = re.compile(r"<mxGeometry\b[^>]*/>")
    written = 0
    for item in moved:
        mark = text.find(f'id="{item.id}"')
        if mark < 0:
            continue
        end = text.find("</mxCell>", mark)
        start = text.find("<mxGeometry", mark)
        if start < 0 or start > end:
            continue
        points = item.new[1:-1]
        arr_at = text.find('<Array as="points">', start)
        if 0 <= arr_at < end:
            close = text.find("</Array>", arr_at)
            head = arr_at + len('<Array as="points">')
            indent = line_indent(text, arr_at)
            body = (
                "\n"
                + "".join(
                    f'{indent}    <mxPoint x="{x:.2f}" y="{y:.2f}" />\n'
                    for x, y in points
                )
                + indent
            )
            text = text[:head] + body + text[close:]
            written += 1
            continue
        close_tag = text.find("</mxGeometry>", start, end)
        if 0 <= close_tag < end and points:
            # 几何里已有 sourcePoint/targetPoint 但没有 <Array>：不能当自闭合标签展开，
            # 只能把 <Array> 插到 </mxGeometry> 之前（draw.io 里 Array 排在两者之后）。
            gline = text.rfind("\n", 0, start) + 1
            gap = text[gline:start]
            gindent = gap if not gap.strip() else ""
            body = (
                "\n"
                f'{gindent}  <Array as="points">\n'
                + "".join(
                    f'{gindent}    <mxPoint x="{x:.2f}" y="{y:.2f}" />\n'
                    for x, y in points
                )
                + f"{gindent}  </Array>\n{gindent}"
            )
            text = text[:close_tag] + body + text[close_tag:]
            written += 1
            continue
        empty = geom_re.search(text, start, end)
        if empty is None:
            print(f"  skip {item.id}: no geometry to expand", file=sys.stderr)
            continue
        indent = line_indent(text, empty.start())
        block = (
            '<mxGeometry relative="1" as="geometry">\n'
            f'{indent}    <Array as="points">\n'
            + "".join(
                f'{indent}        <mxPoint x="{x:.2f}" y="{y:.2f}" />\n'
                for x, y in points
            )
            + f"{indent}    </Array>\n"
            f"{indent}</mxGeometry>"
        )
        text = text[: empty.start()] + block + text[empty.end() :]
        written += 1

    target = Path(args.out)
    if target.is_symlink():
        raise SystemExit("拒绝写入符号链接目标")
    _atomic_write(target, text.encode("utf-8"))
    print(f"rewrote {written} edges -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
