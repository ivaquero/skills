# ruff: noqa: S314
# 门控内联抑制：解析对象是本包自己修的本地 .drawio（svg2drawio 的产物），
# 不是不可信网络输入；包内只用标准库、不能引入 defusedxml，故 S314 不适用。
# 理由与实测见 SKILL.md「踩坑点」第 13 条。
"""把装不下文字的框加高，让文字回到框内。

svg2drawio 抄的是原 SVG 里逐行摆好的文字，行距固定 1.2×字号，而框高常常只够
两行；三行的标签于是上下各溢出七八像素。文字是写死的 ``<br>``，改宽度不会减少
行数——**唯一不动文字的办法是把框加高**。

本脚本只改 ``y`` 与 ``height``：

* 先试**居中长高**（文字留在原位置），上方或下方没空时退而**贴边长高**（底边或顶边不动）；
* 长高前先查这个方向有没有别的框、有没有**过路的连线**（非本框 source/target 的边），
  只在空隙里长，宁可少长也不让线穿进框里；
* 挂在本框上的边，若用 ``exitY/entryY`` 分数定位，会按新高度重算分数，保持锚点绝对坐标不变；
* 空隙不够长到刚好装下时记为 ``blocked``，不动它，交给人工或改用加宽重排。

只处理 ``whiteSpace=nowrap`` 的框：``wrap`` 的行数由宽度决定，加高不会减少行数。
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

from fix_width import text_lines
from fix_zorder import (
    load as load_zorder,
    path_of,
)

DEFAULT_SIZE = 13.0
LINE_HEIGHT = 1.2
TOL = 2.0
GEOM_RE = re.compile(r"<mxGeometry\b[^>]*>")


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


def font_size(style: dict[str, str]) -> float:
    try:
        return float(style.get("fontSize", DEFAULT_SIZE))
    except ValueError:
        return DEFAULT_SIZE


def block_height(cell, style) -> tuple[int, float] | None:
    """返回 (行数, 需要的高度) ；非 nowrap 或无文字返回 None。"""
    if (style.get("whiteSpace") or "wrap").lower() != "nowrap":
        return None
    lines = text_lines(cell.get("value"))
    if not lines:
        return None
    return len(lines), len(lines) * font_size(style) * LINE_HEIGHT


def room(boxes, cid, box) -> tuple[float, float]:
    """上下各有多少自由空间（横向必须重叠才算挡路）。"""
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    up = dn = 1e9
    for oid, ob in boxes.items():
        if oid == cid:
            continue
        if min(x + w, ob["x"] + ob["w"]) - max(x, ob["x"]) <= 1:
            continue
        if ob["y"] + ob["h"] <= y + 0.5:
            up = min(up, y - (ob["y"] + ob["h"]))
        elif ob["y"] >= y + h - 0.5:
            dn = min(dn, ob["y"] - (y + h))
    return up, dn


def penetrated(rect, paths, skip) -> float:
    """rect 内最深的非附着边穿入量。"""
    x, y, w, h = rect
    worst = 0.0
    for eid, src, tgt, pts in paths:
        if skip in (src, tgt):
            continue
        for a, b in itertools.pairwise(pts):
            if max(a[0], b[0]) < x or min(a[0], b[0]) > x + w:
                continue
            if max(a[1], b[1]) < y or min(a[1], b[1]) > y + h:
                continue
            n = max(2, int(math.dist(a, b) // 2))
            for k in range(n + 1):
                px = a[0] + (b[0] - a[0]) * k / n
                py = a[1] + (b[1] - a[1]) * k / n
                if x < px < x + w and y < py < y + h:
                    worst = max(worst, min(px - x, x + w - px, py - y, y + h - py))
    return worst


def grow_rect(mode: str, box, g: float):
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    if mode == "sym":
        return (x, y - g / 2, w, h + g), y - g / 2
    if mode == "up":
        return (x, y - g, w, h + g), y - g
    return (x, y, w, h + g), y


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out")
    ap.add_argument("--pad", type=float, default=2.0, help="文字块之外再留的余量")
    ap.add_argument("--tol", type=float, default=TOL, help="小于这个溢出的不动")
    ap.add_argument(
        "--max-penetration", type=float, default=1.0, help="允许过路连线贴边多少 px"
    )
    ap.add_argument("--quiet", action="store_true", help="只打统计，不列明细")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.out and Path(args.src).resolve() == Path(args.out).resolve():
        raise SystemExit("输出路径不得等于输入路径")

    raw = Path(args.src).read_bytes()
    loaded = load_zorder(raw)
    if loaded is None:
        print("没有 mxGraphModel，跳过", file=sys.stderr)
        return 2
    boxes, edge_map = loaded
    cells = {c.get("id"): c for c in ET.fromstring(raw).iter("mxCell")}
    paths = []
    for eid, edge in edge_map.items():
        pts = path_of(edge, boxes)
        if len(pts) >= 2:
            paths.append((eid, edge["src"], edge["tgt"], pts))

    plan, blocked, wrap_skip = [], [], 0
    for cid, box in boxes.items():
        cell = cells.get(cid)
        if cell is None:
            continue
        style = box["st"]
        got = block_height(cell, style)
        if got is None:
            if (
                text_lines(cell.get("value"))
                and (style.get("whiteSpace") or "wrap").lower() != "nowrap"
            ):
                wrap_skip += 1
            continue
        nlines, need = got
        if need <= box["h"] + args.tol:
            continue
        up, dn = room(boxes, cid, box)
        want = need + args.pad - box["h"]
        best = None
        for mode, cap in (("sym", 2 * min(up, dn)), ("up", up), ("down", dn)):
            top = min(cap, want)
            while top >= need - box["h"] - 0.01:
                rect, ny = grow_rect(mode, box, top)
                if penetrated(rect, paths, cid) <= args.max_penetration:
                    if best is None or top > best[1]:
                        best = (mode, top, ny)
                    break
                top = round(top - 0.5, 1)
        if best is None:
            blocked.append((cid, round(need - box["h"], 1), round(min(up, dn), 1)))
            continue
        mode, g, ny = best
        plan.append(
            {
                "id": cid,
                "mode": mode,
                "y": round(ny, 2),
                "h": round(box["h"] + g, 1),
                "old_h": round(box["h"], 1),
                "lines": nlines,
            }
        )

    print(f"cells {len(cells)}  vertices {len(boxes)}  edges {len(edge_map)}")
    print(f"text overflow (nowrap)          {len(plan) + len(blocked)}")
    print(f"  growable                      {len(plan)}")
    print(f"  blocked (no room)             {len(blocked)}")
    print(f"  wrap cells (not handled)      {wrap_skip}")
    if not args.quiet:
        for p in sorted(plan, key=lambda d: -(d["h"] - d["old_h"]))[:8]:
            print(
                f"    {p['id']:<9} {p['old_h']:5.1f} -> {p['h']:5.1f}"
                f"  {p['mode']:<4} lines={p['lines']}"
            )
        for cid, over, gap in blocked:
            print(f"    blocked {cid:<9} over={over:5.1f}px gap={gap:5.1f}px")

    if args.dry_run or not args.out:
        return 0

    text = raw.decode("utf-8")
    # 保留原行尾：CRLF 文件先归一化成 LF 处理，写回时再还原，其他行的行尾不变。
    nl = "\r\n" if "\r\n" in text else "\n"
    if nl == "\r\n":
        text = text.replace("\r\n", "\n")
    for item in plan:
        cid = item["id"]
        mark = text.find(f'id="{cid}"')
        end = text.find("</mxCell>", mark)
        head = GEOM_RE.search(text, mark)
        if mark < 0 or head is None or head.start() > end:
            continue
        tag = head.group(0)
        new = re.sub(r'\by="[^"]*"', f'y="{item["y"]:.2f}"', tag, count=1)
        new = re.sub(r'\bheight="[^"]*"', f'height="{item["h"]:.1f}"', new, count=1)
        if new != tag:
            text = text[: head.start()] + new + text[head.end() :]

    # 锚点分数跟着新高度走，保持绝对坐标不变
    for eid, edge in edge_map.items():
        for side, cid in (("exit", edge["src"]), ("entry", edge["tgt"])):
            item = next((p for p in plan if p["id"] == cid), None)
            if item is None:
                continue
            box = boxes[cid]
            f = float(edge["st"].get(f"{side}Y", 0.5))
            abs_y = box["y"] + f * box["h"]
            nf = (abs_y - item["y"]) / item["h"] if item["h"] else f
            mark = text.find(f'id="{eid}"')
            end = text.find("</mxCell>", mark)
            at = text.find('style="', mark, end)
            stop = text.find('"', at + 7)
            if at < 0 or stop > end:
                continue
            block = text[at:stop]
            new = re.sub(rf"\b{side}Y=[0-9.]+", f"{side}Y={nf:.4f}", block, count=1)
            if new != block:
                text = text[:at] + new + text[stop:]

    result = text if nl == "\n" else text.replace("\n", nl)
    target = Path(args.out)
    if target.is_symlink():
        raise SystemExit("拒绝写入符号链接目标")
    _atomic_write(target, result.encode("utf-8"))
    print(f"rewrote {len(plan)} cells -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
