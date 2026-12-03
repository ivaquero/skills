# ruff: noqa: S314
# 门控内联抑制：解析对象是本包自己修的本地 .drawio（svg2drawio 的产物），
# 不是不可信网络输入；包内只用标准库、不能引入 defusedxml，故 S314 不适用。
# 理由与实测见 SKILL.md「踩坑点」第 13 条。
"""Move edges below the boxes that should hide them (z-order, not geometry).

A .drawio file is painted in document order: a cell later in the file covers one
earlier in it.  svg2drawio dumps every edge at the end of the file, so edges
always paint on top of every box -- while in the source SVG the box is often on
top.  Two symptoms follow:

* an edge anchored *inside* a filled box shows the in-box tail as a stray tick
  on top of the box;
* a long edge visibly crosses a box it was meant to pass behind.

This script touches no coordinates.  It moves such an edge to just *before* (in
document order) the last filled box its path overlaps, so that box covers the
part that was supposed to be hidden.

Only boxes with a real fill count: ``fillColor=none`` paints nothing but the
outline, so moving an edge below it changes nothing (see quirks §12).

``--pass-through`` adds the other half of the story: an edge whose two ends are
both *outside* every box, but whose path still grazes one.  The default path
above never sees those, because it keys off ``inside_endpoints``.  With the flag
the edge moves before the earliest box it grazes, so the whole grazed span hides
at once.  ``--visible-only`` restricts that to boxes that actually hide
something -- a leftover empty ``#fefefe`` text patch does not (§17).
"""

from __future__ import annotations

import argparse
import itertools
import math
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

INSET = 1.5
SAMPLE = 2.0
GRID = 120.0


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


def build_grid(boxes):
    """Bucket filled boxes into square cells so sampling stays linear."""
    grid = {}
    for cid, box in boxes.items():
        if not filled(box["st"]) or box["w"] <= 0 or box["h"] <= 0:
            continue
        for gx in range(int(box["x"] // GRID), int((box["x"] + box["w"]) // GRID) + 1):
            for gy in range(
                int(box["y"] // GRID), int((box["y"] + box["h"]) // GRID) + 1
            ):
                grid.setdefault((gx, gy), []).append(cid)
    return grid


def parse_style(s: str) -> dict[str, str]:
    out = {}
    for kv in (s or "").split(";"):
        if not kv:
            continue
        k, _, v = kv.partition("=")
        out[k] = v
    return out


def filled(st: dict[str, str]) -> bool:
    fill = (st.get("fillColor") or "").lower()
    if fill in ("", "none"):
        return False
    if fill.startswith("#") and len(fill) == 9 and fill.endswith("00"):
        return False
    return st.get("opacity") not in ("0", "0.0")


def visible(box) -> bool:
    """Does this box hide what is drawn beneath it, in practice?

    svg2drawio leaves thousands of empty ``#fefefe`` rectangles behind (the old
    text backgrounds).  Paper colour over paper colour changes nothing, so an
    edge grazing one of them is harmless; only a box with text, or with a fill
    that is neither near-white nor transparent, is worth re-ordering for (§17).
    """
    if (box.get("val") or "").strip():
        return True
    fill = (box["st"].get("fillColor") or "").lower()
    return fill not in ("", "none", "#fefefe", "#ffffff")


def load(raw: bytes):
    """Return (boxes, edges) with document-order indices attached."""
    root = ET.fromstring(raw)
    model = root.find("diagram/mxGraphModel/root")
    if model is None:
        return None
    cells = list(model.findall("mxCell"))
    boxes, edges = {}, {}
    for idx, c in enumerate(cells):
        geom = c.find("mxGeometry")
        cid = c.get("id")
        if c.get("vertex") == "1" and geom is not None:
            boxes[cid] = {
                "x": float(geom.get("x") or 0),
                "y": float(geom.get("y") or 0),
                "w": float(geom.get("width") or 0),
                "h": float(geom.get("height") or 0),
                "ord": idx,
                "st": parse_style(c.get("style") or ""),
                "val": c.get("value") or "",
            }
        elif c.get("edge") == "1":
            waypoints = []
            if geom is not None:
                arr = geom.find("Array")
                if arr is not None:
                    waypoints = [
                        (float(p.get("x") or 0), float(p.get("y") or 0))
                        for p in arr.findall("mxPoint")
                    ]
            edges[cid] = {
                "ord": idx,
                "st": parse_style(c.get("style") or ""),
                "wps": waypoints,
                "src": c.get("source"),
                "tgt": c.get("target"),
            }
    return boxes, edges


def path_of(edge, boxes):
    st = edge["st"]
    pts = []
    if edge["src"] in boxes:
        b = boxes[edge["src"]]
        pts.append(
            (
                b["x"] + b["w"] * float(st.get("exitX", 0.5)),
                b["y"] + b["h"] * float(st.get("exitY", 0.5)),
            )
        )
    pts.extend(edge["wps"])
    if edge["tgt"] in boxes:
        b = boxes[edge["tgt"]]
        pts.append(
            (
                b["x"] + b["w"] * float(st.get("entryX", 0.5)),
                b["y"] + b["h"] * float(st.get("entryY", 0.5)),
            )
        )
    return pts


def inside_endpoints(edge, boxes):
    """[(box_id, depth)] for endpoints strictly inside a filled box."""
    out = []
    for side, tid in (("exit", edge["src"]), ("entry", edge["tgt"])):
        box = boxes.get(tid)
        if box is None or box["w"] <= 0 or box["h"] <= 0 or not filled(box["st"]):
            continue
        fx = float(edge["st"].get(side + "X", 0.5))
        fy = float(edge["st"].get(side + "Y", 0.5))
        px = box["x"] + box["w"] * fx
        py = box["y"] + box["h"] * fy
        depth = min(
            px - box["x"],
            box["x"] + box["w"] - px,
            py - box["y"],
            box["y"] + box["h"] - py,
        )
        if depth > INSET:
            out.append((tid, depth))
    return out


def overlapped(points, boxes, skip, grid=None):
    """Filled boxes whose interior the path samples into."""
    if grid is None:
        grid = build_grid(boxes)
    hit = {}
    for a, b in itertools.pairwise(points):
        n = max(2, int(math.dist(a, b) // SAMPLE))
        for k in range(n + 1):
            x = a[0] + (b[0] - a[0]) * k / n
            y = a[1] + (b[1] - a[1]) * k / n
            for cid in grid.get((int(x // GRID), int(y // GRID)), ()):
                if cid in skip:
                    continue
                box = boxes[cid]
                if (
                    box["x"] + 1 < x < box["x"] + box["w"] - 1
                    and box["y"] + 1 < y < box["y"] + box["h"] - 1
                ):
                    hit[cid] = 1
    return hit


def span_of(buf: bytes, cid: str):
    """Byte span of the whole `<mxCell ...>...</mxCell>` block, line-aligned.

    ``start`` reaches back to the beginning of the line only when nothing but
    indentation sits in between, so a minified file (one cell per document, no
    newlines inside) keeps a span that begins exactly at ``<mxCell`` instead of
    collapsing to offset 0 and swallowing the whole file.
    """
    key = b'id="' + cid.encode() + b'"'
    i = buf.find(key)
    if i < 0 or buf.find(key, i + 1) >= 0:
        return None
    start = buf.rfind(b"<mxCell ", 0, i)
    if start < 0:
        return None
    lead = buf.rfind(b"\n", 0, start)
    if lead >= 0 and buf[lead + 1 : start].strip() == b"":
        start = lead + 1
    gt = buf.find(b">", i)
    if gt < 0:
        return None
    if buf[gt - 1 : gt] == b"/":
        end = gt + 1
    else:
        close = buf.find(b"</mxCell>", i)
        if close < 0:
            return None
        end = close + len(b"</mxCell>")
    if buf[end : end + 1] == b"\n":
        end += 1
    return start, end


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--skip", default="", help="edge ids to leave alone, comma separated"
    )
    ap.add_argument(
        "--max-boxes",
        type=int,
        default=3,
        help="skip edges whose path overlaps more than this many boxes (default 3)",
    )
    ap.add_argument(
        "--pass-through",
        action="store_true",
        help="also re-order edges that graze a box without ending inside one",
    )
    ap.add_argument(
        "--visible-only",
        action="store_true",
        help="with --pass-through, ignore empty near-white boxes that hide nothing",
    )
    args = ap.parse_args()

    if args.out and Path(args.src).resolve() == Path(args.out).resolve():
        raise SystemExit("输出路径不得等于输入路径")

    raw = Path(args.src).read_bytes()
    loaded = load(raw)
    if loaded is None:
        print("no mxGraphModel/root", file=sys.stderr)
        return 2
    boxes, edges = loaded
    grid = build_grid(boxes)
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}

    plan, skipped = [], []
    pass_through = 0
    for eid, edge in sorted(edges.items(), key=lambda kv: kv[1]["ord"]):
        if eid in skip:
            continue
        inside = inside_endpoints(edge, boxes)
        if inside:
            if edge["ord"] < max(boxes[b]["ord"] for b, _ in inside):
                continue  # box already paints above the edge
            points = path_of(edge, boxes)
            if len(points) < 2:
                continue
            hit = overlapped(points, boxes, {edge["src"], edge["tgt"]}, grid)
            hit.update({b: 1 for b, _ in inside})
            if len(hit) > args.max_boxes:
                skipped.append((eid, len(hit)))
                continue
            plan.append((eid, max(hit, key=lambda z: boxes[z]["ord"])))
            continue

        if not args.pass_through:
            continue
        points = path_of(edge, boxes)
        if len(points) < 2:
            continue
        hit = overlapped(points, boxes, {edge["src"], edge["tgt"]}, grid)
        above = [b for b in hit if edge["ord"] > boxes[b]["ord"]]
        if args.visible_only:
            above = [b for b in above if visible(boxes[b])]
        if not above:
            continue
        if len(hit) > args.max_boxes:
            skipped.append((eid, len(hit)))
            continue
        # before the *earliest* grazed box, so every grazed span hides at once
        plan.append((eid, min(above, key=lambda z: boxes[z]["ord"])))
        pass_through += 1

    # insert from the furthest-down box backwards, so earlier inserts do not
    # shift the anchors we have not processed yet
    plan.sort(key=lambda item: boxes[item[1]]["ord"], reverse=True)
    buf = raw
    moved = []
    for eid, anchor in plan:
        span = span_of(buf, eid)
        target = span_of(buf, anchor)
        if span is None or target is None:
            skipped.append((eid, -1))
            continue
        chunk = buf[span[0] : span[1]]
        buf = buf[: span[0]] + buf[span[1] :]
        target = span_of(buf, anchor)
        buf = buf[: target[0]] + chunk + buf[target[0] :]
        moved.append((eid, anchor))

    print(f"boxes {len(boxes)}  edges {len(edges)}")
    print(f"moved {len(moved)} edges  (pass-through planned {pass_through})")
    for eid, anchor in moved[:40]:
        print(f"    {eid:<9} -> before {anchor}")
    if len(moved) > 40:
        print(f"    ... {len(moved) - 40} more")
    if skipped:
        print(f"skipped {len(skipped)}: {skipped[:8]}")
    print(f"bytes {len(raw)} -> {len(buf)}")

    if args.dry_run or not args.out:
        return 0
    target = Path(args.out)
    if target.is_symlink():
        raise SystemExit("拒绝写入符号链接目标")
    _atomic_write(target, buf)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
