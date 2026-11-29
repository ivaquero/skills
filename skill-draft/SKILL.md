---
name: skill-draft
description: Turn a workflow or domain knowledge into a Skill package, and make every file in it pass a quality gate before it is saved. Trigger words: create a skill, new skill, write SKILL.md, save this workflow as a skill, edit a skill, validate a skill package, add a file type to the gate.
agent_created: true
---

# skill-draft

Create or modify a Skill package, and make every file in it pass the gate
before it lands on disk.

**Skill type**: process (流程型) — this package owns a workflow and a gate, not
a tone.

## Iron rules

- A file is not done until the gate passes. Run the gate immediately after
  every Write or Edit.
- Use system tools only. Do not install dependencies, and do not add config
  just to downgrade rules.
- Suppress false positives inline, and state why the tool is wrong rather
  than the code.
- Wording and structure are not this skill's concern: how to write steps,
  set pointers, or layer content is all covered by `writing-for-agents`.
  This skill owns only the skeleton and the gate.

## Steps

### Fix the identity

Settle these with the user; none of them is optional.

- `name`: lowercase kebab, and it must equal the package directory name,
  or the skill will not load.
- `description`: one line of capability plus trigger branches, written as
  the words the user would actually say.
- Invocation: leave `description` for skills that the model or another
  skill should trigger automatically; add `disable-model-invocation: true`
  for the ones the user types by hand.
- Type: `constraint` (约束型, owns a tone), `process` (流程型, owns a
  workflow) or `mixed` (混合型). Which one it is decides what to review,
  so state it in the first paragraph of the body — a constraint skill is
  judged on its prohibitions and boundaries, a process skill on its steps
  and completion criteria.

Write nothing else into the frontmatter. `name`, `description` and the
platform fields (`agent_created`, `disable-model-invocation`) are the whole
allowed set, and `skill-frontmatter` in the gate fails on any other key. A
`title` gets read as the document title and demotes the body's H1; `version`
and `tags` and display-name keys only drift out of date.

### Fix the skeleton

```text
<name>/
├── SKILL.md        required
├── scripts/        code that runs deterministically and is rewritten often
├── references/     long specs, loaded on demand
└── assets/         templates and fonts for output, never entering context
```

Create only the directories you need. Something belongs in `references/`
only if the body points to it.

Every package also carries a one-command self-check in `scripts/`, written
with the standard library and running offline. It has to cover at least three
things: package-internal consistency (the docs against the code, `name`
against the directory name), a round-trip over real data, and a comparison
against an external baseline or rule table. The gate in step 4 checks the
files; this checks the package.

### Write the files

Write steps imperatively (verb first), one completion criterion per step,
and push long specs down into `references/`. Scripts inside the package may
use the standard library only, so that the package runs on any machine.

Never write a machine-local absolute path into the body or the scripts
(`C:\Users\...`, `/home/...`). A package gets copied and ported, and a
hard-coded path turns into wrong information the moment it is copied.
Refer to this skill itself with the `<this skill dir>` placeholder, and to
the home directory with `~` or `Path.home()`. The gate's `no-local-paths`
check backstops this.

### Pass the gate

One command runs everything:

```bash
# <this skill dir> is where this skill package lives;
# for a user-level install that is ~/.workbuddy/skills/skill-draft
python <this skill dir>/scripts/verify.py <file-or-dir>...
```

Every type's pipeline has three stages: builtin check, repair, verify.
The repair stage's exit code is ignored; the verify stage must be all zero.
Currently covered: `.py`, `.md`, `.json`/`.jsonc`, the `.ts`/`.js` family,
`.css`/`.scss`/`.less`, `.png`.

To see which rules exist and whether the tools are present, run `--list`:

```bash
python <this skill dir>/scripts/verify.py --list
```

Residual problems come in two kinds.

- The machine cannot fix them: real type errors, `ruff` violations with no
  autofix such as `PERF401`, and the class of `oxlint` warnings that has no
  autofix. Fix those by hand.
- The tool already fixed them: nothing to do, the script has written the
  result to disk.

Rerun the gate after fixing, until the exit code is 0. Exit code 2 means
the gate or the rules table itself is broken.

### Actually run it

The package's entry script must be executed once for real, against a
minimal sample. Static checks cannot catch runtime problems.

```bash
python <skill>/scripts/<entry>.py <minimal-sample>
```

### Report

Give one table with "file / residual problems / gate exit code". Write 0
when there are no residual problems. For compression results, include the
bytes saved.

## Extending

Adding a file type usually means editing `scripts/file-types.json` only,
with no code change.

1. Add a block under `types`: `id`, `suffixes`, plus the two command
   groups `fix` and `verify`. Write commands as arrays; the engine appends
   the file paths at the end.
2. When a tool accepts only some suffixes, also declare its `suffixes`
   under `tools`. The engine validates before running: handing a file to a
   tool that does not accept it fails loudly and exits, instead of
   producing a false failure that can never be fixed.
3. When a tool silently skips files it does not recognize, give it
   `no_target_markers`. Such output is then classified as a rules-table
   error instead of masquerading as a file problem.
4. When you need in-process validation (syntax, parsing, binary
   integrity), add a function in `scripts/checkers.py`, register it in
   `CHECKERS`, and reference it with `{"check": "name"}`; `only` can
   restrict it to specific file names. Checks that are not tied to a
   suffix and should apply to the whole package go into the top-level
   `package_checks`, and the engine runs them over every collected file —
   that is how `no-local-paths` is wired in.
5. A package that ships `scripts/selfcheck.py`, `sm_selftest.py`,
   `corner_audit.py`, `corner_bank.py`, `check_style.py` or `checkers.py` is
   run through `package_selfcheck`, so the gate also fails when that script
   exits non-zero, holds no failure primitive, has no `__main__` guard, or
   prints nothing. A failure primitive is any of: an `assert` statement, a
   `check*()` / `expect()` / `fail()` call, a `fails` or `failures` list that
   is appended to, or a literal non-zero exit. End the run with a summary
   line; a silent exit 0 counts as a broken self-check.

`report_savings: true` makes the engine report byte counts before and
after optimization, which is useful for compression tools.

## Porting an existing Skill to a new corpus

Moving a built skill package from one dataset to another (a different
repo, bucket, or corpus) is not just a path change. The skeleton has
usually internalized the old corpus's shape, and it fails silently once
moved.

1. **Quantify first, then act.** Run the old corpus and the new corpus and
   produce a shape distribution table for each (field occurrence rate,
   dominant values, mechanism and extension share). Editing the recipe
   from impressions only bakes in the old corpus's bias.
2. **Watch for the dominant trait to flip.** The two corpora may have
   opposite shapes. What decides the default recipe is not the average but
   the single most common case. The old default recipe may cover only a
   few percent of the new corpus, and then you need a new recipe rather
   than a parameter tweak.
3. **Over-strict required fields kill the main recipe.** A field that
   virtually always appears in the old corpus may be rare in the new one.
   Leave it in `required` and the main recipe fails to render for most
   cases in the new corpus. Downgrade it to optional and validate on
   demand inside the constructor. A way to expose such over-strict config:
   make the self-check render **using only the parameters the recipe
   itself declares** (`required` ∪ `optional`), so that feeding one extra
   field that should not exist fails immediately.
4. **Samples must really exist.** Every Samples path in the docs must
   resolve to a real file inside the package or in the upstream repo;
   prefer paths inside the package. An invented sample path is worse than
   no sample at all: it makes the next person build against a file that
   does not exist.
5. **One change has to sync three places.** When the recipe directory
   changes, update in order: the recipe directory itself, the recipe
   documentation (decision tree plus sections), and the coverage survey
   document (a new recipe must come with its population evidence in the
   new corpus, meaning the number of manifests that support it). Miss any
   one of them and the self-check assertion "docs cover all recipes"
   stops you.
6. **Hard-coded parsing is a time bomb.** If a parser hard-codes column
   counts, heading levels, or header text, it will break on a new corpus.
   Make it structure-driven instead: recognize headers rather than
   positions, and headings at any level rather than `###`. Add an
   assertion that "rewriting the same line must be byte-identical", to
   protect the columns this skill does not own.

## Gotchas

Nineteen surprises the gate and its tools have produced, one per bullet, live in
`references/gotchas.md`: which `.rumdl.toml` actually wins, how `MD013` measures
width, why `ruff check --no-fix` can still rewrite a file, the `except (A, B):`
PEP 758 trap at `target-version = "py314"`, `ruff format` reaching into `.md`
fences, and the fact that the gate never runs a package's own self-check.
Read it before you debug a red gate; add a new entry there, not here.

## Anti-patterns

- Delivering after editing a file without rerunning the gate, or turning a
  rule off to go green when the gate reports errors.
- Creating `ruff.toml` / `ty.toml` to downgrade the code checks, or relaxing a
  layout rule in `.rumdl.toml` without recording which rule and why. Layout
  rules may be relaxed; content-quality rules may not.
- Writing `description` as an introduction with no branches, so the skill
  never triggers.
- Cramming all long specs into SKILL.md, or conversely stuffing all the
  steps into `references/`.
- Using third-party libraries in package scripts: others cannot install
  them, and the gate cannot run either.
- Putting `# ty: ignore[...]` in the middle of an expression, which
  comments out the trailing `)` along with it.
- Adding behaviour-changing switches such as `--fix-dangerously` to the
  gate for convenience.
- Putting a skill package inside a repo that has its own CI while using
  extensions the host CI scans for data files. Read the host's CI script
  before naming files: the Scoop bucket CI validates "any changed `.json`
  in the repo" against the manifest schema, so non-manifest data files
  have to be named `.jsonc`.
