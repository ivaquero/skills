#!/usr/bin/env python3
"""Convert Typst chapter files into marimo notebooks.

The converter targets the Typst subset used by prose-heavy technical chapters:
headings, definition/example admonitions, figures with images, ``#code`` blocks
and inline/display math. It is deliberately not a general Typst compiler.

Output conventions match marimo-book:
  * one shared import cell (default ``import networkx as nx``)
  * one merged code cell per source chapter, with cell-level variables
    privatised so marimo does not report multiple definitions
  * reference-style image links so image paths survive the book staging step
"""

from __future__ import annotations

import argparse
import ast
import io
import re
import tokenize
from pathlib import Path

UMAP = {
    "∈": r"\in ",
    "≤": r"\le ",
    "≥": r"\ge ",
    "∞": r"\infty ",
    "∼": r"\sim ",
    "∝": r"\propto ",
    "⋅": r"\cdot ",
    "≠": r"\neq ",
    "⊆": r"\subseteq ",
    "≈": r"\approx ",
    "⟶": r"\longrightarrow ",
    "→": r"\to ",
    "‖": r"\|",
    "∀": r"\forall ",
    "∂": r"\partial ",
    "×": r"\times ",
    "𝔼": r"\mathbb{E}",
    "∑": r"\sum ",
    "∏": r"\prod ",
    "α": r"\alpha ",
    "β": r"\beta ",
    "γ": r"\gamma ",
    "δ": r"\delta ",
    "ε": r"\epsilon ",
    "ζ": r"\zeta ",
    "η": r"\eta ",
    "θ": r"\theta ",
    "κ": r"\kappa ",
    "λ": r"\lambda ",
    "μ": r"\mu ",
    "ν": r"\nu ",
    "π": r"\pi ",
    "ρ": r"\rho ",
    "σ": r"\sigma ",
    "τ": r"\tau ",
    "φ": r"\phi ",
    "χ": r"\chi ",
    "ψ": r"\psi ",
    "ω": r"\omega ",
    "𝑨": r"\boldsymbol{A}",
    "𝒙": r"\boldsymbol{x}",
    "𝒑": r"\boldsymbol{p}",
    "quad": r"\quad ",
    "dots": r"\dots ",
}
FUNCS = r"\b(sum|prod|ln|log|max|min|exp|sin|cos)_"


def matching(s: str, start: int, op: str, cl: str) -> int:
    """Find the delimiter matching ``s[start]``, ignoring strings and fences."""
    depth = 0
    i = start
    in_str = False
    esc = False
    fence = False
    while i < len(s):
        if s.startswith("```", i):
            fence = not fence
            i += 3
            continue
        c = s[i]
        if fence:
            i += 1
            continue
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == op:
                depth += 1
            elif c == cl:
                depth -= 1
                if depth == 0:
                    return i
        i += 1
    raise ValueError(
        f"unbalanced {op}{cl} at offset {start}: {s[start : start + 80]!r}"
    )


def split_args(s: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for c in s:
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        if c == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(c)
    if buf:
        parts.append("".join(buf).strip())
    return parts


def convert_func(s: str, name: str) -> str:
    out: list[str] = []
    i = 0
    pat = re.compile(r"(?<![A-Za-z])" + name + r"\(")
    while True:
        m = pat.search(s, i)
        if not m:
            out.append(s[i:])
            break
        out.append(s[i : m.start()])
        p = m.end() - 1
        end = matching(s, p, "(", ")")
        args = split_args(s[p + 1 : end])
        out.append("\\" + name + "".join("{" + convert_math(a) + "}" for a in args))
        i = end + 1
    return "".join(out)


def convert_scripts(s: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(s):
        c = s[i]
        if c in "_^" and i + 1 < len(s):
            if s[i + 1] == "(":
                end = matching(s, i + 1, "(", ")")
                out.append(c + "{" + convert_math(s[i + 2 : end]) + "}")
                i = end + 1
                continue
            m = re.match(r"\\text\{[^}]*\}", s[i + 1 :])
            if m:
                out.append(c + "{" + m.group(0) + "}")
                i += 1 + len(m.group(0))
                continue
        out.append(c)
        i += 1
    return "".join(out)


def convert_math(expr: str) -> str:
    s = expr.strip()
    for a, b in UMAP.items():
        s = s.replace(a, b)
    s = re.sub(r'"([^"\\]*(?:\\.[^"\\]*)*)"', lambda m: r"\text{" + m.group(1) + "}", s)
    s = re.sub(FUNCS, lambda m: "\\" + m.group(1) + "_", s)
    s = re.sub(r"\b(ln|log|max|min|exp|sin|cos)\b", lambda m: "\\" + m.group(1), s)
    s = convert_func(s, "binom")
    s = convert_func(s, "frac")
    s = convert_scripts(s)
    return re.sub(r"\s+", " ", s).strip()


def convert_inline(text: str) -> str:
    text = re.sub(
        r"\$([^$\n]+)\$", lambda m: "$" + convert_math(m.group(1)) + "$", text
    )
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"**\1**", text)
    text = re.sub(r"@([\w\u4e00-\u9fff-]+)", r"\1", text)
    return text


def extract_bracket(text: str, start: int) -> tuple[str, int]:
    end = matching(text, start, "[", "]")
    return text[start + 1 : end], end + 1


def parse_call(text: str, start: int) -> tuple[str, int]:
    end = matching(text, start, "(", ")")
    return text[start + 1 : end], end + 1


def caption_markdown(cap: str) -> str:
    cap = cap.strip()
    if cap.startswith("["):
        cap, _ = extract_bracket(cap, 0)
    elif cap.startswith('"'):
        cap = cap[1:-1].replace('\\"', '"')
    return convert_inline(cap)


def figure_markdown(inner: str, image_prefix: str, ref: str) -> str:
    m = re.search(r'image\("([^"]+)"', inner)
    path = m.group(1) if m else ""
    if path.startswith("../"):
        resolved = path
    elif path.startswith("images/"):
        resolved = image_prefix + path
    else:
        resolved = image_prefix + path
    c = re.search(r"caption:\s*", inner)
    cap = ""
    if c:
        j = c.end()
        if j < len(inner) and inner[j] == "[":
            cap, _ = extract_bracket(inner, j)
        elif j < len(inner) and inner[j] == '"':
            k = j + 1
            while k < len(inner):
                if inner[k] == '"' and inner[k - 1] != "\\":
                    break
                k += 1
            cap = inner[j + 1 : k]
    return f"![{caption_markdown(cap)}][{ref}]\n\n[{ref}]: {resolved}"


def unescape_code(raw: str) -> str:
    raw = raw.strip().rstrip(",").rstrip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines)
    if raw.startswith('"') and raw.endswith('"'):
        raw = raw[1:-1]
    return raw.replace('\\"', '"').replace("\\\\", "\\")


def block_to_admonition(kind: str, prefix: str, body: str) -> str:
    label = "定义" if kind == "definition" else "例"
    title_m = re.match(r"\(\s*title:\s*\[([^\]]*)\]\s*\)", prefix)
    if not title_m:
        title_m = re.match(r"\(\s*ctext\(\"([^\"]*)\"\)\s*\)", prefix)
    if title_m:
        label += "：" + convert_inline(title_m.group(1))
    lines = [line.strip() for line in body.strip().splitlines() if line.strip()]
    tag = "!!! note" if kind == "definition" else "!!! example"
    return "\n".join([f'{tag} "{label}"'] + ["    " + convert_inline(x) for x in lines])


def parse_chapter(text: str, image_prefix: str, counter) -> list[tuple[str, str]]:
    """Return ordered ``(kind, content)`` blocks for one Typst chapter."""
    blocks: list[tuple[str, str]] = []
    md: list[str] = []
    i = 0

    def flush() -> None:
        if md:
            blocks.append(("md", "\n".join(md).strip()))
            md.clear()

    while i < len(text):
        line_end = text.find("\n", i)
        if line_end == -1:
            line_end = len(text)
        line = text[i:line_end]
        stripped = line.strip()

        if stripped.startswith(("#import ", "#show:")):
            i = line_end + 1
            continue
        if re.fullmatch(r"<[^>]+>", stripped):
            i = line_end + 1
            continue
        if stripped == "$":
            end = line_end + 1
            while end < len(text):
                nxt = text.find("\n", end)
                if nxt == -1:
                    nxt = len(text)
                if text[end:nxt].strip() == "$":
                    break
                end = nxt + 1
            expr = text[line_end + 1 : end].replace("$", " ")
            flush()
            md.append("$$\n" + convert_math(expr) + "\n$$")
            i = text.find("\n", end) + 1 if text.find("\n", end) != -1 else len(text)
            continue

        m = re.match(r"^(={1,3})\s+(.*)$", stripped)
        if m:
            md.append("#" * len(m.group(1)) + " " + convert_inline(m.group(2)))
            i = line_end + 1
            continue

        handled = False
        for kind in ("definition", "example"):
            if stripped.startswith("#" + kind):
                m = re.match(r"#" + kind + r"\b", stripped)
                if not m:
                    continue
                j = i + m.end()
                prefix = ""
                if j < len(text) and text[j] == "(":
                    arg, j = parse_call(text, j)
                    prefix = "(" + arg + ")"
                while j < len(text) and text[j].isspace():
                    j += 1
                if j < len(text) and text[j] == "[":
                    body, j = extract_bracket(text, j)
                    flush()
                    md.append(block_to_admonition(kind, prefix, body))
                    i = j
                    handled = True
                    break
        if handled:
            continue

        if stripped.startswith("#figure("):
            j = i + stripped.index("(")
            inner, j = parse_call(text, j)
            flush()
            md.append(figure_markdown(inner, image_prefix, f"img-{next(counter)}"))
            i = j
            continue

        if stripped.startswith("#code("):
            j = i + stripped.index("(")
            inner, j = parse_call(text, j)
            flush()
            blocks.append(("code", unescape_code(inner)))
            i = j
            continue

        if stripped:
            md.append(convert_inline(stripped))
        i = line_end + 1

    flush()
    return blocks


def export_names(statement: str) -> set[str]:
    """Names introduced by a simple import statement."""
    s = statement.strip()
    names: set[str] = set()
    m = re.match(r"^(?:from\s+[\w.]+\s+)?import\s+(.+)$", s)
    if not m:
        return names
    for part in m.group(1).split(","):
        part = part.strip()
        if not part:
            continue
        if " as " in part:
            names.add(part.split(" as ", 1)[1].strip())
        elif s.startswith("from "):
            names.add(part)
        else:
            names.add(part.split(".")[0])
    return names


def privatize_code(src: str, shared: set[str]) -> str:
    """Prefix cell-level assignments with ``_`` to avoid cross-cell conflicts."""
    tree = ast.parse(src)
    assigned: set[str] = set()
    import_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            assigned.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            assigned.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            import_lines.add(node.lineno)
            assigned |= export_names(ast.get_source_segment(src, node) or "")
    assigned = {n for n in assigned if not n.startswith("_")} - shared

    lines = src.splitlines()
    for idx, line in enumerate(lines, 1):
        if idx not in import_lines:
            continue
        if export_names(line) & shared:
            lines[idx - 1] = ""
            continue
        if not assigned:
            continue
        m = re.match(r"^(\s*)(from\s+[\w.]+\s+import\s+)(.+)$", line)
        if m:
            parts = []
            for part in m.group(3).split(","):
                part = part.strip()
                if " as " in part:
                    orig, alias = [x.strip() for x in part.split(" as ", 1)]
                    parts.append(f"{orig} as _{alias}" if alias in assigned else part)
                else:
                    parts.append(f"{part} as _{part}" if part in assigned else part)
            lines[idx - 1] = m.group(1) + m.group(2) + ", ".join(parts)
            continue
        m = re.match(r"^(\s*)(import\s+)(.+)$", line)
        if m:
            parts = []
            for part in m.group(3).split(","):
                part = part.strip()
                if " as " in part:
                    orig, alias = [x.strip() for x in part.split(" as ", 1)]
                    parts.append(f"{orig} as _{alias}" if alias in assigned else part)
                else:
                    root = part.split(".")[0]
                    parts.append(f"{part} as _{root}" if root in assigned else part)
            lines[idx - 1] = m.group(1) + m.group(2) + ", ".join(parts)
    src = "\n".join(lines)

    tokens = []
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if (
            tok.type == tokenize.NAME
            and tok.string in assigned
            and tok.start[0] not in import_lines
        ):
            tok = tok._replace(string="_" + tok.string)
        tokens.append(tok)
    return tokenize.untokenize(tokens)


def render_notebook(
    title: str,
    subtitle: str,
    blocks: list[tuple[str, str]],
    shared_imports: list[str],
    generated_with: str,
) -> str:
    parts = [
        "import marimo",
        "",
        f'__generated_with = "{generated_with}"',
        'app = marimo.App(width="medium")',
        "",
        "",
        "@app.cell",
        "def _():",
        "    import marimo as mo",
        "",
        "    return (mo,)",
        "",
        "",
    ]
    if shared_imports:
        parts.extend(
            [
                "@app.cell",
                "def _():",
            ]
        )
        parts.extend("    " + stmt for stmt in shared_imports)
        parts.extend(
            [
                "",
                "    return ("
                + ", ".join(
                    sorted({n for stmt in shared_imports for n in export_names(stmt)})
                )
                + ",)",
                "",
                "",
            ]
        )

    buf: list[str] = [f"# {title}"]
    if subtitle:
        buf.extend(["", subtitle])

    def emit_md() -> None:
        nonlocal buf
        if not buf:
            return
        body = "\n".join(buf).rstrip().replace('"""', r"\"\"\"")
        parts.extend(
            [
                "@app.cell(hide_code=True)",
                "def _(mo):",
                '    mo.md(r"""',
            ]
        )
        parts.extend("    " + line if line else "" for line in body.splitlines())
        parts.extend(
            [
                '    """)',
                "    return",
                "",
                "",
            ]
        )
        buf = []

    for kind, content in blocks:
        if kind == "md":
            buf.append(content)
            continue
        emit_md()
        code = privatize_code(
            content, {n for stmt in shared_imports for n in export_names(stmt)}
        )
        parts.extend(
            [
                "@app.cell",
                "def _("
                + ", ".join(
                    sorted({n for stmt in shared_imports for n in export_names(stmt)})
                )
                + "):",
            ]
            if shared_imports
            else ["@app.cell", "def _():"]
        )
        parts.extend("    " + ln if ln else "" for ln in code.splitlines())
        parts.extend(["    return", "", ""])
    emit_md()
    parts.extend(['if __name__ == "__main__":', "    app.run()", ""])
    return "\n".join(parts)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--chapter",
        action="append",
        required=True,
        help="Typst source file; repeat to combine chapters into one notebook.",
    )
    p.add_argument("--output", required=True, help="Output marimo .py path.")
    p.add_argument("--title", required=True, help="Notebook H1 title.")
    p.add_argument("--subtitle", default="", help="Optional intro paragraph.")
    p.add_argument(
        "--image-prefix",
        default="../",
        help="Prefix prepended to image paths starting with images/ (default ../).",
    )
    p.add_argument(
        "--shared-import",
        action="append",
        default=None,
        help="Import statement hoisted into a shared cell. "
        "Default: 'import networkx as nx'. Repeatable.",
    )
    p.add_argument(
        "--no-shared-import",
        action="store_true",
        help="Do not create a shared import cell.",
    )
    p.add_argument(
        "--generated-with",
        default="0.25.2",
        help="Value for __generated_with (default 0.25.2).",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.no_shared_import:
        shared_imports: list[str] = []
    elif args.shared_import is not None:
        shared_imports = args.shared_import
    else:
        shared_imports = ["import networkx as nx"]

    counter = iter(range(1, 10_000))
    blocks: list[tuple[str, str]] = []
    for idx, chapter in enumerate(args.chapter):
        text = Path(chapter).read_text(encoding="utf-8")
        parsed = parse_chapter(text, args.image_prefix, counter)
        code_chunks = [c for k, c in parsed if k == "code"]
        blocks.extend((k, c) for k, c in parsed if k != "code")
        if code_chunks:
            blocks.append(("code", "\n\n".join(code_chunks)))
        if idx < len(args.chapter) - 1:
            blocks.append(("md", "---"))

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        render_notebook(
            args.title, args.subtitle, blocks, shared_imports, args.generated_with
        ),
        encoding="utf-8",
    )
    print(f"wrote {output} ({len(blocks)} blocks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
