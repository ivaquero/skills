# Python packages: `uv` is the only installer

`no-bare-pip` enforces this file. The audit that produced it touched eight packages
and found the same defect in three different places, which is why the check reads
every file in a package instead of only `SKILL.md`.

## The rule

Chinese wording, deployed verbatim into the packages that run Python:

> Python 包只用 `uv`——工程仓库（有或新建 `pyproject.toml`）走 `uv add` / `uv sync` /
> `uv run --with <包> <脚本>`，不用 `uv pip`；无项目文件、脚本必须由 PATH 上的 `python`
> 直接执行的宿主环境，才用 `uv pip install --system <包名>`（能隔离时先 `uv venv`）；
> 两条都不通就报告缺哪个包、试过什么并停下等用户，绝不回退 `pip` / `pip3` /
> `python -m pip`；`uv` 缺失先装 `uv`（`scoop install uv` / `winget install astral-sh.uv`）。

Two routes, chosen by what the package is:

| Situation                                           | Route                                                       |
| :-------------------------------------------------- | :---------------------------------------------------------- |
| A project that has, or should get, `pyproject.toml` | `uv add <pkg>` / `uv sync` / `uv run --with <pkg> <script>` |
| A host interpreter with no project file             | `uv venv .venv`, else `uv pip install --system <pkg>`       |
| Neither reachable                                   | report what is missing and stop; do not improvise           |

`--system` is what makes the host route honest: it installs into the interpreter the
scripts actually run under, so the package is importable without activating anything.
Without it, `uv pip install` needs a virtual environment.

## Why the check looks at scripts too

A compatibility note that commands the interpreter-module form is visible and gets
argued about. The one that survived here for months was a string printed when an
import fails:

```python
raise ModuleNotFoundError("请在同一环境执行：pip install openpyxl")  # ❌ 反例，不得照抄
```

The reader cannot tell that text from an instruction the author approved, and it is
copied into the next command line verbatim. Prose that forbids pip elsewhere in the
same package never reached that string.

## Pardons the check applies

- `uv pip install ...` — the word belongs to uv's subcommand namespace, not to pip.
- `python -m venv --without-pip .venv` — a flag that removes the tool.
- `apt install python3-pip` — a distribution package name.
- A line carrying `反例`, `错误示范`, `不得照抄`, `❌`, `bad:` or `wrong:` — the author
  is quoting a counterexample, not giving an instruction.

Anything else that reads as a command is a finding: an install verb on the
executable, or the interpreter-module form.

In prose the denial has to be of the right strength. An explicit prohibition (`禁止`,
`严禁`, `绝不`, `never`, `not allowed`) clears a command anywhere in its paragraph, because
the wording this repository ships puts it after the command. A weak word (`没有`, `不是`,
`不用`) only counts ahead of it. The first live run proved why: a sentence that ordered an
install and happened to end with 「没有侧边书签」 slipped past the earlier paragraph test, and
tightening it turned six findings into eight.

## Writing about the rule without tripping it

The polarity test is **local**: the marker nearest before the command decides. A
paragraph that ends with a denial does not excuse a sentence that opens with an
instruction, which is precisely how the old compatibility notes read — they commanded
the interpreter form and denied the bare executable in the same breath.

```bash
uv pip install --system openpyxl        # the route this package should name
pip install openpyxl                    # ❌ 反例，不得照抄
```

A fence gets no paragraph pardon: an executable line runs whatever the prose claims.
When a document must show the forbidden shape, keep the marker on that same line.

## Triage

A finding is not always an instruction. Two shapes survive in packages written before
this rule:

- a self-check that recognises a declared dependency only when it is written as a
  `pip`-and-verb line, so the match is a reference to a convention the parser still
  implements;
- a message that names such a line as a noun while reporting a missing declaration.

Neither is cleared by adding a marker. The package genuinely cannot express the uv
route: teach the parser to accept `uv pip install` and `uv add` next to the old
spelling, then rewrite the prose. Marking instead of fixing hides the coupling that
made the finding worth reading.

## Fixing a finding

1. Decide the route from the table above; most skill packages are host-runtime cases,
   so `uv pip install --system <pkg>` is the drop-in replacement.
2. If the package owns a `pyproject.toml`, prefer `uv add` and commit the lock file.
3. Fix the string in the script, not only the document beside it — the script is what
   the next agent executes.
4. If the machine has no `uv`, install `uv`; that is a setup step, not a licence to
   fall back.
5. When the package's own self-check parses the install line to decide what is declared,
   change the parser in the same pass. A parser that recognises only the old spelling
   turns the document fix into a "dependency not declared" failure, which reads like a
   typo and is really the coupling that produced the finding.
6. A self-check that matches every `--flag` in prose against its scripts' `argparse` will
   read `--system` and `--with` as claims about its own command line. Add them to that
   check's foreign-flag list; do not shorten the shared wording to dodge it.
7. Re-run the check over the whole repository afterwards. The point of the fix is that
   nothing else in the tree reads as an instruction, and a tightened rule tends to
   surface hits the loose one pardoned.
