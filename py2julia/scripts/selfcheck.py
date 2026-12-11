#!/usr/bin/env python3
"""Offline self-check for the py2julia skill package.

Standard library only; writes only inside a temporary directory.
Exit codes: 0 pass, 1 a self-check failed.

The package used to ship ``scripts/export_baselines.template.py``, which imported
numpy and scipy. That is legal code for the *migrated* repository and illegal for
this package, whose ``scripts/`` must run on a bare interpreter (``skill-inspect``
enforces the same line with ``script-stdlib-only``). The skeleton moved into
``references/contract-testing.md`` as documentation, and check_scripts() below is
what keeps it from creeping back as a ``.py`` file.
"""

from __future__ import annotations

import ast
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
FAILURES: list[str] = []

TRIGGER_MARKERS = ("触发", "时使用", "trigger", "use when", "when the user")
TYPE_TOKENS = ("约束型", "流程型", "混合型", "constraint", "process", "mixed")


def report(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""))
    if not ok:
        FAILURES.append(name)


def split_frontmatter(text: str) -> tuple[str, str]:
    """Return ``(frontmatter, body)``; empty frontmatter when the block is absent."""
    match = re.match(
        r"\ufeff?---[ \t]*\r?\n(.*?)\r?\n(?:---|\.\.\.)[ \t]*(\r?\n|\Z)",
        text,
        re.DOTALL,
    )
    if not match:
        return "", text
    return match.group(1), text[match.end() :]


def check_frontmatter(text: str, dir_name: str) -> list[str]:
    """`name` must equal the directory, and the description must carry a trigger."""
    block, body = split_frontmatter(text)
    found: list[str] = []
    name = re.search(r"^name:[ \t]*(\S+)[ \t]*$", block, re.MULTILINE)
    if name is None:
        found.append("frontmatter has no name key")
    elif name.group(1) != dir_name:
        found.append(f"name={name.group(1)} but directory is {dir_name}")
    if "description:" not in block:
        found.append("frontmatter has no description key")
    lowered = block.lower()
    if not any(marker in lowered for marker in TRIGGER_MARKERS):
        found.append("description has no trigger branch")
    opening = "\n".join(body.splitlines()[:40]).lower()
    if not any(token in opening for token in TYPE_TOKENS):
        found.append("body does not declare the skill type in its opening section")
    return found


def check_pointers(skill_text: str, root: Path) -> list[str]:
    """Every path the body names must exist, and no file may go unmentioned."""
    found: list[str] = []
    named = set(
        re.findall(
            r"(?:references|scripts|assets)/[A-Za-z0-9_.\-]+\.[A-Za-z][A-Za-z0-9]*",
            skill_text,
        )
    )
    found.extend(
        f"pointer dangles: {rel}" for rel in sorted(named) if not (root / rel).is_file()
    )
    for sub in ("references", "scripts", "assets"):
        directory = root / sub
        if not directory.is_dir():
            continue
        found.extend(
            f"not indexed by SKILL.md: {sub}/{path.name}"
            for path in sorted(directory.iterdir())
            if path.is_file() and f"{sub}/{path.name}" not in named
        )
    return found


def fence_openers(text: str) -> list[tuple[int, str]]:
    """Opening fence lines as ``(line number, info string)``."""
    opens: list[tuple[int, str]] = []
    inside = False
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped.startswith("```"):
            continue
        if inside:
            inside = False
            continue
        inside = True
        opens.append((lineno, stripped[3:].strip()))
    return opens


def check_fences(paths: list[Path]) -> list[str]:
    """A fence without a language trips rumdl's MD040, the gate this package failed."""
    found: list[str] = []
    for path in paths:
        for lineno, info in fence_openers(path.read_text(encoding="utf-8")):
            if not info:
                found.append(f"{path.name}:{lineno} fence has no language")
    return found


def third_party_imports(source: str) -> list[str]:
    """Top-level import roots that are neither stdlib nor a sibling module."""
    local = {path.stem for path in HERE.glob("*.py")}
    found: list[str] = []
    tree = ast.parse(source, filename="<selfcheck>")
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module.split(".")[0]]
        found.extend(
            root_name
            for root_name in names
            if root_name not in sys.stdlib_module_names and root_name not in local
        )
    return sorted(set(found))


def check_scripts() -> list[str]:
    """Package scripts are stdlib-only: a visitor must be able to run them bare."""
    found: list[str] = []
    for path in sorted(HERE.glob("*.py")):
        if path.name == Path(__file__).name:
            continue
        found += [
            f"{path.name} imports {mod}"
            for mod in third_party_imports(path.read_text(encoding="utf-8"))
        ]
    return found


def fenced_python(text: str) -> list[tuple[int, str]]:
    """Python fences as ``(first content line, code)``.

    The export skeleton lives in ``references/contract-testing.md``, not in
    ``scripts/``, so the engine's stdlib rule never reads it -- ``scripts/*.py``
    is all it scans. Moving code out of a scanned directory must not move it out
    of the rule, hence this reader-side check.
    """
    blocks: list[tuple[int, str, list[str]]] = []
    done: list[tuple[int, str]] = []
    for num, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("```"):
            info = stripped[3:].strip()
            if blocks and not info:
                start, _, body = blocks.pop()
                done.append((start, "\n".join(body)))
            elif info and info.split()[0] in {"python", "py"}:
                blocks.append((num + 1, info, []))
            continue
        if blocks:
            blocks[-1][2].append(line)
    return done


def check_doc_python(paths: list[Path]) -> list[str]:
    """Third-party imports in a doc fence are allowed only when labelled.

    The rule the package lives under is ``scripts/*.py`` = stdlib only. A fence
    in a reference file may show numpy because the reader runs it in *their*
    repo, but only if the prose above it says this is a template/example rather
    than shipped code -- otherwise the doc quietly smuggles non-stdlib code past
    the gate that the scripts directory is held to.
    """
    found: list[str] = []
    for path in paths:
        lines = path.read_text(encoding="utf-8").splitlines()
        for start, code in fenced_python("\n".join(lines)):
            lead = "\n".join(lines[: max(start - 2, 0)])[-600:]
            declared = bool(re.search(r"模板|示例|illustrative|template", lead))
            mods = third_party_imports(code)
            if mods and not declared:
                found.append(
                    f"{path.name}:{start} imports {', '.join(mods)} unlabelled"
                )
    return found


def check_section_claims(skill_text: str, root: Path) -> list[str]:
    """A line saying `references/x.md` 第 N 节 must point at a numbered section that exists."""
    found: list[str] = []
    for line in skill_text.splitlines():
        docs = re.findall(r"references/([A-Za-z0-9_\-\.]+\.md)", line)
        numbers = re.findall(r"第\s*(\d+)(?:、\s*(\d+))?\s*节", line)
        if not docs or not numbers:
            continue
        for doc in docs:
            path = root / "references" / doc
            if not path.is_file():
                continue
            headings = set(
                re.findall(
                    r"^##\s+(\d+)\b", path.read_text(encoding="utf-8"), re.MULTILINE
                )
            )
            found.extend(
                f"{doc} has no section {num}"
                for pair in numbers
                for num in pair
                if num and num not in headings
            )
    return found


def check_negative_samples() -> None:
    """The checks above must be able to fail, otherwise a green run proves nothing."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "scripts").mkdir()
        (root / "references").mkdir()
        bad_skill = root / "SKILL.md"
        bad_skill.write_text(
            "---\nname: other-name\ndescription: Do a thing.\n---\n\n# Title\n\n"
            "## Overview\n\nSee `references/gone.md`.\n\n```\nbare fence\n```\n",
            encoding="utf-8",
        )
        (root / "references" / "dead.md").write_text("# dead\n", encoding="utf-8")
        drift = check_frontmatter(bad_skill.read_text(encoding="utf-8"), "sample")
        report(
            "negative: wrong name is caught",
            any("directory" in f for f in drift),
            str(drift),
        )
        report(
            "negative: missing trigger is caught", any("trigger" in f for f in drift)
        )
        report(
            "negative: missing type is caught", any("skill type" in f for f in drift)
        )
        pointers = check_pointers(bad_skill.read_text(encoding="utf-8"), root)
        report(
            "negative: dangling pointer is caught",
            any("dangles" in f for f in pointers),
            str(pointers),
        )
        report(
            "negative: unindexed file is caught",
            any("not indexed" in f for f in pointers),
        )
        fences = check_fences([bad_skill])
        report("negative: bare fence is caught", len(fences) == 1, str(fences))
        third = third_party_imports("import numpy\ndef f():\n    return 1\n")
        report("negative: third-party import is caught", third == ["numpy"], str(third))
        clean = third_party_imports("import ast\nfrom pathlib import Path\n")
        report("positive: stdlib imports pass", clean == [], str(clean))
        broken = fence_openers("# h\n\n```python\nx = 1\n```\n")
        report("positive: tagged fence passes", broken == [(3, "python")], str(broken))
        in_doc = root / "unlabelled.md"
        in_doc.write_text("# h\n\n```python\nimport scipy\n```\n", encoding="utf-8")
        caught = check_doc_python([in_doc])
        report(
            "negative: unlabelled doc fence import is caught",
            len(caught) == 1 and "scipy" in caught[0],
            str(caught),
        )
        labelled = root / "labelled.md"
        labelled.write_text(
            "# h\n\n这是模板，复制到读者仓库后运行。\n\n```python\nimport scipy\n```\n",
            encoding="utf-8",
        )
        report(
            "positive: labelled template fence passes",
            check_doc_python([labelled]) == [],
            str(check_doc_python([labelled])),
        )
        tagged = fenced_python(
            "```text\nimport numpy\n```\n```python\nimport ast\n```\n"
        )
        report(
            "positive: only python fences are read",
            len(tagged) == 1 and third_party_imports(tagged[0][1]) == [],
            str(tagged),
        )


def check_package() -> None:
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    report(
        "frontmatter and skill type",
        not check_frontmatter(text, SKILL.name),
        str(check_frontmatter(text, SKILL.name)),
    )
    pointers = check_pointers(text, SKILL)
    report(
        "pointers resolve and everything is indexed", not pointers, "; ".join(pointers)
    )
    fences = check_fences(
        [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]
    )
    report("every fence carries a language", not fences, "; ".join(fences))
    scripts = check_scripts()
    report("scripts are stdlib-only", not scripts, "; ".join(scripts))
    doc_code = check_doc_python(sorted((SKILL / "references").glob("*.md")))
    report(
        "python fenced in the docs is stdlib-only", not doc_code, "; ".join(doc_code)
    )
    claims = check_section_claims(text, SKILL)
    report("section-number claims resolve", not claims, "; ".join(claims))
    report(
        "no empty directory",
        all(any(d.iterdir()) for d in (HERE, SKILL / "references")),
    )
    # A machine-local absolute path makes the package wrong on another box. The
    # pattern is generic (any home directory on any machine), never this host's.
    local = re.compile(r"[A-Za-z]:[\\/]{1,2}[Uu]sers[\\/]|/home/[A-Za-z0-9_.\-]+/")
    scanned = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]
    scanned += [
        path for path in sorted(HERE.glob("*.py")) if path.name != Path(__file__).name
    ]
    hits = [
        path.name for path in scanned if local.search(path.read_text(encoding="utf-8"))
    ]
    report("no machine-local absolute path", not hits, "; ".join(hits))


def main() -> int:
    check_package()
    check_negative_samples()
    print(f"\n{len(FAILURES)} failure(s)")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
