#!/usr/bin/env python3
"""code_eq —— 「只改了注释/空白」护栏(纯标准库)。

剥离引号感知的 // 注释与空行后逐行比较两个 .typ。改注释、对齐注释列之后
跑它, 判据: exit 0 = 代码区完全一致, 版式必然不变; exit 1 = 代码有差异
(打印首个差异行), 必须重新走测量回归。

用法: python code_eq.py a.typ b.typ
"""

import sys

from audit_units import strip_comment


def codelines(path):
    out = []
    with open(path, encoding="utf-8") as f:
        lines = list(f)
    for raw in lines:
        s = strip_comment(raw.rstrip("\r\n")).rstrip()
        if s:
            out.append(s)
    return out


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    a, b = codelines(argv[0]), codelines(argv[1])
    if a == b:
        print(f"code-identical: {len(a)} lines")
        return 0
    print(f"DIFF: {len(a)} vs {len(b)} code lines")
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else "<eof>"
        y = b[i] if i < len(b) else "<eof>"
        if x != y:
            print(f"  @{i + 1}\n    A: {x[:100]}\n    B: {y[:100]}")
            break
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
