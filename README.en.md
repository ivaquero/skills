# skills

[中文](README.md) · [Design notes](docs/design.en.md)

A collection of my daily Agent Skills.

Design principles, implementation trade-offs, algorithms and flowcharts are in [docs/design.en.md](docs/design.en.md); the last column of the contents table links straight to each section.

Each skill is a self-contained package: a `SKILL.md` that the model loads on demand, plus `scripts/` (deterministic code), `references/` (long specs, read only when needed) and `assets/` (templates and data that never enter context). A skill's `name` in its frontmatter must equal its directory name, or it will not load.

This repo is the main working copy. A skill becomes available to WorkBuddy once it sits in a skills directory the app scans, and the two candidate locations differ in scope:

| Level   | Path                                  | Availability                                                   |
| :------ | :------------------------------------ | :------------------------------------------------------------- |
| User    | `~/.workbuddy/skills/<name>/`         | Every project on this machine                                  |
| Project | `<project>/.workbuddy/skills/<name>/` | That project only, and shared with anyone who gets the project |

A skill's directory name and its frontmatter `name` must match, or it will not load.

## Installing a skill

### Put the package where the app looks

The simplest install is a copy — WorkBuddy scans the directory tree on each launch, so a plain copy works with no further steps:

```bash
cp -r <skill> ~/.workbuddy/skills/<skill>            # user level, all projects
cp -r <skill> <project>/.workbuddy/skills/<skill>    # project level, that repo only
```

To keep one editable copy instead, link to it rather than copying:

```powershell
# Windows: a directory junction needs no administrator rights
New-Item -ItemType Junction -Path "$env:USERPROFILE\.workbuddy\skills\<skill>" -Target "<repo>\<skill>"
```

```bash
# macOS / Linux
ln -s "<repo>/<skill>" ~/.workbuddy/skills/<skill>
```

### Install with npx

For a skill that already lives in a public Git repository or on a marketplace, the `skills` CLI does the fetch and the placement in one step, so nothing has to be copied by hand:

```bash
npx skills find "keyword"                        # search interactively
npx skills add <owner>/<repo> -g -y              # every skill in a repo, user level
npx skills add <owner>/<repo>@<skill-name> -g -y # one named skill
npx skills add <owner>/<repo> -y                 # project level (the default)
```

## Using a skill

None of these skills needs an explicit command to fire. None declares `disable-model-invocation`, so WorkBuddy loads one by matching your wording against the `description` and its trigger words. Two things follow from that: phrasing the request in the vocabulary the skill already lists is what makes it load, and naming the skill outright is the way to force it when a request could plausibly match more than one.

The examples below use each skill's own trigger words. Where a skill wraps a CLI, the invocation it will build is shown too, since knowing the shape of an exact call is often more useful than knowing the trigger phrase.

### skill-inspect

Triggers: *audit skill, inspect skill, review a skill package, check SKILL.md, skill compliance.*

```text
Audit the media-merge skill and list every finding.
```

```text
Inspect every skill in this repo, but do not change any files yet.
```

```text
I approve the dead references finding; fix just that one and re-audit.
```

The third one is the repair path: the default run is read-only, `--fix` runs only for a finding the user has explicitly approved, and the read-only audit runs again afterwards.

### docs-enhance

Triggers: *optimize docs, enhance documentation, restructure docs, split README, split technical doc, docs enhance, docs restructure, user-friendly docs, documentation audit.*

```text
Optimize this README and all docs; keep them focused and user-friendly.
```

```text
Split technical.md into design.md and development.md by content.
```

```text
Check whether the test counts in the docs match the code, then fix the drift.
```

This is not a prose-polishing skill: its iron rules are "every number in the docs comes from a command", "never retype large bodies of text", and "three checks before you call it done". The first example asks the language direction once (keep original / full Chinese / mixed), then splits by reader — README stays user-facing, engineering detail moves down. The second uses `split_doc.py` to cut at heading boundaries, renumber sections and anchors, run a conservation check, and leave a redirect stub at the old path. The third actually runs the tests and `grep` for authoritative values; real catches include "docs said 118, actual 145" and "six suites Qt-free, but clipboard imports PySide6".

### docs-summarize

Triggers: *thesis summary, chapter summary, knowledge-point notes, reading notes, organise by chapter, close reading, docx summary, per-chapter markdown, merge markdown, export PDF, plus the Chinese terms for summarising a long document volume by volume.*

```text
Turn these docx volumes into per-chapter knowledge summaries and mark the gaps honestly instead of inventing them.
```

```text
Merge the chapter markdown files in order and export a PDF with a cover, a table of contents and bookmarks.
```

Reconnaissance before reading: `--peek 3` prints the opening and closing paragraphs of every volume, which is how a break between volumes gets caught — the summary must name the missing range, and anything rebuilt has to say so. The rhythm is "read a chapter, write its markdown right away"; leaving the writing until the end loses detail. The two heavy scripts need python-docx / reportlab / fonttools, so they live as complete templates under `references/` rather than in `scripts/`, which the repo keeps standard-library-only; PDF side bookmarks additionally need pymupdf, and without it the file still builds with one line of notice.

### media-merge

Triggers: *merge video, merge audio, join, concatenate, append a clip, merge music, merge in groups, merge by range, ffmpeg merge, concat, extract and merge audio tracks, mismatched frame rate, mismatched resolution, mismatched sample rate, plus the Chinese terms for merging and stitching media.*

```text
Merge conquer-1 and conquer-2 into one video.
```

```text
Check the frame rate and resolution first, then stitch video-01 through video-11.
```

```text
Show me the parameters for these 34 clips; I'll decide whether to split them into three groups.
```

```text
Merge these m4a files into a single mp3 without dropping the bitrate.
```

```text
Append family.mp4 to the end of family-merged.mp4.
```

The third one is the interactive path: table first, then the grouping question, and nothing runs until the user agrees. The fifth lands in the cheapest tier: same geometry, different codecs, so only the 4.5-minute newcomer is re-encoded and the 24.5-minute main part keeps its original bitstream. The fourth works the same way — four m4a files share a sample rate and only one is 48 kHz, so just that one gets re-encoded.

### docs-scrape

Triggers: *scrape an article, save a web page, export an article, article to markdown, article to pdf, download a tweet, save a tweet, X long-form post, twitter post, x.com link, extract body text, web archive, offline reading, plus the Chinese terms for the same actions.*

```text
Grab this X long-form post into a local folder, text and images both.
```

```text
Save this page as markdown; skip the images if they won't download.
```

```text
Check which of these domains are reachable before deciding how to fetch.
```

```text
Fetch it and give me a PDF too — I want to send it to a colleague.
```

The first one takes the X channel: the body lives in `article.content.blocks` inside the API JSON, so fetching the page itself yields an empty shell. The second adds `--no-images`, which leaves remote URLs in the document — that folder is then no longer self-contained. The third is probe mode: `000` means unreachable, not 404, and swapping the endpoint beats swapping the tool. The fourth adds `--pdf`: outputs are named after the article title (`<title>.md` / `.html` / `.pdf`), and the PDF is printed by the local Chrome against the same stylesheet, so it matches the reading view. An existing archive gets a PDF through the `pdf` subcommand: it reads the md only, re-fetches nothing, and names the file after the H1.

### project-py

Triggers: *Python, py, ruff, ty, lint, micromamba, mamba, conda, uv, matplotlib, subplots, dead code, plus the Chinese terms for type checking, package management, running a script, virtual environments and dead code.*

```text
Add error bars to these plots and clean up the figure code.
```

```text
I need scipy for the next section — set it up.
```

```text
Lint and type-check the python/ directory.
```

```text
Run code/fit_model.py.
```

The second is worth noting: this skill will not install anything until it has asked which of `micromamba` / `uv` you want, and which environment by name — `pip install` is refused outright, and a package that exists in no environment at all is a reason to stop and report, not a licence to reach for pip. The fourth shows the same gate on the running side: a script whose imports reach past the standard library does not run until the environments on the machine have been probed and you have picked one in a prompt — and that prompt always offers a pause-and-install-it-yourself way out, which returns the install to you rather than opening the pip door.

### project-tex

Triggers: *LaTeX, latex, tex, begin, aligned, bmatrix, vmatrix, mathrm, atop, plus the Chinese terms for formula, matrix, determinant, equation system and piecewise function.*

```text
Reformat this LaTeX derivation as a multi-line formula, picking the environment by meaning.
```

```text
Write up this piecewise function in LaTeX, with a matrix to go with it.
```

```text
Check the LaTeX in this formula.
```

The third is the mechanical half: it runs `python <this skill dir>/scripts/check_style.py <file>`, which is report-only and exits 0 when clean. The script knows Markdown as well as `.tex` — it finds math inside `$…$`, `$$…$$`, `\(…\)`, `\[…\]` and `latex`-fenced blocks, so a lecture note gets the same audit as a source file.

### typ-book

Triggers: *Typst, typ, qooklet, .typ, figure, tableq, read(), plus the Chinese terms for lecture notes and book chapters. Slides: use typ-slide instead.*

```text
Add a section on histogram equalisation to the image processing handout.
```

```text
This section needs a bordered callout — write a helper for it.
```

```text
Turn this code sample into a worked example in the handout, with the output image beside it.
```

The two prompts that matter most here are the ones that trip the rules: the second example asks for a new helper, which must first get a package search; the third example's code must come back as a real file under `python/` reached through `read()`, never inlined into the `.typ`. Slide layout belongs to `typ-slide`.

### typ-slide

Triggers: *touying, touying-quick, slides, deck, slide, Typst presentation, skeleton, columns, colbreak, dense tables, glyphs, projection.*

```text
Turn this .typ file into a touying deck with a chapter title page and outline.
```

```text
The right column is empty after splitting — check why #colbreak() did not take effect.
```

```text
This xlsx-derived table was shrunk to 9pt; fix it to the projection minimum and recheck glyphs.
```

This package covers touying decks only: skeleton and subfolder variant, the two column-block forms, CJK glyph show rules, dense-table projection floor, full-page figures and per-page review. Shared asset rules, sentence integrity and typstyle stay in `typ-book`; load both when writing a deck. Done means a clean compile, no overflow from `slide_qa.py`, and no PDF pushed to the user.

### svg2drawio

Triggers: *SVG to draw.io, convert to drawio, .drawio file, Edraw to drawio, eddx to drawio, batch SVG conversion, PDF to SVG to drawio, glyph reconstruction, repair drawio, drawio edges wrong, edges not orthogonal, line cuts across a box, nodes too wide, text not centred, text overflow, svg2drawio leftovers, plus the Chinese terms for converting diagrams and inferring glyphs.*

```text
Convert this Edraw SVG to draw.io, keeping the text editable.
```

```text
These SVGs came from a PDF; probe them first, then pick the pipeline.
```

```text
The right half of this drawio has diagonal edges where they should bend at right angles. Fix it.
```

One question separates the two pipelines: does the SVG contain real `<text>` elements? If yes, graphics are embedded per unit and the text is pulled out into editable cells; if not, glyphs are decoded first and the boxes, connectors and labels are rebuilt as native objects. Drawings that render but have broken geometry are repaired in the order diagnose, anchors, routing, layout, z-order, accepted by a side-by-side render and an idempotency re-run.

### typ2drawio

Triggers: *Typst lecture notes to draw.io, typ2drawio, mind map from lecture notes, batch .drawio generation, four-way radial mind map, vNN lecture mind map, concept map, plus the Chinese terms for aligning outputs by lesson number.*

```text
Turn this batch of vNN lecture notes into four-way radial .drawio mind maps.
```

```text
Align the outputs with the lesson docx numbers, then verify them.
```

The four-way radial layout, geometry and palette all come from `references/layout.md`; verification is read-only and rejects formula noise, overlapping nodes and mismatched numbering.

### typ2marimo

Triggers: *Typst chapters to marimo, typ to marimo, merge several .typ files into one notebook, add chapters to a marimo-book TOC, fix multiple-definitions or broken image paths after conversion.*

```text
Merge 11-random-graphs.typ and 14-global-metrics.typ into one marimo notebook titled "Random graphs and global metrics".
```

```text
The converted notebook reports multiple-definitions and the images 404; fix both.
```

```text
Convert these three .typ chapters into notebooks and wire them into the marimo-book TOC; check the image prefix first.
```

It handles text chapters, not general Typst layout: Typst math becomes LaTeX, `#definition`/`#example` become admonitions, `#code` blocks merge into one code cell per chapter with cell-level variables prefixed by `_`, and images become reference-style links so book builds cannot rewrite their paths. A shared `import networkx as nx` cell is generated by default and can be replaced or disabled. Done means three gates pass: zero `marimo check` issues, an ipynb export with no error outputs, and a `marimo-book build` with no missing-image warnings; source `.typ` files are deleted only after all three pass.

### drawio2vsdx

Triggers: *drawio to vsdx, drawio2vsdx, batch vsdx conversion, mind map to Visio, vsdx shape geometry, document node shape, vsdx verification, shape-fidelity regression, stale vsdx output, plus the Chinese terms for converting and verifying Visio files.*

```text
Convert this batch of .drawio files to Visio .vsdx without installing Visio.
```

```text
One shape in the vsdx is wrong; find the rule, then fix it.
```

The OPC package is generated in pure Python. Static verification and reverse-render spot checks always come as a pair, and the shape-geometry regression stops a one-line fix from breaking the rest of the batch.

### png2julia

Triggers: *reproduce a figure, match the original image, orphan PNG, no source script, redraw PNG, original palette, colour picking, Makie replica, GR style, field lines too dense, plus the Chinese terms for redrawing figures against a reference PNG.*

```text
Reproduce the PNGs in images/ that have no script behind them as Julia (Makie) code, emit SVG and wire it into the text.
```

```text
This phase-plane figure is too dense and has no arrows; improve legibility while keeping how the original was drawn.
```

Decide how the original was drawn first, then choose the data path: line art, scatter, style replica and phase plane take four separate routes, and every colour value comes from the pixels (`scripts/extract_colors.ps1`) rather than from eyeballing. A pixel-level diff gates the delivery — a render that succeeds is not yet a replica that holds.

### py2julia

Triggers: *migrate to Julia, python to julia, chapter-by-chapter port, dual-track repository, contract tests on the Julia side, numerical baseline alignment, CairoMakie replica, plus the Chinese terms for porting Python chapters to Julia.*

```text
Port this textbook's Python chapters to Julia one at a time, and both sides must agree on the numbers.
```

```text
Add numerical baseline contract tests on the Julia side so CI runs them every time.
```

Six steps per port: build the shared package, port the script, align on numerical baselines, run visual QA, update the document references, delete the old implementation. The baseline exporter's skeleton stays in `references/contract-testing.md`; third-party dependencies appear only inside documentation examples, so the package's `scripts/` remains standard-library-only. Cross-repo orphan modules (no chapter references, no figure outputs) take a separate branch: algorithms sink into the package API, baselines are fixed-seed single-track, and deletion scope is confirmed up front. See `references/cross-repo-orphan-port.md`.

## Contents

| Group               | Skill                               | One line                                                      | Design                                     |
| :------------------ | :---------------------------------- | :------------------------------------------------------------ | :----------------------------------------- |
| Tooling             | [`skill-inspect`](#skill-inspect)   | Audit an existing skill, report first, fix on approval        | [Design](docs/design.en.md#skill-inspect)  |
| Tooling             | [`media-merge`](#media-merge)       | Audio/video stitching: probe, then pick the cheapest plan     | [Design](docs/design.en.md#media-merge)    |
| Tooling             | [`svg2drawio`](#svg2drawio)         | SVG to draw.io, then repair the reverse-engineered output     | [Design](docs/design.en.md#svg2drawio)     |
| Tooling             | [`typ2drawio`](#typ2drawio)         | Typst lectures to draw.io mind maps                           | [Design](docs/design.en.md#typ2drawio)     |
| Tooling             | [`typ2marimo`](#typ2marimo)         | Typst chapters to marimo notebooks, checked at every stage    | [Design](docs/design.en.md#typ2marimo)     |
| Tooling             | [`drawio2vsdx`](#drawio2vsdx)       | draw.io to Visio .vsdx, with fidelity checks                  | [Design](docs/design.en.md#drawio2vsdx)    |
| Tooling             | [`png2julia`](#png2julia)           | Orphan PNGs reproduced as Makie scripts against the original  | [Design](docs/design.en.md#png2julia)      |
| Tooling             | [`py2julia`](#py2julia)             | Python chapters ported to Julia with numerical contract tests | [Design](docs/design.en.md#py2julia)       |
| Docs                | [`docs-enhance`](#docs-enhance)     | Verify facts, split docs by reader, restructure safely        | [Design](docs/design.en.md#docs-enhance)   |
| Docs                | [`docs-summarize`](#docs-summarize) | Long documents to per-chapter notes, then to a Chinese PDF    | [Design](docs/design.en.md#docs-summarize) |
| Docs                | [`docs-scrape`](#docs-scrape)       | Web articles to a local archive: probe, then route            | [Design](docs/design.en.md#docs-scrape)    |
| Project conventions | [`project-py`](#project-py)         | Python: environment, packages, style, ruff + ty               | [Design](docs/design.en.md#project-py)     |
| Project conventions | [`project-tex`](#project-tex)       | LaTeX math: environments, brackets, notation                  | [Design](docs/design.en.md#project-tex)    |
| Project conventions | [`typ-book`](#typ-book)             | Typst shared: assets, sentence integrity, typstyle            | [Design](docs/design.en.md#typ-book)       |
| Project conventions | [`typ-slide`](#typ-slide)           | touying decks: skeleton, columns, glyphs, review              | [Design](docs/design.en.md#typ-slide)      |

Trigger words and invocation examples for every skill are in "Using a skill" above.
