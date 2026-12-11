#!/usr/bin/env python3
"""audit_units —— Typst 源文件数值精度审计(纯标准库)。

规则: 代码区(注释外)的长度字面量, em 最多 E 位小数、pt 最多 P 位小数;
注释不参与判定(行尾常保留实测目标值)。可 --keep 排除个别键(如 em 基准
字号这类「测量事实」, 收位会整体缩放版面)。

用法:
    python audit_units.py file.typ [--em 2] [--pt 1] [--keep bodySize]...
退出码: 0 干净; 1 有违规(逐行打印 行号/字面量/所在行)。
"""

import re
import sys


def strip_comment(line):
    """按引号感知截掉 // 注释; 返回代码段。"""
    q = None
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if q:
            if c == "\\":
                i += 2
                continue
            if c == q:
                q = None
        elif c in "\"'`":
            q = c
        elif c == "/" and i + 1 < n and line[i + 1] == "/":
            return line[:i]
        i += 1
    return line


def audit(path, em=2, pt=1, keep=()):
    viol = []
    with open(path, encoding="utf-8") as f:
        lines = list(f)
    for n, raw in enumerate(lines, 1):
        code = strip_comment(raw.rstrip("\r\n"))
        if any(k in code for k in keep):
            continue
        for m in re.finditer(r"(\d+)\.(\d+)(em|pt)", code):
            limit = em if m.group(3) == "em" else pt
            if len(m.group(2)) > limit:
                viol.append((n, m.group(0), raw.strip()[:90]))
    return viol


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    path = argv[0]
    em, pt, keep, rest = 2, 1, [], argv[1:]
    i = 0
    while i < len(rest):
        if rest[i] == "--em":
            em = int(rest[i + 1])
            i += 2
        elif rest[i] == "--pt":
            pt = int(rest[i + 1])
            i += 2
        elif rest[i] == "--keep":
            keep.append(rest[i + 1])
            i += 2
        else:
            i += 1
    viol = audit(path, em, pt, keep)
    for n, lit, ln in viol:
        print("%4d| %s  <-- %s" % (n, ln, lit))
    print(
        "violations: %d (em<=.%df, pt<=.%df, keep=%s)"
        % (len(viol), em, pt, keep or "[]")
    )
    return 1 if viol else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
