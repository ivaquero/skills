# Gotchas

One entry per thing the bucket, its CI or the tooling has surprised us with. Add
a line as soon as a new one shows up -- this is where the density is.

- **A non-manifest `.json` anywhere in this package turns CI red.**
  Symptom: CI fails on a file that is plainly not a manifest.
  Cause: the bucket CI hands Scoop's manifest gate every changed path matching
  its `*.json` include pattern -- a `-like` match on the repo-relative path,
  anywhere in the tree, so the `-Path` argument narrows nothing -- and validates
  each against `schema.json`.
  Action: keep data in `assets/recipes.jsonc` (or a `.py` module). The suffix is
  the whole point -- `*.json` does not match `.jsonc` -- and the content stays
  strict JSON, since the rename dodges the gate rather than licensing comments
  (`json-parse` in skill-inspect would reject those).
- **A resolved `$Scoop` path anywhere fails the self-check.**
  Symptom: `sm_selftest.py` reports a literal `<drive>:\...\buckets\...`.
  Cause: the environment is read on every run precisely so that one package
  works on every machine; a stored copy breaks that promise.
  Action: read `SCOOP`, then `Scoop`, at run time; never bake the result in.
- **`arch 32bit` is refused on purpose, and upstream still carries it.**
  Symptom: passing `32bit` fails with a deliberate message rather than a generic
  typo complaint.
  Cause: this bucket ships 64bit and arm64 only, so there is no `--url32` /
  `--hash32` to accept it.
  Action: use `64bit+arm64`. The 528 upstream files that still declare `32bit`
  are survey data in `references/coverage.md`, not a supported option.
- **A `{"script": ...}` checkver cannot be probed offline.**
  Symptom: `--checkver` reports that it cannot probe the manifest.
  Cause: the script form needs a live Scoop environment, which the command does
  not have.
  Action: run `bin/checkver.ps1` instead.
- **`"checkver": "github"` reads `homepage`, never the download URL.**
  Symptom: `ERROR <app> checkver expects the homepage to be a github
  repository`, then a 404 against `<homepage>/releases/latest`.
  Cause: the string form takes the repo from `homepage` alone, so a project
  whose homepage is a Pages site or its own domain breaks it -- `moviebox` and
  `music-dl` both did, while `lint` stayed green because this skill's probe
  falls back to the repository in the download URL.
  Action: use `{"github": "https://github.com/o/r"}` and leave `homepage`
  pointing at the real site.
- **A `checkver` that scrapes an HTML page can go quiet.**
  Symptom: `couldn't match '<regex>' in <url>` -- no update, no 404, no clue.
  Cause: the page now renders its list client-side, so the version never
  reaches the HTML; `anaconda.org/conda-forge/micromamba/files` did this to
  `micromamba`.
  Action: find the JSON endpoint behind it. For anaconda that is
  `api.anaconda.org/release/<owner>/<package>/latest`, which lists only the
  newest release's distributions and is roughly 180x smaller than the full
  file listing.
- **The self-check measures the installed bucket, not this package.**
  Symptom: `sm_selftest.py` fails on a manifest you have never touched.
  Cause: the round-trip and lint-baseline groups read
  `$Scoop/buckets/main-plus`, which grows with every autoupdate commit -- the
  package ships no bucket of its own.
  Action: read the failure as news about the bucket rather than a broken skill;
  the package groups (catalog, docs, name) are the ones judging the package.
- **The line-ending pass reaches outside this skill, and it is read-only.**
  Symptom: `lint` reports files under `bin/`, `scripts/` and `.github/`.
  Cause: `W112` walks the whole working tree, because `.editorconfig` demands
  CRLF for `[*]`; those directories belong to Scoop and to the repo's CI.
  Action: leave them alone. `--fix-format` normalises only the two things this
  skill owns, `bucket/*.json` and `README.md`, and a README sync writes CRLF
  unconditionally, so it cannot quietly strip the endings from a file it only
  meant to add one row to.
- **`github-cli-archive` refuses a shortcut.**
  Symptom: a package that genuinely ships a desktop app cannot use the obvious
  recipe.
  Cause: this bucket is bin-first -- 39 of its 40 packages install through `bin`
  and it declares no `shortcuts` at all -- so the recipe declines one on
  purpose.
  Action: read the refusal as the signal that the package is not a CLI tool, and
  pick a recipe that emits `shortcuts`.
- **The rule engine has a blind spot: archive format versus `autoupdate`.**
  Symptom: `lint` is green, yet the installed build is the wrong one.
  Cause: no rule compares the install archive's extension with the URL
  `autoupdate` points at. `typst-ts` installs from a `.zip` while its
  `autoupdate` points at a `.tar.gz`.
  Action: check that pair by hand.
- **A release that renames its assets breaks `autoupdate`, and no rule sees it.**
  Symptom: Excavator reports `URL ... is not valid`, then
  `ERROR Could not update <app>, hash for <file> failed!`.
  Cause: the manifest's `autoupdate.url` still spells the old asset name, so
  the built URL 404s. `sttr` renamed `sttr_<version>_windows_amd64.zip` to
  `sttr_Windows_x86_64.zip` at 0.2.28 and the manifest sat at 0.2.24.
  Action: compare the URL against the release's asset list
  (`gh api repos/<o>/<r>/releases`), then rehash from the same release. Read
  the new name literally -- do not carry `$version` into the file name.
- **Upstreams that publish tag-only releases make `checkver: "github"` chase
  a version with no binaries.**
  Symptom: Excavator bumps the version, then `Could not update <app>`.
  Cause: `github` reads the newest release, whatever it contains; `shimmy`
  shipped v2.6.2-v2.6.4 with an empty asset list, so only v2.6.1 was
  installable.
  Action: point `checkver.url` at the releases API and match on an asset URL
  instead of the tag -- `/download/v([\d.]+)/<asset>\\.exe` picks the newest
  release that actually ships the file.
