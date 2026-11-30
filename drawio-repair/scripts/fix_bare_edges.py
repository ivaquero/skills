#!/usr/bin/env python3
# ruff: noqa: S314
# 门控内联抑制：解析对象是本包自己修的本地 .drawio / .svg（svg2drawio 的产物），
# 不是不可信网络输入；包内只用标准库、不能引入 defusedxml，故 S314 不适用。
# 理由与实测见 SKILL.md「踩坑点」第 13 条。
"""修复 svg2drawio 留下的悬空折线。

这些文件里的连线被拆成大量互不相接的短线段：端点悬空、没有 source/target，
在 draw.io 里拖动节点时线不会跟随。本脚本按几何把片段接回路径，
补上 source/target 与锚点，端点坐标保持不变。

只改写缺 source/target 的 edge，其余 cell 原样保留。
"""

from __future__ import annotations

import argparse
import collections
import math
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

TOL_JUNCTION = 4.0  # 线段断口的合并容差
TOL_NODE = 12.0  # 悬空端吸附到节点的最大距离
JUNCTION_STYLE = "ellipse;html=1;fillColor=none;strokeColor=none;"
ANCHOR_KEYS = ("exitX", "exitY", "entryX", "entryY", "exitPerimeter", "entryPerimeter")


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


def edge_points(cell: ET.Element) -> list[tuple[float, float]] | None:
    geom = cell.find("mxGeometry")
    if geom is None:
        return None
    sp = geom.find("mxPoint[@as='sourcePoint']")
    tp = geom.find("mxPoint[@as='targetPoint']")
    if sp is None or tp is None:
        return None
    pts = [(float(sp.get("x", 0)), float(sp.get("y", 0)))]
    arr = geom.find("Array[@as='points']")
    if arr is not None:
        pts.extend(
            (float(p.get("x", 0)), float(p.get("y", 0)))
            for p in arr.findall("mxPoint")
            if p.get("as") is None
        )
    pts.append((float(tp.get("x", 0)), float(tp.get("y", 0))))
    return pts


class UnionFind:
    def __init__(self, n: int) -> None:
        self.p = list(range(n))

    def find(self, a: int) -> int:
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


def cluster_endpoints(ends: list[tuple[float, float]], tol: float) -> list[int]:
    n = len(ends)
    uf = UnionFind(n)
    order = sorted(range(n), key=lambda i: ends[i][0])
    for a in range(n):
        i = order[a]
        for b in range(a + 1, n):
            j = order[b]
            if ends[j][0] - ends[i][0] > tol:
                break
            if (
                abs(ends[j][1] - ends[i][1]) <= tol
                and math.dist(ends[i], ends[j]) <= tol
            ):
                uf.union(i, j)
    return [uf.find(i) for i in range(n)]


def strip_anchors(style: str) -> str:
    parts = [
        kv for kv in style.split(";") if kv and kv.split("=", 1)[0] not in ANCHOR_KEYS
    ]
    return ";".join(parts) + ";" if parts else ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument(
        "--dry-run", action="store_true", help="只打印将要做的改动，不写文件"
    )
    args = ap.parse_args()

    if Path(args.src).resolve() == Path(args.out).resolve():
        raise SystemExit("拒绝 --out 与 --src 指向同一路径（会破坏源文件）")

    tree = ET.parse(args.src)
    model = tree.getroot().find("diagram/mxGraphModel")
    if model is None:
        raise SystemExit("找不到 mxGraphModel")
    root = model.find("root")
    if root is None:
        raise SystemExit("找不到 root")

    cells = list(root.findall("mxCell"))
    boxes: dict[str, tuple[float, float, float, float]] = {}
    used_ids: set[str] = set()
    for c in cells:
        used_ids.add(c.get("id", ""))
        if c.get("vertex") == "1":
            g = c.find("mxGeometry")
            if g is not None:
                boxes[c.get("id", "")] = (
                    float(g.get("x", 0)),
                    float(g.get("y", 0)),
                    float(g.get("width", 0)),
                    float(g.get("height", 0)),
                )

    segs: list[tuple[ET.Element, list[tuple[float, float]]]] = []
    for c in cells:
        if c.get("edge") != "1" or (c.get("source") and c.get("target")):
            continue
        pts = edge_points(c)
        if pts and len(pts) >= 2:
            segs.append((c, pts))

    if not segs:
        raise SystemExit("没有需要修复的边")

    n = len(segs)
    ends: list[tuple[float, float]] = []
    ref: list[tuple[int, int]] = []
    for si, (_, pts) in enumerate(segs):
        ends.append(pts[0])
        ref.append((si, 0))
        ends.append(pts[-1])
        ref.append((si, 1))

    comp = cluster_endpoints(ends, TOL_JUNCTION)
    node_of = {(si, e): comp[i] for i, (si, e) in enumerate(ref)}
    adj: dict[int, list[tuple[int, int]]] = collections.defaultdict(list)
    for (si, e), cid in node_of.items():
        adj[cid].append((si, e))
    degree = {cid: len(v) for cid, v in adj.items()}

    visited: set[int] = set()

    def walk(si: int, e0: int) -> tuple[list[tuple[float, float]], int, int, int]:
        visited.add(si)
        pts = list(segs[si][1]) if e0 == 0 else list(reversed(segs[si][1]))
        start_c = node_of[(si, e0)]
        side = (si, 1 - e0)
        cur = node_of[side]
        while degree.get(cur, 0) == 2:
            nxt = [x for x in adj[cur] if x != side]
            if len(nxt) != 1:
                break
            sj, ej = nxt[0]
            if sj in visited:
                break
            visited.add(sj)
            add = list(segs[sj][1]) if ej == 0 else list(reversed(segs[sj][1]))
            pts.extend(add[1:])
            side = (sj, 1 - ej)
            cur = node_of[side]
        return pts, si, start_c, cur

    paths: list[tuple[list[tuple[float, float]], int, int, int]] = []
    for si in range(n):
        if si in visited:
            continue
        if degree.get(node_of[(si, 0)], 0) != 2:
            paths.append(walk(si, 0))
        elif degree.get(node_of[(si, 1)], 0) != 2:
            paths.append(walk(si, 1))
    paths.extend(walk(si, 0) for si in range(n) if si not in visited)

    centroids: dict[int, tuple[float, float]] = {}
    for cid in adj:
        if degree[cid] < 3:
            continue
        pts = [ends[i] for i, (si, e) in enumerate(ref) if comp[i] == cid]
        centroids[cid] = (
            sum(p[0] for p in pts) / len(pts),
            sum(p[1] for p in pts) / len(pts),
        )

    junction_id: dict[int, str] = {}
    k = 0
    for cid in sorted(centroids, key=lambda c: (centroids[c][0], centroids[c][1])):
        k += 1
        jid = f"jx{k}"
        while jid in used_ids:
            k += 1
            jid = f"jx{k}"
        used_ids.add(jid)
        junction_id[cid] = jid

    def anchor(cid: int, pt: tuple[float, float]):
        if cid in junction_id:
            return ("junction", junction_id[cid], 0.5, 0.5)
        best_d, best_id = float("inf"), ""
        for bid, (x, y, w, h) in boxes.items():
            dx = max(x - pt[0], 0.0, pt[0] - (x + w))
            dy = max(y - pt[1], 0.0, pt[1] - (y + h))
            d = math.hypot(dx, dy)
            if d < best_d:
                best_d, best_id = d, bid
        if best_id and best_d <= TOL_NODE:
            x, y, w, h = boxes[best_id]
            if w > 0 and h > 0:
                return ("node", best_id, (pt[0] - x) / w, (pt[1] - y) / h)
        return ("free", None, None, None)

    stats = collections.Counter()
    max_drift = 0.0

    first_edge: ET.Element | None = None
    for c in root.findall("mxCell"):
        if c.get("edge") == "1" and not (c.get("source") and c.get("target")):
            first_edge = c
            break

    new_cells: list[ET.Element] = []
    for pts, si_head, c_start, c_end in paths:
        cell = segs[si_head][0]
        a = anchor(c_start, pts[0])
        b = anchor(c_end, pts[-1])
        stats[a[0]] += 1
        stats[b[0]] += 1

        style = strip_anchors(cell.get("style") or "")
        if a[0] == "node":
            cell.set("source", a[1])
            style += f"exitX={a[2]:.4f};exitY={a[3]:.4f};"
            x, y, w, h = boxes[a[1]]
            max_drift = max(max_drift, math.dist((x + w * a[2], y + h * a[3]), pts[0]))
        elif a[0] == "junction":
            cell.set("source", a[1])
            style += "exitX=0.5000;exitY=0.5000;"
            max_drift = max(max_drift, math.dist(centroids[c_start], pts[0]))
        else:
            cell.attrib.pop("source", None)

        if b[0] == "node":
            cell.set("target", b[1])
            style += f"entryX={b[2]:.4f};entryY={b[3]:.4f};"
            x, y, w, h = boxes[b[1]]
            max_drift = max(max_drift, math.dist((x + w * b[2], y + h * b[3]), pts[-1]))
        elif b[0] == "junction":
            cell.set("target", b[1])
            style += "entryX=0.5000;entryY=0.5000;"
            max_drift = max(max_drift, math.dist(centroids[c_end], pts[-1]))
        else:
            cell.attrib.pop("target", None)

        cell.set("style", style)

        geom = cell.find("mxGeometry")
        if geom is None:
            geom = ET.SubElement(
                cell, "mxGeometry", {"relative": "1", "as": "geometry"}
            )
        for p in list(geom):
            geom.remove(p)
        if a[0] == "free":
            ET.SubElement(
                geom,
                "mxPoint",
                {"x": f"{pts[0][0]:.3f}", "y": f"{pts[0][1]:.3f}", "as": "sourcePoint"},
            )
        if b[0] == "free":
            ET.SubElement(
                geom,
                "mxPoint",
                {
                    "x": f"{pts[-1][0]:.3f}",
                    "y": f"{pts[-1][1]:.3f}",
                    "as": "targetPoint",
                },
            )
        if len(pts) > 2:
            arr = ET.SubElement(geom, "Array", {"as": "points"})
            for px, py in pts[1:-1]:
                ET.SubElement(arr, "mxPoint", {"x": f"{px:.3f}", "y": f"{py:.3f}"})

        new_cells.append(cell)

    for cid, (cx, cy) in centroids.items():
        jc = ET.Element(
            "mxCell",
            {
                "id": junction_id[cid],
                "value": "",
                "style": JUNCTION_STYLE,
                "vertex": "1",
                "parent": "1",
            },
        )
        ET.SubElement(
            jc,
            "mxGeometry",
            {
                "x": f"{cx - 0.5:.3f}",
                "y": f"{cy - 0.5:.3f}",
                "width": "1",
                "height": "1",
                "as": "geometry",
            },
        )
        new_cells.append(jc)

    # 保真写回：只在原字节文本上替换受影响的 mxCell，其余字节（注释、缩进、属性顺序）原样保留。
    raw = Path(args.src).read_bytes()
    text = raw.decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    cell_re = re.compile(r"<mxCell\b[^>]*?(?:/>|>.*?</mxCell>)", re.DOTALL)
    id_re = re.compile(r'\sid="([^"]*)"')

    spans: dict[str, tuple[int, int]] = {}
    for m in cell_re.finditer(text):
        found = id_re.search(m.group(0))
        if found:
            spans[found.group(1)] = (m.start(), m.end())

    insert_id = first_edge.get("id") if first_edge is not None else None
    if insert_id not in spans:
        insert_id = segs[0][0].get("id")
    if insert_id not in spans:
        raise SystemExit("找不到插入位置：首个边的 id 不在文档 cell 中")
    insert_pos = spans[insert_id][0]
    lead = text.rfind(nl, 0, insert_pos) + len(nl)
    indent = text[lead:insert_pos]
    if indent.strip():
        indent = ""

    def attr(value: str) -> str:
        return (
            '"'
            + value.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
            + '"'
        )

    def serialize(elem: ET.Element, pad: str) -> str:
        head = (
            "<" + elem.tag + "".join(f" {k}={attr(v)}" for k, v in elem.attrib.items())
        )
        if not len(elem):
            return pad + head + " />"
        lines = [pad + head + ">"]
        lines.extend(serialize(child, pad + "  ") for child in elem)
        lines.append(pad + f"</{elem.tag}>")
        return nl.join(lines)

    inserted = (nl + indent).join(serialize(c, indent) for c in new_cells)
    edits: list[tuple[int, int, str]] = [
        (*spans[cid], "") for cid in {c.get("id") for c, _ in segs} if cid in spans
    ]
    edits.append((insert_pos, insert_pos, inserted))
    edits.sort(key=lambda e: (e[0], e[1]))

    out: list[str] = []
    pos = 0
    for start, end, repl in edits:
        if start < pos:
            continue
        out.append(text[pos:start])
        out.append(repl)
        pos = end
    out.append(text[pos:])
    result = "".join(out)

    if args.dry_run:
        ids = ", ".join(c.get("id") or "?" for c in new_cells)
        print(
            f"[dry-run] 将替换 {len(segs)} 个边 cell 为 {len(new_cells)} 个 cell：{ids}"
        )
        print("[dry-run] 未写文件")
        return
    target = Path(args.out)
    if target.is_symlink():
        raise SystemExit("拒绝写入符号链接目标")
    _atomic_write(target, result.encode("utf-8"))

    total_points = sum(len(p) for p, *_ in paths)
    print(f"输入边 {n} 条 -> 输出边 {len(paths)} 条")
    print(f"junction 顶点 {len(junction_id)} 个")
    print(f"端点归属 {dict(stats)}")
    print(f"路径总点数 {total_points}")
    print(f"端点漂移上界 {max_drift:.3f} px（仅 junction 处，其余为精确复现）")
    print(f"写出 {args.out}")


if __name__ == "__main__":
    main()
