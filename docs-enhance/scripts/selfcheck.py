#!/usr/bin/env python3
"""Offline self-check for the docs-enhance skill package.

Writes only to a temporary directory. Standard library only.
Exit codes: 0 pass, 1 a self-check failed.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
FAILURES: list[str] = []


def report(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""))
    if not ok:
        FAILURES.append(name)


def load(module_name: str):
    spec = importlib.util.spec_from_file_location(
        module_name, HERE / f"{module_name}.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load module {module_name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cli(script: str, *args: str) -> tuple[int, str]:
    result = subprocess.run(
        [sys.executable, str(HERE / script), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode, result.stdout + result.stderr


def check_package() -> None:
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    front = text.split("---", 2)
    report("frontmatter delimiters", len(front) >= 3)
    name_line = next((ln for ln in front[1].splitlines() if ln.startswith("name:")), "")
    report(
        "name equals directory", name_line.strip() == f"name: {SKILL.name}", name_line
    )
    report("description has triggers", "触发词" in front[1])
    report("declares skill type", "技能类型" in text)
    report(
        "lint and format use rumdl",
        "rumdl check" in text and "rumdl fmt" in text,
    )
    docs = [SKILL / "SKILL.md", *(SKILL / "references").glob("*.md")]
    report(
        "no other formatter in package",
        not any(
            tool in doc.read_text(encoding="utf-8")
            for doc in docs
            for tool in ("prettier", "markdownlint-cli2")
        ),
    )
    for ref in ("references/workflow.md", "references/gotchas.md"):
        report(f"reference indexed: {ref}", ref in text and (SKILL / ref).exists())
    forbidden_paths = ("D:" + chr(92), "C:" + chr(92) + "Users", "/Users/", "D:/GitHub")
    for path in HERE.glob("*.py"):
        if path.name == "selfcheck.py":
            continue  # the forbidden literals are declared here, not used as paths
        source = path.read_text(encoding="utf-8")
        local = [p for p in forbidden_paths if p in source]
        report(f"no local path in {path.name}", not local, str(local))
    for directory in (HERE, SKILL / "references"):
        report(f"no empty dir: {directory.name}", any(directory.iterdir()))


def check_check_docs() -> None:
    mod = load("check_docs")
    report(
        "slug strips dots",
        mod.slug("7.1 Matcher tuning files") == "71-matcher-tuning-files",
    )
    report("slug keeps CJK", mod.slug("1. 配置参考") == "1-配置参考")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        good = root / "good.md"
        good.write_text(
            "# Doc\n\n## 1. Alpha\n\nSee [Beta](#2-beta).\n\n## 2. Beta\n\n"
            "[local](other.md)\n",
            encoding="utf-8",
        )
        (root / "other.md").write_text("# Other\n", encoding="utf-8")
        report("check_docs clean", mod.check_file(good, {}) == [], "positive case")
        bad = root / "bad.md"
        bad.write_text(
            "# Bad\n\n## 1. Alpha\n\n[missing](nope.md) and [bad](#9-nope)\n\n"
            "## 3. Beta\n\n## 3. Beta\n",
            encoding="utf-8",
        )
        findings = mod.check_file(bad, {})
        report(
            "check_docs detects missing file",
            any("missing link target" in f for f in findings),
        )
        report("check_docs detects bad anchor", any("not found" in f for f in findings))
        report(
            "check_docs detects duplicate",
            any("duplicate anchor" in f for f in findings),
        )
        report("check_docs detects number gap", any("expected" in f for f in findings))
        code, _ = cli("check_docs.py", str(good))
        report("check_docs CLI exit 0 on clean", code == 0)
        code, _ = cli("check_docs.py", str(bad))
        report("check_docs CLI exit 1 on findings", code == 1)


def check_split_doc() -> None:
    mod = load("split_doc")
    source_lines = [
        "# Original",
        "",
        "## Contents",
        "",
        "- [1. Alpha](#1-alpha)",
        "- [2. Beta](#2-beta)",
        "",
        "## 1. Alpha",
        "",
        "See [Beta](#2-beta).",
        "",
        "## 2. Beta",
        "",
        "Tail.",
    ]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "source.md").write_text(
            "\n".join(source_lines) + "\n", encoding="utf-8"
        )
        plan = {
            "source": "source.md",
            "parts": [
                {
                    "out": "a.md",
                    "intro": ["# A"],
                    "contents": ["- [1. Alpha](#1-alpha)"],
                    "start": "## 1. Alpha",
                    "end": "## 2. Beta",
                    "renumber": {},
                },
                {
                    "out": "b.md",
                    "intro": ["# B"],
                    "contents": [],
                    "start": "## 2. Beta",
                    "end": None,
                    "renumber": {"2": "1"},
                },
            ],
            "stub": {"out": "source.md", "content": ["# Redirect", "", "- [a](a.md)"]},
        }
        report("split_doc dry run", len(mod.run(plan, root, dry_run=True)) == 3)
        report("dry run wrote nothing", not (root / "a.md").exists())
        report("split_doc writes", len(mod.run(plan, root)) == 3)
        a = (root / "a.md").read_text(encoding="utf-8")
        b = (root / "b.md").read_text(encoding="utf-8")
        stub = (root / "source.md").read_text(encoding="utf-8")
        report("part A contains heading", "## 1. Alpha" in a)
        report("part B renumbered heading", "## 1. Beta" in b and "## 2. Beta" not in b)
        report("part B renumbered anchor", "#1-beta" not in b and "## 1. Beta" in b)
        report("stub written", stub.startswith("# Redirect"))
        report("no content lost", "Tail." in b and "See [Beta]" in a)

        broken = dict(plan)
        broken["parts"] = [dict(plan["parts"][0], start="## 9. Missing")]
        try:
            mod.run(broken, root, no_stub=True)
            report(
                "split_doc rejects missing boundary",
                False,
                "negative case did not fail",
            )
        except ValueError:
            report(
                "split_doc rejects missing boundary",
                True,
                "negative case failed as expected",
            )

        gap = {
            "source": "source.md",
            "parts": [
                {"out": "x.md", "start": "## 1. Alpha", "end": "## 2. Beta"},
                {"out": "y.md", "start": "## 2. Beta", "end": None},
            ],
        }
        (root / "source.md").write_text(
            "\n".join(source_lines[:7] + source_lines[8:]) + "\n", encoding="utf-8"
        )
        try:
            mod.run(gap, root, no_stub=True)
            report("split_doc rejects gap", False, "negative case did not fail")
        except ValueError:
            report("split_doc rejects gap", True, "negative case failed as expected")

        code, _ = cli(
            "split_doc.py",
            "--plan",
            str(root / "missing-plan.json"),
            "--root",
            str(root),
        )
        report("split_doc CLI exit 1 on bad plan", code == 1)


def main() -> int:
    check_package()
    check_check_docs()
    check_split_doc()
    print(f"\n{len(FAILURES)} failure(s)")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
