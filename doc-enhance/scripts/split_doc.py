#!/usr/bin/env python3
"""Split a numbered Markdown document into parts by heading boundaries.

Applies a major-section renumber map to headings, Contents labels and anchor
links, writes each part, and replaces the source with a redirect stub. A
conservation check runs before any write: the selected line ranges must be
contiguous and non-overlapping, or the script exits without touching files.

Standard library only. All paths come from the plan file / argv.

Exit codes:
    0  clean (also when --dry-run reports a valid plan)
    1  invalid plan or failed conservation check; nothing was written
    2  usage or file-read failure
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
from pathlib import Path

HEADING_RE = re.compile(r"^(#{2,6})(\s+)(\d+)((?:\.\d+)*)(\.?\s+.*)$")
LABEL_RE = re.compile(r"\[(\d+)((?:\.\d+)*\.?\s)")
ANCHOR_RE = re.compile(r"#(\d+(?:-\d+)*)(-[^\s)\]]+)")


def _remap_major(value: str, mapping: dict[str, str]) -> str:
    """Map an old major number (possibly glued to a minor, e.g. '71') to new."""
    first, *rest = value.split("-")
    for old in sorted(mapping, key=len, reverse=True):
        if first.startswith(old):
            return "-".join([mapping[old] + first[len(old) :], *rest])
    return value


def apply_renumber(line: str, mapping: dict[str, str]) -> str:
    """Renumber headings, Contents labels and anchors in one line."""
    if not mapping:
        return line

    def heading(match: re.Match[str]) -> str:
        major = match.group(3)
        if major not in mapping:
            return match.group(0)
        return "".join(
            [
                match.group(1),
                match.group(2),
                mapping[major],
                match.group(4),
                match.group(5),
            ]
        )

    def label(match: re.Match[str]) -> str:
        major = match.group(1)
        if major not in mapping:
            return match.group(0)
        return "[" + mapping[major] + match.group(2)

    def anchor(match: re.Match[str]) -> str:
        return "#" + _remap_major(match.group(1), mapping) + match.group(2)

    line = HEADING_RE.sub(heading, line)
    line = LABEL_RE.sub(label, line)
    return ANCHOR_RE.sub(anchor, line)


def _line_index(lines: list[str], target: str, role: str) -> int:
    matches = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == target]
    if len(matches) != 1:
        raise ValueError(
            f"{role}: expected exactly one line {target!r}, found {len(matches)}"
        )
    return matches[0]


def _write(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")


def run(
    plan: dict, root: Path, dry_run: bool = False, no_stub: bool = False
) -> list[str]:
    """Execute a split plan; return a human-readable report. No writes on error."""
    source = root / plan["source"]
    lines = source.read_text(encoding="utf-8").splitlines()
    parts = plan["parts"]
    if not parts:
        raise ValueError("plan has no parts")

    ranges: list[tuple[int, int]] = []
    for part in parts:
        start = _line_index(lines, part["start"], "start")
        end = _line_index(lines, part["end"], "end") if part.get("end") else len(lines)
        if start >= end:
            raise ValueError(
                f"{part['out']}: start line {start + 1} >= end line {end + 1}"
            )
        ranges.append((start, end))

    ordered = sorted(ranges)
    for (prev_start, prev_end), (start, _end) in itertools.pairwise(ordered):
        if start < prev_end:
            raise ValueError(
                f"overlapping ranges: [{prev_start}, {prev_end}) and [{start}, …)"
            )
    for i in range(1, len(ordered)):
        prev_end = ordered[i - 1][1]
        start = ordered[i][0]
        if start != prev_end:
            gap = lines[prev_end:start]
            raise ValueError(
                f"gap between parts at lines {prev_end + 1}-{start}: {gap[:3]}"
            )

    stub = plan.get("stub")
    if stub is None and not dry_run and not no_stub:
        raise ValueError(
            'plan has no "stub"; pass --no-stub to leave the source untouched'
        )
    for part in parts:
        if (root / part["out"]).resolve() == source.resolve() and not (
            stub and stub.get("out") == part["out"]
        ):
            raise ValueError(
                f"{part['out']}: a part would overwrite the source without a stub"
            )

    report: list[str] = []
    prepared: list[tuple[Path, list[str]]] = []
    for part, (start, end) in zip(parts, ranges):
        mapping = part.get("renumber", {})
        body = [apply_renumber(line, mapping) for line in lines[start:end]]
        head = list(part.get("intro", [])) + list(part.get("contents", []))
        if head:
            head.append("")
        output = head + body
        path = root / part["out"]
        changed = sum(1 for a, b in zip(lines[start:end], body) if a != b)
        report.append(
            f"{part['out']}: source lines {start + 1}-{end} ({end - start}), "
            f"{changed} line(s) renumbered, {len(output)} written"
        )
        prepared.append((path, output))

    for path, output in prepared:
        if not dry_run:
            _write(path, output)
    if stub is not None:
        stub_path = root / stub["out"]
        report.append(f"{stub['out']}: redirect stub ({len(stub['content'])} lines)")
        if not dry_run:
            _write(stub_path, list(stub["content"]))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True, help="JSON split plan")
    parser.add_argument("--root", type=Path, default=Path("."), help="project root")
    parser.add_argument(
        "--dry-run", action="store_true", help="report only, write nothing"
    )
    parser.add_argument(
        "--no-stub", action="store_true", help="allow a plan without a stub"
    )
    args = parser.parse_args(argv)
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        report = run(
            plan, args.root.resolve(), dry_run=args.dry_run, no_stub=args.no_stub
        )
    except (OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for line in report:
        print(line)
    print("dry-run: no files written" if args.dry_run else "split complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
