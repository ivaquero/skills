# ruff: noqa: S314
# 门控内联抑制：解析对象是本包自己修的本地 .drawio / .svg（svg2drawio 的产物），
# 不是不可信网络输入；包内只用标准库、不能引入 defusedxml，故 S314 不适用。
# 理由与实测见 SKILL.md「踩坑点」第 13 条。
"""Fix svg2drawio anchor projection damage in a .drawio file.

svg2drawio records each edge endpoint as a *direction* (``exitX/exitY`` plus
``exitPerimeter=1``).  draw.io then projects that point onto the shape border
along the ray coming from the shape centre, which is not the direction of the
line.  For endpoints that sit well inside a box the projection lands on the far
side, so the line overshoots across the box or grows a stray diagonal.

This script pins every endpoint to an exact coordinate instead:

* endpoint already on the border  -> keep the fractions, drop the perimeter flag
* endpoint strictly inside a filled box -> clip the segment to the border along
  the segment's own direction, then store that point with the perimeter flag off
* endpoint on a text label (no fill) -> untouched apart from the flag

The edit is byte-preserving: only the ``style="..."`` attribute of a changed
cell is rewritten, every other byte stays as is.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

CELL_RE = re.compile(r"<mxCell\b[^>]*>")
ID_RE = re.compile(r'\bid="([^"]*)"')
STYLE_RE = re.compile(r'\bstyle="([^"]*)"')

INSET = 0.5
DECIMALS = 4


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
    """Rebuild a style string, keeping the original trailing semicolon style."""
    body = ";".join(f"{k}={v}" if v != "" else k for k, v in d.items())
    return body + ";"


def box_of(cell: ET.Element) -> tuple[float, float, float, float] | None:
    g = cell.find("mxGeometry")
    if g is None:
        return None
    try:
        return (
            float(g.get("x", 0)),
            float(g.get("y", 0)),
            float(g.get("width", 0)),
            float(g.get("height", 0)),
        )
    except TypeError:
        return None
    except ValueError:
        return None


def inside(p, box, inset=INSET) -> bool:
    x, y, w, h = box
    return (x + inset < p[0] < x + w - inset) and (y + inset < p[1] < y + h - inset)


def clip_to_border(p, q, box):
    """Walk from p towards q and return where the segment leaves the box."""
    x, y, w, h = box
    dx, dy = q[0] - p[0], q[1] - p[1]
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return None
    ts = []
    if dx > 1e-12:
        ts.append((x + w - p[0]) / dx)
    elif dx < -1e-12:
        ts.append((x - p[0]) / dx)
    if dy > 1e-12:
        ts.append((y + h - p[1]) / dy)
    elif dy < -1e-12:
        ts.append((y - p[1]) / dy)
    ts = [t for t in ts if t > 0]
    if not ts:
        return None
    t = min(ts)
    if t > 1.0 + 1e-9:  # q is still inside the box
        return None
    return (p[0] + dx * t, p[1] + dy * t)


def filled(cell: ET.Element) -> bool:
    st = parse_style(cell.get("style") or "")
    fill = (st.get("fillColor") or "").lower()
    if fill in ("", "none"):
        return False
    if fill.startswith("#") and len(fill) == 9 and fill.endswith("00"):
        return False
    return st.get("opacity") not in ("0", "0.0")


def endpoint_points(edge: ET.Element, boxes):
    """Return (raw_source, raw_target, path_points) using the stored fractions."""
    st = parse_style(edge.get("style") or "")
    src, tgt = edge.get("source"), edge.get("target")
    g = edge.find("mxGeometry")
    waypoints = []
    if g is not None:
        arr = g.find("Array[@as='points']")
        if arr is not None:
            waypoints.extend(
                (float(p.get("x") or 0), float(p.get("y") or 0))
                for p in arr.findall("mxPoint")
            )
    ps = None
    if src in boxes:
        x, y, w, h = boxes[src]
        ps = (x + w * float(st.get("exitX", 0.5)), y + h * float(st.get("exitY", 0.5)))
    elif g is not None:
        p = g.find("mxPoint[@as='sourcePoint']")
        if p is not None:
            ps = (float(p.get("x") or 0), float(p.get("y") or 0))
    pt = None
    if tgt in boxes:
        x, y, w, h = boxes[tgt]
        pt = (
            x + w * float(st.get("entryX", 0.5)),
            y + h * float(st.get("entryY", 0.5)),
        )
    elif g is not None:
        p = g.find("mxPoint[@as='targetPoint']")
        if p is not None:
            pt = (float(p.get("x") or 0), float(p.get("y") or 0))
    path = [p for p in (ps, *waypoints, pt) if p is not None]
    return ps, pt, path


def has_fill(box_cell) -> bool:
    return box_cell is not None and filled(box_cell)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--all",
        action="store_true",
        help="also clip endpoints inside unfilled (text) shapes",
    )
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
    by_id = {c.get("id"): c for c in cells}
    boxes = {c.get("id"): box_of(c) for c in cells if c.get("vertex") == "1"}
    boxes = {k: v for k, v in boxes.items() if v is not None}

    changed: dict[str, str] = {}
    stats = {"projection_fixed": 0, "clipped": 0, "flag_only": 0, "skipped": 0}
    max_move = 0.0
    worst = None

    for c in cells:
        if c.get("edge") != "1":
            continue
        st = parse_style(c.get("style") or "")
        ps, pt, path = endpoint_points(c, boxes)
        if len(path) < 2:
            stats["skipped"] += 1
            continue
        new_st = dict(st)
        touched = False

        for kind, box_id, pt_value, neighbour in (
            ("exit", c.get("source"), ps, path[1]),
            ("entry", c.get("target"), pt, path[-2]),
        ):
            if pt_value is None or box_id not in boxes:
                continue
            box = boxes[box_id]
            perimeter = st.get(f"{kind}Perimeter")
            target = pt_value
            if inside(pt_value, box) and (args.all or has_fill(by_id.get(box_id))):
                clipped = clip_to_border(pt_value, neighbour, box)
                if clipped is not None:
                    target = clipped
                    stats["clipped"] += 1
            if perimeter is not None:
                new_st.pop(f"{kind}Perimeter", None)
                if target == pt_value:
                    stats["flag_only"] += 1
                touched = True
            if target != pt_value:
                fx = (target[0] - box[0]) / box[2] if box[2] else 0.5
                fy = (target[1] - box[1]) / box[3] if box[3] else 0.5
                new_st[f"{kind}X"] = f"{fx:.{DECIMALS}f}"
                new_st[f"{kind}Y"] = f"{fy:.{DECIMALS}f}"
                touched = True
                move = (
                    (target[0] - pt_value[0]) ** 2 + (target[1] - pt_value[1]) ** 2
                ) ** 0.5
                if move > max_move:
                    max_move, worst = move, (c.get("id"), kind, pt_value, target)
        if touched:
            stats["projection_fixed"] += (st.get("exitPerimeter") == "1") + (
                st.get("entryPerimeter") == "1"
            )
            cid = c.get("id")
            if cid is not None:
                changed[cid] = style_str(new_st)

    print(f"cells {len(cells)}  edges {sum(1 for c in cells if c.get('edge') == '1')}")
    print(f"styles rewritten {len(changed)}")
    for k, v in stats.items():
        print(f"  {k:16s} {v}")
    if worst:
        print(
            f"  largest snap {max_move:.1f}px on {worst[0]} {worst[1]}: "
            f"({worst[2][0]:.1f},{worst[2][1]:.1f}) -> ({worst[3][0]:.1f},{worst[3][1]:.1f})"
        )

    if args.dry_run or not args.out:
        return 0

    # rewrite only the style="..." of the affected cells, in place
    out = []
    pos = 0
    n = 0
    for m in CELL_RE.finditer(text):
        cid = ID_RE.search(m.group(0))
        if not cid or cid.group(1) not in changed:
            continue
        head, mid = text[pos : m.start()], m.group(0)
        new_style = changed[cid.group(1)]
        sm = STYLE_RE.search(mid)
        if not sm:
            continue
        mid = mid[: sm.start(1)] + new_style + mid[sm.end(1) :]
        out.append(head)
        out.append(mid)
        pos = m.end()
        n += 1
    out.append(text[pos:])
    result = "".join(out)
    target = Path(args.out)
    if target.is_symlink():
        raise SystemExit("拒绝写入符号链接目标")
    _atomic_write(target, result.encode("utf-8"))
    print(f"rewrote {n} cells -> {args.out} ({len(result)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
