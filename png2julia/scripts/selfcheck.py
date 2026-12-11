#!/usr/bin/env python3
"""Offline self-check for the png2julia skill package.

Standard library only; writes only inside a temporary directory.
Exit codes: 0 pass, 1 a self-check failed.

Why this package needs its own gate: the only tool here is
``scripts/extract_colors.ps1``, and ``skill-inspect``'s rules table has no block
for ``.ps1`` -- it prints those suffixes as "outside the gate". Nothing else in
the repository ever looks at that file, so the parameter names the workflow
promises and the references the body points at are verified here or not at all.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
FAILURES: list[str] = []

TRIGGER_MARKERS = ("触发", "时使用", "适用", "trigger", "use when", "when the user")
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
    """`name` equals the directory, the description triggers, the body declares a type."""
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


def named_paths(skill_text: str) -> set[str]:
    """Every `references/…`, `scripts/…`, `assets/…` path the body spells out."""
    return set(
        re.findall(
            r"(?:references|scripts|assets)/"
            r"[A-Za-z0-9_.\-\u4e00-\u9fff]+\.[A-Za-z][A-Za-z0-9]*",
            skill_text,
        )
    )


def check_pointers(skill_text: str, root: Path) -> list[str]:
    """Pointers resolve, and no file on disk is left unindexed."""
    found: list[str] = []
    named = named_paths(skill_text)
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
    """A fence without a language trips rumdl's MD040."""
    return [
        f"{path.name}:{lineno} fence has no language"
        for path in paths
        for lineno, info in fence_openers(path.read_text(encoding="utf-8"))
        if not info
    ]


def ps_params(source: str) -> set[str]:
    """Parameter names declared in the PowerShell `param( … )` block."""
    block = re.search(r"param\s*\(\s*(.*?)\n\s*\)", source, re.DOTALL)
    if block is None:
        return set()
    return {name.lower() for name in re.findall(r"\$(\w+)", block.group(1))}


def check_powershell(skill_text: str, root: Path) -> list[str]:
    """Every `-Flag` the workflow tells the reader to pass must exist in the script.

    The gate never parses `.ps1`, so a renamed parameter would only surface as a
    runtime failure on someone's machine.
    """
    found: list[str] = []
    for script in sorted((root / "scripts").glob("*.ps1")):
        if f"scripts/{script.name}" not in skill_text:
            found.append(f"scripts/{script.name} is never referenced")
            continue
        declared = ps_params(script.read_text(encoding="utf-8"))
        if not declared:
            found.append(f"{script.name} has no param() block")
            continue
        used = {
            flag.lower()
            for flag in re.findall(r"-\[?(\w+)\]?(?=[\s\]=])", skill_text)
            if flag.lower() in {"image", "top", "x", "y", "w", "h", "zoom", "outpng"}
        }
        missing = sorted(used - declared)
        if missing:
            found.append(f"{script.name} lacks parameters {missing}")
        if script.read_text(encoding="utf-8").count("$ErrorActionPreference") == 0:
            found.append(f"{script.name} does not set $ErrorActionPreference")
    return found


def check_section_claims(skill_text: str, root: Path) -> list[str]:
    """A line saying `references/x.md` 第 N 节 must point at a section that exists."""
    found: list[str] = []
    for line in skill_text.splitlines():
        docs = re.findall(r"references/([A-Za-z0-9_.\-]+\.md)", line)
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


def check_local_paths(root: Path) -> list[str]:
    """No machine-local absolute path: the package must run on any box."""
    local = re.compile(r"[A-Za-z]:[\\/]{1,2}[Uu]sers[\\/]|/home/[A-Za-z0-9_.\-]+/")
    scanned = [root / "SKILL.md", *sorted((root / "references").glob("*.md"))]
    scanned += sorted((root / "scripts").glob("*"))
    return [
        path.name
        for path in scanned
        if path.is_file()
        and path.name != Path(__file__).name
        and local.search(path.read_text(encoding="utf-8"))
    ]


def check_negative_samples() -> None:
    """The checks must be able to fail, or a green run proves nothing."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "scripts").mkdir()
        (root / "references").mkdir()
        bad = root / "SKILL.md"
        bad.write_text(
            "---\nname: other-name\ndescription: Redraw a PNG.\n---\n\n# Title\n\n"
            "## 流程\n\n见 `references/gone.md`；分节写 `references/parted.md` 第 9 节；"
            "参数写 `-Zoom`。\n\n"
            "```\nbare fence\n```\n",
            encoding="utf-8",
        )
        (root / "references" / "dead.md").write_text("# dead\n", encoding="utf-8")
        (root / "references" / "parted.md").write_text(
            "# part\n\n## 1 一\n\n## 2 二\n", encoding="utf-8"
        )
        (root / "scripts" / "tool.ps1").write_text(
            "param([int]$Top = 12)\nWrite-Output $Top\n", encoding="utf-8"
        )
        drift = check_frontmatter(bad.read_text(encoding="utf-8"), "sample")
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
        pointers = check_pointers(bad.read_text(encoding="utf-8"), root)
        report(
            "negative: dangling pointer is caught",
            any("dangles" in f for f in pointers),
            str(pointers),
        )
        report(
            "negative: unindexed file is caught",
            any("not indexed" in f for f in pointers),
        )
        fences = check_fences([bad])
        report("negative: bare fence is caught", len(fences) == 1, str(fences))
        claims = check_section_claims(bad.read_text(encoding="utf-8"), root)
        report("negative: bad section claim is caught", bool(claims), str(claims))
        report(
            "positive: real parameter is accepted",
            ps_params("param(\n    [int]$Top = 12\n)") == {"top"},
        )
        report(
            "negative: missing param() block is caught",
            bool(check_powershell("see `scripts/tool.ps1` with -Zoom 3", root)),
        )


def check_package() -> None:
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    drift = check_frontmatter(text, SKILL.name)
    report("frontmatter, trigger and skill type", not drift, "; ".join(drift))
    pointers = check_pointers(text, SKILL)
    report(
        "pointers resolve and everything is indexed", not pointers, "; ".join(pointers)
    )
    paths = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]
    fences = check_fences(paths)
    report("every fence carries a language", not fences, "; ".join(fences))
    claims = check_section_claims(text, SKILL)
    report("section-number claims resolve", not claims, "; ".join(claims))
    ps = check_powershell(text, SKILL)
    report("PowerShell parameters match the workflow", not ps, "; ".join(ps))
    local = check_local_paths(SKILL)
    report("no machine-local absolute path", not local, "; ".join(local))
    directories = [HERE, SKILL / "references"]
    report(
        "no empty directory",
        all(any(d.iterdir()) for d in directories if d.is_dir()),
    )


def main() -> int:
    check_package()
    check_negative_samples()
    print(f"\n{len(FAILURES)} failure(s)")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
