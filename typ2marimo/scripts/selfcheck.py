#!/usr/bin/env python3
"""Self-check for the typ2marimo converter (no external dependencies)."""

from __future__ import annotations

import ast
import subprocess
import sys
import tempfile
from pathlib import Path

FIXTURE = """#import "lib/lib.typ": *
#show: chapter-style.with(title: "测试章节", info: info)

= 图与网络

#definition(title: [图])[
  图$G = (V, E)$由顶点集$V$与边集$E ⊆ binom(V, 2)$构成。
]

令$p ∈ [0, 1]$，则
$
  𝔼[|E|] = p binom(n, 2), quad P("deg"(v) = k) = binom(n - 1, k) p^k.
$

#figure(
  image("images/sample.png", width: 70%),
  caption: [示例图：$G(n, p)$],
)

#code(
  "import networkx as nx
g = nx.krackhardt_kite_graph()
print(g.number_of_nodes())",
)
"""


def main() -> int:
    here = Path(__file__).resolve().parent
    converter = here / "typ2marimo.py"
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        src = root / "fixture.typ"
        out = root / "notebook.py"
        src.write_text(FIXTURE, encoding="utf-8")
        cmd = [
            sys.executable,
            str(converter),
            "--chapter",
            str(src),
            "--output",
            str(out),
            "--title",
            "测试章节",
            "--subtitle",
            "转换自检",
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        text = out.read_text(encoding="utf-8")
        ast.parse(text)
        checks = {
            "marimo app": 'app = marimo.App(width="medium")' in text,
            "heading": "# 图与网络" in text,
            "admonition": '!!! note "定义：图"' in text,
            "display math": "$$" in text and r"\binom{V}{2}" in text,
            "reference image": "[img-1]: ../images/sample.png" in text,
            "shared import": "import networkx as nx" in text,
            "privatised variable": "_g = nx.krackhardt_kite_graph()" in text,
            "main guard": 'if __name__ == "__main__":' in text,
        }
        failures = []
        for name, ok in checks.items():
            if not ok:
                failures.append(name)
        if failures:
            print("selfcheck FAILED:", ", ".join(failures))
            return 1
        print("selfcheck OK:", ", ".join(checks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
