#!/usr/bin/env python3
"""Fork-parity gate for this skills monorepo.

WHY THIS EXISTS
    The scoop-* and anchor-* skills are distributed as copy-paste forks so each
    skill stays self-contained on another machine. That is intentional. The cost
    is drift: a fix that lands in one fork silently misses the others, and a
    helper that shares a name across forks can grow an incompatible signature
    while every fork still passes its own self-test. There is no CI here, so
    today the only thing keeping the forks coherent is a human remembering to
    propagate. This script turns "engineer remembered" into "gate refused".

DESIGN
    It never imports the skill code and never touches the network or $Scoop —
    it is pure filesystem + hashing + regex, so it is deterministic and offline.
    Three tiers:

      1. byte-identical  : files declared identical must hash identical across
                           every fork in the group (the anchor engine).
      2. symbol-present  : markers that MUST exist in every fork of a family
                           (the caching / --profile / rehash-order additions).
                           Dropping one in any fork is a hard failure — this is
                           what pins the propagation so it cannot regress.
      3. value-parity    : a canonical value extracted per fork (lint rule ids,
                           env-var lookup, key function signatures). All forks
                           MUST agree, UNLESS the divergence is explicitly
                           recorded in RECORDED_DIVERGENCES. New, unrecorded
                           drift fails; a recorded divergence is a loud warning;
                           a recorded divergence that has since been unified is
                           reported so you can retire the allowance.
      4. doc-parity      : the forks' SKILL.md skeletons. Section levels and
                           the indexed `references/*.md` set must match across a
                           family, so a section cannot be added to one copy and
                           forgotten in the others. Heading wording is not
                           compared (the anchor forks name their language in a
                           heading); absences that are deliberate are recorded in
                           DOC_DIVERGENCES and reported, never silent.
      5. config-shape    : the forks' corner-config.json structure. Values are
                           per-language and must differ; the *shape* (which keys
                           and which per-question flags exist) must not. This is
                           what catches "allow_random was dropped from one fork"
                           -- the audit only reads one package at a time, so a
                           flag deleted together with its documentation is
                           invisible to it.

    Run from the repo root:  python tools/parity_check.py
    Exit 0 clean, 1 on any hard failure. Exit 0 with warnings still means the
    tree matches the recorded baseline.

Exit-code contract (mirrors the skills themselves): 0 = parity holds, 1 = drift.
"""

from __future__ import annotations

import hashlib
import json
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


def _anchor_forks() -> list[str]:
    return sorted(d.name for d in ROOT.glob("anchor-*") if (d / "scripts").is_dir())


# --------------------------------------------------------------------------- #
# Tier 1 — byte-identical groups
# --------------------------------------------------------------------------- #
BYTE_IDENTICAL_GROUPS = [
    {
        "name": "anchor engine (all five corner_*.py)",
        "files": [
            "scripts/corner_config.py",
            "scripts/corner_skill.py",
            "scripts/corner_audit.py",
            "scripts/corner_bank.py",
            "scripts/corner_pdf.py",
        ],
        "note": (
            "byte-identical by construction: tools/sync_core.py copies this engine "
            "out of anchor_core/scripts/ into every anchor-* fork, so the only "
            "per-fork file is scripts/identity.py (package name, language key, "
            "config filename, PDF header table)."
        ),
    },
    {
        "name": "anchor editor schemas (both *.schema.v1.json)",
        "files": [
            "assets/corner-config.schema.v1.json",
            "assets/question-bank.schema.v1.json",
        ],
        "note": (
            "byte-identical by construction: tools/sync_core.py copies them out of "
            "anchor_core/assets/. The question-bank schema's own description promises "
            "a repository-level guard for this; this tier is that guard."
        ),
    },
]


def check_byte_identical(forks: list[str]) -> list[str]:
    """Return a list of human-readable failure strings (empty == pass)."""
    failures: list[str] = []
    for group in BYTE_IDENTICAL_GROUPS:
        for rel in group["files"]:
            hashes = {}
            for fork in forks:
                if not (ROOT / fork / rel).is_file():
                    continue
                hashes[fork] = _sha(_read(f"{fork}/{rel}"))
            missing = [
                f"{fork}/{rel}"
                for fork in forks
                if any((ROOT / fork / other).is_file() for other in group["files"])
                and not (ROOT / fork / rel).is_file()
            ]
            if missing:
                failures.append(
                    f"[byte-identical] {group['name']}: {rel} missing in "
                    f"{', '.join(missing)} — every fork in the group must carry it."
                )
            distinct = set(hashes.values())
            if len(distinct) > 1:
                odd = ", ".join(sorted(hashes))
                failures.append(
                    f"[byte-identical] {group['name']}: {rel} differs across "
                    f"{odd} — this file is declared identical; reconcile it or "
                    f"move the language-specific bits into corner_config.py."
                )
    return failures


# --------------------------------------------------------------------------- #
# Tier 2 — required symbols in every fork of a family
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
# Tier 3 — value parity, with an explicit recorded-divergence ledger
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
# Tier 4 — document parity: the forks' skeletons must not drift
# --------------------------------------------------------------------------- #
DOC_PARITY_FAMILIES = {"scoop": ("scoop-", 3), "anchor": ("anchor-", 2)}

# Headings a fork may legitimately lack, family -> heading text -> why. Everything
# else in the skeleton is compared; an entry here is reported on every run so it
# cannot become a silent hole.
DOC_DIVERGENCES: dict[str, dict[str, str]] = {
    # Empty: the anchor forks now carry the same section skeleton (the field-visit
    # scenario and the per-venue hint table were ported to anchor-spanish).
}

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

    Heading wording is deliberately out of scope: the anchor forks name their own
    language in a heading, and the scoop forks word bucket-specific sections
    differently. What must not drift is the shape -- a fork that gains or loses a
    section changes the level sequence -- and the set of `references/*.md` each
    SKILL.md indexes, which is what keeps a sunk section reachable in every copy.
    """
    failures: list[str] = []
    warnings: list[str] = []
    info: list[str] = []
    for family, (prefix, expected) in DOC_PARITY_FAMILIES.items():
        members = [f for f in forks if f.startswith(prefix)]
        if len(members) != expected:
            failures.append(
                f"[doc-parity] {family}: expected {expected} forks, found "
                f"{len(members)} ({', '.join(members) or 'none'}) -- a fork that "
                f"disappeared is drift too"
            )
            continue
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
# Tier 5 — config-shape parity: same structure, per-language values
# --------------------------------------------------------------------------- #
CONFIG_GLOB = "assets/*-corner-config.json"

# Paths whose *keys* are language-specific identifiers
# (`grammar_points.indicatif` / `.indicativo`, phase labels, level bands): the key
# text is masked to `.*` so only "this layer exists and has a fixed inner shape"
# is compared. Add a path here only when the divergence is genuinely the language.
ID_KEYED_PATHS = frozenset({"grammar_points", "style.phase_labels", "vocab_targets"})

# `style.pure_french` / `style.pure_spanish`: one purity switch, named after the
# target language. Same field, so both normalise to `style.pure_*`.
PURE_FLAG_RE = re.compile(r"^pure_[a-z]+$")


def _config_path(fork: str) -> str | None:
    """Repo-relative config path for a fork; None unless exactly one exists."""
    hits = sorted((ROOT / fork).glob(CONFIG_GLOB))
    return hits[0].relative_to(ROOT).as_posix() if len(hits) == 1 else None


def _shape(node: object, prefix: str = "") -> set[str]:
    """Set of key paths; a layer named in ID_KEYED_PATHS collapses to `.*`."""
    out: set[str] = set()
    if isinstance(node, dict):
        for key, val in node.items():
            if prefix == "style" and PURE_FLAG_RE.match(key):
                child = "style.pure_*"
            elif prefix in ID_KEYED_PATHS:
                child = f"{prefix}.*"
            else:
                child = f"{prefix}.{key}" if prefix else key
            out.add(child)
            out |= _shape(val, child)
    elif isinstance(node, list):
        for item in node:
            out |= _shape(item, f"{prefix}[]")
    return out


def _load_config(rel: str) -> dict | None:
    try:
        doc = json.loads(_read(rel))
    except json.JSONDecodeError:
        return None
    return doc if isinstance(doc, dict) else None


def check_config_shape(forks: list[str]) -> list[str]:
    """Compare the anchor forks' config structure, ignoring per-language values.

    Two levels: the global key-path set, and per-question attribute sets keyed by
    the question id (Q1..Qn are stable across the forks). The per-question compare
    exists because a union over list items would hide a flag present on Q7 of one
    fork and absent on Q7 of the other.
    """
    failures: list[str] = []
    loaded = {fork: _load_config(_config_path(fork) or "") for fork in forks}
    loaded = {fork: cfg for fork, cfg in loaded.items() if cfg is not None}
    if len(loaded) < 2:
        return failures
    base = sorted(loaded)[0]
    base_cfg = loaded[base]
    base_shape = _shape(base_cfg)
    base_plan = {
        str(q.get("id")): tuple(sorted(q)) for q in base_cfg.get("question_plan") or []
    }
    for fork in sorted(loaded):
        if fork == base:
            continue
        rel = _config_path(fork) or f"assets/*-corner-config.json ({fork})"
        shape = _shape(loaded[fork])
        extra = sorted(shape - base_shape)
        missing = sorted(base_shape - shape)
        if extra or missing:
            failures.append(
                f"[config-shape] {rel} differs from {_config_path(base)} "
                f"in key structure (only in {fork}: {extra or '-'}; "
                f"only in {base}: {missing or '-'}) -- the two forks must carry the "
                f"same keys; per-language values are not compared"
            )
        plan = {
            str(q.get("id")): tuple(sorted(q))
            for q in loaded[fork].get("question_plan") or []
        }
        if set(plan) != set(base_plan):
            failures.append(
                f"[config-shape] {fork}: question_plan ids {sorted(plan)} != "
                f"{sorted(base_plan)} -- a question was added or dropped in one fork"
            )
            continue
        for qid in sorted(base_plan):
            here, there = set(plan[qid]), set(base_plan[qid])
            if here != there:
                failures.append(
                    f"[config-shape] {fork} question_plan[{qid}]: attributes differ "
                    f"from {base} (only in {fork}: {sorted(here - there) or '-'}; "
                    f"only in {base}: {sorted(there - here) or '-'})"
                )
    return failures


def main() -> int:
    forks = _scoop_forks() + _anchor_forks()
    if not forks:
        print("no fork families found under the repo root", file=sys.stderr)
        return 1

    failures: list[str] = []
    warnings: list[str] = []
    info: list[str] = []

    failures += check_byte_identical(_anchor_forks())
    failures += check_required_symbols(forks)
    f3, w3, i3 = check_value_parity(forks)
    failures += f3
    warnings += w3
    info += i3
    f4, w4, i4 = check_doc_parity(forks)
    failures += f4
    warnings += w4
    info += i4
    failures += check_config_shape(_anchor_forks())

    # files present on disk but covered by no tier -> nudge (not a failure)
    uncovered = []
    for fork in _scoop_forks():
        for py in sorted((ROOT / fork / "scripts").glob("*.py")):
            rel = f"scripts/{py.name}"
            family = REQUIRED_SYMBOLS.get("scoop", {})
            if rel not in family and not any(
                rel in g["files"] for g in BYTE_IDENTICAL_GROUPS
            ):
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
