# Gotchas

One entry per thing the audit engine or its tools have surprised us with, in the order
they were found. Read this before touching a script, a config file, or a gate
result that does not make sense; add a line as soon as a new one shows up.

- **The config that counts is the repo's own `.rumdl.toml`, not this
  machine's user config.** `rumdl` looks for `.rumdl.toml` upward from
  **each file** it is handed, not from the caller's directory, and once it
  finds one it drops the user config (`%APPDATA%\rumdl\rumdl.toml`)
  **whole** instead of merging key by key: any key the project file omits
  falls back to the built-in default, never to the user's value. Here that
  file is the workspace-root `.rumdl.toml`, holding
  `disable = ["MD013", "MD025", "MD029", "MD033"]` and
  `line-length = 120`, so **long lines, repeated H1s, ordered-list
  numbering, and inline HTML do not warn, and the gate will not stop
  them.** Those four rules are off because the repo switched them off, and
  the file ships with the repo, so the same holds for every package here on
  any machine. To judge a package at `rumdl`'s built-in strictness, ignore
  every config file: `rumdl check --no-config <file>` (alias `--isolated`;
  the verify stage has no such switch). Inline overrides survive it, which
  keeps one deliberate threshold while dropping the rest:
  `rumdl check --no-config --config 'MD013.line-length = 60' <file>`.
- `MD013` (only when not disabled) is what forces manual rewrapping. It
  measures display width: CJK characters count as 2 columns, with a
  default limit of 80. And being too wide is not enough on its own; there
  must also be a space at or past column 80. Pure-CJK long sentences
  often do not warn, while long sentences containing English and inline
  code always do. To calibrate the measured width, use an inline threshold
  — with `--no-config`, since this repo disables `MD013`:
  `rumdl check --no-config --config 'MD013.line-length = 60' <file>`. The
  number in the error message is the measured width, more reliable than
  counting by hand. Without `--no-config` the threshold alone reports
  nothing here: a disabled rule stays disabled no matter how low you set
  its limit.
- `MD025` (only when not disabled) is what demotes a body H1: with
  `title:` in the frontmatter, `rumdl` treats it as the document title,
  the body `#` becomes a "second level-1 heading", and `fmt`'s fix is to
  **demote that H1 to H2** — a silent structural change, which only
  demotes and never promotes. This repo's config disables the rule, so the
  effect does not occur here; and SKILL.md's frontmatter writes only
  `name` + `description` with no `title:`, so it stays safe on any
  machine.
- Three configuration traps. First, `rumdl config file` names the file it
  actually loaded, and prints `No configuration file found (using
  defaults)` when there is none — but it answers for the **cwd**: `config
  file` and `config get` resolve upward from the current directory, while
  `check` and `fmt` resolve upward from **each file**. When the two
  disagree, trust the `check` run. Second, `config get` needs a qualified
  key — `global.disable`, not `disable`, which exits 2 with `Unknown key:
  disable. Must be in the form global.key, MDxxx.key, or MDxxx`. The source
  tag on the line (`default` / `project config` / `user config`) is what
  says which file won. To list everything the project file sets in one
  shot, skip the per-key loop: `rumdl config --no-defaults` prints only the
  non-default keys, tagged `[from .rumdl.toml]`. Third, **an unrecognized
  key is ignored**: `rumdl` writes `[config warning] Unknown global option
  in <file>: <key>` to stderr and still exits 0, so a typo is
  indistinguishable from not writing the key at all. Every `rumdl` step in
  the rules table therefore carries `--deny-config-warnings`, which turns
  that warning into exit 2. Two limits on it. It bites only in the verify
  stage: the gate ignores repair-step exit codes, and `--fix` / plain `fmt`
  still write the file before exiting 2. And it covers unknown option
  names, unknown rule names (`disable = ["MD999"]`, `[MD13]`) and unknown
  top-level keys — but **not** a value of the wrong type:
  `line-length = "wide"` is accepted without a single warning. After
  editing config, `get` every key.
- `rumdl fmt`'s exit code does not indicate whether anything changed; only
  `rumdl fmt --check` returns 1 when a change is needed. Calling a file
  clean requires both `check` and `fmt --check`.
- `oxlint` reports rule problems as warnings with exit code 0 by default,
  so running it alone misses warnings. The verify stage must pass
  `--deny-warnings`, or the gate lets unfixed warnings through.
- `oxlint` only accepts the JS/TS family. Handing it `.css` / `.scss` /
  `.less` reports "No files found" and exits 1, which is a false failure;
  CSS goes through `oxfmt` only.
- Suffixes that `oxfmt` does not support fail loudly and exit, so do not
  put things like `.vue` / `.svelte` into the rules table.
- `oxipng` returns 0 whether or not it could still compress, so that
  column cannot be called clean by exit code. Rely on the builtin
  `png-integrity`, which rechecks chunk structure and CRCs.
- `oxipng` only does lossless compression and keeps all metadata by
  default. For smaller files you can add `-s` or raise `-o` by hand, but
  that goes beyond "compression"; do not enable it by default.
- `ruff check` enables 413 rules by default, including `PLW`-style ones,
  far beyond the classic `E4/E7/E9/F`. Verified with `--isolated`: this is
  the built-in default set of 0.16.x.
- **A bare `ruff check` stops being a check once the host config sets
  `fix`.** A repo whose `pyproject.toml` carries `fix = true` or
  `fix-only = true` — this one carries both — turns it into a silent
  rewriter: exit 0, empty output, and the violations drop out of the
  report. `--no-fix` closes only the first half, because `fix-only` is a
  separate key that keeps swallowing unfixable ones. Hence the verify
  stage's `--no-fix --no-fix-only`; drop either flag and the gate can no
  longer fail on a violation that has no autofix.
- `ty check --fix` autofixes very little; a non-zero return is normal and
  the real fixes are manual. ty resolves third-party packages from the
  project root's `pyproject.toml` and `.venv` by default; when a package's
  scripts use only the standard library, no extra flags are needed.
- The gate leaves no trace. Syntax compilation runs through in-process
  `compile()`, and `ruff` and `rumdl` always get `--no-cache`. So no
  `__pycache__`, `.ruff_cache`, or `.rumdl_cache` appears in the package
  directory.
- `no-local-paths` only matches **this machine's real home directory**
  (`Path.home()` and the values of `USERPROFILE` / `HOME`; both slash
  styles, case-insensitive), so the `C:/Users/someone` used as an example
  in docs does not false-positive, and binary files are skipped silently.
  It can stay on by default precisely because it does not false-positive —
  a check that false-positives gets turned off sooner or later.
- `skill-frontmatter` rejects any top-level key outside `name`,
  `description`, `agent_created` and `disable-model-invocation`. The set is a
  constant in `checkers.py` rather than a rules-table entry, so widening it
  takes a code change: the keys it catches are always display names and
  version numbers that no reader consumes, and each one is a claim that
  quietly goes stale.
- Do not remove the syntax-compilation stage. An older `ruff format` used to
  strip the parentheses from `except (A, B):` regardless of target version
  (a bug since fixed), and this stage is what turns that rewrite into a loud
  failure the next time the gate runs.
- At `target-version = "py314"` ruff drops those parentheses *on purpose*
  (PEP 758), and the result parses on 3.14+ only. Code that has to keep
  parsing on an older interpreter therefore avoids the tuple form entirely:
  the `no-local-paths` checker keeps its two failure modes in separate
  `except` clauses, which no formatter rewrites. A bare `# fmt: skip` is the
  other way out, but it stops protecting the line the moment the comment is
  lost, and prose after the directive silently disables it.
- `except-clause-compat` turns that house rule into a gate finding: the
  paren-less form always reports, and the tuple form reports only when the
  nearest `ruff` config resolves to a target that rewrites it, so the check
  stays quiet where the parentheses are safe. `except (A, B) as e:` is exempt
  because the formatter leaves it alone, and the scan is token-based, so the
  pattern quoted in prose or a string literal is not mistaken for code.
- **`ruff format` reaches into `.md` code fences, and in a CRLF package that
  is a line-ending bug wearing a formatting costume.** Fences marked
  `python` / `py` get formatted; those marked `text` or left bare do not.
  The diff then reads as a no-op: the
  `-` and `+` lines are identical to the eye, while the fence's line endings
  really do flip and the package's own line-ending invariant breaks.
  `pyproject.toml` therefore carries `[tool.ruff.format] exclude = ["*.md"]`,
  which keeps markdown out of `ruff`'s reach, so a hand-run `ruff format .`
  no longer edits the docs. Moving `ruff format` into the markdown group
  instead is not the way out: the rules table refuses to load, because a
  step's tool must accept the type's suffixes (`markdown hands .md to ruff,
  which only accepts .py`). Markdown content belongs to `rumdl`; `ruff` only
  ever sees `.py`.
- **A read-only audit still has two ways to write.** `--fix` is the obvious
  one: it runs every repair step in the rules table before re-verifying. The
  quiet one is `--run-selfchecks`: several packages' self-check scripts create
  temporary files or rewrite their own README. The default audit runs neither;
  both flags require approval because an audit that mutates its subject cannot
  be used to decide what to fix.
- **A folded YAML description is one string, not many lines.** Scoop packages
  write `description: >` followed by indented lines, so a checker that only
  reads the rest of the `description:` line sees a single `>` and reports a
  missing trigger branch. `_description_text()` folds the indented lines until
  the next top-level key; the trigger check uses that, not the raw line.
- **Static self-check shape and a live self-check run are different checks.**
  Without `--run-selfchecks` the engine verifies that a registered script has
  a failure primitive, a `__main__` guard, and no syntax errors, but it does
  not execute it. A green static audit therefore says "this script can fail",
  not "this script passed". Say which one the report means.
- **A UTF-8 BOM makes a valid frontmatter look missing.** Decoding with plain
  `utf-8` keeps the BOM as the first character, so `source.startswith("---")`
  fails and the checker reports `frontmatter missing` on a file that has one.
  `_read_text()` uses `utf-8-sig`, which strips the BOM and decodes a BOM-less
  file identically; every checker goes through it, so the fix is in one place.
- **YAML allows `...` to close frontmatter, not only `---`.** A checker that
  looks for a single `FRONTMATTER_END = "\n---"` string reports `frontmatter
  not closed` on a legal `...` block. `FRONTMATTER_END_RE` now accepts both
  closers, and only at a line start followed by a newline or EOF — a `----`
  divider or prose `...` must not silently end the block. Both `_frontmatter_parts`
  and `skill_frontmatter` use the same regex, so body offsets stay consistent.
- **A `": "` inside an unquoted `description` makes a real YAML parser reject the
  whole frontmatter.** The host reads frontmatter with YAML, while
  `skill_frontmatter` only checks that `description:` exists with a regex. A
  plain scalar such as `description: Audit files. Trigger words: audit` is not
  one string to YAML: `": "` starts a mapping value, so `yaml.safe_load` raises
  `mapping values are not allowed here` and the skill cannot load even though
  the checker reports no finding. Quote the value or use a folded scalar.
  `_unquoted_colon_in_description()` now flags exactly the unquoted `": "` /
  trailing-colon form and stays silent for quoted, folded, flow and
  trailing-comment values; the self-check carries all four samples, so
  `python scripts/checkers.py` reproduces both sides.
- **An installed copy can lag the repository and every gate still reads green.**
  The audit walks the repo; the host loads its own skill directory, and nothing
  compares the two. A round of fixes therefore ends with a sync plus a hash
  comparison of both trees — file sets *and* contents, because a missing file
  and a stale file look identical from inside the repo. Until that comparison
  passes, the numbers in the report describe files that are not the ones in use.
- **A hand-run `ruff` drops `.ruff_cache/` inside the installed copy.** The gate
  passes `--no-cache` precisely so nothing is written next to package files; an
  ad-hoc `ruff check <pkg>/scripts/...` does not, and leaves
  `.ruff_cache/{.gitignore,CACHEDIR.TAG,<version>/…}` behind in the copy the host
  reads. Only a file-set comparison catches it — content hashes match, so a
  content-only diff reports the package as in sync.
- **`no-bare-pip` reads the marker nearest the command, not the paragraph.** A
  paragraph-level denial test — the shape `project-py` uses inside its own self-check —
  passes a sentence that commands the interpreter-module form and then disowns the bare
  executable; that exact sentence shipped in three compatibility notes, phrased as
  「不直接调用 `pip`」 while telling the reader what to run instead. Local polarity
  separates them, and a code fence gets no paragraph pardon at all: prose can hedge, a
  runnable line cannot.
- **`uv pip install` contains the word `pip`.** Scanning `\bpip\b` reports the fix as
  the defect and makes the rule unrunnable, because the recommended command is uv's own
  pip-compatible namespace. The check tests what sits *before* the token (`uv `,
  `--without-`, `python3-`), which is also how it stays quiet about
  `python -m venv --without-pip` and an apt package name.
- **A counterexample needs its marker on the same line, and only the explicit set
  counts.** `no-bare-pip` pardons a line carrying `反例` / `错误示范` / `不得照抄` /
  `❌` / `bad:` / `wrong:` so a document can quote the forbidden shape while criticising
  it. Generic denial words (`没有`, `不是`) deliberately do not qualify there: they occur
  in ordinary prose, and treating them as a same-line pardon would let a compatibility
  note describing the old command read as documentation.
- **The engine is subject to its own rule.** `checkers.py` carries the forbidden
  shapes inside self-check fixtures, so each such physical line ends with a
  `# 反例，不得照抄` comment — the marker lives on the source line, not in the string,
  so the fixture still reproduces a violation when it is written to disk and scanned.
- **A code file has no comment exemption, and that caught the engine itself.** The first
  run after tightening flagged a `#` comment in `checkers.py` that quoted the
  interpreter-module form while explaining the rule. That is intended: in a script, a
  string, a comment and a docstring are all text the next agent may copy, and no
  paragraph pardon applies. Describe the shape instead of quoting it, or mark the line.
- **Weak denial words only count ahead of the command; strong ones anywhere.**
  `没有`, `不是`, `不用` are ordinary vocabulary, so treating them as a paragraph-wide
  pardon let a real instruction through: a dependency sentence whose only denial was
  「只是没有侧边书签」 — about a missing bookmark, three clauses later — read as prohibited.
  Splitting the list into strong (`禁止`, `严禁`, `绝不`, `never`, …) and weak, and letting
  strong denials land after the command, keeps the English wording of this repository's
  own rule legal while closing that hole; the live re-scan found two hits the loose
  version had pardoned.
