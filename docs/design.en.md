# Design notes

[中文](design.md) · [Back to README](../README.md)

This file holds the design principles, implementation trade-offs, algorithms and architecture notes for each skill, plus the repo's gate, self-check and editing conventions. Installation, trigger words and invocation examples stay in the [README](../README.md).

Where a group is one architecture ported more than once, the shared part is drawn once for the group and a member's diagram shows only what that member adds.

Sections: [Tooling](#tooling) · [Project conventions](#project-conventions) · [Scoop buckets](#scoop-buckets) · [Working on a skill](#working-on-a-skill)

## Tooling

### skill-inspect

Audit an existing Skill package, give every finding with evidence, and change nothing until the user names the item to fix.

Read-only audit and explicit repair are two separate commands:

```bash
python <this skill dir>/scripts/verify.py <package-or-file>...      # read-only audit
python <this skill dir>/scripts/verify.py --fix <approved-package>  # repair approved items only
```

The default run covers builtin checks and verify-stage tools; repair steps are skipped. `--run-selfchecks` executes package self-checks because some of them write files; `--list` prints the rules table and tool availability. Exit codes: `0` clean, `1` findings, `2` the engine or rules table is broken. Verify-stage coverage:

| Type                       | Tools                                         |
| :------------------------- | :-------------------------------------------- |
| `.py`                      | ruff + ty, plus in-process syntax compilation |
| `.md`                      | rumdl                                         |
| `.json` / `.jsonc`         | parse validation                              |
| `.ts` / `.js` family       | oxlint + oxfmt                                |
| `.css` / `.scss` / `.less` | oxfmt                                         |
| `.png`                     | chunk / CRC recheck only, no compression pass |

Adding a file type normally means editing `scripts/file-types.json` only, with no code change; in-process checks go into `scripts/checkers.py`. The package uses the Python standard library and nothing else, so it runs on any machine.

Package checks are `no-local-paths`, `references-index` (no dead files under `references/`), `no-empty-dirs`, `script-stdlib-only`, and `package-selfcheck`. By default the last one inspects self-check scripts statically — can they fail, do they have a `__main__` guard, do they parse — and only `--run-selfchecks` runs them as child processes on the current interpreter. A static green is not a live pass; the report must say which one it means. The `Gotchas` section records the traps that cost real debugging time: why `oxlint` needs `--deny-warnings`, why `oxipng`'s exit code cannot be trusted, and why a folded YAML description fools a checker that reads only one line.

The flow, with repair taking place only after approval:

```mermaid
flowchart TD
    A["1 Fix the scope: package paths, all repo packages by default"] --> B["2 Read-only audit: builtin checks + verify tools"]
    B --> C{"exit code"}
    C -->|0| D["3 Judge the hard rules a script cannot see"]
    C -->|1| E["Record FAIL / WARN with evidence"]
    C -->|2| F["Engine or rules table is broken; fix that first"]
    E --> D
    D --> G["4 Report: package / check / verdict / evidence / action"]
    G --> H{"User approves item by item"}
    H -->|approved| I["5 Run --fix on approved items only"]
    H -->|not approved| J["Stop here, change nothing"]
    I --> K["6 Re-audit read-only and report both exit codes"]
```

### media-merge

Stitch several videos or audio files into one or several groups with ffmpeg, and make "should this be re-encoded, and which parts" a decidable question.

The first pass only probes and prints a table; nothing is written. Whether to merge at all, and how to split, is the user's call — dozens of clips and several gigabytes are common, and defaulting to one big merge means finding out it was cut in the wrong place an hour later. The table carries only the columns a decision needs (video: codec, resolution, fps, frames, duration, audio; audio: codec, sample rate, channels, bitrate, duration), and the index it prints is what later selects a group.

The probe starts by type: all-video goes down the video lane, all-audio down the audio lane, and a mix is rejected outright. The two lanes are judged on different dimensions:

| Type  | What it compares                                    | `copy`          | `encode-minor`               | `normalize`                    |
| :---- | --------------------------------------------------- | --------------- | ---------------------------- | ------------------------------ |
| Video | Resolution, fps, pix_fmt, SAR, colour, codec, audio | all match       | only the video codec differs | geometry or audio differs      |
| Audio | Codec, sample rate, channels                        | all three match | only the codec differs       | sample rate or channels differ |

The key is to read "geometry" and "codec" separately: geometry decides whether scaling and padding are needed, codec decides whether anything must be re-encoded. Judged together, "only the codec differs" collapses into a full normalize pass and re-encodes the main part for nothing. Audio is the exception to that rule — `-c copy` needs one codec per track, so letting the video parts pass through while their audio codecs differ yields a mixed-codec track; any audio mismatch is promoted to `normalize`.

One command produces the table, and `-f md` makes it paste-ready; `--groups` splits the ordered inputs by index into independent jobs:

```bash
python <this skill dir>/scripts/mmerge.py -f md a.mp4 b.mp4                    # table + whole-set plan
python <this skill dir>/scripts/mmerge.py --groups 1-11,12-25,26-34 a.mp4 ...  # grouped preview
python <this skill dir>/scripts/mmerge.py --groups 1-11,12-25,26-34 --run a.mp4 ...
python <this skill dir>/scripts/mmerge.py --audio-only --run a.mp4 b.mp4
```

Groups are computed **independently** by default: an all-1080p group stays 1080p while an all-720p group stays 720p, which minimises what each group loses. The catch is that the groups may end up with different parameters and can no longer be joined directly. `--uniform` makes every group share one target instead, and the trade is asymmetric — pulling a 1080p group down to 720p loses real detail, while pushing 720p up only costs bytes. That trade belongs to the user, not to a default.

The audio target codec follows the source rather than "bigger file, better": all-lossless stays `flac`, an mp3 majority goes back to mp3, everything else becomes `aac`. Sample rate and channel count take the maximum across sources (upsampling loses nothing, downsampling does), and the bitrate tracks the lossy sources clamped to 128–320 kbps. Squeezing lossless into lossy is the easiest mistake to make, so the script does not offer it.

Long material always goes in two stages — normalize each clip into `segs/`, then concatenate. A single `concat` filter is one big N-input pipeline that dies with everything on it when interrupted; per-clip segments can be resumed, which is the only way the 34-clip, 2h21m batch ever finished. The one exception is flac: raw `.flac` cannot be joined with `-c copy` (the block size in the header goes wrong and the result plays only the first segment), so the final step switches to a concat filter — flac to flac is lossless.

`references/params.md` holds the measured preset/CRF speed and bitrate tables, the canvas and padding trade-offs, the audio bitrate rules, and which containers survive a `-c copy` join. `references/casebook.md` holds six real cases and the pitfall list, including ffprobe's CRLF output silently breaking comparisons on Windows, float frame rates fed to integer comparisons, `-c copy` stamping the first segment's `avcC` onto the whole file, embedded cover art read as a video stream, and flac joins that only produce half the audio — problems that only surface on a real machine.

```mermaid
flowchart TD
    A["1 Probe: codec, resolution, fps, sample rate, channels"] --> P["2 Print the table; user decides: merge, and how to split"]
    P -->|Analysis only| Z["Stop, nothing written"]
    P -->|Merge whole set| T{"Input type"}
    P -->|Merge in groups| S["3 Slice by range, judge each group alone"]
    S --> T
    T -->|All audio| B1{"Codec, sample rate, channels"}
    B1 -->|All match| E
    B1 -->|Only codec differs| F
    B1 -->|Rate or channels differ| C
    T -->|All video| B{"Geometry matches?"}
    B -->|No| C
    B -->|Yes| D{"Codec and audio match?"}
    D -->|Yes| E["copy: -c copy, no re-encode"]
    D -->|No| F["encode-minor: re-encode the minority"]
    C["normalize: scale to fit + centre-pad"] --> G["Write each clip into segs/"]
    F --> G
    G --> H["Join: demuxer copy, filter for flac"]
    E --> I["4 Check duration and decode"]
    H --> I
    I --> J{"Drift or decode errors?"}
    J -->|Yes| C
    J -->|No| K["5 Check the seam, then deliver"]
```

### svg2drawio

Converts SVG to draw.io along two pipelines, and decides which one applies before discussing fidelity or editability.

`--probe` reports the page box, text-element count, glyph-reference count, glyph definitions, font subsets, path classes and multi-subpath strokes. The decision rests on one question: **is the text real `<text>`?** If yes, the graphics are embedded per unit as SVG image cells, the text is pulled out into editable cells, and both are wrapped in a group. If not, everything is rebuilt semantically — glyph outlines are first decoded into a character table, then boxes, connectors and labels are reconstructed as native objects.

One route cannot serve both: `mxGraphModel` has no Bezier primitive, so graphics can only be embedded or approximated; and a cairo/Pango export from a PDF has **no `<text>` at all** — 13994 `<use>` elements, each pointing at a glyph in a font subset. Treating it as an embed looks like a success and leaves not one editable character. So the second pipeline starts with glyph decoding, not with conversion.

Decoding needs rasterisation and a distance transform, which means numpy / Pillow / scipy, and therefore stays **out of the package scripts** (those are standard library only, or they break on the next machine). The algorithm and its parameters live in `references/outline-pipeline.md`: 64×64 cells with the glyph **centred** (off-centre turns `r` into `P`, and it fails in a regular, hard-to-see way), an IoU prefilter down to 40 candidates before chamfer scoring, advance widths recovered from the `x` gaps between adjacent `<use>` elements, serif plus Cyrillic and Greek coverage, and homoglyph normalisation keyed on the word's script.

```bash
python <this skill dir>/scripts/rebuild.py page.svg --probe          # which pipeline
python <this skill dir>/scripts/svg2drawio.py a.svg -o out/          # embed
python <this skill dir>/scripts/rebuild.py page.svg --glyphs g.tsv   # rebuild
python <this skill dir>/scripts/selfcheck.py                         # 14 checks
```

The rebuild thresholds are all measured: a filled path under 12×12 is an arrowhead, `fill-opacity < 0.3` is a shadow, four `C` plus one `Z` is a card border, everything else stroked is a connector. Corner radii come from where the straight top edge starts, not from "first point minus left edge".

The three most expensive traps: one `d` often holds several unrelated lines (leave them joined and the page fills with diagonals); a "bus" that runs to a box and doubles back is walked twice if you merge by stroke, which is invisible on solid lines and turns every dashed bus solid as the two phases interleave; and an edge missing `edge="1"` draws nothing at all, while the XML stays perfectly valid.

`references/drawio-quirks.md` lists thirteen hard constraints (including `dashPattern` being measured in stroke widths, a single-waypoint `<Array>` being dropped, and document order being z-order); `references/verification.md` covers 1:1 alignment, IoU and residual connected components for large charts — the 2526×4167 build with 1210 connectors lands at IoU 0.74, with residues above 4px reduced to thin 5×50 strips.

```mermaid
flowchart TD
    A["1 probe: page box, text elements, glyph refs, path classes"] --> Q{"text is real elements"}
    Q -->|yes| S["2 embed: unit to inline SVG + text cell + group"]
    Q -->|no, thousands of glyphs| R["3 rebuild: glyph table to boxes / connectors / labels"]
    Q -->|neither| I["whole page as one image"]
    S --> C["4 selfcheck: 14 structural checks"]
    R --> C
    C -->|FAIL| Q2["locate it from the quirk table, never by eye"]
    Q2 --> C
    C -->|all green| V["5 export at 1:1, compare with the SVG render"]
    V -->|RMSE 0.02-0.07 or IoU 0.74| D["zoom on line ends, arrow tips, rotated text"]
    V -->|solid bright blocks| B["structural defect, back to the stage that owns it"]
    D --> E["6 report: cells, unit counts, what stays editable"]
```

The former `drawio-repair` is now the downstream stage of this package: a diagram that renders but whose geometry was damaged in transit — lines broken into dozens of stubs, edges cutting diagonally across boxes, boxes two or three times wider than their text. Diagnosis comes before touching anything. `diag.py` reports six metrics at once, and each one is bound to a script that does exactly one thing, so "should this edge move" is answered by a count reaching zero rather than by eye:

```bash
python <this skill dir>/scripts/diag.py --src a.drawio --right 8700
python <this skill dir>/scripts/render.py --src before.drawio --compare after.drawio --out cmp.png
python <this skill dir>/scripts/selfcheck.py
```

```mermaid
flowchart TD
    A["7 diag: six metrics, then name the defects and their counts"] --> S1["Structure: fix_bare_edges re-joins the gaps"]
    S1 --> S2["Anchors: fix_anchors drops perimeter flags, writes exact fractions, trims to the box edge"]
    S2 --> S3["Routing: fix_ortho adds waypoints, short spans snap, iterated to a zero rewrite count"]
    S3 -->|"layout must follow routing"| S4["Layout: fix_width, then fix_height, then fix_labels on SVG evidence"]
    S4 --> S5["Z-order: fix_zorder moves document order only, never coordinates"]
    S5 --> V2["9 render: old and new side by side, whole-page thumbnail plus two 1.5x crops"]
    V2 --> C{"Five checks: cell set unchanged, geometry numbers explained, idempotent, no crossing, occlusion matches"}
    C -->|"fails"| S1
    C -->|"passes"| R["Deliver: which cells changed, on what evidence, what was left alone and why"]
```

The order is fixed at structure → anchors → routing → layout → z-order, for one reason: **resizing a box moves its anchors**. Width and height go last, or freshly straightened edges are pulled back into diagonals; z-order comes after everything, because it moves no coordinate and only asks which of the geometry so far should have been covered by a box.

Three shapes that look like defects but are intent set every default: a run of seven waypoints 2–4 px apart is a rounded-corner sample, not a slanted segment; a grid of boxes sharing one width and one x is a table-style legend, and narrowing it takes the table apart; a self-loop is usually one leg of a marriage or inheritance line, and forcing it orthogonal moves the V vertex off the junction it shares with another edge, so `fix_ortho.py` skips those by default.

Writes are byte-level: only the one attribute or waypoint array of the matched cell is replaced, and neither line endings nor indentation move. Re-serialising with `ElementTree` blows the diff up to the whole file, and universal newlines quietly turn CRLF into LF. Measured details live in `references/repair-quirks.md`; the acceptance checklist and thresholds live in `references/repair-verification.md`.

### typ2drawio

Turns a batch of `vNN-*.typ` lecture notes into editable `mxGraphModel` .drawio files with a fixed layout: the centre carries only the chapter name, the four sectors follow the geometry and palette in `references/layout.md`, and prerequisite topics come solely from the lesson docx. With a docx directory the output numbers come from docx filenames; otherwise they come from the lecture `NN`.

```bash
python <this skill dir>/scripts/typ2drawio.py --typ-dir LECTURES --docx-dir LESSONS --out-dir OUT --preview OUT/preview.html
python <this skill dir>/scripts/verify_drawio.py --out-dir OUT --docx-dir LESSONS
python <this skill dir>/scripts/selfcheck.py
```

Generation and verification are separate: the read-only verifier rejects formula and example-identifier noise, overlapping node rectangles, edges crossing unrelated nodes, labels buried under nodes, reversed containment arrows and numbering mismatches. `selfcheck.py` then cross-checks package consistency, a sample round trip and the external rules table.

```mermaid
flowchart TD
    A["1 List lectures and docx, fix the numbering source"] --> B["2 Parse headings, formula lines, noise words"]
    B --> C["3 Four-way radial layout, editable mxCells"]
    C --> D["4 Write .drawio and the preview page"]
    D --> E{"5 verify_drawio"}
    E -->|rejected| B
    E -->|passed| F["Deliver"]
```

### drawio2vsdx

Converts draw.io `mxCell` diagrams to Visio .vsdx with fidelity: the OPC package is generated in pure Python, so Visio is not required. `<br>` becomes a real line break and page sizes are converted at 96 PPI. Shape geometry, colour syntax and endpoint rules live in an external rules table, and any change goes through the reverse test first.

```bash
python <this skill dir>/scripts/drawio2vsdx.py --in-dir OUT --out-dir VSDX
python <this skill dir>/scripts/verify_vsdx.py --drawio-dir OUT --vsdx-dir VSDX
python <this skill dir>/scripts/selfcheck.py
```

Static verification and reverse rendering always come as a pair: the former catches a flattened document bottom edge or a shape set that no longer matches the rules table; the latter reads the VSDX back and renders it again. `selfcheck.py` also uses a negative sample to confirm the verifier really fails when it should.

```mermaid
flowchart TD
    A["1 Read mxCells from .drawio"] --> B["2 Convert geometry and style via the rules table"]
    B --> C["3 Generate the OPC package, write .vsdx"]
    C --> D{"4 verify_vsdx static check"}
    D -->|rejected| B
    D -->|passed| E["5 Reverse-render spot check"]
    E --> F["Deliver"]
```

### png2julia

Reproduces PNG figures already on disk as reproducible Julia (Makie) scripts, emits SVG and wires it into the text. There is exactly one reference — the old image: layout, ticks, colours and numeric parameters all align to it, with no invented style. Acceptance is judged at the width the figure actually renders at in the book (a 470 px preview), not at the original pixel size.

Classification comes before drawing, because two misreadings are the expensive ones: an old `.svg` with the same name may not share a source with the PNG (the old figure drew a 3D time series while the original is a 2D phase plane), and the original may never have been computed at all — it can be an analytic line drawing or a schematic. Classification decides whether numbers have to be recovered: an analytic form is written directly, a family with free parameters gets a small sweep script compared shape-by-shape and quantile-by-quantile, and a figure that belongs to a system in the text is integrated outright (hand-written fixed-step RK4, transient discarded before recording).

Colours are never eyeballed: `scripts/extract_colors.ps1` produces a pixel histogram (quantised on an 8-grid so antialiasing noise merges away), and the same script's `-Zoom 3` crops and magnifies when an arrowhead, an intersection or a glyph has to be read.

```bash
powershell -File <this skill dir>/scripts/extract_colors.ps1 -Path images/x.png -Zoom 3
julia --project julia/chNN_x.jl
rsvg-convert -w 470 images/x.svg -o .tmp/preview.png
python <this skill dir>/scripts/selfcheck.py
```

The most valuable check in this package's self-test exists nowhere else: `.ps1` is outside the reach of `skill-inspect`'s rule table (`file-types.json` has no `.ps1` block), so whether `extract_colors.ps1`'s `param()` covers every switch the prose mentions and sets `$ErrorActionPreference` is only enforced here. The red line comes from a real accident: one batch replacement destroyed 28 caption lines at once, so a pattern containing `$` must go through a single-quoted literal string, be dry-run first, and have its diff file set checked after the write.

```mermaid
flowchart TD
    A["1 Classify: subject / layout / style stack / source system"] --> B{"How was the original made"}
    B -->|analytic line art| C["2 Fix parameters: write the analytic form"]
    B -->|free parameters| D["2 Fix parameters: sweep and compare shape, quantiles"]
    B -->|a system in the text| E["2 Fix parameters: integrate with hand-written RK4, drop transient"]
    C --> F["3 Colour and layout measured from the pixel histogram"]
    D --> F
    E --> F
    F --> G["4 Write the script (read the Makie pitfall list first)"]
    G --> H{"5 Preview at 470 px"}
    H -->|mismatch| G
    H -->|matches| I["6 Wire into the text + three-part verification + deliver"]
```

### py2julia

Migrates Python scientific-computing and plotting scripts to Julia + CairoMakie one chapter at a time, keeping both tracks numerically aligned with contract tests, and deletes the Python implementation only after all six steps are green. A big-bang rewrite is forbidden: it turns "are the numbers right" into a question nobody can localize.

Alignment runs on baselines, not on looking at plots. `tests/export_baselines.py` exports a few representative numbers per chapter (eigenvalues, final integrated states, RHS evaluations) and serialises them as Julia literals into `julia/<Pkg>/test/baselines/`; assertion tolerances are graded by nature — 1e-9 for plain linear algebra, 1e-12 for the RHS, 1e-5 for long integrations amplified along an unstable manifold. A missing baseline makes `runtests.jl` skip politely, so chapters can advance one at a time. The counter-intuitive prerequisite: `solve_ivp` defaults to `rtol=1e-3`, so baselines must be regenerated at `rtol=1e-10, atol=1e-12` — otherwise Julia's fixed-step RK4 is "more accurate" and the assertion fails on the correct side.

For a source module in another repo with no chapter or figure references, take the separate branch documented in `py2julia/references/cross-repo-orphan-port.md`: confirm reproduction target and deletion scope up front, sink algorithms into the package API with thin chapter scripts, make RNG seeds explicit, sync stdlib dependencies across Project and both Manifests, use fixed-seed single-track baselines when Python cannot run (never presented as dual-track proof), keep figures out of the body when their sign convention conflicts with the text, and isolate concurrent external edits during cleanup.

```bash
python tests/export_baselines.py
julia --project=julia/<Pkg> -e 'using Pkg; Pkg.test()'
python <this skill dir>/scripts/selfcheck.py
```

Deletion needs explicit user authorisation and touches only the scripts migrated and verified in that round; the shared package and unmigrated chapters stay. The round ends when all three verifications are green — `pytest`, `Pkg.test` and a full book build — and changes stay in the working tree: nothing is committed on the user's behalf, and freshly generated SVGs are untracked files that have to be added by hand.

This package's self-test scans one layer deeper: moving a script from `scripts/` into a python fence inside `references/` makes it invisible to `skill-inspect`'s `script_stdlib_only`, which is the stdlib gate bypassed by changing a directory. The self-test therefore parses `references/*.md` fences too, and allows a third-party import only when the text above it says the block is a template or an example.

```mermaid
flowchart TD
    A["1 Inventory and skeleton: map dependencies to Julia modules"] --> B["2 Porting conventions: out-of-place, dotted ops, line-by-line parity"]
    B --> C["3 Contract baseline: export numbers, assert by grade"]
    C --> D["4 Port scripts + visual QA against the old figures"]
    D --> E{"Are all three verifications green"}
    E -->|no| B
    E -->|yes| F["5 Update document references and CI"]
    F --> G["6 Delete the Python originals with authorisation, never commit"]
```

## Docs

### docs-enhance

Turn documentation work into a workflow with authoritative facts, a conservation check and explicit acceptance criteria, rather than prose polishing by feel. Two failures drive the design: numbers in docs drift away from the code, and every reader gets squeezed into the same file. The first is solved by "every number comes from a command"; the second by "one reader class per document".

The flow has eight fixed steps: survey → ask direction once → verify facts against code/tests → assign readers → restructure programmatically → repair backlinks → run three checks → deliver. Directional questions (language, whether to split, along which axis) are asked once at the start; everything else is resolved by reading files.

```mermaid
flowchart TD
    A["1 Survey: Glob + Read + wc -l"] --> B["2 Ask direction once: language / split boundary"]
    B --> C["3 Verify facts: tests and grep give authoritative values"]
    C --> D["4 Assign readers: README / design / development"]
    D --> E["5 Restructure: split_doc.py, dry-run first"]
    E --> F["6 Repair backlinks: check_docs.py on links and anchors"]
    F --> G["7 Three checks: links / tests / lint all green"]
    G --> H["8 Deliver: present_files + fact-correction list"]
```

Two scripts split deterministic and defensive work:

| Script                  | Responsibility                                                                                             | Exit codes                                             |
| :---------------------- | :--------------------------------------------------------------------------------------------------------- | :----------------------------------------------------- |
| `scripts/check_docs.py` | link targets exist, anchors match heading slugs, numbering continuous, fences paired, no duplicate anchors | 0 clean / 1 findings / 2 read failure                  |
| `scripts/split_doc.py`  | split at **whole heading lines**, renumber sections and anchors, conservation check, write redirect stub   | 0 success / 1 bad plan or failed check / 2 usage error |

The conservation check is the fuse: each split boundary must occur exactly once in the source, slices must abut with no gaps or overlaps, and any violation aborts before a single file is written. The renumber map applies to headings, Contents labels and `#N-...` anchors together, so changing a section number cannot silently break a link.

Three real failures are recorded in `references/gotchas.md`: stale test counts (118 vs 145), a fixed `expectedFailure` still labelled as open, and a "Qt-free suites" claim invalidated by a new top-level import. Together they justify the iron rule that every number in the docs must be recomputed from a command.

### docs-summarize

Turns a book-length docx — often split across several volumes — into per-chapter study notes in markdown, with an optional merged Chinese PDF. Two real problems shape the flow: reading the whole book into context loses detail and blows the window, and multi-volume books routinely have gaps that a model is tempted to paper over. The answers are "read a chapter, write a chapter" and "gaps must be stated explicitly".

The flow has six fixed steps: inventory volumes and gaps → convert to marked-up text → locate chapter line ranges → read and write chapter by chapter → optionally merge into a PDF → delivery checks.

```mermaid
flowchart TD
    A["1 Inventory: Glob + --peek 3 on each volume"] --> B["2 Convert: docx to ##<H1> marked text"]
    B --> C["3 Boundaries: --index lists H1/H2 line ranges"]
    C --> D["4 Chapters: read at most 200 lines, write, then read on"]
    D --> E{"5 Does the user want a PDF"}
    E -->|yes| F["md_to_pdf: two passes + bookmarks"]
    E -->|no| G["6 Deliver: present_files per-chapter md"]
    F --> G
    G --> H["Check: gaps noted, TOC page non-empty, page count above 0"]
```

| Resource                            | Responsibility                                                                                                                                    | Why it lives there                           |
| :---------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------------ | :------------------------------------------- |
| `references/docx-to-marked-text.md` | Full template: docx to marked-up text, globs and directories, flattened tables, `--peek` recon, text boxes, nested tables, notes, maths, comments | needs python-docx, so not `scripts/`         |
| `references/md-to-pdf.md`           | Full template: merged PDF with cover, TOC, bookmarks, font probing, plus seven pitfalls                                                           | needs reportlab and fontTools, same reason   |
| `references/summary-structure.md`   | Structure, naming and fidelity rules for each chapter file                                                                                        | writing rules, nothing to execute            |
| `scripts/selfcheck.py`              | Static checks: pointers, fence languages, template compiles, CLI contract, dependency list                                                        | standard library only, so `scripts/` is fine |

Interfaces drift most easily between template and prose: a flag documented in the body that argparse never declares makes a copied command fail. `selfcheck.py` therefore extracts the `add_argument(...)` set from the python fences in `references/` and compares it against every long flag in the body; in the other direction it verifies that third-party imports inside the templates are all listed in an install line (the first run caught `pymupdf` missing). The script also builds a deliberately broken copy of itself to prove the rules can go red.

Both templates were calibrated by actually running them rather than by reading them. The first landing run of 52 assertions exposed three defects: `--index` printed list offsets instead of physical line numbers in the written file, a missing input died as a bare `PackageNotFoundError`, and ordered-list numbers vanished from the PDF. The book-scale stress pass then surfaced five shapes that disappear silently — sidebars inside floating text boxes, tables nested inside a cell, footnotes and endnotes parked in their own part, inline OMML maths under `m:t`, and review comments in `word/comments.xml` — none of which `Paragraph.text` or `Cell.text` can reach, so the template now extracts all five behind `[公式]`, `[框]`, `[嵌套表: …]`, `[脚注 n]` and `[批注 n]` markers: maths is only linearised rather than re-typeset, and comments are labelled as somebody else's words, so neither may be copied back out as if it were the source text. `selfcheck.py` carries a contract for each of these fixes: an entry proves the current shape holds and that reverting to the old one is caught, which means fence code and guard strings have to move together.

### docs-scrape

Saves a web article as a local archive. The hard part is not parsing; it is **finding out which route is open**.

A failed fetch is almost never a dead site. There are three distinct causes, and each needs a different response: the host gave the fetch tool no remote backend (`local fallback disabled`), the domain is blocked by network policy (connection refused — curl reports `000`), or the body is not in the HTML at all. Treating `000` as a 404 sends you into retries, user-agent swaps and headless browsers, none of which help. So the first step is a ten-second probe that prints the real status of every host, and the channel is chosen from that.

```bash
python <this skill dir>/scripts/scrape.py probe https://x.com/<user>/status/<id>
python <this skill dir>/scripts/scrape.py <url>                # writes articles/<title slug>
python <this skill dir>/scripts/scrape.py <url> --no-images    # text only, remote image URLs kept
python <this skill dir>/scripts/selfcheck.py                   # offline self-check
```

The X channel reads the body from `article.content.blocks`, a Draft.js structure. It hides a trap that **loses images without raising anything**: `entityMap` arrives as an array, but `entityRanges[].key` points at each entry's own `key` field, not at its array index. In real data the 18 image blocks carry keys `0,2,3,4,…,20` while the entry with `key=0` sits at position 15 — index into the array and a `LINK` entity is taken for an image, and that image silently disappears. `assets/sample-x.json` is built around this trap, and one self-check guards it. Two smaller ones: headings carry a full-length `Bold` range (copied verbatim it renders as `## **Heading**`), and the cover is usually absent from `media_entities` (looking only there loses it for good).

Images are a second, independent channel problem: when `pbs.twimg.com` is blocked, an image search thumbnail service often still answers, so a failed direct fetch falls back to `https://www.bing.com/th?u=<urlencode>`. The cost is that the result may be a thumbnail capped at 1600px, so `metadata.json` records a `route` per image (`direct` / `proxy` / `failed`) and the report has to say which. The file extension comes from the bytes rather than the URL — the proxy transcodes png to jpeg, so naming by URL produces a file whose extension lies.

Outputs are named after the article title: the three body files are `<title>.md`, `<title>.html` and optionally `<title>.pdf`, while `metadata.json` and `raw.json` keep fixed names (they describe the fetch, not the article). Title-to-filename goes through `render.stem()`, which keeps case and punctuation and only replaces characters the filesystem rejects, plus the two Windows rules (no trailing dot or space, no reserved device names); the folder name goes through `render.slug()` instead — lowercased, hyphenated, cut at 60 characters — because a folder has to work as a URL segment while a filename is read by a person. Both documents reference relative paths, so the folder moves as a unit; `--no-images` is exactly what breaks that property.

`--pdf` is an optional step and worth spelling out: **it does not go through markdown**. The Doc can already render HTML, so converting md again would mean re-parsing everything — pandoc wraps a standalone image in `figure` + `figcaption` (alt text is 配图, so every figure gets a stray caption), hard line breaks need re-adding, relative paths need re-resolving. The print version therefore calls the same `render.to_html()` and appends a `PRINT_CSS` block (A4, pt-based sizes, no page breaks inside figures or quotes, capped image height, forced light theme), then hands it to the local Chrome / Edge with `--headless=new`. Layout matches the reading view by construction; the price is a browser dependency — and when there is none, the command says so instead of falling back to something ugly. There are no page numbers: Chrome's CSS printing has no `@page` counters, and its built-in header is "title + date + URL", which looks worse than nothing. Layout conventions and the `metadata.json` field table live in `references/output.md`.

Retrofitting a PDF onto an **existing archive** is the other path: `scrape.py pdf <dir-or-md>`. The Doc is gone by then, so the md is all that is left and pandoc comes back in — but the stylesheet is still `render.CSS` + `PRINT_CSS`, so both PDFs look the same. Two preprocessing steps run before pandoc, both aimed at real defects in older archives: `_harden_quotes` adds hard line breaks inside blockquotes (otherwise a multi-line prompt template collapses into one paragraph), and `_tidy_emphasis` moves the whitespace out of `**bold **` (CommonMark requires the closing asterisk to touch the text, so the spaced form is not emphasis and the asterisks print literally). Both touch marker positions only, never the words, and fenced code blocks are skipped; the filename comes from the md's H1, and passing a directory requires exactly one `.md` — several is an error, not a guess.

The flow, with degradation drawn where it actually happens:

```mermaid
flowchart TD
    A["1 Probe: real status of each host"] --> B{"Where is the body"}
    B -->|X long-form| C["fxtwitter endpoint, syndication as fallback"]
    B -->|Ordinary page| D["Fetch HTML: use article, else whole page minus chrome"]
    C --> E["2 Parse into Doc: blocks / runs / media"]
    D --> E
    E --> F{"Direct image fetch works"}
    F -->|Yes| G["direct"]
    F -->|No| H["Image proxy, magic-byte check, then write"]
    G --> I["3 Write md + html + metadata + raw.json"]
    H --> I
    I --> J["4 Check block / word / image counts, report degradation"]
```

## Project conventions

These three encode house rules for a separate lectures repository. The first two only describe conventions: they ask before acting, but never inspect the files you write. `project-tex` is the exception among them — it ships a checker, so it has a mechanical half as well.

### project-py

Rules for writing `.py` source. Notebooks are explicitly out of scope.

- **Package manager is a hard gate.** `pip install` is forbidden — including when the package is missing from every environment on the machine. Dependencies change only through `micromamba` or `uv`, and the choice is settled with the user first — with `micromamba`, the specific environment name is asked for before anything runs. If neither route is available, the task stops and reports what was probed and what is missing; `pip` is not the fallback.
- **Running is gated too.** A script whose imports reach past the standard library is not executed until the machine's `micromamba` / `mamba` environments have been probed and the environment has been picked by the user in an interactive prompt. That prompt always carries a "pause, I will install it myself" exit, which ends the task instead of installing anything silently — and picking it hands the install back to the user rather than unlocking `pip`.
- **Style.** Iterate with `enumerate()` / `zip()`, never `range(len())`; Matplotlib through the object-oriented interface with `constrained_layout=True`; batch decorations through `ax.set(...)` and pass spines as one list.
- **Static checking order is fixed: format → check → ty.** Formatting is not optional, because `ruff check` passing says nothing about formatting. `ty` must be pointed at an interpreter that actually has the dependencies, or it floods the output with false `unresolved-import` alarms.
- **What the dead-code scan reports is a lead, not a verdict.** `scripts/deadcode_scan.py` counts references to find unused top-level definitions, but **a decorated function is always treated as live** — `@app.get("/path")` registers through a path string, so the name never appears a second time, which is the one real blind spot of reference counting. Run the linter right after deleting: a dead function is often the only consumer of some import, and F401 will find the rest.
- **No absolute paths and no pinned version numbers** anywhere in docs, scripts or config — including `ty.toml`. Both are resolved at run time, since a hard-coded path turns into wrong information the moment the machine changes.

`references/toolchain.md` holds the command cookbook and the isolation notes, and `references/deadcode.md` holds the dead-code workflow along with its blind spots.

Three paths into the same skill: a dependency change, an ordinary edit, and a script to run:

```mermaid
flowchart TD
    A["A dependency has to change"] --> B{"Ask first: micromamba or uv"}
    B -->|pip| X["Refused outright, never an option, not even as a last resort"]
    B -->|micromamba| C["Then ask for the environment name"]
    B -->|uv| D["The repo .venv, nothing else to ask"]
    C --> E["Install through that manager"]
    D --> E
    E --> W["Write or edit the .py source"]
    W --> G["1 ruff format, always first"]
    G --> H["2 ruff check with no-fix, notebooks excluded"]
    H --> I["3 ty check, pointed at the environment holding the dependencies"]
    I --> J{"all three clean"}
    J -->|no| K["Fix, then rerun from step 1"]
    K --> G
    J -->|yes| L["Walk the checklist, then report"]

    R["A script has to run"] --> S{"Do the imports stay inside the standard library"}
    S -->|yes| T["Run it, nothing to ask"]
    S -->|no| U["Probe the micromamba and mamba environments, test the imports"]
    U --> M{"Does any environment already have every import"}
    M -->|no| N["Say what is missing and stop, pip is never the fallback"]
    M -->|yes| V{"Offer the candidates, the user picks one"}
    V -->|an environment| Y["Run inside it, never through pip"]
    V -->|pause and install it myself| Z["Report what was probed and stop"]
```

### project-tex

House style for LaTeX math. Every rule is a "don't write X, write Y" pair, so the skill exists to stop the same handful of habits from creeping back into lecture notes:

- **Pick the environment by meaning.** A multi-line formula, matrix or case split gets the environment that says what it is — `gathered`, `gather`, `aligned`, `cases`, `vmatrix`, `bmatrix` — never the semantically empty `array`. If you cannot say why a formula uses its environment, it is the wrong one.
- **Size brackets explicitly.** `\left…\right` is replaced by a fixed `\big` / `\Big` / `\bigg` / `\Bigg` chosen to fit the content, which keeps delimiters stable between edits instead of silently resizing.
- **One spelling per notation.** `^{\top}` for transpose, `\to` for limits, `\underset{}{}` rather than `\limits_`, and `\mathrm` / `\mathbf` / `\mathit` in place of the legacy `{\rm }` / `{\bf }` / `{\it }`. Every `\underset` writes both argument slots, using empty braces when one is unused.
- **Run the checker after writing.** `scripts/check_style.py` is the mechanical twin of the rule table, sharing the same nine ids, and reports rather than rewrites; exit code 0 is the completion criterion.

`references/examples.md` holds copy-ready blocks for each environment, which is the part hard to infer from the rule table alone.

Four steps, and the checker is the completion criterion:

```mermaid
flowchart TD
    A["Write or edit a formula"] --> B["1 Pick the outer environment by meaning"]
    B --> C["2 Fix bracket sizes and notation"]
    C --> D["3 Fix the font commands"]
    D --> E["4 Run check_style.py on the changed file"]
    E --> F{"findings"}
    F -->|some| G["Apply the hint, then rerun"]
    G --> E
    F -->|none, exit code 0| H["Done; --selfcheck proves script and rule table still agree"]
```

The checker is worth a note on its own: it reads Markdown as well as `.tex`, extracting math from `$…$`, `$$…$$`, `\(…\)`, `\[…\]` and `latex`-fenced code blocks, and blanking the rest without disturbing character offsets so a finding still maps to the right line and column. `--selfcheck` (older name `--list-rules`) doubles as a consistency audit, failing if an id exists in the script but is undocumented in `SKILL.md`.

### project-typ

Rules for writing and editing Typst lecture decks.

- **Check the packages before writing a helper.** Before defining any custom function, search `qooklet`, `touying-quick` and `theorion` for an existing implementation — most layout needs (tables, code blocks, callouts, equation numbering, figure references) are already solved, and re-implementing them produces inconsistent typography.
- **All external content lives in files, never inlined.** Code goes to `python/`, `blender/` or `exercises/` and comes back through `read()`; images go to `images/` and are wrapped in `figure(image(...), caption: none)`; data goes to `data/`, preferably as CSV, and feeds `tableq(data, k)`. Paths are always relative to the repository root.
- **Layout.** Fixed-height two-column blocks use `columns()` with an explicit `#colbreak()` between the panes, each pane wrapped in its own `#[ … ]` — dropping the `#colbreak()` silently changes the layout, because `columns()` is flowing rather than positioned.
- **Prose is not to be chopped up.** Long Chinese sentences stay intact; clause breaks use commas and semicolons, not periods.
- **Don't show the PDF.** Compiling is for verification only. Report the conclusion — whether it built, which line failed, which pages `slide_qa.py` flagged — instead of pushing a PDF into the user's editor.

`references/packages.md` documents the exported symbols of the three packages; `references/syntax.md` collects high-frequency Typst patterns and pitfalls.

The deck is the last thing touched, everything external is a file first:

```mermaid
flowchart TD
    A["Change a .typ deck"] --> B{"A new helper is needed"}
    B -->|yes| C["Search lib/lib.typ, then packages/local, then packages/preview"]
    C --> D{"Already solved"}
    D -->|yes| E["Use the package version"]
    D -->|no| F["Write it into the repo lib/, never inline"]
    B -->|no| G
    E --> G["Everything external lands in a file"]
    F --> G
    G --> H["Code to python/ blender/ exercises/, pulled back with read()"]
    G --> I["Images to images/, wrapped in figure(image(...), caption: none)"]
    G --> J["Data to data/, CSV first, feeding tableq(data, n)"]
    H --> K["typstyle; restore CRLF when the file was CRLF"]
    I --> K
    J --> K
    K --> L["Compile with the font path, then slide_qa.py"]
    L --> M["Report the conclusion: did it build, which line failed, which pages were flagged"]
```

## Scoop buckets

Three sibling skills that turn "upstream shipped something new" or "upstream shipped a new version" into a single command. They share an architecture: a recipe catalog, a shared library, a three-command CLI, a self-check, and a rule engine that validates the result before it is written.

They differ only where their target repositories force them to. The extras builds are the same skill ported to two buckets with different README conventions and different dominant package shapes; `scoop-extras-cn` additionally documents its divergence from `scoop-extras-plus` in the divergence section of its own `references/lint-rules.md` and at the top of its `references/coverage.md`.

|                 | `scoop-main-plus`          | `scoop-extras-plus`          | `scoop-extras-cn`          |
| :-------------- | :------------------------- | :--------------------------- | :------------------------- |
| Target bucket   | `$Scoop/buckets/main-plus` | `$Scoop/buckets/extras-plus` | `$Scoop/buckets/extras-cn` |
| Recipes         | 18                         | 16                           | 16                         |
| Lint rules      | 23                         | 23                           | 23                         |
| README language | English                    | English                      | Chinese                    |

**Common shape of each.** All three expose the same three trigger commands:

| Command    | Alias   | Job                                                             |
| :--------- | :------ | :-------------------------------------------------------------- |
| `generate` | `gen`   | Build a manifest from a recipe and fill it in                   |
| `update`   | `upd`   | Edit fields, bump the version, recompute hashes, probe upstream |
| `lint`     | `check` | Run the rule catalog and repair formatting                      |

Everything runs offline except `--checkver`, `--fetch-hash` and `--rehash`. Python standard library only, and the repo's Python target is 3.14; the scripts use no version-gated syntax, so an older 3.x still parses them. The scripts derive the package root themselves and run from any working directory.

One pipeline behind all three commands:

```mermaid
flowchart TD
    S["Resolve the bucket root: --repo, else a walk up from the cwd, else $Scoop/buckets/name"] --> G
    G["Upstream shipped a new package"] --> GEN["generate, alias gen"]
    U["Upstream shipped a new version"] --> UPD["update, alias upd"]
    A["Audit what is already there"] --> LIN["lint, alias check"]
    GEN --> RC["Recipe catalog, assets/recipes.jsonc"]
    RC --> RE["Rule engine, 23 rules"]
    UPD --> RE
    LIN --> RE
    RE --> D{"Error-level findings"}
    D -->|yes| X["The write is blocked, force overrides"]
    D -->|no| W["Write bucket/app.json plus the README summary row"]
```

### Shared guarantees

- **The bucket root is resolved at run time**, never baked in. The expansion order is `--repo <path>`, then a walk up from the current directory, then the bucket's own installed copy under `$Scoop`. No file in any package stores an expanded Scoop path, and the self-check fails if a literal reappears.
- **The rule engine runs before the write.** Error-level findings block it; `--force` overrides. `--dry-run` previews, `--print-json` dumps the result.
- **Existing key order is preserved.** `update` only slots *new* fields into their canonical position; a full reorder needs an explicit `--reorder`.
- **Hashes are never invented.** Either `--fetch-hash` streams the download and computes it, `--hash-from-file` uses a package already on disk, or the run prints the hint to follow up with `bin/checkhashes.ps1`.
- **The README is controlled.** Syncing touches only the summary tables it recognises and leaves every other column byte-identical. A missing section skips the sync with an explanation rather than mangling the file.
- **Line endings are CRLF repo-wide.** `.editorconfig` sets `end_of_line = crlf` for `[*]`, and `.gitattributes` makes the working tree match. A full `lint` walks the tree and reports every text file that is not CRLF (`W112`); that pass is read-only, and `--fix-format` rewrites only the two things the skill owns, `bucket/*.json` and `README.md`.
- **32bit is not supported.** `arch` accepts `64bit` and `arm64` only, so `url32` / `hash32` are neither accepted nor emitted.

The write target is always `<repo>/bucket/<app>.json` plus the README row; `bin/`, `scripts/` and `.github/` belong to Scoop and to each repo's CI and are never written to — the `W112` pass reads them, reports them, and leaves them alone.

### scoop-main-plus

Manifests for the **Main-Plus** bucket, which is bin-first: 39 of its 40 packages install through `bin` and it declares no `shortcuts` at all. A shortcut is the exception and signals that the package is not really a CLI tool. The bucket resolves to `$Scoop/buckets/main-plus` from any working directory when no `--repo` is given.

`generate` settles six questions up front — upstream, what ships, version, what goes on PATH, whether a shortcut is genuinely wanted, and the implementation language for the README — and asks rather than guesses. This bucket emits canonical key order, uses `--flat-url` to collapse a single-architecture `architecture` block, and documents the population evidence behind each of its 18 recipes in `references/coverage.md`.

`generate` asks before it builds, and the hash has three sanctioned sources:

```mermaid
flowchart TD
    A["generate: upstream shipped a new package"] --> Q["Settle six questions by asking, never guessing"]
    Q --> Q1["Upstream, what ships, version"]
    Q1 --> Q2["What goes on PATH, whether a shortcut is really wanted, README language"]
    Q2 --> R["List the recipes, cross-checked against references/recipes.md"]
    R --> AR["arch takes 64bit and arm64 only, or flat-url to collapse the single-architecture block"]
    AR --> HS{"Where does the hash come from"}
    HS -->|fetch-hash| B["Build, write bucket/app.json, sync the README row"]
    HS -->|hash-from-file| B
    HS -->|neither given| HINT["The command prints the bin/checkhashes.ps1 hint"]
    HINT --> B
    B --> L["lint the app to confirm"]
```

### scoop-extras-plus

Manifests for the **Extras-Plus** bucket (56 manifests, English-facing). Sixteen recipes; the README carries one `## ⭐️ Summary` table across five `###` sections with the three columns `App / Auto-Update ? / Note`.

`lint` aims at a baseline of **0 error-level findings** anywhere in the bucket, but the package self-check does not treat that as a hard assertion: the external bucket can acquire error-level findings from any upstream commit, so the self-check still prints the details, records only a warning, and reserves failure for issues the package itself can fix. `lint` prints live counts rather than a frozen number, because the bucket grows with every autoupdate commit. `SKILL.md` lists the real issues found so far, each tagged with the rule that caught it — a version pinned in the URL that no longer matches `version`, an `md5:` hash prefix Scoop does not accept, and a few README spellings that drifted from the manifest name.

Most questions about this bucket are answered by `lint` alone:

```mermaid
flowchart TD
    A["A question about extras-plus"] --> Q{"What is being asked"}
    Q -->|which packages have drifted| L["lint, read-only, W104 answers it without a bump"]
    Q -->|add a package| G["gen, 16 recipes, the README row goes into the one Summary table"]
    Q -->|bump a version| U["upd, checkver, apply, rehash"]
    L --> R["Rule engine, 23 rules"]
    G --> R
    U --> R
    R --> C["Report; the baseline is zero errors, so counts print live"]
```

### scoop-extras-cn

Manifests for the **Extras-CN** bucket (88 manifests, Chinese-facing). Same recipe catalog, same builders, same canonical key order as the Extras-Plus build; the differences are the ones this bucket actually forces, and the divergence section of `references/lint-rules.md` tabulates all of them; the flags and invocations live in `references/cli.md`.

What makes this one distinct:

- **Bilingual descriptions.** 57 of 88 manifests use Chinese, so rules that enforce English phrasing stand down for any string containing CJK — and the trailing-period check with them, since a Chinese sentence legitimately ends with a full-width full stop.
- **A four-column README** (a Chinese display-name column before `App`) with CJK cells padded to display width, split across a cross-platform group, a Windows-only group and an open-source-mirror group, plus a two-column plain-text mirror table.
- **A rule that was dead code elsewhere.** The README check was gated on the literal English heading `## ⭐️ Summary`, which this repo spells with a Chinese heading, so it never fired. Re-gated on "the README has summary tables", it surfaced 35 findings that split cleanly into 17 stable-convention entries and 18 genuine README gaps — a good illustration of why a check nobody can pass is worse than no check.

Two upstream rule fixes were carried into this build because they are latent bugs rather than repo-specific choices: the `jsonpath` / `xpath` regex requirement, and a recursive-delete pattern that was over-escaped and could never match.

The README path is where this build differs most:

```mermaid
flowchart TD
    A["Add or sync a package in extras-cn"] --> B{"Is the description Chinese"}
    B -->|yes, 57 of 88 are| C["English-phrasing rules stand down, the trailing-period check with them"]
    B -->|no| D["The English rules apply as written"]
    C --> E["Sync the README summary row"]
    D --> E
    E --> F["Four columns, Chinese display name before App, CJK cells padded by display width"]
    F --> G{"Does the spelling match the manifest name"}
    G -->|no| H["W105 fires and names the spelling it found"]
    G -->|yes| I["Row written, every other column byte-identical"]
```

## Working on a skill

Each skill validates itself offline:

```bash
python scripts/selfcheck.py                # most packages: identity, doc pointers, round trip
python scripts/sm_selftest.py              # Scoop skills: full self-check
python scripts/check_style.py --selfcheck  # project-tex: script ↔ rule table, both ways
python skill-inspect/scripts/verify.py .   # skill-inspect: read-only audit, no writes by default
```

The self-checks are not decoration. They enforce recipe ↔ builder coverage both ways, docs ↔ code consistency (`project-tex`'s rule table must match the code word for word, and `project-py` / `project-typ` reconcile their own checklists against the rules), round-trip serialization against the real bucket, README sync idempotence, and, in every package, the rules that `SKILL.md`'s `name` equals the directory name and that every file it references really exists.

In a read-only audit `package-selfcheck` inspects the shape of those scripts only; `--run-selfchecks` actually executes them, and only when the target is a whole package or the whole repo. Column widths in `docs/*.md` are the only hard rule for tables; those in a package's `references/` are diagnosed but never reflowed — the three Scoop self-checks require byte-identical README round trips, and a blanket reformat would break them.

For a read-only check: `python skill-inspect/scripts/verify.py --list` prints the audit rules table, and `python tools/parity_check.py` checks that the shared scripts across the Scoop forks have not drifted, and that each family's `SKILL.md` keeps the same section skeleton and `references/` index: wording may differ, a missing section or a dropped index entry may not. An audit is read-only by default; `--fix` writes to disk, and `--run-selfchecks` may do so too, so both need prior approval.

### Three conventions worth knowing before you edit

**Never add a `.json` data file to a Scoop skill.** The bucket CI validates every *changed* `.json` in the repository against Scoop's manifest schema — repo-wide, because the changed-file listing ignores its path filter. A non-manifest `.json` inside a skill turns CI red. That is why the recipe catalog ships as `assets/recipes.jsonc`: the `.jsonc` name is a deliberate dodge, and its content stays strict JSON rather than using comments.

**Never write a machine-local absolute path into a skill.** Packages get copied and ported, and a hard-coded path becomes wrong the moment it is copied. Refer to the skill itself with the `<this skill dir>` placeholder and to the home directory with `~`, and resolve tool and environment locations at run time. `skill-inspect`'s `no-local-paths` check backstops this.

**Do not leave a multi-exception clause for `ruff format` to rewrite.** On Python 3.14 it turns `except (A, B):` into the PEP 758 bare form `except A, B:`, which only 3.14+ can parse. `except (A, B) as e:` is no escape either: it trips F841, the autofix drops `as`, and formatting rewrites it back to the bare form. Split the exceptions into separate `except` clauses and verify the repo with `ast.parse(src, feature_version=(3, 13))`. The gate's repair stage writes to disk, so this is not a theoretical risk.
