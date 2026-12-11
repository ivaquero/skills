#!/usr/bin/env python3
"""pdfread —— 纯标准库的极简 PDF 版面提取器。

用途: 提取文本行(基线 y、起点 x、内容)与直线段(表格竖线/横线定位),
供 tex2typ 的「编译→测量→修正」校准循环使用。对 typst 与 pdflatex/
xelatex 产出的 PDF(经典 xref、Flate 流、Type0+ToUnicode)可靠;
不处理加密、ObjStm、预测器压缩(版面测量不需要)。

作为库:
    import pdfread
    pages = pdfread.extract(path)
    # pages: [{ "spans":[{"y":..,"x":..,"t":..,"size":..}],
    #          "vlines":[[x,y1,y2]], "hlines":[[y,x1,x2]] }, ...]
"""

import math
import re
import zlib

REF_RE = re.compile(rb"\s+(\d+)\s+R\b")


def _skipws(d, i):
    while i < len(d) and d[i : i + 1] in (b" ", b"\t", b"\r", b"\n", b"\x00", b"\x0c"):
        i += 1
    return i


class Reader:
    def __init__(self, data):
        self.d = data

    def value(self, i, top=False):
        d = self.d
        i = _skipws(d, i)
        c = d[i : i + 1]
        if c == b"<":
            if d[i + 1 : i + 2] == b"<":
                return self.dict_(i + 2)
            j = d.find(b">", i)
            if j < 0:
                raise ValueError("unclosed hex string")
            hx = re.sub(rb"\s", b"", d[i + 1 : j])
            return j + 1, bytes.fromhex(hx.decode("ascii", "ignore"))
        if c == b"(":
            return self.lit(i)
        if c == b"[":
            arr = []
            i = _skipws(d, i + 1)
            while i < len(d) and d[i : i + 1] != b"]":
                i, v = self.value(i)
                if isinstance(v, int):
                    m = REF_RE.match(d, i)
                    if m:
                        arr.append(("R", v))
                        i = m.end()
                        i = _skipws(d, i)
                        continue
                arr.append(v)
                i = _skipws(d, i)
            return i + 1, arr
        if c == b"/":
            j = i + 1
            while j < len(d) and d[j : j + 1] not in (
                b" ",
                b"\t",
                b"\r",
                b"\n",
                b"<",
                b">",
                b"(",
                b")",
                b"[",
                b"]",
                b"{",
                b"}",
                b"/",
                b"%",
            ):
                j += 1
            return j, "/" + d[i + 1 : j].decode("latin-1")
        m = re.match(rb"[-+]?[0-9]*\.?[0-9]+", d[i : i + 40])
        if m:
            tok = m.group(0)
            num = int(tok) if re.fullmatch(rb"[-+]?\d+", tok) else float(tok)
            if top:
                return i + len(tok), num
            mm = REF_RE.match(d, i + len(tok))
            if mm and isinstance(num, int) and mm.group(1) == b"0":
                return mm.end(), ("R", num)
            return i + len(tok), num
        for kw in (b"true", b"false", b"null"):
            if d[i : i + len(kw)] == kw:
                return i + len(kw), kw.decode() == "true" if kw != b"null" else None
        raise ValueError("bad token @%d: %r" % (i, d[i : i + 20]))

    def dict_(self, i):
        d = self.d
        out = {}
        i = _skipws(d, i)
        while i < len(d) and d[i : i + 2] != b">>":
            if d[i : i + 1] != b"/":
                i = _skipws(d, i + 1)
                continue
            i, k = self.value(i)
            i = _skipws(d, i)
            if d[i : i + 2] == b">>":
                out[k[1:]] = True
                continue
            i, v = self.value(i)
            out[k[1:]] = v
            i = _skipws(d, i)
        return i + 2, out

    def lit(self, i):
        d = self.d
        depth, out, i = 1, bytearray(), i + 1
        while depth and i < len(d):
            c = d[i]
            if c == 0x5C:  # backslash
                nx = d[i + 1 : i + 2]
                esc = {
                    b"n": 10,
                    b"r": 13,
                    b"t": 9,
                    b"b": 8,
                    b"f": 12,
                    b"(": 40,
                    b")": 41,
                    b"\\": 92,
                }
                if nx in esc:
                    out.append(esc[nx])
                    i += 2
                    continue
                m = re.match(rb"[0-7]{1,3}", d[i + 1 : i + 4])
                if m:
                    out.append(int(m.group(0), 8) & 255)
                    i += 1 + len(m.group(0))
                    continue
                i += 2
                continue
            if c == 0x28:
                depth += 1
            elif c == 0x29:
                depth -= 1
                if not depth:
                    i += 1
                    break
            out.append(c)
            i += 1
        return i, bytes(out)


class Stream:
    def __init__(self, dic, raw):
        self.dic = dic
        self.raw = raw


def load(path):
    with open(path, "rb") as f:
        data = f.read()
    rd = Reader(data)
    objs = {}
    for m in re.finditer(rb"(\d+)\s+\d+\s+obj\b", data):
        num = int(m.group(1))
        try:
            i, val = rd.value(m.end(), top=True)
        except ValueError:
            continue
        except IndexError:
            continue
        i = _skipws(data, i)
        if data[i : i + 6] == b"stream" and isinstance(val, dict):
            j = i + 6
            if data[j : j + 2] == b"\r\n":
                j += 2
            elif data[j : j + 1] in (b"\n", b"\r"):
                j += 1
            ln = val.get("Length")
            if isinstance(ln, int) and 0 <= ln <= len(data) - j:
                raw = data[j : j + ln]
            else:
                e = data.find(b"endstream", j)
                raw = data[j:e].rstrip(b"\r\n")
            objs[num] = Stream(val, raw)
        else:
            objs[num] = val
    return data, objs


def decode(st):
    f = st.dic.get("Filter")
    raw = st.raw
    if f in ("/FlateDecode", ["FlateDecode"]):
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return zlib.decompressobj().decompress(raw)
    if f == "/ASCIIHexDecode":
        return bytes.fromhex(re.sub(rb"\s|>", b"", raw).decode("ascii", "ignore"))
    return raw


class Doc:
    def __init__(self, path):
        self.data, self.objs = load(path)
        self.cache = {}

    def deref(self, v):
        if isinstance(v, tuple) and v and v[0] == "R":
            return self.objs.get(v[1])
        return v

    def get(self, dic, key, default=None):
        if not isinstance(dic, dict):
            return default
        return self.deref(dic.get(key, default))

    def pages(self):
        roots = [
            o
            for o in self.objs.values()
            if isinstance(o, dict) and o.get("Type") == "/Pages" and "Parent" not in o
        ]
        out = []

        def walk(node):
            node = self.deref(node)
            if not isinstance(node, dict):
                return
            if node.get("Type") == "/Page":
                out.append(node)
                return
            for k in self.get(node, "Kids", []) or []:
                walk(k)

        if roots:
            walk(roots[0])
        else:
            out = [
                o
                for o in self.objs.values()
                if isinstance(o, dict) and o.get("Type") == "/Page"
            ]
        return out

    # ---- ToUnicode ----
    def tounic(self, font):
        key = id(font)
        if key in self.cache:
            return self.cache[key]
        m = {}
        tu = self.get(font, "ToUnicode")
        if isinstance(tu, Stream):
            txt = decode(tu)
            for blk in re.findall(rb"beginbfchar(.*?)endbfchar", txt, re.DOTALL):
                for s, t in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
                    m[int(s, 16)] = bytes.fromhex(t.decode()).decode(
                        "utf-16-be", "replace"
                    )
            for blk in re.findall(rb"beginbfrange(.*?)endbfrange", txt, re.DOTALL):
                for lo_, hi_, dst_ in re.findall(
                    rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk
                ):
                    lo, hi = int(lo_, 16), int(hi_, 16)
                    base = bytes.fromhex(dst_.decode())
                    codes = [
                        base[k : k + 2].decode("utf-16-be", "replace")
                        for k in range(0, len(base), 2)
                    ]
                    if len(codes) == 1:
                        for cp in range(lo, hi + 1):
                            m[cp] = chr(ord(codes[0]) + cp - lo)
                    else:
                        for j, cp in enumerate(range(lo, hi + 1)):
                            if j < len(codes):
                                m[cp] = codes[j]
                for lo_, hi_, arr_ in re.findall(
                    rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[((?:\s*<[0-9A-Fa-f]+>\s*)+)\]",
                    blk,
                ):
                    lo = int(lo_, 16)
                    for j, hx in enumerate(re.findall(rb"<([0-9A-Fa-f]+)>", arr_)):
                        m[lo + j] = bytes.fromhex(hx.decode()).decode(
                            "utf-16-be", "replace"
                        )
        self.cache[key] = m
        return m

    def fontmap(self, page):
        res = self.get(page, "Resources", {}) or {}
        out = {}
        fonts = self.get(res, "Font", {}) or {}
        for k, v in fonts.items():
            f = self.deref(v)
            if isinstance(f, dict):
                out[k] = {"cid": f.get("Subtype") == "/Type0", "map": self.tounic(f)}
        return out

    # ---- content stream ----
    def run_page(self, page):
        H = float((self.get(page, "MediaBox", [0, 0, 612, 792]) or [0, 0, 612, 792])[3])
        conts = self.get(page, "Contents", [])
        if isinstance(conts, dict) or isinstance(conts, Stream):
            conts = [conts]
        blob = b"".join(
            decode(c)
            for c in (self.deref(x) for x in conts or [])
            if isinstance(c, Stream)
        )
        spans, segs = [], []
        self._exec(blob, self.fontmap(page), [1, 0, 0, 1, 0, 0], spans, segs, H, page)
        top = [(x1, H - y1, x2, H - y2) for x1, y1, x2, y2 in segs]
        vl = sorted(
            {
                (round(x, 2), round(min(y1, y2), 2), round(max(y1, y2), 2))
                for x, y1, x2, y2 in top
                if abs(x - x2) <= 0.6 and abs(y1 - y2) >= 30
            }
        )
        hl = sorted(
            {
                (round((y1 + y2) / 2, 2), round(min(x1, x2), 2), round(max(x1, x2), 2))
                for x1, y1, x2, y2 in top
                if abs(y1 - y2) <= 0.6 and abs(x1 - x2) >= 30
            }
        )
        return {
            "spans": spans,
            "vlines": [list(v) for v in vl],
            "hlines": [list(v) for v in hl],
        }

    def _exec(self, blob, fonts, ctm0, spans, segs, H, page, depth=0):
        ctm = ctm0
        stack = []
        tm = [1, 0, 0, 1, 0, 0]
        tlm = tm[:]
        tl = 0.0
        cur = []
        start = None
        font = None
        ops = []
        i = 0
        n = len(blob)
        rd = Reader(blob)

        def pt(x, y, m):
            return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])

        while i < n:
            c = blob[i : i + 1]
            if c in (b" ", b"\t", b"\r", b"\n", b"\x00", b"\x0c"):
                i += 1
                continue
            if c == b"%":
                j = blob.find(b"\n", i)
                i = n if j < 0 else j + 1
                continue
            if c == b"/":
                j = i + 1
                while j < n and blob[j : j + 1] not in (
                    b" ",
                    b"\t",
                    b"\r",
                    b"\n",
                    b"<",
                    b">",
                    b"(",
                    b")",
                    b"[",
                    b"]",
                    b"/",
                ):
                    j += 1
                ops.append("/" + blob[i + 1 : j].decode("latin-1"))
                i = j
                continue
            if c == b"(":
                i, s = rd.lit(i)
                ops.append(s)
                continue
            if c == b"<":
                if blob[i + 1 : i + 2] == b"<":
                    ops.append("<<")
                    i += 2
                    continue
                j = blob.find(b">", i)
                if j < 0:
                    i += 1
                    continue
                ops.append(
                    bytes.fromhex(
                        re.sub(rb"\s", b"", blob[i + 1 : j]).decode("ascii", "ignore")
                    )
                )
                i = j + 1
                continue
            if c == b"[":
                j, arr = rd.value(i)
                ops.append(arr)
                i = j
                continue
            m = re.match(rb"[-+]?[0-9]*\.?[0-9]+", blob[i : i + 24])
            if m:
                tok = m.group(0)
                ops.append(int(tok) if re.fullmatch(rb"[-+]?\d+", tok) else float(tok))
                i += len(tok)
                continue
            m = re.match(rb"[A-Za-z*'\"]+", blob[i : i + 12])
            if not m:
                i += 1
                continue
            op = m.group(0).decode()
            i += len(m.group(0))
            if op == "BI":  # inline image: skip to EI
                j = blob.find(b"EI", i)
                i = n if j < 0 else j + 2
                ops = []
                continue
            a = ops
            try:
                if op == "q":
                    stack.append(ctm)
                elif op == "Q" and stack:
                    ctm = stack.pop()
                elif op == "cm":
                    ctm = mul([a[-6], a[-5], a[-4], a[-3], a[-2], a[-1]], ctm)
                elif op == "BT":
                    tm = [1, 0, 0, 1, 0, 0]
                elif op == "Tf":
                    font = a[-2][1:] if isinstance(a[-2], str) else None
                    fs = float(a[-1])
                    if font in fonts:
                        fonts[font]["size"] = fs
                elif op == "Td":
                    tm = mul([1, 0, 0, 1, a[-2], a[-1]], tm)
                elif op == "TD":
                    tl = -float(a[-1])
                    tm = mul([1, 0, 0, 1, a[-2], a[-1]], tm)
                elif op == "Tm":
                    tm = [float(x) for x in a[-6:]]
                elif op == "T*":
                    tm = mul([1, 0, 0, 1, 0, -tl], tm)
                elif op in ("Tj", "TJ", "'"):
                    if op == "'":
                        tm = mul([1, 0, 0, 1, 0, -tl], tm)
                    if op == "TJ":
                        items = a[-1] if a and isinstance(a[-1], list) else []
                        pieces = [x for x in items if isinstance(x, (bytes, bytearray))]
                    else:
                        pieces = (
                            [a[-1]] if isinstance(a[-1], (bytes, bytearray)) else []
                        )
                    txt = "".join(
                        dec(x, fonts.get(font) if font in fonts else None)
                        for x in pieces
                    )
                    if txt.strip():
                        x0, y0 = pt(tm[4], tm[5], ctm)
                        em = abs(
                            fonts.get(font, {}).get("size", 1.0)
                            * math.sqrt(abs(det(tm)))
                        )
                        spans.append(
                            {
                                "y": round(H - y0, 2),
                                "x": round(x0, 2),
                                "t": txt,
                                "size": round(em, 2),
                            }
                        )
                elif op == "m":
                    cur = [pt(a[-2], a[-1], ctm)]
                elif op == "l" or op == "c":
                    p = pt(a[-2], a[-1], ctm)
                    cur.append(p)
                    segs.append((cur[-2][0], cur[-2][1], p[0], p[1]))
                elif op in ("v", "y"):
                    p = pt(a[-2], a[-1], ctm)
                    cur.append(p)
                elif op == "re":
                    x = float(a[-4])
                    y = float(a[-3])
                    w = float(a[-2])
                    h = float(a[-1])
                    p1 = pt(x, y, ctm)
                    p2 = pt(x + w, y + h, ctm)
                    if abs(w) < abs(h):
                        xc = (p1[0] + p2[0]) / 2
                        segs.append((xc, p1[1], xc, p2[1]))
                    else:
                        yc = (p1[1] + p2[1]) / 2
                        segs.append((p1[0], yc, p2[0], yc))
                elif op == "Do":
                    xo = (
                        self.get(self.get(page, "Resources", {}) or {}, "XObject", {})
                        or {}
                    )
                    obj = (
                        self.deref(xo.get(str(a[-1])[1:]))
                        if isinstance(xo, dict)
                        else None
                    )
                    if (
                        isinstance(obj, Stream)
                        and obj.dic.get("Subtype") == "/Form"
                        and depth < 3
                    ):
                        mat = obj.dic.get("Matrix", [1, 0, 0, 1, 0, 0])
                        sub = self.fontmap(obj.dic)
                        for k, v in sub.items():
                            fonts.setdefault(k, v)
                        self._exec(
                            decode(obj),
                            fonts,
                            mul(mat, ctm),
                            spans,
                            segs,
                            H,
                            obj.dic,
                            depth + 1,
                        )
            except IndexError:
                pass
            except TypeError:
                pass
            except ValueError:
                pass
            except AttributeError:
                pass
            ops = []


def det(m):
    return m[0] * m[3] - m[1] * m[2]


def mul(a, b):
    return [
        a[0] * b[0] + a[2] * b[1],
        a[1] * b[0] + a[3] * b[1],
        a[0] * b[2] + a[2] * b[3],
        a[1] * b[2] + a[3] * b[3],
        a[0] * b[4] + a[2] * b[5] + a[4],
        a[1] * b[4] + a[3] * b[5] + a[5],
    ]


def dec(bs, finfo):
    if not isinstance(bs, (bytes, bytearray)):
        return ""
    if finfo and finfo.get("cid"):
        mp = finfo.get("map", {})
        out = []
        for k in range(0, len(bs) - 1, 2):
            cid = (bs[k] << 8) | bs[k + 1]
            out.append(mp.get(cid, ""))
        return "".join(out)
    return bs.decode("latin-1")


def extract(path):
    doc = Doc(path)
    return [doc.run_page(p) for p in doc.pages()]


if __name__ == "__main__":
    import json
    import sys

    pages = extract(sys.argv[1])
    print(json.dumps(pages, ensure_ascii=False))
