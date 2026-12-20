#!/usr/bin/env python3
"""Self-check for the typ-slides skill package.

Standard library only, offline, one command:

    python selfcheck.py
    python selfcheck.py --list

Three groups plus two negative-sample probes, each one an invariant that
would otherwise only be caught by a human rereading the files:

    identity          frontmatter keys, `name` against the directory, the type line
    docs              every `references/` pointer resolves, and nothing is orphaned
    skeleton          the deck skeleton really uses `#show: touying-quick.with(...)`
    negative-samples  the two checkers above flag bad fixtures instead of passing
    boundaries        the deck rules stayed in this package and the shared rules left

Exit code 0 when clean, 1 when a check reported something, 2 when the package
itself cannot be read. Report-only -- nothing is ever rewritten.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent
SKILL_MD = PACKAGE / "SKILL.md"
REFERENCES = PACKAGE / "references"

FRONTMATTER_END = "\n---"
REQUIRED_KEYS = ("name", "description")
ALLOWED_KEYS = frozenset(
    {"name", "description", "agent_created", "disable-model-invocation"}
)
TYPE_WORDS = ("约束型", "流程型", "混合型")
DECK_MARKER = "#show: touying-quick.with("
# Shared rules are allowed to be *mentioned* as a pointer to typ-book, but
# they must not appear as owned sections of this package. Probe headings only.
SHARED_HEADINGS = (
    "### 代码：",
    "### 图片：",
    "### 数据：",
    "### 字形：",
    "### 文字：",
    "## 格式化：typstyle",
)
DECK_ONLY = ("deck 骨架", "分栏块", "密表", "踩坑点", "检查清单")

KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):", re.MULTILINE)
NAME_RE = re.compile(r"^name:[ \t]*(.+?)[ \t]*$", re.MULTILINE)
REF_POINTER_RE = re.compile(r"references/[A-Za-z0-9._-]+\.[A-Za-z0-9]+")
ANY_H2_RE = re.compile(r"^## ", re.MULTILINE)


def _read(path: Path) -> str | None:
    """Read UTF-8 text, or None when the file cannot be read at all.

    The two failure modes stay in separate clauses on purpose: a formatter
    rewrites ``except (A, B):`` into the bare PEP 758 form on newer Pythons,
    which does not parse on 3.13 and below.
    """
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None
    except UnicodeDecodeError:
        return None


def _split_frontmatter(source: str) -> tuple[str, str] | None:
    """Return (frontmatter, body), or None when the block is missing or unclosed."""
    if not source.startswith("---"):
        return None
    end = source.find(FRONTMATTER_END, 3)
    if end == -1:
        return None
    return source[3:end], source[end + len(FRONTMATTER_END) :]


def check_identity(source: str) -> list[str]:
    """Frontmatter keys, `name` against the directory, and the type line."""
    parts = _split_frontmatter(source)
    if parts is None:
        return ["SKILL.md: frontmatter is missing or not closed"]
    block, body = parts
    problems: list[str] = []
    keys = KEY_RE.findall(block)
    extra = [key for key in keys if key not in ALLOWED_KEYS]
    if extra:
        problems.append(
            "SKILL.md: frontmatter keys outside the allowed set: " + ", ".join(extra)
        )
    missing = [key for key in REQUIRED_KEYS if key not in keys]
    if missing:
        problems.append("SKILL.md: frontmatter is missing: " + ", ".join(missing))
    match = NAME_RE.search(block)
    if match is None:
        problems.append("SKILL.md: frontmatter is missing name")
    else:
        name = match.group(1).strip().strip("\"'")
        if name != PACKAGE.name:
            problems.append(
                f"SKILL.md: name {name!r} does not match the directory "
                f"{PACKAGE.name!r}, so the skill will not load"
            )
    head = "\n".join(body.splitlines()[:12])
    if "技能类型" not in head:
        problems.append("SKILL.md: the body does not state 技能类型 near the top")
    elif not any(word in head for word in TYPE_WORDS):
        problems.append(
            "SKILL.md: the type line names none of " + " / ".join(TYPE_WORDS)
        )
    return problems


def check_docs(source: str) -> list[str]:
    """Every `references/` pointer resolves, and no reference file is orphaned."""
    pointed = set(REF_POINTER_RE.findall(source))
    on_disk = (
        {f"references/{path.name}" for path in REFERENCES.iterdir() if path.is_file()}
        if REFERENCES.is_dir()
        else set()
    )
    problems = [
        f"SKILL.md: points at {rel}, which does not exist"
        for rel in sorted(pointed - on_disk)
    ]
    problems += [
        f"SKILL.md: never points at {rel}, so nothing loads it"
        for rel in sorted(on_disk - pointed)
    ]
    return problems


def check_skeleton(source: str) -> list[str]:
    """The skeleton section must actually show the touying-quick show rule."""
    problems: list[str] = []
    if DECK_MARKER not in source:
        problems.append(
            "SKILL.md: the deck skeleton never shows `#show: touying-quick.with(`"
        )
    headings = set(ANY_H2_RE.findall(source))
    if not headings:
        problems.append("SKILL.md: no `##` headings at all")
    problems.extend(
        f"SKILL.md: the deck rule {marker!r} is missing"
        for marker in DECK_ONLY
        if marker not in source
    )
    return problems


def check_boundaries(source: str) -> list[str]:
    """Shared rules must stay in typ-book; deck rules must stay here."""
    return [
        f"SKILL.md: shared section {marker!r} belongs to typ-book, not here"
        for marker in SHARED_HEADINGS
        if marker in source
    ]


def check_negative_samples(source: str) -> list[str]:
    """The checkers must flag bad fixtures, not pass on an empty match.

    Probes are self-contained: a missing reference, an orphan reference, a
    skeleton with no show rule, and a body that leaked a shared rule.
    """
    del source  # fixtures are self-contained; the real body is checked elsewhere
    problems: list[str] = []
    orphan_ref = "references/ghost.md"
    if not any("ghost.md" in row for row in check_docs(orphan_ref)):
        problems.append(
            "selfcheck: check_docs did not flag a pointer to a missing reference"
        )
    # A body that points at every on-disk reference must pass: this catches an
    # empty `pointed` set turning the orphan check into a permanent false alarm.
    on_disk = (
        [f"references/{path.name}" for path in REFERENCES.iterdir() if path.is_file()]
        if REFERENCES.is_dir()
        else []
    )
    all_refs = " ".join(on_disk)
    if check_docs(all_refs):
        problems.append(
            "selfcheck: check_docs flagged a body pointing at every reference"
        )
    bad_skeleton = '## deck 骨架\n\n```typst\n#import "lib/lib.typ": *\n```\n'
    if not any("touying-quick.with" in row for row in check_skeleton(bad_skeleton)):
        problems.append(
            "selfcheck: check_skeleton did not flag a skeleton without the show rule"
        )
    leaked = "## 形态判定\n\n### 代码：存文件，用 `read()` 取回\n"
    if not any("typ-book" in row for row in check_boundaries(leaked)):
        problems.append("selfcheck: check_boundaries did not flag a leaked shared rule")
    return problems


CHECKS: tuple[tuple[str, Callable[[str], list[str]]], ...] = (
    ("identity", check_identity),
    ("docs", check_docs),
    ("skeleton", check_skeleton),
    ("boundaries", check_boundaries),
    ("negative-samples", check_negative_samples),
)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["--list"]:
        for check_id, _ in CHECKS:
            print(check_id)
        return 0
    if args:
        print(f"usage: {Path(__file__).name} [--list]", file=sys.stderr)
        return 2
    source = _read(SKILL_MD)
    if source is None:
        print(f"cannot read {SKILL_MD}", file=sys.stderr)
        return 2
    failures = [
        f"[{check_id}] {message}"
        for check_id, check in CHECKS
        for message in check(source)
    ]
    for message in failures:
        print(message)
    if failures:
        print(f"\n{len(failures)} finding(s)", file=sys.stderr)
        return 1
    print(f"selfcheck OK: {', '.join(check_id for check_id, _ in CHECKS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
