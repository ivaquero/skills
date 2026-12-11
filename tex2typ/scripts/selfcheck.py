#!/usr/bin/env python3
"""tex2typ 脚本包自检: 合成一份含 Type0+ToUnicode、Flate 流、竖线/横线、
Td/Tm/T*/TJ 与 q/cm 平移的 PDF, 走 pdfread→measure→audit→code_eq 全链路,
断言数值; 同时内嵌「必须能失败」的反例。退出码 0=全部通过。

用法: python selfcheck.py
"""

import json
import os
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import measure  # noqa: E402
import pdfread  # noqa: E402
from audit_units import audit  # noqa: E402
from code_eq import codelines  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(
        ("PASS " if ok else "FAIL ")
        + name
        + ((" :: " + str(detail)) if detail and not ok else "")
    )
    if not ok:
        FAILS.append(name)


def build_pdf(path, dy=0.0, extra=False):
    """生成 612x792 单页测试 PDF; dy 把全部纵坐标平移, extra 追加一个 span。"""

    def Y(v):
        return v - dy

    ops = [
        "q 1 0 0 1 10 0 cm",
        "BT /F0 10 Tf 62 %.2f Td <00410042> Tj ET" % Y(710),
        "Q",
        "BT /F1 12 Tf 72 %.2f Td (Hello) Tj ET" % Y(680),
        "BT /F1 12 Tf 72 %.2f Td 0 -15 Td (World) Tj ET" % Y(650),
        "BT /F1 12 Tf 1 0 0 1 72 %.2f Tm [<61> -30 <62>] TJ ET" % Y(610),
        "BT /F1 12 Tf 72 %.2f Td (   ) Tj ET" % Y(585),
        "BT /F0 10 Tf 1 0 0 1 72 %.2f Tm [<0043><0044>] TJ ET" % Y(560),
    ]
    if extra:
        ops.append("BT /F1 12 Tf 72 %.2f Td (Extra) Tj ET" % Y(535))
    ops += [
        "0.6 w 100 %.2f m 100 %.2f l S" % (Y(750), Y(500)),
        "300 %.2f m 500 %.2f l S" % (Y(680), Y(680)),
        "200 %.2f 0.6 120 re f" % Y(600),
    ]
    content = ("\n".join(ops)).encode()
    zcontent = zlib.compress(content)
    cmap = (
        b"/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
        b"2 beginbfchar\n<0041> <4F60>\n<0042> <597D>\nendbfchar\n"
        b"1 beginbfrange\n<0043> <0044> [<4E19> <4E01>]\nendbfrange\nendcmap\n"
    )

    objs = {
        1: b"<</Type/Catalog/Pages 2 0 R>>",
        2: b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        3: (
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]"
            b"/Resources<</Font<</F0 6 0 R /F1 5 0 R>>>>/Contents 4 0 R>>"
        ),
        4: b"<</Length "
        + str(len(zcontent)).encode()
        + b"/Filter/FlateDecode>>stream\n"
        + zcontent
        + b"\nendstream",
        5: b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
        6: (
            b"<</Type/Font/Subtype/Type0/BaseFont/AAAAAA+Test/Encoding/Identity-H"
            b"/DescendantFonts[7 0 R]/ToUnicode 8 0 R>>"
        ),
        7: (
            b"<</Type/Font/Subtype/CIDFontType2/BaseFont/AAAAAA+Test"
            b"/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>"
            b"/FontDescriptor 9 0 R/DW 1000>>"
        ),
        8: b"<</Length "
        + str(len(cmap)).encode()
        + b">>stream\n"
        + cmap
        + b"endstream",
        9: (
            b"<</Type/FontDescriptor/FontName/AAAAAA+Test/Flags 4"
            b"/FontBBox[-100 -200 1100 900]/ItalicAngle 0/Ascent 880/Descent -120>>"
        ),
    }
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = {}
    for n in sorted(objs):
        offs[n] = len(out)
        out += ("%d 0 obj\n" % n).encode() + objs[n] + b"\nendobj\n"
    xref = len(out)
    out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)).encode()
    for n in sorted(objs):
        out += ("%010d 00000 n \n" % offs[n]).encode()
    out += (
        "trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objs) + 1, xref)
    ).encode()
    with open(path, "wb") as f:
        f.write(bytes(out))


def test_pdfread(tmp):
    a = os.path.join(tmp, "a.pdf")
    build_pdf(a)
    pages = pdfread.extract(a)
    check("pages==1", len(pages) == 1, len(pages))
    if not pages:
        return
    sp = pages[0]["spans"]
    got = [(s["t"], s["y"], s["x"], s["size"]) for s in sp]
    want = [
        ("你好", 82.0, 72.0, 10.0),
        ("Hello", 112.0, 72.0, 12.0),
        ("World", 157.0, 72.0, 12.0),
        ("ab", 182.0, 72.0, 12.0),
        ("丙丁", 232.0, 72.0, 10.0),
    ]
    check("spans 顺序/文本/基线x/字号(CID+ToUnicode+TJ+T*+空白过滤)", got == want, got)
    vl = pages[0]["vlines"]
    check(
        "vlines m/l + 细 re",
        [v for v in vl if v[2] - v[1] >= 30]
        == [[100.0, 42.0, 292.0], [200.3, 72.0, 192.0]],
        vl,
    )
    hl = pages[0]["hlines"]
    check("hline", [h for h in hl if h[2] - h[1] >= 30] == [[112.0, 300.0, 500.0]], hl)


def test_measure(tmp):
    a, b, c = (os.path.join(tmp, x + ".pdf") for x in "abc")
    build_pdf(a)
    build_pdf(b, dy=2.0)
    build_pdf(c, dy=2.0, extra=True)
    check("cmp 自反 exit0", measure.cmp(a, a, 0.05, 2) == 0)
    check("cmp 平移 exit1", measure.cmp(a, b, 0.05, 2) == 1)
    pairs, mode = measure.pair(measure.sig(a)[0], measure.sig(b)[0])
    check("index 配对", mode == "index" and len(pairs) == 5, (mode, len(pairs)))
    pairs2, mode2 = measure.pair(measure.sig(a)[0], measure.sig(c)[0])
    check(
        "anchors 退化配对",
        mode2 == "anchors" and len(pairs2) == 5,
        (mode2, len(pairs2)),
    )
    sigj = os.path.join(tmp, "sig.json")
    sp, vl, npg = measure.sig(a)
    payload = [
        {
            "spans": [
                {"p": s[0], "y": s[1], "x": s[2], "t": s[3]} for s in sp if s[0] == pi
            ],
            "vlines": vl[pi] if pi < len(vl) else [],
        }
        for pi in range(npg)
    ]
    with open(sigj, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    check("json 签名可回放", measure.cmp(sigj, b, 0.05, 2) == 1)


def wtxt(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def test_audit(tmp):
    f = os.path.join(tmp, "s.typ")
    wtxt(
        f,
        "#let sp = (\n"
        "  line: 1.5em,          // 0.9999em 注释干扰\n"
        "  leading: 0.8203em,    // 违规 em 4 位\n"
        "  bodySize: 9.96pt,     // 违规 pt 2 位\n"
        "  ec: 3.3pt,            // 合规\n"
        ")\n",
    )
    v = [m for _, m, _ in audit(f)]
    check("audit 抓到 0.8203em/9.96pt", sorted(v) == ["0.8203em", "9.96pt"], v)
    v2 = [m for _, m, _ in audit(f, keep=["bodySize"])]
    check("audit --keep 豁免生效", v2 == ["0.8203em"], v2)


def test_code_eq(tmp):
    f1, f2, f3 = (os.path.join(tmp, x) for x in ("e1.typ", "e2.typ", "e3.typ"))
    wtxt(f1, "#let sp = (\n  x: 1em,  // 目标 9.96\n)\n")
    wtxt(f2, "#let sp = (\n  x: 1em,    // 重排注释\n)\n")
    wtxt(f3, "#let sp = (\n  x: 2em,\n)\n")
    check("code_eq 注释改动=相同", codelines(f1) == codelines(f2))
    check("code_eq 数值改动=不同", codelines(f1) != codelines(f3))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        test_pdfread(tmp)
        test_measure(tmp)
        test_audit(tmp)
        test_code_eq(tmp)
    print("-" * 40)
    if FAILS:
        print("SELFCHECK FAILED:", ", ".join(FAILS))
        return 1
    print("SELFCHECK OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
