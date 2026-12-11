---
name: scoop-extras-cn
description: >
  Generate, update and lint Scoop manifests in the extras-cn bucket
  (bucket/*.json): scaffold from recipes, bump version, rehash, lint 23 rules.
  Triggers: scoop manifest, generate/update/lint manifest, checkver, autoupdate,
  hash, version bump, Excavator, extras-cn, scoop-extras-cn, 生成/更新/检查 manifest.
agent_created: true
---

# Scoop Extras CN Manifest Forge

**Skill type**: process (流程型) — a three-command workflow (generate / update /
lint) plus a rule engine; the hard constraints are preconditions, not the point.

Turn "upstream shipped something new" or "upstream shipped a new version" into a
single command. All three trigger commands -- **generate / update / lint** --
share the recipe catalog and the rule engine. Python standard library only, and
everything runs offline except `--checkver`, `--fetch-hash` and `--rehash`.

This is the **Extras-CN** build of the skill, adapted to
`github.com/Scoopforge/Extras-CN` and the copy of that bucket Scoop has
installed. It was ported from the Extras-Plus build.

**Target**: `$env:Scoop/buckets/extras-cn`, the copy of this bucket Scoop has
installed. The path is read from the environment at run time and is never
expanded in this package, so the globally installed skill works on any machine
and from any cwd. `--repo <path>` overrides it.

Package layout:

- `scripts/sm_lib.py` shared layer: paths (including the `$env:Scoop` / `$SCOOP` lookup),
  serialization, the 15 builders, checkver, rule engine, README table sync
- `scripts/scoop_manifest.py` the three-command CLI
- `scripts/sm_selftest.py` self-check: recipes <-> builders, bucket resolution,
  docs <-> code, repo round-trip, lint baseline
- `references/manifest-fields.md` manifest field reference (this repo's rules)
- `references/recipes.md` when each of the 16 recipes applies, and what it emits
- `references/lint-rules.md` the 23 rules and how to fix each one
- `references/gotchas.md` the 21 surprises behind the "Gotchas" section, in full
- `references/cli.md` the flags of all three commands, with the invocations
- `references/coverage.md` the upstream survey behind the catalog, and the gaps
- `assets/recipes.jsonc` the single source of truth for recipes: plain JSON under
  a deliberately non-`.json` name -- see the "Hard constraints" section

Scripts derive the package root themselves, so **they run from any cwd**:

```bash
python scripts/scoop_manifest.py <command> [options]
python scripts/sm_selftest.py
```

Installation location is the host's decision: this repository is the main
source, and the package runs the same from either copy.
Every example below is relative to the package root.

## Hard constraints

- **Output**: `$env:Scoop/buckets/extras-cn/bucket/<app>.json` by default,
  optionally plus a README summary row in the same repo.
  Never write to `bin/`, `scripts/` or `.github/` -- those belong to Scoop's
  official scripts and to the bucket's own CI. The bucket ships
  `scripts/AppsUtils.psm1` (a module manifests import); it is not a file in
  this package and this skill never generates it.
- **Preserve existing order**: `update` only slots **new** fields into their
  canonical position; existing fields keep their place. A full reorder needs
  an explicit `--reorder`.
- **Self-check before writing**: the result goes through the rule engine
  first, and error-level findings block the write (`--force` overrides).
- **`--repo` is accepted before or after the subcommand** and is rarely
  needed: the installed copy of this bucket outranks the cwd, and a `--repo`
  that is not a bucket root is refused rather than trusted -- the "Gotchas" section has
  both symptoms.
- **Never add a `.json` file to this package.** The recipe catalog is data,
  not a manifest, hence `assets/recipes.jsonc`; keep its content strict JSON,
  because the name dodges the CI manifest gate rather than licensing
  comments (`json-parse` in skill-inspect would reject those). The "Gotchas" section has
  the mechanism.
- **README is controlled**: each summary table's header is exactly three
  columns and a missing section skips the sync with an explanation.
  `--section` is validated before anything is written, so a typo fails
  loudly instead of silently doing nothing; what counts as valid is in the
  "Gotchas" section, and the names **this** repo uses are in the "How this repo
  differs from the English-language buckets" section of `references/manifest-fields.md`.

## The three trigger commands

| Command      | Alias   | Job                                                                           |
| :----------- | :------ | :---------------------------------------------------------------------------- |
| **generate** | `gen`   | Build a manifest from a recipe and fill it in, optionally sync README         |
| **update**   | `upd`   | Edit fields / bump version + rewrite URLs / recompute hashes / probe upstream |
| **lint**     | `check` | Run the 23 rules, repair formatting                                           |

All three share the recipe catalog and the rule engine. Shared option
`--repo <bucket repo root>` overrides the target. Every flag of every
command, with the invocations: `references/cli.md`.

## generate

**Settle five things first** and ask the user for anything missing; do not
guess:

1. Who is upstream: a GitHub repo, or a website / own CDN?
2. What ships: portable archive / NSIS installer / InnoSetup / bare exe /
   plugin?
3. Version number (without the leading `v`)
4. Where the entry point is: the exe a shortcut should point at (relative to
   `$dir`, backslashes) and any command-line alias
5. README section: `跨平台` / `Win 专属` / `开源镜像`, optionally narrowed
   with a `####` sub-heading such as `外语学习` or `学术研究` (see the
   "How this repo differs from the English-language buckets" section of
   `references/manifest-fields.md`)

An unknown `--section` is rejected up front with the list of valid values,
rather than writing the manifest and leaving the README untouched. Unsure
about the recipe? Run `--list-recipes` for when each recipe applies, its
parameters and same-kind samples, then compare against
`references/recipes.md`.

**Pick one of three ways to obtain the hash, never invent it**: `--fetch-hash`
streams the download and computes it; `--hash-from-file <path>` uses a package
already on disk; if neither is given, run `bin/checkhashes.ps1` afterwards (the
command prints that hint).

**Tauri `*_x64-setup.exe` has no recipe of its own** -- the "Gotchas" section has the
reason and the workaround.

**Rhythm**: `--dry-run` to preview, then drop it to write and sync the
README, then `lint --name <app>` to confirm.

```bash
python scripts/scoop_manifest.py gen --name myapp --recipe github-nsis-7z \
  --version 3.4.5 --desc "Super app" --homepage https://github.com/o/r \
  --url64 "https://github.com/o/r/releases/download/v3.4.5/app.exe#/dl.7z" \
  --shortcut-exe app.exe --section "外语学习" --dry-run
```

`--from` batches a spec file instead of one app per invocation; the variants
are in `references/cli.md`.

## update

`--set` takes a dotted path and parses the value as JSON, falling back to a
string. New fields land in their canonical key position (`persist` goes
between `extract_to` and `env_set`, not at the end of the file); `--unset`
deletes. `--version <x>` rewrites the old version hard-coded in every
download URL.

```bash
python scripts/scoop_manifest.py upd --name myapp --checkver --apply --rehash
```

`--checkver` understands every form tabulated in the "checkver forms"
section of `references/manifest-fields.md`. **The `{"script": ...}` form
needs a Scoop environment and explicitly reports that it cannot probe
offline**; use `bin/checkver.ps1` instead.

Safety net: the rule engine runs after every change and error-level findings
**block the write** (`--force` overrides); `--dry-run` previews and
`--print-json` dumps the result. `upd` leaves the README alone unless
`--readme` is passed, which syncs it and keeps the existing note column (for
example `by @CronusLM`). The remaining invocation shapes are in
`references/cli.md`.

## lint

```bash
python scripts/scoop_manifest.py lint --name douyin    # a single app
python scripts/scoop_manifest.py lint --fix-format     # formatting only
```

`--fix-format` touches formatting only (indent / CRLF / trailing newline)
and never JSON semantics. Exit code: error-level findings give 1; warnings
alone give 0, or 1 with `--strict`.

Line endings are checked repo-wide, not just per manifest: a full `lint`
also walks the working tree -- skipping `.git/` and the tool caches -- and
reports every text file that is not CRLF, which is what `.editorconfig`
demands for `[*]`. That pass is read-only and reaches into directories this
skill does not own; the traps inside it are in the "Gotchas" section.

Rules and their fixes live in `references/lint-rules.md`; the remaining
flags (`--json`, `--strict`, `--rules`) and the full run are in
`references/cli.md`.

## Boundaries

Not for: installers that need interaction, MSI customisation, or packages with
private unpacking logic beyond `$PLUGINSDIR` (hand-writing is easier); archives
over 2GB (aria2 and hash verification degrade); **32bit architecture** — `arch`
takes `64bit` and `arm64` only, so `url32` / `hash32` are neither accepted nor
emitted; and any change under `bin/`, `scripts/` or `.github/`.

## Gotchas

Twenty-one so far, one per thing this bucket, its CI or the tooling has pulled
on us. **The entries themselves are in `references/gotchas.md`**, written as
Symptom / Cause / Action; the titles below are its index. Read it before
hand-fixing a manifest, and add a line there the moment a new one shows up.

- **A non-manifest `.json` anywhere in this package turns CI red.**
- **The installed bucket outranks the cwd, and a bad `--repo` is refused.**
- **Tauri's `*_x64-setup.exe` has no recipe of its own.**
- **The line-ending pass reaches outside this skill, and it is read-only.**
- **Valid `--section` values come from the README, not from the catalog.**
- **A `{"script": ...}` checkver cannot be probed offline.**
- **The self-check measures the installed bucket, not this package.**
- **Plain `rumdl fmt` litters the directory it runs in.**
- **A vendor CDN can refuse a download URL that lacks its query string.**
- **`releases/latest` means "most recently published", not "newest version".**
- **Tie the checkver tag to the autoupdate tag with a backreference.**
- **GitHub release assets publish their own sha256 now.**
- **A locked-down CDN can refuse the CI runner while accepting this machine.**
- **A Chinese WAF can cut the TLS handshake for the runner alone.**
- **An `autoupdate.url` without any `hash` crashes Excavator on `Get-Member`.**
- **A vendor CDN can throttle concurrent fetches, and that breaks a probing checkver.**
- **A derived package can lag its own main version.**
- **Version strings on SPA sites must be mined, not scraped.**
- **An empty `changed` list used to swallow `--readme`.**
- **`checkver.script` is PowerShell, and it hides two traps.**
- **Upstream can repack the same version, silently invalidating the hash.**

## Maintenance

```bash
python scripts/sm_selftest.py            # full self-check (offline)
python scripts/sm_selftest.py --verbose  # print every detail
```

The default target is the same bucket the skill writes to, so
`$env:Scoop/buckets/extras-cn` needs no `--repo`; pass one only to point at a
different checkout.

The self-check has 8 groups, in run order: recipe catalog shape, recipe <->
builder coverage both ways and the no-`.json` guard -> bucket resolution
(`$env:Scoop/buckets/extras-cn` is the default target, `--repo` overrides it,
and no hard-coded Scoop root appears anywhere in the package) -> virtual
rendering of all 16 recipes -> README summary-table dialects (this repo's
four-column tables alongside the English ones) -> repo serialization round-trip
-> README table round-trip and row-insert idempotence -> the lint baseline over
the real bucket -> docs <-> code consistency (`lint-rules.md` matches `RULES`
word for word, `recipes.md` maps one-to-one onto `recipes.jsonc`,
`SKILL.md`'s `name` equals the directory name, and every `references/*.md` is
indexed by `SKILL.md`).

**Adding a recipe** (4 steps, and the self-check catches omissions): add an entry
to the `recipes` array in `recipes.jsonc` (`id` / `label` / `when` /
`builder` / `required` / `refs`) and document any new parameters in `param_docs`
-> register
a builder of the same name in `BUILDERS` in `sm_lib.py` -> add a `## <recipe id>`
section to `recipes.md` -> run `sm_selftest.py`.

**Adding a rule**: change `RULES` in `sm_lib.py` and the table in
`lint-rules.md` together, keeping the wording identical.

**Editing docs**: every markdown file in the package passes `rumdl check`;
finish with `rumdl fmt --no-cache` (the "Gotchas" section). Tables here routinely run
past 80 columns -- the repo's `.rumdl.toml` disables `MD013`, so that is
fine.
