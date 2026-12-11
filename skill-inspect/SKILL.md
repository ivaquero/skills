---
name: skill-inspect
description: "Audit existing Skill packages against the repo's hard rules and report findings without changing files. Trigger words: audit skill, inspect skill, review a skill package, check SKILL.md, skill compliance, 审核 skill, 检查 skill, 校验 skill 包, 审查 SKILL.md, skill 合规."
agent_created: true
---

# skill-inspect

Audit existing Skill packages, report every finding with evidence, and change
nothing until the user says which item to fix.

**Skill type**: process (流程型) — this package owns an audit workflow and a
read-only engine, not a tone.

## Iron rules

- Read-only is the default. Never pass `--fix` before the user has approved a
  concrete finding.
- Each finding cites a file and line, a checker name, or verbatim tool output.
  "It looks wrong" is not a finding.
- Separate hard-rule failures, suggestions, and manual judgements. Never present
  a heuristic as a hard rule.
- Do not disable, downgrade, or suppress a rule to make an audit green. Record
  why a tool is wrong, inline, at the point where it is wrong.
- The report comes before any repair. A fix without an approved finding is an
  unauthorized edit.

## Steps

### Fix the scope

Collect the package directories to audit. With no arguments, find every
`SKILL.md` under the current repository and audit each parent directory. With
arguments, use exactly the paths given. Never expand the scope to a personal
directory or a global install link farm; ask first when the target is unclear.

Completion: the list of package paths is written down before any check runs.

### Run the deterministic audit

```bash
python <this skill dir>/scripts/verify.py <package-or-file>...
```

The default run is read-only: builtin checks and verify-stage tools only, with
no repair step. `--list` prints the rules table and tool availability.
`--run-selfchecks` also executes each package's own self-check; those scripts
may write files, so use it only after approval. `--fix` runs the repair steps,
then re-verifies; it is the opt-in repair mode, not the audit mode.

Exit codes: `0` no residual problems, `1` findings to report, `2` the engine or
its rules table is broken. A code `2` is an infrastructure failure, not a
package defect — fix the engine before reporting package results.

Completion: one audit line per package, plus the full finding text for every
non-zero result.

### Judge what a script cannot see

Read the package's `SKILL.md` against `docs/basics.md` and record a judgement
for these items. Mark them `manual` in the report; do not pretend a script
decided them.

- Boundary: does the three-question test pass, is one sentence enough to say
  what it does, and is any step just a raw pass-through to an existing tool?
- Trigger: does `description` actually contain the words a user would say, and
  would a plausible non-matching request stay untriggered?
- Writing: does every step start with a verb and carry a testable completion
  criterion?
- Orchestration: are intermediate artifacts, paths, and pause points named?
- Length: run `python tools/tokencheck.py` — it fixes the token formula, compares
  against the soft 5000 token / 500 line threshold, and checks the ending carries a
  `篇幅说明`; exit 1 means over the line with no reason given. Do not re-derive the
  count by hand, and do not accept a number in prose that the tool did not print.

Completion: every manual item has either a verdict with evidence or an explicit
`not assessed` note with the reason.

### Write the report

Give one table with columns `package / check / verdict / evidence / action`.
Use `PASS`, `FAIL`, `WARN`, or `manual` for the verdict; write `-` for action
when no fix is proposed. Put hard-rule failures first, then suggestions, then
manual items. A clean package still gets a row with `PASS` and `0` findings.

Completion: every package in scope has a row for each failed check, and no
action appears without an approved finding behind it.

### Fix approved items only

For each finding the user explicitly approves, rerun with `--fix` limited to
that path:

```bash
python <this skill dir>/scripts/verify.py --fix <approved-package>
```

Rerun the read-only audit afterwards and report the before/after exit codes.
If the approved item is a self-check defect, add `--run-selfchecks` so the
corrected script actually runs. Never treat a silent exit 0 as a pass: a
self-check must be able to fail and must print a summary.

Completion: every fix has the user's approval in the conversation, the
read-only rerun exit code, and the list of files the repair touched.

### Close the review ledger

When the audit is tracking `docs/skill-review.md`, remove only the entries that
were just verified as fixed. Leave unapproved and unresolved entries in place.

Completion: the ledger contains no resolved entry, and no unresolved entry was
deleted.

## What the engine checks

| Group         | Checks                                                                     |
| :------------ | :------------------------------------------------------------------------- |
| Identity      | frontmatter keys, `name` equals directory name, `description` exists       |
| Trigger       | description has a trigger branch, including folded YAML descriptions       |
| Structure     | body declares skill type, `references/` has no dead files, no empty dirs   |
| Portability   | no machine-local absolute paths                                            |
| Scripts       | stdlib-only imports, syntax compilation, ruff + ty, no bare `pip`          |
| Verification  | self-check has a failure primitive, a `__main__` guard, and printed output |
| Data / assets | JSON parses, PNG chunks and CRCs hold                                      |

The rules table lives in `scripts/file-types.json`; add a file type by adding a
block there, not by adding a branch to the engine.

## Extending

To add a deterministic check, write a `(Path) -> list[str]` function in
`scripts/checkers.py`, register it in `CHECKERS`, and point a `builtins` entry
in `file-types.json` at its name. Use `package_checks` when the check needs the
whole package, and `only` when it applies to a single file name such as
`SKILL.md`. Add a positive and a negative sample to `checkers.py`'s own
`self_check()` — a checker with no failing sample has never been proven to
fail.

## Python packages

`no-bare-pip` scans every file in the package, not only the prose: the shape that
actually shipped here was an error string printing an install command, which the next
reader copies verbatim. `references/python-packages.md` holds the uv routes, the
pardons, and the writing convention — a literal counterexample needs `❌` or `反例` on
its own line, because the test reads the marker nearest the command, and only an explicit
prohibition (`禁止`, `绝不`, `never`) elsewhere in the paragraph outweighs it.

## Gotchas

Tool quirks and past surprises live in `references/gotchas.md`, one per entry.
Read it before debugging a red result or changing a rules table. Found a new
one? Add it there, not here.

## Anti-patterns

- Passing `--fix` to "see what happens", or fixing before reporting.
- Turning off a rule, deleting a failing sample, or calling an untested
  checker green.
- Reporting a heuristic as a hard rule, or a hard rule as a suggestion.
- Auditing a directory the user did not name, or silently widening the scope.
- Deleting review-ledger entries that were never fixed.
- Hard-coding a machine path into a checker or a sample.
