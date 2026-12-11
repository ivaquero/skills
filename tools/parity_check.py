#!/usr/bin/env python3
"""Fork-parity gate for the scoop-* bucket skills.

WHY THIS EXISTS
    The scoop-* skills are distributed as copy-paste forks so each skill stays
    self-contained on another machine. That is intentional. The cost is drift: a
    fix that lands in one fork silently misses the others, and a helper that
    shares a name across forks can grow an incompatible signature while every
    fork still passes its own self-test. There is no CI here, so today the only
    thing keeping the forks coherent is a human remembering to propagate. This
    script turns "engineer remembered" into "gate refused".

DESIGN
    It never imports the skill code and never touches the network or $Scoop —
    it is pure filesystem + hashing + regex, so it is deterministic and offline.
    Three tiers:

      1. symbol-present  : markers that MUST exist in every fork of a family
                           (the caching / --profile / rehash-order additions).
                           Dropping one in any fork is a hard failure — this is
                           what pins the propagation so it cannot regress.
      2. value-parity    : a canonical value extracted per fork (lint rule ids,
                           env-var lookup, key function signatures). All forks
                           MUST agree, UNLESS the divergence is explicitly
                           recorded in RECORDED_DIVERGENCES. New, unrecorded
                           drift fails; a recorded divergence is a loud warning;
                           a recorded divergence that has since been unified is
                           reported so you can retire the allowance.
      3. doc-parity      : the forks' SKILL.md skeletons. Section levels and
                           the indexed `references/*.md` set must match across a
                           family, so a section cannot be added to one copy and
                           forgotten in the others. Heading wording is not
                           compared; absences that are deliberate are recorded in
                           DOC_DIVERGENCES and reported, never silent.
      4. core-parity     : the byte-identical function/assignment body set in
                           sm_lib.py -- the de facto shared library. Each name
                           in CORE_FUNCTIONS / CORE_ASSIGNMENTS must be present
                           in all three forks with identical source text. This
                           is the gate for the de-duplicated core: a change in
                           one fork cannot silently miss the other two.

    Run from the repo root:  python tools/parity_check.py
    Exit 0 clean, 1 on any hard failure. Exit 0 with warnings still means the
    tree matches the recorded baseline.

Exit-code contract (mirrors the skills themselves): 0 = parity holds, 1 = drift.
"""

from __future__ import annotations

import ast
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    """Read a repo-relative file; return '' if missing (a missing file is itself
    a parity failure the caller will surface via the empty hash / no-match)."""
    path = ROOT / rel
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except IsADirectoryError:
        return ""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _scoop_forks() -> list[str]:
    return sorted(d.name for d in ROOT.glob("scoop-*") if (d / "scripts").is_dir())


# --------------------------------------------------------------------------- #
# Tier 1 — required symbols in every fork of a family
# --------------------------------------------------------------------------- #
REQUIRED_SYMBOLS = {
    "scoop": {
        "scripts/sm_lib.py": [
            r"def load_recipes\(",
            r"_recipes_cache",
            r"def parse_summary\(",
            r"_parse_summary_memo",
            r"def scan_line_endings\(",
        ],
        "scripts/scoop_manifest.py": [
            r"def cmd_lint\(",
            r"--profile",
            r"# Recompute hash",  # pins the rehash-after-bump ordering fix
        ],
        "scripts/sm_selftest.py": [
            r"--verbose",
            r"use_utf8_stdio",
        ],
    },
}


def check_required_symbols(forks: list[str]) -> list[str]:
    failures: list[str] = []
    for family, spec in REQUIRED_SYMBOLS.items():
        prefix = f"{family}-" if family != "scoop" else "scoop-"
        members = [f for f in forks if f.startswith(prefix)]
        for rel, patterns in spec.items():
            for fork in members:
                text = _read(f"{fork}/{rel}")
                failures.extend(
                    f"[symbol-present] {fork}/{rel}: missing required marker "
                    f"{pat!r} — this optimization/fix is expected in every "
                    f"{family} fork; propagate it."
                    for pat in patterns
                    if not re.search(pat, text)
                )
    return failures


# --------------------------------------------------------------------------- #
# Tier 2 — value parity, with an explicit recorded-divergence ledger
# --------------------------------------------------------------------------- #
def _extract_rule_ids(text: str) -> tuple[str, ...]:
    return tuple(sorted(set(re.findall(r'["\'](E\d{3}|W\d{3})["\']', text))))


def _extract_scoop_env(text: str) -> str:
    m = re.search(r"SCOOP_ENV_VARS?\s*=\s*(.+)", text)
    return m.group(1).strip() if m else "<none>"


def _extract_signature(text: str, name: str) -> str:
    m = re.search(rf"def {name}\((.*?)\)", text, re.DOTALL)
    if not m:
        return "<missing>"
    params = [
        p.strip()
        for p in m.group(1).split(",")
        if p.strip() and not p.strip().startswith("#")
    ]
    return f"{name}({', '.join(params)})"


VALUE_CHECKS = {
    "scoop lint rule-id set (sm_lib.py)": (
        "scripts/sm_lib.py",
        _extract_rule_ids,
    ),
    "scoop env-var lookup (sm_lib.py)": (
        "scripts/sm_lib.py",
        _extract_scoop_env,
    ),
    "scoop find_repo_root signature (sm_lib.py)": (
        "scripts/sm_lib.py",
        lambda t: _extract_signature(t, "find_repo_root"),
    ),
    "scoop insert_summary_row signature (sm_lib.py)": (
        "scripts/sm_lib.py",
        lambda t: _extract_signature(t, "insert_summary_row"),
    ),
}

# Divergences we know about today and are deliberately tolerating. Each entry is
# the value-check key -> a short reason. A check NOT listed here that diverges is
# an unexpected new drift and fails the gate. Keep this ledger honest: when you
# reconcile a fork, delete the entry (the tool tells you when one is now unified).
RECORDED_DIVERGENCES = {
    "scoop lint rule-id set (sm_lib.py)": (
        "not portable as-is: main-plus implements E012 (`checkver: github` but the "
        "homepage is not a GitHub repository) and E013 (a checkver field has a type "
        "Scoop's schema rejects), while the extras forks validate the same structure "
        "under the single E005 umbrella. Porting the two content rules needs its own "
        "pass -- every extras manifest carrying checkver has to be re-linted against "
        "them before the rule set can be declared shared"
    ),
    "scoop find_repo_root signature (sm_lib.py)": (
        "by design: main-plus takes only (start), resolves --repo by walking up from "
        "it, and prefers the cwd over $Scoop so a run inside a checkout edits that "
        "checkout. The extras forks take (explicit, start), require --repo to already "
        "be a bucket root, and prefer $Scoop over the cwd so the installed copy -- the "
        "one Scoop reads -- wins from any directory"
    ),
    "scoop insert_summary_row signature (sm_lib.py)": (
        "the buckets' summary tables are labelled differently (main-plus "
        "App/Language/Auto-Update, extras App/Auto-Update/Note), so main-plus takes a "
        "slot-keyed mapping and leaves a cell it was not given alone, while extras "
        "take three positional cells and refuse a header that is not that trio rather "
        "than write into the wrong column"
    ),
}


def check_value_parity(forks: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Return (failures, warnings, info)."""
    scoop = [f for f in forks if f.startswith("scoop-")]
    failures: list[str] = []
    warnings: list[str] = []
    info: list[str] = []
    for key, (rel, extract) in VALUE_CHECKS.items():
        values = {fork: extract(_read(f"{fork}/{rel}")) for fork in scoop}
        distinct = set(values.values())
        if len(distinct) <= 1:
            if key in RECORDED_DIVERGENCES:
                info.append(
                    f"[value-parity] {key}: now UNIFIED across forks — you can "
                    f"remove it from RECORDED_DIVERGENCES."
                )
            continue
        if key in RECORDED_DIVERGENCES:
            rendered = "; ".join(f"{f}={values[f]}" for f in sorted(values))
            warnings.append(
                f"[value-parity] {key}: DIVERGED (recorded — "
                f"{RECORDED_DIVERGENCES[key]}) :: {rendered}"
            )
        else:
            rendered = "; ".join(f"{f}={values[f]}" for f in sorted(values))
            failures.append(
                f"[value-parity] {key}: UNRECORDED divergence — {rendered}. "
                f"Either reconcile the forks or add an explained entry to "
                f"RECORDED_DIVERGENCES."
            )
    return failures, warnings, info


# --------------------------------------------------------------------------- #
# Tier 3 — document parity: the forks' skeletons must not drift
# --------------------------------------------------------------------------- #
DOC_PARITY_FAMILIES = {"scoop": ("scoop-", 3)}

# Headings a fork may legitimately lack, family -> heading text -> why. Everything
# else in the skeleton is compared; an entry here is reported on every run so it
# cannot become a silent hole.
DOC_DIVERGENCES: dict[str, dict[str, str]] = {}

# Reference files one fork is allowed to index beyond what the others index.
# (family, fork) -> (paths, why). The comparison subtracts these before diffing,
# so the entry cannot quietly excuse a different file going missing.
REF_DIVERGENCES: dict[tuple[str, str], tuple[tuple[str, ...], str]] = {
    ("scoop", "scoop-extras-cn"): (
        ("references/cli.md",),
        (
            "extras-cn keeps the three commands' flags in references/cli.md; the "
            "other two document them inline in SKILL.md"
        ),
    ),
}

HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
REF_MENTION_RE = re.compile(r"references/[A-Za-z0-9._-]+\.md")


def _skeleton(text: str, drop: set[str]) -> list[str]:
    """Heading levels in document order, minus any heading recorded as divergent."""
    levels: list[str] = []
    for line in text.splitlines():
        match = HEADING_RE.match(line)
        if match and match.group(2) not in drop:
            levels.append(match.group(1))
    return levels


def check_doc_parity(forks: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Compare each family's section skeleton and indexed reference set.

    Heading wording is deliberately out of scope: the scoop forks word
    bucket-specific sections differently. What must not drift is the shape -- a
    fork that gains or loses a section changes the level sequence -- and the set
    of `references/*.md` each SKILL.md indexes, which is what keeps a sunk section
    reachable in every copy.
    """
    failures: list[str] = []
    warnings: list[str] = []
    info: list[str] = []
    for family, (prefix, expected) in DOC_PARITY_FAMILIES.items():
        members = [f for f in forks if f.startswith(prefix)]
        if len(members) < expected:
            failures.append(
                f"[doc-parity] {family}: expected {expected} forks, found "
                f"{len(members)} ({', '.join(members) or 'none'}) -- a fork that "
                f"disappeared is drift too"
            )
            continue
        if len(members) > expected:
            # expected 是下限：多出 fork 是扩张而不是漂移，但仍要有人把新包纳入表格。
            added = members[expected:]
            info.append(
                f"[doc-parity] {family}: 新增 fork：{', '.join(added)}，请确认已纳入 "
                f"REQUIRED_SYMBOLS/VALUE_CHECKS/etc"
            )
        recorded = DOC_DIVERGENCES.get(family, {})
        drop = set(recorded)
        info.extend(
            f"[doc-parity] {family}: '{heading}' may be absent ({reason})"
            for heading, reason in recorded.items()
        )
        baseline = members[0]
        base_levels = _skeleton(_read(f"{baseline}/SKILL.md"), drop)
        base_refs = set(REF_MENTION_RE.findall(_read(f"{baseline}/SKILL.md")))
        base_extra, base_why = REF_DIVERGENCES.get((family, baseline), ((), ""))
        if base_extra:
            base_refs -= set(base_extra)
            info.append(
                f"[doc-parity] {family}: {baseline} may index "
                f"{', '.join(base_extra)} ({base_why})"
            )
        for fork in members[1:]:
            levels = _skeleton(_read(f"{fork}/SKILL.md"), drop)
            if levels != base_levels:
                failures.append(
                    f"[doc-parity] {family}: {fork} has a different section skeleton "
                    f"from {baseline} ({len(levels)} vs {len(base_levels)} headings: "
                    f"{','.join(levels)} vs {','.join(base_levels)}) -- a section was "
                    f"added, dropped or re-levelled in one copy only"
                )
            refs = set(REF_MENTION_RE.findall(_read(f"{fork}/SKILL.md")))
            extra, why = REF_DIVERGENCES.get((family, fork), ((), ""))
            if extra:
                refs -= set(extra)
                info.append(
                    f"[doc-parity] {family}: {fork} may index "
                    f"{', '.join(extra)} ({why})"
                )
            if refs != base_refs:
                failures.append(
                    f"[doc-parity] {family}: {fork} indexes a different reference set "
                    f"than {baseline} (only in {fork}: {sorted(refs - base_refs)}; "
                    f"only in {baseline}: {sorted(base_refs - refs)})"
                )
    return failures, warnings, info


# --------------------------------------------------------------------------- #
# Tier 4 — core parity: byte-identical bodies in the shared library
# --------------------------------------------------------------------------- #
# These are the top-level definitions whose source text is currently identical
# in all three forks. They are the de-duplicated core: the physical copies stay
# in each self-contained skill package, and this list plus the hash check below
# is what makes them behave as one shared library. A body edited in one fork
# only is a hard failure; a body edited in all three together passes (the hash
# is recomputed each run, not pinned). To promote a new definition once it has
# been propagated to all forks, add its name here.
CORE_FUNCTIONS = (
    "_all_urls",
    "_apply_autoupdate",
    "_apply_bin",
    "_apply_comment",
    "_apply_env",
    "_apply_notes",
    "_apply_shortcut",
    "_apply_uninstall_hooks",
    "_atomic_write",
    "_au_hash_block",
    "_autoupdate_url",
    "_b_api_jsonpath",
    "_b_github_asset_jsonpath",
    "_b_github_exe_installer",
    "_b_github_git_clone",
    "_b_github_innosetup",
    "_b_github_msi",
    "_b_github_nsis_7z",
    "_b_github_portable_zip",
    "_b_github_source_archive",
    "_b_non_github_single",
    "_b_portable_multifile",
    "_b_powershell_gallery",
    "_b_redirect_arch",
    "_b_webpage_regex",
    "_base",
    "_check_shortcuts",
    "_extract_dir_au",
    "_finish",
    "_hash_entries",
    "_hash_ok",
    "_iter_urls",
    "_msi_on_disk_name",
    "_pick",
    "_place_urls",
    "_py_pattern",
    "_read_text_bytes",
    "_render_table",
    "_repo_from_manifest",
    "_rule_E001",
    "_rule_E002",
    "_rule_E003",
    "_rule_E004",
    "_rule_E006",
    "_rule_E007",
    "_rule_E008",
    "_rule_E009",
    "_rule_E011",
    "_rule_W102",
    "_rule_W103",
    "_rule_W104",
    "_rule_W106",
    "_rule_W107",
    "_rule_W108",
    "_rule_W109",
    "_rule_W110",
    "_rule_W111",
    "_script_texts",
    "_sorted_by",
    "_split_row",
    "_validate_catalog",
    "assets_dir",
    "bucket_dir",
    "dumps_manifest",
    "github_repo_of",
    "jsonpath_get",
    "lint_manifest_text",
    "load_manifest",
    "load_recipes",
    "order_for",
    "order_tree",
    "place_new_keys",
    "recipe_by_id",
    "references_dir",
    "scan_line_endings",
    "sha256_file",
    "skill_root",
    "sub",
    "to_crlf",
    "use_utf8_stdio",
    "write_manifest",
)
CORE_ASSIGNMENTS = (
    "ARCH_HASH_PARAM",
    "ARCH_MEMBER_ORDER",
    "ARCH_ORDER",
    "ARCH_PARAM",
    "AUTOUPDATE_ORDER",
    "CANONICAL_ORDER",
    "CATALOG_KEYS",
    "CHECKVER_ORDER",
    "CHECKVER_SELFCONTAINED",
    "HTTP_ALLOW_HOSTS",
    "LINT_RULES",
    "NSIS_PAYLOAD_ARM64",
    "NSIS_PAYLOAD_DEFAULT",
    "REPO_SCAN_EXCLUDE_DIRS",
    "REQUIRED_FIELDS",
    "SCOOP_ENV_VARS",
    "SPDX_LIKE",
    "_PARSE_SUMMARY_MEMO_MAX",
    "_parse_summary_memo",
    "_recipes_cache",
)


def _top_level_bodies(text: str) -> dict[str, tuple[str, str]]:
    """Map top-level func/assignment name -> (kind, exact source text).

    Source is sliced from the file rather than regenerated from the AST, so
    whitespace and comments are part of the fingerprint. A definition's name
    is unique per kind; functions and assignments live in separate namespaces
    at this level, so the key is prefixed with the kind.
    """
    tree = ast.parse(text)
    lines = text.splitlines(keepends=True)
    out: dict[str, tuple[str, str]] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = "".join(lines[node.lineno - 1 : node.end_lineno])
            out[f"fn:{node.name}"] = ("function", body)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            body = "".join(lines[node.lineno - 1 : node.end_lineno])
            for target in targets:
                if isinstance(target, ast.Name):
                    out[f"as:{target.id}"] = ("assignment", body)
    return out


def check_core_parity(forks: list[str]) -> tuple[list[str], list[str]]:
    """Return (failures, info) for the shared-library body set."""
    failures: list[str] = []
    info: list[str] = []
    bodies = {
        fork: _top_level_bodies(_read(f"{fork}/scripts/sm_lib.py")) for fork in forks
    }
    names = [("function", n) for n in CORE_FUNCTIONS]
    names += [("assignment", n) for n in CORE_ASSIGNMENTS]
    for kind, name in names:
        key = f"{'fn' if kind == 'function' else 'as'}:{name}"
        variants = {fork: bodies[fork].get(key, (None, None))[1] for fork in forks}
        missing = [fork for fork, body in variants.items() if body is None]
        if missing:
            failures.append(
                f"[core-parity] {kind} {name!r} missing from: "
                f"{', '.join(missing)} — must exist in all {len(forks)} forks"
            )
            continue
        hashes = {
            fork: _sha(body) for fork, body in variants.items() if body is not None
        }
        if len(set(hashes.values())) > 1:
            by_hash: dict[str, list[str]] = {}
            for fork, digest in hashes.items():
                by_hash.setdefault(digest, []).append(fork)
            groups = "; ".join(
                f"{digest[:8]}={','.join(sorted(members))}"
                for digest, members in sorted(by_hash.items())
            )
            failures.append(
                f"[core-parity] shared {kind} {name!r} has diverged "
                f"({groups}) — propagate the change to every fork"
            )
    info.append(
        f"[core-parity] {len(names)} shared definitions checked byte-for-byte "
        f"across {len(forks)} forks"
    )
    return failures, info


def _package_dirs() -> list[str]:
    """Top-level directories that carry a SKILL.md, i.e. the real package list."""
    return sorted(p.name for p in ROOT.iterdir() if (p / "SKILL.md").is_file())


# name -> patterns that must all appear in that file for the package to count as indexed
_INVENTORY_DOCS = {
    "README.md": ("### {name}", "[`{name}`](#{name})"),
    "README.en.md": ("### {name}", "[`{name}`](#{name})"),
    "docs/design.md": ("### {name}",),
    "docs/design.en.md": ("### {name}",),
}


def check_inventory_parity() -> tuple[list[str], list[str]]:
    """Every package on disk must be indexed by both READMEs and both design docs.

    The tiers above only compare the scoop forks against each other, so a package
    missing from the human-facing index stays green: the article-scrape ->
    docs-scrape rename left README.en.md three packages behind and nothing noticed.
    """
    failures: list[str] = []
    info: list[str] = []
    names = _package_dirs()
    for rel, patterns in _INVENTORY_DOCS.items():
        text = _read(rel)
        if not text:
            failures.append(f"[inventory] {rel} is missing or unreadable")
            continue
        missing = [
            name
            for name in names
            if not all(pattern.format(name=name) in text for pattern in patterns)
        ]
        if missing:
            failures.append(f"[inventory] {rel} does not index: " + ", ".join(missing))
        else:
            info.append(f"[inventory] {rel} indexes all {len(names)} packages")
    link_re = re.compile(r"\[`([a-z0-9][a-z0-9-]*)`\]\(#[a-z0-9-]+\)")
    for rel in ("README.md", "README.en.md"):
        anchored = set(link_re.findall(_read(rel)))
        failures.extend(
            f"[inventory] {rel} links to `{name}`: no such package"
            for name in sorted(anchored - set(names))
        )
    return failures, info


def main() -> int:
    forks = _scoop_forks()
    if not forks:
        print("no scoop-* forks found under the repo root", file=sys.stderr)
        return 1

    failures: list[str] = []
    warnings: list[str] = []
    info: list[str] = []

    failures += check_required_symbols(forks)
    f2, w2, i2 = check_value_parity(forks)
    failures += f2
    warnings += w2
    info += i2
    f3, w3, i3 = check_doc_parity(forks)
    failures += f3
    warnings += w3
    info += i3
    f4, i4 = check_core_parity(forks)
    failures += f4
    info += i4
    f5, i5 = check_inventory_parity()
    failures += f5
    info += i5

    # files present on disk but covered by no tier -> nudge (not a failure)
    uncovered = []
    for fork in _scoop_forks():
        for py in sorted((ROOT / fork / "scripts").glob("*.py")):
            rel = f"scripts/{py.name}"
            family = REQUIRED_SYMBOLS.get("scoop", {})
            if rel not in family:
                uncovered.append(f"{fork}/{rel}")
    if uncovered:
        info.append(
            "[coverage] not covered by any parity tier (fine, but consider a "
            "rule): " + ", ".join(uncovered)
        )

    for line in warnings:
        print(f"WARN {line}")
    for line in info:
        print(f"INFO {line}")
    for line in failures:
        print(f"FAIL {line}", file=sys.stderr)

    print(
        f"\nparity: {len(failures)} failure(s), {len(warnings)} recorded "
        f"divergence(s), {len(info)} note(s) across {len(forks)} forks"
    )
    if failures:
        print(
            "RESULT: drift detected — reconcile or record the divergence.",
            file=sys.stderr,
        )
        return 1
    print("RESULT: parity holds (baseline locked).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
