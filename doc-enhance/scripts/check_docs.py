#!/usr/bin/env python3
"""Validate Markdown internal links, anchors, heading numbers and fences.

Read-only. Standard library only. Paths come from argv; none are hard-coded.

Exit codes:
    0  clean
    1  findings to report
    2  usage or file-read failure
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
NUMBERED_H2_RE = re.compile(r"^##\s+(\d+)\.")
EXTERNAL_RE = re.compile(r"^(?:https?://|mailto:|data:)", re.IGNORECASE)


def slug(text: str) -> str:
    """GitHub-style anchor slug for a heading."""
    text = text.replace("`", "").lower()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    return re.sub(r"\s+", "-", text.strip())


def _parse(path: Path) -> tuple[list[str], list[tuple[int, int, str]], list[str]]:
    """Return (lines, headings as (line_no, level, text), findings)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    headings: list[tuple[int, int, str]] = []
    findings: list[str] = []
    fence: str | None = None
    for no, line in enumerate(lines, 1):
        marker = FENCE_RE.match(line)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif fence == token:
                fence = None
            continue
        if fence is not None:
            continue
        match = HEADING_RE.match(line)
        if match:
            headings.append((no, len(match.group(1)), match.group(2).strip()))
    if fence is not None:
        findings.append(f"{path}: unclosed fenced code block (opened with {fence})")
    return lines, headings, findings


def check_file(path: Path, cache: dict[Path, tuple[set[str], list[str]]]) -> list[str]:
    """Check one Markdown file; use cache for parsed heading slugs."""
    lines, headings, findings = _parse(path)
    slugs: set[str] = set()
    seen: dict[str, int] = {}
    for no, _level, text in headings:
        key = slug(text)
        if key in seen:
            findings.append(
                f"{path}:{no}: duplicate anchor '{key}' (also line {seen[key]})"
            )
        else:
            seen[key] = no
        slugs.add(key)
    cache[path.resolve()] = (slugs, findings)

    # Numbered H2 headings, ignoring fenced code blocks.
    numbers = []
    fence = None
    for no, line in enumerate(lines, 1):
        marker = FENCE_RE.match(line)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif fence == token:
                fence = None
            continue
        if fence is not None:
            continue
        match = NUMBERED_H2_RE.match(line)
        if match:
            numbers.append((no, int(match.group(1))))
    if numbers:
        expected = numbers[0][1]
        for no, value in numbers:
            if value != expected:
                findings.append(
                    f"{path}:{no}: heading number {value}, expected {expected}"
                )
            expected = value + 1

    fence = None
    for no, line in enumerate(lines, 1):
        marker = FENCE_RE.match(line)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif fence == token:
                fence = None
            continue
        if fence is not None:
            continue
        # Inline code spans contain examples, not real links.
        prose = re.sub(r"`[^`]*`", "", line)
        for target in LINK_RE.findall(prose):
            if EXTERNAL_RE.match(target):
                continue
            file_part, sep, anchor = target.partition("#")
            if not sep and not file_part:
                findings.append(f"{path}:{no}: empty link target")
                continue
            if file_part:
                resolved = (path.parent / file_part).resolve()
                if not resolved.exists():
                    findings.append(f"{path}:{no}: missing link target '{file_part}'")
                    continue
            else:
                resolved = path.resolve()
            if anchor:
                target_slugs, _ = cache.setdefault(resolved, _slugs_of(resolved))
                if anchor not in target_slugs:
                    findings.append(
                        f"{path}:{no}: anchor '#{anchor}' not found in {resolved.name}"
                    )
    return findings


def _slugs_of(path: Path) -> tuple[set[str], list[str]]:
    if not path.exists():
        return set(), []
    _lines, headings, findings = _parse(path)
    return {slug(text) for _no, _level, text in headings}, findings


def collect(
    paths: list[Path],
) -> tuple[list[str], dict[Path, tuple[set[str], list[str]]]]:
    cache: dict[Path, tuple[set[str], list[str]]] = {}
    findings: list[str] = []
    for path in paths:
        if not path.exists():
            findings.append(f"{path}: file not found")
            continue
        if path.suffix.lower() not in {".md", ".markdown"}:
            findings.append(f"{path}: not a Markdown file")
            continue
        findings.extend(check_file(path, cache))
    return findings, cache


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path, help="Markdown files to check")
    args = parser.parse_args(argv)
    try:
        findings, _ = collect(args.files)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if findings:
        for finding in findings:
            print(finding)
        print(f"{len(findings)} finding(s)")
        return 1
    print(f"clean: {len(args.files)} file(s), no broken links or anchors")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
