# ruff: noqa: S314
# 门控内联抑制：解析对象是本包自己修的本地 .drawio / .svg（svg2drawio 的产物），
# 不是不可信网络输入；包内只用标准库、不能引入 defusedxml，故 S314 不适用。
# 理由与实测见 SKILL.md「踩坑点」第 13 条。
"""一次诊断：这个 .drawio 有哪些病、数量多少、最坏在哪。

输出各一组指标，对应各种修法：

| 指标 | 含义 | 对应修法 |
| --- | --- | --- |
| bare edges | 没有 source/target 的悬空折线 | ``fix_bare_edges.py`` |
| perimeter flags | 残留的 ``exitPerimeter/entryPerimeter`` | ``fix_anchors.py`` |
| slanted edges | 斜段超过 ``--min-diag`` 的边 | ``fix_ortho.py`` |
| oversize boxes | 比文字宽出 ``--min-slack`` 且超过 ``--min-ratio`` 倍的框 | ``fix_width.py`` |
| text overflow | ``nowrap`` 框里文字块比框高（行数×字号×1.2） | ``fix_height.py`` |
| align=left labels | 继承自 svg2drawio 的左对齐标签 | ``fix_labels.py`` |

只读不写；退出码 0 表示读成功（有病也返回 0），2 表示输入不可读。
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from fix_ortho import box_points, longest_slanted
from fix_width import legend_ids, measure, parse_style, text_lines
from fix_zorder import (
    build_grid,
    inside_endpoints,
    load as load_zorder,
    overlapped,
    path_of,
)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", required=True)
    ap.add_argument("--font-dir", default=None)
    ap.add_argument("--min-diag", type=float, default=20.0)
    ap.add_argument("--min-slack", type=float, default=35.0)
    ap.add_argument("--min-ratio", type=float, default=1.30)
    ap.add_argument("--right", type=float, default=None, help="右半区起点 x，单独统计")
    ap.add_argument("--top", type=int, default=5)
    args = ap.parse_args()

    path = Path(args.src)
    raw = path.read_bytes()
    try:
        tree = ET.fromstring(raw)
    except ET.ParseError as exc:
        print(f"{path}: XML 解析失败 {exc}", file=sys.stderr)
        return 2
    cells = list(tree.iter("mxCell"))
    vertices = [c for c in cells if c.get("vertex") == "1"]
    edges = [c for c in cells if c.get("edge") == "1"]
    boxes = {}
    for cell in vertices:
        geom = cell.find("mxGeometry")
        if geom is None:
            continue
        boxes[cell.get("id")] = tuple(
            float(geom.get(k, 0)) for k in ("x", "y", "width", "height")
        )
    print(
        f"file {path.name}  cells {len(cells)}  vertices {len(vertices)}  edges {len(edges)}"
    )

    styles = Counter(
        parse_style(c.get("style") or "").get("edgeStyle", "(none)") for c in edges
    )
    print("edgeStyle " + "  ".join(f"{k}={v}" for k, v in styles.most_common(6)))

    bare = [c for c in edges if not c.get("source") or not c.get("target")]
    print(f"bare edges (no source/target)   {len(bare)}")

    flags = [
        c.get("id")
        for c in edges
        if "exitPerimeter" in (c.get("style") or "")
        or "entryPerimeter" in (c.get("style") or "")
    ]
    print(f"perimeter flags left            {len(flags)}")

    slanted, right_slanted, worst = [], 0, []
    for cell in edges:
        start, end, waypoints = box_points(cell, boxes)
        if start is None or end is None:
            continue
        route = [start, *waypoints, end]
        span = longest_slanted(route)
        if span <= args.min_diag:
            continue
        slanted.append(cell.get("id"))
        worst.append((span, cell.get("id")))
        if args.right is not None and (route[0][0] + route[-1][0]) / 2 >= args.right:
            right_slanted += 1
    tail = f"  (x>={args.right:.0f}: {right_slanted})" if args.right is not None else ""
    print(f"slanted edges >{args.min_diag:.0f}px      {len(slanted)}{tail}")
    for span, cid in sorted(worst, reverse=True)[: args.top]:
        print(f"    {cid:<9} {span:6.0f}px")

    zorder = load_zorder(raw)
    if zorder is None:
        print("edges over boxes (z-order)      ?")
    else:
        zboxes, zedges = zorder
        zgrid = build_grid(zboxes)
        anchor_hits, cross_hits = [], []
        for eid, edge in zedges.items():
            inside = inside_endpoints(edge, zboxes)
            if inside and edge["ord"] > max(zboxes[b]["ord"] for b, _ in inside):
                depth = max(d for _, d in inside)
                anchor_hits.append((depth, eid))
            points = path_of(edge, zboxes)
            if len(points) < 2:
                continue
            hit = overlapped(points, zboxes, {edge["src"], edge["tgt"]}, zgrid)
            if any(edge["ord"] > zboxes[b]["ord"] for b in hit):
                cross_hits.append(eid)
        print(f"edges over boxes (anchor)       {len(anchor_hits)}")
        for depth, cid in sorted(anchor_hits, reverse=True)[: args.top]:
            print(f"    {cid:<9} depth={depth:5.1f}px")
        print(f"edges over boxes (crossing)     {len(cross_hits)}")
        for cid in cross_hits[: args.top]:
            print(f"    {cid}")

    skip = legend_ids(cells)
    font_dir = Path(args.font_dir) if args.font_dir else None
    if font_dir is None:
        import os

        font_dir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    oversize, unmeasured = [], 0
    for cell in vertices:
        if cell.get("id") in skip:
            continue
        style = parse_style(cell.get("style") or "")
        if (style.get("fillColor") or "none").lower() in ("", "none"):
            continue
        got = measure(cell, font_dir)
        if got is None:
            unmeasured += 1
            continue
        need, w, _h = got
        if need <= 0:
            continue
        if w - need >= args.min_slack and w / need >= args.min_ratio:
            oversize.append((w - need, cell.get("id"), w, need))
    print(
        f"filled boxes {len(vertices) - sum(1 for c in vertices if 'none' in (c.get('style') or ''))}"
        f"  legend rows {len(skip)}  oversize {len(oversize)}  unmeasured {unmeasured}"
    )
    for slack, cid, w, need in sorted(oversize, reverse=True)[: args.top]:
        print(f"    {cid:<9} w={w:6.1f} need={need:6.1f} slack={slack:5.1f}")

    over_text = []
    for cell in vertices:
        style = parse_style(cell.get("style") or "")
        if (style.get("whiteSpace") or "wrap").lower() != "nowrap":
            continue
        nlines = len(text_lines(cell.get("value")))
        if not nlines:
            continue
        geom = cell.find("mxGeometry")
        if geom is None:
            continue
        try:
            size = float(style.get("fontSize", 13))
        except ValueError:
            continue
        need = nlines * size * 1.2
        h = float(geom.get("height") or 0)
        if need > h + 2:
            over_text.append((need - h, cell.get("id"), nlines, h))
    print(f"text overflow (nowrap)          {len(over_text)}")
    for over, cid, nlines, h in sorted(over_text, reverse=True)[: args.top]:
        print(f"    {cid:<9} lines={nlines}  h={h:5.1f}  over={over:5.1f}px")

    left = [
        c.get("id")
        for c in vertices
        if parse_style(c.get("style") or "").get("align") == "left"
    ]
    print(f"align=left labels               {len(left)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
