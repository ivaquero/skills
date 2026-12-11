#!/usr/bin/env python3
"""measure —— tex2typ 校准循环的测量 CLI(依赖同目录 pdfread.py, 纯标准库)。

用法(在本目录或将其加入 sys.path 后):
    python measure.py dump  <pdf> [-o sig.json]     导出版面签名(默认打印摘要)
    python measure.py cmp   <a> <b> [--tol 0.05] [--top N]
        a/b 为 .pdf 或 .json 签名; 输出分页 span 数、max|dy|、max|dx|、
        位移明细、竖线对比。退出码: 0=max|dy|<=tol, 1=超差, 2=页数/span数不匹配。

配对规则: 两侧 span 序列等长时按 index 配对; 不等长时退化为「两侧均唯一
出现的文本」锚点配对(首轮草稿阶段用, 此时结构差异大, 只能按锚点修)。
"""

import json
import sys

from pdfread import extract


def sig(obj):
    """统一成 [ [page, y, x, text], ... ] + 每页竖线。"""
    if isinstance(obj, str) and obj.lower().endswith(".pdf"):
        obj = extract(obj)
    spans, vlines = [], []
    for pi, p in enumerate(obj):
        for s in p["spans"]:
            spans.append([pi, s["y"], s["x"], s["t"]])
        vlines.append([v for v in p["vlines"] if v[2] - v[1] >= 30])
    return spans, vlines, len(obj)


def load_any(path):
    if path.lower().endswith(".json"):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return path


def pair(A, B):
    """返回 [(ia, ib)] 配对 + 模式标记。"""
    if len(A) == len(B):
        return list(zip(range(len(A)), range(len(B)))), "index"
    ca, cb = {}, {}
    for i, s in enumerate(A):
        ca.setdefault(s[3], []).append(i)
    for i, s in enumerate(B):
        cb.setdefault(s[3], []).append(i)
    pairs = []
    for t, ia in ca.items():
        ib = cb.get(t, [])
        if len(ia) == len(ib) == 1:
            pairs.append((ia[0], ib[0]))
    pairs.sort()
    return pairs, "anchors"


def vdiff(va, vb):
    """逐页配对竖线(x 差<2 且 y 区间重叠最多), 返回差异行。"""
    out = []
    for pi in range(max(len(va), len(vb))):
        la = va[pi] if pi < len(va) else []
        lb = vb[pi] if pi < len(vb) else []
        used = set()
        for a in la:
            cands = [
                (abs(a[0] - b[0]), j)
                for j, b in enumerate(lb)
                if j not in used and abs(a[0] - b[0]) < 2.0
            ]
            if not cands:
                out.append(f"p{pi + 1} 缺竖线 x={a[0]:.2f} y={a[1]:.2f}-{a[2]:.2f}")
                continue
            _, j = min(cands)
            used.add(j)
            b = lb[j]
            d = (round(b[0] - a[0], 2), round(b[1] - a[1], 2), round(b[2] - a[2], 2))
            if max(abs(v) for v in d) > 0.05:
                out.append(
                    f"p{pi + 1} x{d[0]:+.2f} ytop{d[1]:+.2f} ybot{d[2]:+.2f} "
                    f"(a: x{a[0]:.2f} y{a[1]:.2f}-{a[2]:.2f})"
                )
        for j, b in enumerate(lb):
            if j not in used:
                out.append(f"p{pi + 1} 多出竖线 x={b[0]:.2f} y={b[1]:.2f}-{b[2]:.2f}")
    return out


def cmp(a, b, tol=0.05, topn=8):
    A, VA, na = sig(load_any(a))
    B, VB, nb = sig(load_any(b))
    cnt = lambda ss: [
        sum(1 for s in ss if s[0] == pi)
        for pi in range(max(1, (ss[-1][0] + 1) if ss else 1))
    ]
    print(
        f"pages a/b: {na}/{nb}   spans a/b: {len(A)}/{len(B)}  每页 a={cnt(A)} b={cnt(B)}"
    )
    pairs, mode = pair(A, B)
    dy = [round(B[j][1] - A[i][1], 2) for i, j in pairs]
    dx = [round(B[j][2] - A[i][2], 2) for i, j in pairs]
    moved = sum(1 for v in dy if abs(v) > tol)
    my = max((abs(v) for v in dy), default=0.0)
    mx = max((abs(v) for v in dx), default=0.0)
    print(
        f"配对 {len(pairs)} 对({mode})  moved={moved}  "
        f"max|dy|={my:.2f}  max|dx|={mx:.2f}  (tol={tol:.2f})"
    )
    order = sorted(range(len(pairs)), key=lambda k: -abs(dy[k]))[:topn]
    for k in order:
        if abs(dy[k]) <= tol and abs(dx[k]) <= tol:
            break
        i, j = pairs[k]
        print(
            f"   y{dy[k]:+.2f} x{dx[k]:+.2f} p{A[i][0] + 1} y={A[i][1]:.2f} {A[i][3][:22]!r}"
        )
    for line in vdiff(VA, VB)[:10]:
        print("   vline:", line)
    if mode == "anchors":
        return 2
    return 0 if my <= tol else 1


def main(argv):
    if not argv or argv[0] not in ("dump", "cmp"):
        print(__doc__)
        return 2
    if argv[0] == "dump":
        spans, vlines, npages = sig(argv[1])
        if len(argv) > 3 and argv[2] == "-o":
            pages = []
            for pi in range(npages):
                pages.append(
                    {
                        "spans": [
                            {"p": s[0], "y": s[1], "x": s[2], "t": s[3]}
                            for s in spans
                            if s[0] == pi
                        ],
                        "vlines": vlines[pi],
                    }
                )
            with open(argv[3], "w", encoding="utf-8") as f:
                json.dump(pages, f, ensure_ascii=False)
            print(f"dumped {len(spans)} spans -> {argv[3]}")
        else:
            print(
                f"pages={npages} spans={len(spans)} vlines={[len(v) for v in vlines]}"
            )
        return 0
    a, b = argv[1], argv[2]
    tol, topn = 0.05, 8
    rest = argv[3:]
    i = 0
    while i < len(rest):
        if rest[i] == "--tol":
            tol = float(rest[i + 1])
            i += 2
        elif rest[i] == "--top":
            topn = int(rest[i + 1])
            i += 2
        else:
            i += 1
    return cmp(a, b, tol, topn)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
