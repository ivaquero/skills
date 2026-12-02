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
- **The installed bucket outranks the cwd.**
  Symptom: run the script from inside a different checkout of this bucket, pass
  no `--repo`, and the manifest lands in the installed copy.
  Cause: the resolution order is `--repo`, then the installed copy under
  `$env:Scoop/buckets/extras-plus`, then a walk up from the cwd -- this build
  deliberately prefers the copy Scoop has installed.
  Action: pass `--repo <path>` whenever you mean the checkout you are standing
  in.
- **The line-ending pass reaches outside this skill, and it is read-only.**
  Symptom: `lint` reports files under `bin/`, `scripts/` and `.github/`.
  Cause: `W112` walks the whole working tree, because `.editorconfig` demands
  CRLF for `[*]`; those directories belong to Scoop and to the repo's CI.
  Action: leave them alone. `--fix-format` normalises only the two things this
  skill owns, `bucket/*.json` and `README.md`, and a README sync writes CRLF
  unconditionally, so it cannot quietly strip the endings from a file it only
  meant to add one row to.
- **README recognition is exact, and an unknown table is skipped.**
  Symptom: a summary row never appears, and nothing is reported as wrong.
  Cause: the header must be exactly the three columns
  `App / Auto-Update ? / Note`; anything else is left untouched rather than
  guessed at, and a missing section skips the sync with an explanation.
  Action: match the existing header -- centering already matches this repo's 5
  tables byte for byte, so an inserted row never disturbs the others.
- **A `{"script": ...}` checkver cannot be probed offline.**
  Symptom: `--checkver` reports that it cannot probe the manifest.
  Cause: the script form needs a live Scoop environment, which the command does
  not have.
  Action: run `bin/checkver.ps1` instead.
- **A `{"script": ...}` checkver still downloads `checkver.url` first.**
  Symptom: the script is never reached -- Excavator reports the download error
  (`The SSL connection could not be established`, `URL <homepage> is not valid`)
  even though the script reads a completely different URL.
  Cause: `bin/checkver.ps1` fetches `checkver.url`, falling back to `homepage`
  under its "Not Specified" branch, and `continue`s on a transport error
  *before* `Invoke-Command` runs the script. A dead homepage therefore sinks a
  script checkver that never uses it (`zlibrary`, whose only reachable upstream
  host is the CDN).
  Action: add a `url` that answers 200 and is cheap -- the script overwrites
  `$page`, so the body is discarded (`https://s3proxy.cdn-zlib.sk/`, 615 bytes).
  Then probe it with `bin/checkver.ps1`: without that fetch step the script is a
  no-op and the symptom looks like a script bug.
- **A prefixed tag or a rolling `latest` release defeats the built-in regex.**
  Symptom: `couldn't match '/releases/tag/(?:v|V)?([\d.]+)' in
  https://api.github.com/repos/o/r/releases/latest`.
  Cause: the default `github` regex assumes the tag is `v<digits>`. Tags such as
  `open-design-v0.24.1` / `note-gen-v0.37.1` never match, and a `/releases/latest`
  that points at a rolling release (`vsnapshot`, `web-39e6ba2f`) never matches
  either -- even when the real versions sit right below it.
  Action: move the endpoint into `checkver.url` and either anchor on
  `"tag_name\"\\s*:\\s*\"<prefix>v([\\d.]+)\""`, or point at the releases *list*
  with `/releases/tag/v([\\d.]+)` -- `Match` takes the first hit in document
  order, so a rolling release is simply skipped (`watt-toolkit`, `linkandroid`).
- **A dash-suffixed version gets truncated, and the truncated URL 404s.**
  Symptom: the app is reported a version that does not exist, the download 404s,
  and Excavator fails with `Could not update <app>`.
  Cause: `jupyterlab-desktop` tags are `v4.6.3-1`; the built-in regex stops at
  the dash and yields `4.6.3`.
  Action: capture the suffix explicitly --
  `"regex": "tag_name\"\\s*:\\s*\"v?([\\d.]+(?:-\\d+)?)\""` -- and read the W107
  warning as a nudge to double-check the comparison, not as a blocker.
- **Upstream can retire the GitHub release assets, or move the repo.**
  Symptom: the API lists a release with an empty `assets` array, or the asset
  names change between versions; hash extraction finds nothing and the fallback
  download 404s.
  Cause: `aionui` moved its installers to `static.aionui.com/releases/$version/`
  and left a note in the release body; `mistweaverco/bananas` renamed itself to
  `dont-be-evil-company/p2p.kiwi` and renamed every asset
  (`bananas-setup_x64.exe` -> `p2p-kiwi-setup_x64.exe`, entry exe
  `bananas.exe` -> `p2p-kiwi.exe`); `debpalash/VoiceStudio` kept its repo, its
  `v` tag and its version scheme but repackaged Tauri -> electron-builder
  between 0.5.3 and 0.5.4, so its MSI (`VoiceStudio_0.5.3_x64_en-US.msi`, still
  published under v0.5.3) stops existing from v0.5.4 on.
  Action: read the release body first, then the project site's JS bundle -- the
  download template is usually a one-liner in it. Rewrite `url` + `autoupdate`,
  and fix `shortcuts` / `bin` when the entry exe was renamed too. Non-GitHub URLs
  get their hash by downloading, which is fine. When `checkver` is healthy and
  only the download 404s, diff the asset list of the last few releases to find
  the migration point instead of trusting the latest one: `voicestudio` 0.5.6
  needed `VoiceStudio-Electron-$version-win-x64.exe#/dl.7z` plus a `shortcuts`
  retarget, `PFiles\VoiceStudio\omnivoice-studio.exe` -> `VoiceStudio.exe`.
- **electron-builder leaves files outside `app-64.7z`, and `extract_dir` drops
  them.**
  Symptom: the app installs and launches, but a bundled sample the vendor
  installer would have placed is missing.
  Cause: the outer NSIS archive of `VoiceStudio` 0.5.6 carries
  `$PLUGINSDIR\app-64.7z`, the `$R0` uninstaller slot *and* plain
  `resources\backend\assets\samples\...`; the dominant
  `extract_dir: "$PLUGINSDIR"` idiom keeps only the first and discards the rest.
  Action: read `7z l` of the installer for top-level entries other than
  `$PLUGINSDIR` -- the inner payload holds only the sample metadata, not the
  clips. When such entries exist, drop `extract_dir` / `extract_to` and clean up
  from `post_install` instead, the shape `ecopaste` and `notegen` use, adding
  the `$R0` slot to the paths it removes.
- **`upd --readme` only fires when another field changed.**
  Symptom: `upd --name X --readme --section "General Use"` prints
  `nothing to change.` and the README keeps its old row.
  Cause: `_sync_readme` sits after the `if not changed: return 0` early exit.
  Action: pair it with a harmless `--set` -- re-setting the same `homepage`
  counts as a change and rewrites identical bytes.
- **Probing versions for real: use the bucket wrapper, with a token.**
  Symptom: `Cannot bind parameter because parameter 'Dir' is specified more than
  once`, or every `api.github.com` URL is reported invalid.
  Cause: `bin/checkver.ps1` in the bucket already forwards `-Dir $dir`, and
  Scoop's `Get-GitHubToken` reads `$env:SCOOP_GH_TOKEN` / `scoop config GH_TOKEN`
  -- not `GITHUB_TOKEN` -- so unauthenticated API calls hit 60/h.
  Action: `$env:SCOOP_GH_TOKEN = (gh auth token)`, then `.\bin\checkver.ps1`
  with no `-Dir`, redirecting `*> $out` because the PowerShell tool drops stdout;
  the file is UTF-16, so decode it before reading. Expect two to four apps per
  run to die with `WebClient 请求期间发生异常` -- this network does that.
- **GitHub's own `digest` is the hash source, so nothing needs downloading.**
  Symptom: none -- this is the cheap path.
  Cause: `get_hash_for_app` runs
  `$..assets[?(@.browser_download_url == '<url>')].digest` against
  `api.github.com/repos/o/r/releases` for every `releases/download/` URL, and
  `sha256:<hex>` normalises to the bare digest.
  Action: pre-fill `hash` from the API instead of downloading a 600 MB
  installer, then spend the download on `7z l` instead: the inner payload name
  differs per version and per architecture (`app-64.7z` on x64 but
  `app-arm64.zip` on arm64 in `aionui` 2.2.2), and only listing the installer
  proves a manifest's `installer.script` still matches.
- **The self-check measures the installed bucket, not this package.**
  Symptom: `sm_selftest.py` fails on a manifest you have never touched.
  Cause: the round-trip and lint-baseline groups read
  `$Scoop/buckets/extras-plus`, which grows with every autoupdate commit -- the
  package ships no bucket of its own.
  Action: read the failure as news about the bucket rather than a broken skill;
  the package groups (catalog, docs, name) are the ones judging the package.
- **`/releases/latest` 404s when every release is a prerelease.**
  Symptom: `api.github.com/repos/o/r/releases/latest` returns 404 even though
  `/releases` lists tagged builds, so a plain `checkver: github` cannot run.
  Cause: GitHub excludes prereleases from the `latest` endpoint; when every tag
  is a beta build (`ohmygame` v0.0.0-beta.*), there is no "latest" release.
  Action: point `checkver.url` at `/releases?per_page=10` and capture the full
  prerelease suffix in the regex, e.g. `v(\d+(?:\.\d+)*(?:-[\w.]+)?)`.
- **Global `--repo` after a subcommand is parsed as `--repo-url`.**
  Symptom: a generated manifest has `"checkver": {"github": "<bucket path>"}`
  instead of the upstream repository URL.
  Cause: the subparser's `--repo-url` accepts the abbreviation `--repo`, so the
  bucket path overwrites `repo_url`.
  Action: put the global `--repo <path>` before `gen` / `upd` / `lint`, and keep
  `--repo-url <url>` after the subcommand.
