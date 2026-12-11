"""skill-inspect builtin checkers: validations that do not go through an external tool.

Each checker has the signature `(path: Path) -> list[str]`, returns problem descriptions,
and an empty list means it passed. Reference one in `file-types.json` with
`{"check": "name"}`; `{"check": "name", "only": ["SKILL.md"]}` limits it to those file names.

To extend: add a function here and register it in `CHECKERS`; the engine needs no change.
"""

from __future__ import annotations

import ast
import io
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import tokenize
import zlib
from collections.abc import Callable
from functools import cache
from pathlib import Path

# YAML closes a frontmatter block with `---` or `...`. The closer must sit at the
# start of a line and be followed by a newline or EOF, so a `----` divider or an
# ellipsis inside prose is never mistaken for the end of frontmatter.
FRONTMATTER_END_RE = re.compile(r"\n(?:---|\.\.\.)(?=\n|$)")
NAME_RE = re.compile(r"^name:[ \t]*(.+?)[ \t]*$", re.MULTILINE)
DESC_RE = re.compile(r"^description:", re.MULTILINE)
TOP_LEVEL_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):")
ALLOWED_FRONTMATTER_KEYS = (
    "name",
    "description",
    "agent_created",
    "disable-model-invocation",
)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_CRC_LIMIT = 8 * 1024 * 1024
IHDR_LENGTH = 13

Checker = Callable[[Path], list[str]]


def _read_text(path: Path) -> tuple[str, list[str]]:
    try:
        # utf-8-sig strips a leading BOM, which would otherwise become part of
        # the first line and make `source.startswith("---")` fail on a valid
        # frontmatter. Files without a BOM decode identically to plain utf-8.
        return path.read_text(encoding="utf-8-sig"), []
    except (UnicodeDecodeError, OSError) as exc:
        return "", [f"cannot read as UTF-8: {exc}"]


def python_syntax(path: Path) -> list[str]:
    """Compile the source once to catch syntax-level errors; the cheapest regression net."""
    source, problems = _read_text(path)
    if problems:
        return problems
    try:
        compile(source, str(path), "exec")
    except (SyntaxError, ValueError) as exc:
        return [f"syntax compile failed: {exc}"]
    return []


def json_parse(path: Path) -> list[str]:
    """Confirm the file parses as JSON, catching hand-written syntax errors in data files."""
    source, problems = _read_text(path)
    if problems:
        return problems
    try:
        json.loads(source)
    except (json.JSONDecodeError, ValueError) as exc:
        return [f"JSON does not parse: {exc}"]
    return []


def skill_frontmatter(path: Path) -> list[str]:
    """Check the frontmatter has name == directory name, a description, and no extra keys.

    `ALLOWED_FRONTMATTER_KEYS` is the single source of truth for the exception list, and
    the exception only ever runs one way: a key the host writes in for itself (a platform
    state flag such as `agent_created`) is not an extra key the author added. Anything the
    author wants to say belongs in the body, not in a frontmatter field.

    Length is deliberately not gated: how long a description should be follows from how
    many trigger branches it needs, so a hard limit would only force useful branches out.
    """
    if path.name != "SKILL.md":
        return []
    source, problems = _read_text(path)
    if problems:
        return problems
    if not source.startswith("---"):
        return ["frontmatter missing"]
    closer = FRONTMATTER_END_RE.search(source, 3)
    if closer is None:
        return ["frontmatter not closed"]
    block = source[3 : closer.start()]
    found: list[str] = []
    match = NAME_RE.search(block)
    if match is None:
        found.append("frontmatter is missing name")
    else:
        name = match.group(1).strip().strip("\"'")
        if name != path.parent.name:
            found.append(
                f"frontmatter name={name!r} does not match "
                f"directory name {path.parent.name!r}"
            )
    if DESC_RE.search(block) is None:
        found.append("frontmatter is missing description")
    elif _unquoted_colon_in_description(block):
        found.append(
            "frontmatter description is an unquoted YAML scalar containing ': '; "
            "quote the value or the host's YAML parser will reject the block"
        )
    found.extend(_extra_frontmatter_keys(block))
    return found


def _extra_frontmatter_keys(block: str) -> list[str]:
    """Flag top-level keys outside the allowed set; extra keys drift out of date silently.

    Only the keys themselves are judged, not the indented list items under them.
    """
    allowed = ", ".join(ALLOWED_FRONTMATTER_KEYS)
    found: list[str] = []
    for line in block.splitlines():
        match = TOP_LEVEL_KEY_RE.match(line)
        if match is not None and match.group(1) not in ALLOWED_FRONTMATTER_KEYS:
            found.append(
                f"frontmatter key {match.group(1)!r} is not allowed; allowed: {allowed}"
            )
    return found


def _unquoted_colon_in_description(block: str) -> bool:
    """Detect a plain `description` scalar whose `: ` makes YAML parsing fail.

    The host reads frontmatter with a real YAML parser, not a regex. In an
    unquoted (plain) scalar, `: ` starts a mapping value, so a line such as
    `description: Audit files. Trigger words: audit` is rejected with
    `mapping values are not allowed here`. Quoted scalars, folded scalars, flow
    collections and trailing comments are legal YAML and must stay silent. This
    is a narrow syntax guard, not a YAML parser: it uses only the standard
    library and deliberately reports just this one failure mode.
    """
    for line in block.splitlines():
        match = re.match(r"^description:[ \t]*(.*)$", line)
        if match is None:
            continue
        value = match.group(1).strip()
        # A leading quote means the scalar is quoted, so a later `: ` is data;
        # a folded scalar takes its content from indented lines, where `: ` is
        # ordinary text. Flow collections are parsed as a single value too.
        if value.startswith(("'", '"', "{", "[")):
            return False
        if re.match(r"^[>|][0-9+-]*$", value):
            return False
        plain = value.split(" #", 1)[0].rstrip()
        return ": " in plain or plain.endswith(":")
    return False


def _frontmatter_parts(path: Path) -> tuple[str, str, list[str]]:
    """Return (frontmatter block, body, problems) for a SKILL.md path."""
    source, problems = _read_text(path)
    if problems:
        return "", "", problems
    if not source.startswith("---"):
        return "", source, ["frontmatter missing"]
    closer = FRONTMATTER_END_RE.search(source, 3)
    if closer is None:
        return "", source, ["frontmatter not closed"]
    return source[3 : closer.start()], source[closer.end() :], []


def _description_text(block: str) -> str:
    """Read `description`, including folded YAML (`>` / `|`) descriptions."""
    lines = block.splitlines()
    folded = {">", "|", ">-", "|-", ">+", "|+"}
    for index, line in enumerate(lines):
        if not line.startswith("description:"):
            continue
        inline = line.partition(":")[2].strip()
        if inline not in folded:
            return inline
        parts: list[str] = []
        for following in lines[index + 1 :]:
            if TOP_LEVEL_KEY_RE.match(following):
                break
            if following.startswith((" ", "\t")):
                parts.append(following.strip())
            elif not following.strip():
                continue
            else:
                break
        return " ".join(parts)
    return ""


TRIGGER_MARKERS: tuple[str, ...] = (
    "触发",
    "时使用",
    "trigger",
    "use when",
    "use this skill when",
    "when the user",
    "when a user",
)


def skill_trigger_branches(path: Path) -> list[str]:
    """A description must say when to fire and in which words a user would ask."""
    if path.name != "SKILL.md":
        return []
    block, _, problems = _frontmatter_parts(path)
    if problems:
        return []
    description = _description_text(block)
    if not description:
        return ["frontmatter description is empty"]
    lowered = description.lower()
    if not any(marker in lowered for marker in TRIGGER_MARKERS):
        return [
            (
                "description has no trigger branch; add 触发词 / Triggers / Use when "
                "and the words a user would actually say"
            )
        ]
    return []


SKILL_TYPE_TOKENS: tuple[str, ...] = (
    "约束型",
    "流程型",
    "混合型",
    "constraint",
    "process",
    "mixed",
)


def skill_type_declared(path: Path) -> list[str]:
    """The opening of the body must say whether the skill is a constraint or a process."""
    if path.name != "SKILL.md":
        return []
    _, body, problems = _frontmatter_parts(path)
    if problems:
        return []
    opening = "\n".join(body.splitlines()[:40]).lower()
    if not any(token in opening for token in SKILL_TYPE_TOKENS):
        return ["body does not declare the skill type in its opening section"]
    return []


def references_index(path: Path) -> list[str]:
    """Every file under references/ must be pointed to by SKILL.md."""
    if path.name != "SKILL.md":
        return []
    source, problems = _read_text(path)
    if problems:
        return problems
    folder = path.parent / "references"
    if not folder.is_dir():
        return []
    return [
        f"references/{item.relative_to(folder).as_posix()} is not pointed to by SKILL.md"
        for item in sorted(folder.rglob("*"))
        if item.is_file() and item.name not in source
    ]


SKIP_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".ruff_cache"}


def no_empty_dirs(path: Path) -> list[str]:
    """An empty directory is an unfinished thought, not a placeholder."""
    if path.name != "SKILL.md":
        return []
    root = path.parent
    found: list[str] = []
    for item in sorted(root.rglob("*")):
        if not item.is_dir() or any(part in SKIP_DIRS for part in item.parts):
            continue
        try:
            contents = list(item.iterdir())
        except OSError:
            continue
        if not contents:
            found.append(f"empty directory: {item.relative_to(root).as_posix()}/")
    return found


def script_stdlib_only(path: Path) -> list[str]:
    """Package scripts must import only the standard library or a sibling module."""
    if path.name != "SKILL.md":
        return []
    scripts = path.parent / "scripts"
    if not scripts.is_dir():
        return []
    local_names = {item.stem for item in scripts.rglob("*.py")} | {"scripts"}
    found: list[str] = []
    for item in sorted(scripts.rglob("*.py")):
        source, problems = _read_text(item)
        if problems:
            continue
        try:
            tree = ast.parse(source, filename=str(item))
        except SyntaxError:
            continue
        except ValueError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                roots = [] if node.level else [(node.module or "").split(".")[0]]
            else:
                continue
            for root in roots:
                if not root or root in local_names or root in sys.stdlib_module_names:
                    continue
                found.append(
                    f"{item.relative_to(scripts.parent).as_posix()}:{node.lineno} "
                    f"imports third-party module {root}; package scripts use only stdlib"
                )
    return sorted(set(found))


def _walk_png_chunks(data: bytes, found: list[str], seen: set[bytes]) -> int:
    """Walk the PNG chunk by chunk, returning the end offset and recording structural problems."""
    check_crc = len(data) <= PNG_CRC_LIMIT
    offset = len(PNG_SIGNATURE)
    while offset + 8 <= len(data):
        length, tag = struct.unpack(">I4s", data[offset : offset + 8])
        body_start = offset + 8
        body_end = body_start + length
        if body_end + 4 > len(data):
            found.append(f"chunk {tag!r} declares length {length} past end of file")
            return offset
        seen.add(tag)
        if tag == b"IHDR":
            if length != IHDR_LENGTH:
                found.append(f"IHDR length should be {IHDR_LENGTH}, got {length}")
            else:
                width, height = struct.unpack(">II", data[body_start : body_start + 8])
                if width == 0 or height == 0:
                    found.append(f"IHDR has invalid dimensions: {width}x{height}")
        if check_crc:
            expected = struct.unpack(">I", data[body_end : body_end + 4])[0]
            actual = zlib.crc32(data[offset + 4 : body_end]) & 0xFFFFFFFF
            if expected != actual:
                found.append(f"chunk {tag!r} CRC mismatch")
        offset = body_end + 4
        if tag == b"IEND":
            break
    return offset


def png_integrity(path: Path) -> list[str]:
    """oxipng rewrites the binary in place; re-check chunk structure and CRCs to confirm it held."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        return [f"cannot read: {exc}"]
    if not data.startswith(PNG_SIGNATURE):
        return ["not a PNG: signature mismatch"]
    found: list[str] = []
    seen: set[bytes] = set()
    offset = _walk_png_chunks(data, found, seen)
    if b"IHDR" not in seen:
        found.append("missing IHDR")
    if b"IEND" not in seen:
        found.append("missing IEND")
    elif offset != len(data):
        found.append(f"{len(data) - offset} extra bytes after IEND")
    return found


@cache
def _home_needles() -> tuple[str, ...]:
    """The spellings of this machine's home directory, used to spot hard-coded local paths.

    Only the home directory that really exists on this machine is used, so an
    illustrative `C:/Users/someone` in documentation never triggers a false positive.
    Anything shorter than 4 characters (such as `C:/`) is dropped, so a whole drive
    never becomes a match pattern.

    The result is cached: it depends only on the environment and the home directory,
    which are fixed for the life of the process, yet before this it was rebuilt for
    every `.py` file the gate scanned.
    """
    candidates = {str(Path.home())}
    for var in ("USERPROFILE", "HOME"):
        value = os.environ.get(var)
        if value:
            candidates.add(value)
    needles: list[str] = []
    for item in sorted(candidates):
        for form in (item, item.replace("\\", "/")):
            if len(form) > 3 and form not in needles:
                needles.append(form)
    return tuple(needles)


@cache
def _home_needles_lowered() -> tuple[tuple[str, str], ...]:
    """Pair each home-path needle with its lowercase form, computed once.

    Matching lowercases both sides, but the error message quotes the original
    spelling, so the pairs carry both and the scan loop does no per-file lowering.
    """
    return tuple((needle, needle.lower()) for needle in _home_needles())


def no_local_paths(path: Path) -> list[str]:
    """A skill package must not carry this machine's absolute paths: elsewhere that text is wrong.

    Only this machine's home directory is a needle. A platform-standard location such
    as `C:/Windows/Fonts` is deliberately out of scope: it is the same on every machine
    of that platform, so it is a portability question, not a stale local path.

    Binary files are skipped silently; portability is not their concern, so a decode
    failure is not counted as a problem.

    The two failure modes deliberately stay in separate clauses. Written as one
    tuple, `except (UnicodeDecodeError, OSError):`, the formatter would rewrite it
    at `target-version = "py314"` into the bare 3.14-only form (PEP 758) and this
    file would stop parsing on the 3.13 interpreter the gate may be running on.
    """
    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return []
    except OSError:
        return []
    lowered = source.lower()
    for needle, needle_lower in _home_needles_lowered():
        if needle_lower in lowered:
            return [
                (
                    f"found this machine's absolute path {needle}; a skill package gets "
                    "copied to other machines and paths, where a hard-coded path is simply "
                    "wrong -- use ~ or the <this skill dir> placeholder instead"
                )
            ]
    return []


# Self-check entry points, keyed by script name. They are discovered from each
# package's scripts/ directory, so adding a package needs no change here. A
# package is checked once, through its SKILL.md (see the `only` filter in the
# rules table). corner_skill.py is deliberately absent: run without arguments
# it writes a brief file into the repo root.
SELFCHECK_ENTRIES: dict[str, tuple[str, ...]] = {
    "selfcheck.py": (),
    "sm_selftest.py": (),
    "corner_audit.py": (),
    "corner_bank.py": (),
    "check_style.py": ("--selfcheck",),
    "checkers.py": (),
}
SELFCHECK_TIMEOUT = 120


def package_selfcheck(path: Path) -> list[str]:
    """Run the owning package's own self-tests, which the gate otherwise skips.

    The gate runs ruff/ty/rumdl but not the per-package round-trip tests, and
    those tests do not run ruff/ty. Wiring them into package_checks closes that
    gap whenever the gate is aimed at a package tree. sys.executable keeps the
    child on the same interpreter as the gate.

    A registered entry only counts when it can fail and says something: a script
    with no failure primitive anywhere is a library someone named wrongly, one
    without a `__main__` guard never runs its own code, and a script that prints
    nothing tells you nothing even when it exits 0.

    Shape checks are always read-only. Execution is opt-in via
    `SKILL_INSPECT_RUN_SELFCHECKS`, because several packages' self-checks write
    files; the audit engine sets that flag only for `--run-selfchecks`.
    """
    scripts = path.parent / "scripts"
    if not scripts.is_dir():
        return [
            (
                f"{path.parent.name}: no scripts/ directory, so there is no self-check "
                "to run — basics (验证 #1) requires one per package"
            )
        ]
    problems: list[str] = []
    entries = [
        (name, args)
        for name, args in sorted(SELFCHECK_ENTRIES.items())
        if (scripts / name).is_file()
    ]
    # Silence is not compliance. Two packages once shipped no self-check at all and
    # still came back green from this function, because an empty scan matched nothing
    # to complain about. Absence of an entry is itself the finding.
    if not entries:
        return [
            (
                f"{path.parent.name}: scripts/ contains no registered self-check "
                f"(entry points: {', '.join(sorted(SELFCHECK_ENTRIES))}) — a package "
                "with nothing to run passes this check only by never being tested"
            )
        ]
    for name, args in entries:
        entry = scripts / name
        if not _failure_form(entry):
            problems.append(
                f"{name}: registered as a self-check but holds no failure "
                f"primitive ({FAILURE_FORMS_HINT}) — it cannot fail, so a green "
                "run proves nothing"
            )
            continue
        if not _has_main_guard(entry):
            problems.append(
                f"{name}: registered as a self-check but has no "
                '`if __name__ == "__main__":` block, so running it directly '
                "executes none of the checks"
            )
            continue
        if os.environ.get("SKILL_INSPECT_RUN_SELFCHECKS") != "1":
            continue
        try:
            result = subprocess.run(
                [sys.executable, str(entry), *args],
                capture_output=True,
                text=True,
                timeout=SELFCHECK_TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            problems.append(f"{name}: self-check timed out ({exc})")
            continue
        except OSError as exc:
            problems.append(f"{name}: cannot start self-check ({exc})")
            continue
        if result.returncode != 0:
            tail = (result.stdout + result.stderr).strip().splitlines()[-8:]
            problems.append(
                f"{name}: self-check exit {result.returncode}: " + " | ".join(tail)
            )
            continue
        if not (result.stdout + result.stderr).strip():
            problems.append(
                f"{name}: self-check exited 0 but printed nothing — add a "
                "summary line so a silent no-op cannot pass"
            )
    return problems


# 能报出失败的形态，每个都带一句用于 finding 的措辞。这张表刻意是闭合的：自检
# 用其中任意一种即可，新形态要加到这里，而不是在运行期猜。
FAILURE_FORMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("an assert statement", re.compile(r"\bassert\s")),
    ("a check() call", re.compile(r"\b\w*check\w*\s*\(")),
    ("an expect() call", re.compile(r"\bexpect\s*\(")),
    ("a fail() call", re.compile(r"\bfail\s*\(")),
    # 名字就叫「失败」且被 append 的列表：`corner_audit.py` / `corner_bank.py` 收进
    # `fails`，由 `_report` 把非空列表翻成退出码 1。刻意不收 `problems.append(` ——
    # 那是辅助函数返回的东西，收进来等于让任何库都自称自检。
    (
        "a `fails`/`failures` list",
        re.compile(r"\b(?:fails|failures)\s*\.\s*append\s*\("),
    ),
    (
        "a literal non-zero exit",
        re.compile(r"\b(?:sys\.exit|SystemExit)\s*\(\s*[1-9]\d*\s*\)"),
    ),
)
FAILURE_FORMS_HINT = ", ".join(form for form, _ in FAILURE_FORMS)
MAIN_GUARD_RE = re.compile(r"""if\s+__name__\s*==\s*['"]__main__['"]\s*:""")


def _failure_form(entry: Path) -> str:
    """第一条命中的失败原语名称；一条都没有时返回空串。"""
    source, problems = _read_text(entry)
    if problems:
        return ""
    for form, pattern in FAILURE_FORMS:
        if pattern.search(source):
            return form
    return ""


def _has_main_guard(entry: Path) -> bool:
    """True when `python <script>` actually runs the script's own code."""
    source, problems = _read_text(entry)
    if problems:
        return False
    return MAIN_GUARD_RE.search(source) is not None


# --------------------------------------------------------------------------- #
# Rules basics states but this gate did not enforce until 2026-12
# --------------------------------------------------------------------------- #

# Tools the package shells out to at run time. Library names are deliberately
# absent: basics (结构 #5) forbids pinning the *environment*, while a pitfall that
# exists because a library renamed an API in one release is knowledge about that
# upstream -- deleting the number would delete the diagnosis.
RUNTIME_TOOLS = (
    r"(?:ruff|rumdl|\bty\b|uv|pandoc|ffmpeg|drawio|typst|node|npm|python|julia)"
)
_TOOL_VERSION = re.compile(
    rf"\b{RUNTIME_TOOLS}\s+v?(\d+\.\d+(?:\.\d+)?)", re.IGNORECASE
)
# A floor or a target is a requirement, not an environment claim, so a comparison
# operator or a requirement word before the version on the same line is a pardon.
_REQUIREMENT = re.compile(
    r"[≥><]=|\d\s*\+|以上|之后|以后|起\b|最低|要求|需要|支持|target|minimum|requires|since",
    re.IGNORECASE,
)

# A self-description of length ("本文档 387 行 / 29 KB") is a claim about the file
# it sits in, so it can be reconciled against that file. Token counts are not checked
# here: the repo's measure lives in `tools/tokencheck.py` (bytes / 3.5, soft limit
# 5000), and duplicating that formula inside the engine would grade a document against
# a number the document cannot reproduce. Ask the tool.
_SELF_SIZE = re.compile(r"(?:本文档|本包正文|正文约)\s*约?\s*(\d{2,4})\s*行")
_SELF_KB = re.compile(r"([\d.]+)\s*KB", re.IGNORECASE)


def no_tool_versions(path: Path) -> list[str]:
    """Package prose must not pin a runtime tool's version.

    basics (结构 #5): 「不写工具版本号…判据：把整包复制到另一台机器，不改一个字就能跑。」
    A recorded version is an observation about one machine; the next machine invalidates
    it silently, and a reader trusts the sentence rather than running the tool.
    """
    if path.name != "SKILL.md":
        return []
    root = path.parent
    found: list[str] = []
    targets = [path]
    if (root / "references").is_dir():
        targets += sorted((root / "references").glob("*.md"))
    for doc in targets:
        for lineno, line in enumerate(doc.read_text(encoding="utf-8").splitlines(), 1):
            for match in _TOOL_VERSION.finditer(line):
                if _REQUIREMENT.search(line[: match.start()]):
                    continue
                found.append(
                    f"{doc.relative_to(root).as_posix()}:{lineno} pins {match.group(0).strip()!r}; "
                    "resolve the version at run time (`<tool> --version`) instead of writing it down"
                )
    return found


def package_index(path: Path) -> list[str]:
    """Every script and asset must be reachable from the prose or from code that is.

    `references-index` covers `references/` only, which leaves the other two
    directories invisible: a script nobody names and nobody imports, or an asset no
    document and no program reads, is dead weight the gate reports as clean. Reaching
    a file through a documented parent counts (a module imported by the documented
    entry point, an asset the entry point globs), so this catches orphans, not detail.
    """
    if path.name != "SKILL.md":
        return []
    root = path.parent
    prose = path.read_text(encoding="utf-8")
    references = (root / "references").glob("*.md")
    prose += "\n" + "\n".join(p.read_text(encoding="utf-8") for p in references)

    scripts_dir = root / "scripts"
    scripts = (
        [
            p
            for p in sorted(scripts_dir.rglob("*.py"))
            if not any(part in SKIP_DIRS for part in p.parts)
        ]
        if scripts_dir.is_dir()
        else []
    )
    sources = {p: p.read_text(encoding="utf-8", errors="replace") for p in scripts}
    named = {p for p in scripts if p.name in prose or p.stem in prose}

    found: list[str] = []
    for script in sources:
        if script in named:
            continue
        if any(
            other in named and script.stem in text for other, text in sources.items()
        ):
            continue
        found.append(
            f"scripts/{script.name} is named by no document and imported by no named script"
        )

    assets_dir = root / "assets"
    if assets_dir.is_dir():
        for asset in sorted(p for p in assets_dir.rglob("*") if p.is_file()):
            if asset.name in prose or any(
                asset.name in text for text in sources.values()
            ):
                continue
            found.append(
                f"assets/{asset.relative_to(assets_dir).as_posix()} is named by no document "
                "and read by no script"
            )
    return found


def self_size_claim(path: Path) -> list[str]:
    """A line that measures its own file must match that file.

    Three packages each carried a stale 「本文档 N 行」 figure after unrelated edits:
    the sentence was written once and never recomputed, which is the failure mode the
    iron rule about recomputing numbers exists to stop. Line count is exact (off by
    one only when a trailing newline is ambiguous); KB gets 10% because the unit is
    not stated as binary or decimal.
    """
    if path.name != "SKILL.md":
        return []
    raw = path.read_bytes()
    lines = raw.decode("utf-8").splitlines()
    actual_lines = len(lines)
    actual_kb = len(raw) / 1024
    found: list[str] = []
    for lineno, line in enumerate(lines, 1):
        claims = _SELF_SIZE.findall(line)
        if not claims:
            continue
        found.extend(
            f"SKILL.md:{lineno} claims {claim} 行, the file has {actual_lines}"
            for claim in claims
            if abs(int(claim) - actual_lines) > 1
        )
        for match in _SELF_KB.finditer(line):
            value = float(match.group(1))
            if abs(value - actual_kb) > max(1.0, actual_kb * 0.1):
                found.append(
                    f"SKILL.md:{lineno} claims {value} KB, the file is {actual_kb:.1f} KB"
                )
    return found


# --------------------------------------------------------------------------- #
# A multi-exception `except` clause must survive a formatter and an old runtime
# --------------------------------------------------------------------------- #

# Both shapes below turned up in this repo on 2026-12-11: `docs-scrape/scripts/pdf.py`
# carried `except OSError, ValueError:` -- valid on 3.14+ only -- because `ruff format` had
# stripped the parentheses off a tuple clause, and every later re-format restored the
# breakage. references/gotchas.md records the mechanism and the fix; this checker enforces it.
_EXCEPT_BARE_RE = re.compile(
    r"^[ \t]*except\*?[ \t]+[A-Za-z_][\w.]*(?:[ \t]*,[ \t]*[A-Za-z_][\w.]+)+[ \t]*:",
    re.MULTILINE,
)
_TARGET_VERSION_RE = re.compile(
    r"""^[ \t]*target-version[ \t]*=[ \t]*["']py(\d{1,3})["']""", re.MULTILINE
)
_REQUIRES_PYTHON_RE = re.compile(
    r"""^[ \t]*requires-python[ \t]*=[ \t]*["'][^"']*?(\d+)\.(\d{1,2})""", re.MULTILINE
)
_PY_FENCE_RE = re.compile(
    r"^[ \t]{0,3}```(?:python3|python|py)[ \t]*\n(.*?)^[ \t]{0,3}```",
    re.DOTALL | re.MULTILINE,
)
# From this ruff target-version up, PEP 758 makes the parentheses optional and the
# formatter removes them. Below it a tuple clause is stable, and only the already
# paren-less form is a problem -- it is what the rewrite produces, so it needs the
# newer interpreter no matter which formatter touched the file.
_PEP_758_TARGET = 314
_PEP_758_VERSION = "3.14"


def _ruff_strips_except_parens(package: Path) -> bool:
    """Would `ruff format` drop the parentheses of `except (A, B):` in this package?

    Ruff takes its effective `target-version` from the nearest ancestor config, which is the
    same file the gate's `ruff format` step resolves when it runs from the repository root.
    A `pyproject.toml` with no `[tool.ruff]` table is not a ruff config at all, so the search
    continues upward; one that exists but pins nothing settles the question at "no rewrite".
    """
    for directory in (package, *package.parents):
        for name in ("ruff.toml", ".ruff.toml", "pyproject.toml"):
            candidate = directory / name
            if not candidate.is_file():
                continue
            try:
                text = candidate.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if name == "pyproject.toml" and "[tool.ruff]" not in text:
                continue
            pinned = _TARGET_VERSION_RE.search(text)
            if pinned:
                return int(pinned.group(1)) >= _PEP_758_TARGET
            floor = _REQUIRES_PYTHON_RE.search(text)  # ruff infers a target from it
            if floor:
                return (
                    int(f"{floor.group(1)}{int(floor.group(2)):02d}") >= _PEP_758_TARGET
                )
            return False
    return False


def _parenless_lines(code: str) -> list[tuple[int, str]]:
    """Statement-level `except A, B:` clauses, with comments and strings excluded.

    The form is a syntax error below 3.14, so an AST cannot see it on the gate's own
    interpreter. Tokens give the line numbers without needing the code to parse, and they
    skip the fixture strings and prose samples that spell the pattern out to explain it.
    """
    lines = code.splitlines()
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(code).readline))
    except Exception:  # noqa: BLE001 -- a fenced fragment is expected to be unlexable here
        # A fragment (a fence holding the body of a function, say) will not tokenize.
        # Fall back to a line scan: in a python fence the pattern is meant to be copied
        # out and run, so flagging an illustrative copy costs little.
        return [
            (number, line.strip())
            for number, line in enumerate(lines, 1)
            if _EXCEPT_BARE_RE.match(line)
        ]
    ignorable = {
        tokenize.NL,
        tokenize.COMMENT,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENCODING,
    }
    starts = {tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING}
    found: list[tuple[int, str]] = []
    for position, token in enumerate(tokens):
        if token.type != tokenize.NAME or token.string != "except":
            continue
        previous = next(
            (
                item
                for item in reversed(tokens[:position])
                if item.type not in ignorable
            ),
            None,
        )
        if previous is not None and previous.type not in starts:
            continue  # not a clause head
        depth = 0
        comma = False
        for follower in tokens[position + 1 :]:
            if follower.type == tokenize.NEWLINE:
                break
            if follower.type in (tokenize.NL, tokenize.COMMENT):
                continue
            if (
                follower.type == tokenize.NAME
                and depth == 0
                and follower.string == "as"
            ):
                break  # bound clauses are not rewritten, so there is nothing to flag
            if follower.type != tokenize.OP:
                continue
            if follower.string in "([{":
                depth += 1
            elif follower.string in ")]}":
                depth -= 1
            elif follower.string == "," and depth == 0:
                comma = True
            elif follower.string == ":" and depth == 0:
                break
        if comma:
            found.append((token.start[0], lines[token.start[0] - 1].strip()))
    return found


def except_clause_compat(path: Path) -> list[str]:
    """Every multi-exception `except` clause stays valid once it leaves this repository.

    `python-syntax` compiles a whole `.py` file and `script-stdlib-only` reads its imports,
    so the shape this rule is about slips past both: a tuple clause compiles happily right
    here, and what the formatter turns it into only compiles on a newer Python than the one
    that produced it. Fenced templates count as sources, because a fenced block is code a
    reader saves as `.py` -- and on 2026-12-11 `docs-summarize` moved its scripts into
    fences, out of `ruff format`'s reach (`[tool.ruff.format] exclude = ["*.md"]`) and out
    of every guard a formatter would otherwise have caught.
    """
    if path.name != "SKILL.md":
        return []
    root = path.parent
    rewritten = _ruff_strips_except_parens(root)
    sources: list[tuple[str, str, int, str]] = []

    scripts_dir = root / "scripts"
    if scripts_dir.is_dir():
        for file in sorted(p for p in scripts_dir.rglob("*.py") if p.is_file()):
            if any(part in SKIP_DIRS for part in file.parts):
                continue
            code, problems = _read_text(file)
            if not problems:
                sources.append((file.relative_to(root).as_posix(), code, 0, ""))

    documents = [path] if path.is_file() else []
    references_dir = root / "references"
    if references_dir.is_dir():
        documents += sorted(references_dir.glob("*.md"))
    for document in documents:
        text, problems = _read_text(document)
        if problems:
            continue
        rel = document.relative_to(root).as_posix()
        for fence in _PY_FENCE_RE.finditer(text):
            offset = text[: fence.start(1)].count("\n")
            sources.append((rel, fence.group(1), offset, " in a python fence"))

    found: list[str] = []
    for rel, code, offset, where in sources:
        lines = code.splitlines()
        for lineno, clause in _parenless_lines(code):
            found.append(
                f"{rel}:{offset + lineno} writes `{clause}`{where}; the paren-less form is "
                f"Python {_PEP_758_VERSION}+ syntax (PEP 758), so older interpreters reject "
                "it -- give each exception its own `except` clause"
            )
        if not rewritten:
            continue
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        except ValueError:  # a NUL byte in a fragment compiles to no AST
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            # A bound clause keeps its parentheses: only a tuple that stands alone can be
            # rewritten, so `except (A, B) as exc:` is stable by design.
            if node.name is not None or not isinstance(node.type, ast.Tuple):
                continue
            clause = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
            found.append(
                f"{rel}:{offset + node.lineno} writes `{clause}`{where}; the repository's ruff "
                f"target-version lets `ruff format` strip the parentheses, and the result is "
                f"Python {_PEP_758_VERSION}+ syntax -- give each exception its own `except` "
                "clause, which no formatter rewrites"
            )
    return found


# --------------------------------------------------------------------------- #
# Python packages: the installer named in a package is uv, never a bare pip call
# --------------------------------------------------------------------------- #

# Two command shapes count as candidates: the interpreter-module form, and an
# install verb hung directly on the executable. Prose that only names the tool
# (「绝不回退 `pip`」) carries neither, so a prohibition list can never read as a
# violation of itself.
_PIP_MODULE_RE = re.compile(r"\bpython[\w.]*[ \t]+-m[ \t]+pip\b")
_PIP_VERB_RE = re.compile(
    r"\b(?:pip|pip3)[ \t]+(?:install|uninstall|download|wheel|freeze|list|show)\b"
)

# Left context that makes the word legal. All three turned up while this rule was
# being written and each is a different mechanism: uv keeps a pip-compatible
# subcommand namespace, `--without-` is a venv flag that removes the tool, and the
# Debian package name just carries the word.
_PIP_LEGAL_BEFORE = ("uv ", "--without-", "without-")
_PIP_PACKAGE_NAME = re.compile(r"\bpython\d*-$")

# A use-verb is only ever judged against the nearest marker ahead of the command.
# The shipped case that paragraph logic cannot separate is one line that both
# commands the interpreter form and denies the bare executable, so 「绝不回退」 has to
# outrank a distant 「由」 and 「需要使用」 has to outrank a trailing 「不直接调用」.
_PIP_USE_RE = re.compile(
    r"使用|要用|需用|请用|必须|需要|应该|一律|统一|改用|改成|换成|替换成|代替|直接调用|执行|运行|照抄|建议"
)
# Two strengths. A strong denial is an explicit prohibition and may sit anywhere in the
# paragraph -- the English wording that clears this package's own PDF skill puts the
# prohibition after the command. A weak denial (`没有`, `不是`) is ordinary vocabulary and
# only counts ahead of the command: the first live run of this check found a prescription
# surviving because an unrelated 「没有侧边书签」 shared its paragraph.
_PIP_STRONG_DENY_RE = re.compile(
    r"禁止|严禁|不许|不得|绝不|不出现|禁用|勿|别用|never|forbidden|avoid|don't|not allowed",
    re.IGNORECASE,
)
_PIP_WEAK_DENY_RE = re.compile(r"不要|不用|不能|不是|不该|没有", re.IGNORECASE)
_PIP_DENY_RE = re.compile(
    rf"(?:{_PIP_STRONG_DENY_RE.pattern}|{_PIP_WEAK_DENY_RE.pattern})",
    re.IGNORECASE,
)
# A deliberate counterexample marker is the author speaking, not the code running,
# so it pardons even inside a fence. It has to be explicit: a generic denial elsewhere
# in the sentence does not, because that is exactly how the old compatibility notes
# read while they were ordering the interpreter-module form.
_PIP_COUNTER_EXAMPLE = (
    "反例",
    "错误示范",
    "不得照抄",
    "不要这样",
    "❌",
    "bad:",
    "wrong:",
)

# A script that prints an install command into its own error text is the leak this
# rule exists for: prose gets reread, an error string gets executed by the next
# agent verbatim. Everything a package ships is therefore in scope, not just `.md`.
_PIP_SCAN_SUFFIXES = frozenset(
    {
        ".md",
        ".txt",
        ".py",
        ".sh",
        ".bash",
        ".zsh",
        ".ps1",
        ".mjs",
        ".cjs",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".json",
        ".jsonc",
        ".toml",
        ".yaml",
        ".yml",
        ".cfg",
        ".ini",
        ".html",
    }
)
_PIP_TEXT_SUFFIXES = frozenset({".md", ".txt"})
_FENCE_RE = re.compile(r"^[ \t]{0,3}(?:```|~~~)")


def _document_rows(text: str) -> list[tuple[int, str, bool, int]]:
    """`(lineno, line, inside_code_fence, paragraph_index)` for a markdown document."""
    rows: list[tuple[int, str, bool, int]] = []
    in_fence = False
    paragraph = 0
    for lineno, line in enumerate(text.splitlines(), 1):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            rows.append((lineno, line, in_fence, paragraph))
            continue
        if not line.strip():
            paragraph += 1
        rows.append((lineno, line, in_fence, paragraph))
    return rows


def _paragraph_texts(text: str) -> list[tuple[int, int, str]]:
    """`(first_lineno, last_lineno, body)` per blank-line-separated block."""
    spans: list[tuple[int, int, str]] = []
    start = 1
    for block in re.split(r"\n[ \t]*\n", text):
        count = len(block.splitlines())
        spans.append((start, start + count - 1, block))
        start += count + 1
    return spans


def _pip_candidates(line: str) -> list[re.Match[str]]:
    """Bare-pip command shapes on the line, minus the spellings uv owns."""
    found: list[re.Match[str]] = []
    for pattern in (_PIP_MODULE_RE, _PIP_VERB_RE):
        for match in pattern.finditer(line):
            head = line[: match.start()]
            if head.endswith(_PIP_LEGAL_BEFORE) or _PIP_PACKAGE_NAME.search(head):
                continue
            found.append(match)
    return found


def _local_polarity(prefix: str) -> str:
    """What the text right before the command says: `use`, `deny`, or `''`."""
    use = None
    for match in _PIP_USE_RE.finditer(prefix):
        use = match
    deny = None
    for match in _PIP_DENY_RE.finditer(prefix):
        deny = match
    if use is None and deny is None:
        return ""
    if deny is not None and (use is None or deny.start() > use.start()):
        return "deny"
    return "use"


def no_bare_pip(path: Path) -> list[str]:
    """No file in the package tells anyone to install Python packages with pip.

    `script-stdlib-only` proves a package's own scripts import nothing third-party;
    it says nothing about the install command a document or an error string hands to
    the next reader, which is how a bare interpreter-module call survived in six
    shipped packages while their prose claimed the environment was managed elsewhere.
    The installer in this repository is uv, so the rule is mechanical: a candidate
    command is cleared only by an explicit counterexample marker on its line, by a
    denial nearest ahead of it, or -- in prose -- by a strong prohibition somewhere in
    its paragraph. See `references/python-packages.md` for the routes.

    Inside a fence or a code file a paragraph does not count: a table of pitfalls
    explains a command, a runnable line executes it.
    """
    if path.name != "SKILL.md":
        return []
    root = path.parent
    found: list[str] = []
    for doc in sorted(item for item in root.rglob("*") if item.is_file()):
        if any(part in SKIP_DIRS for part in doc.parts):
            continue
        suffix = doc.suffix.lower()
        if suffix not in _PIP_SCAN_SUFFIXES:
            continue
        text, problems = _read_text(doc)
        if problems:
            continue
        rel = doc.relative_to(root).as_posix()
        is_text = suffix in _PIP_TEXT_SUFFIXES
        lines = text.splitlines()
        spans = _paragraph_texts(text) if is_text else []
        for lineno, line, in_fence, _ in _document_rows(text):
            candidates = _pip_candidates(line)
            if not candidates:
                continue
            at = candidates[0].start()
            snippet = candidates[0].group(0)
            if any(marker in line for marker in _PIP_COUNTER_EXAMPLE):
                continue
            if not is_text or in_fence:
                if _local_polarity(line[:at]) != "deny":
                    found.append(_pip_finding(rel, lineno, snippet))
                continue
            span = next((item for item in spans if item[0] <= lineno <= item[1]), None)
            if span is None:
                prefix, block = line[:at], line
            else:
                block = span[2]
                head = lines[span[0] - 1 : lineno - 1]
                prefix = "\n".join([*head, line[:at]])
            polarity = _local_polarity(prefix)
            if polarity == "deny":
                continue
            if polarity == "use":
                found.append(_pip_finding(rel, lineno, snippet))
                continue
            if _PIP_STRONG_DENY_RE.search(block) is None:
                found.append(_pip_finding(rel, lineno, snippet))
    return found


def _pip_finding(rel: str, lineno: int, snippet: str) -> str:
    return (
        f"{rel}:{lineno} names `{snippet}` as the way to install; Python packages "
        "go through uv -- project files take `uv add` / `uv sync` / `uv run --with`, "
        "a host interpreter with no project file takes `uv pip install --system`, "
        "and a package that can reach neither reports and stops "
        "(references/python-packages.md)"
    )


CHECKERS: dict[str, Checker] = {
    "python-syntax": python_syntax,
    "json-parse": json_parse,
    "skill-frontmatter": skill_frontmatter,
    "skill-trigger-branches": skill_trigger_branches,
    "skill-type-declared": skill_type_declared,
    "references-index": references_index,
    "no-empty-dirs": no_empty_dirs,
    "script-stdlib-only": script_stdlib_only,
    "png-integrity": png_integrity,
    "no-local-paths": no_local_paths,
    "package-selfcheck": package_selfcheck,
    "no-tool-versions": no_tool_versions,
    "no-bare-pip": no_bare_pip,
    "package-index": package_index,
    "self-size-claim": self_size_claim,
    "except-clause-compat": except_clause_compat,
}


# --------------------------------------------------------------------------- #
# Self-check: the rules table and this module must describe the same world
# --------------------------------------------------------------------------- #


def _check(cond: bool, label: str, results: list[tuple[bool, str]]) -> None:
    """Record one assertion. `assert` is deliberately unused: `python -O` drops it."""
    print(f"{'ok  ' if cond else 'FAIL'} {label}")
    results.append((cond, label))


def _rules_table(package: Path) -> tuple[dict, list[str]]:
    source, problems = _read_text(package / "scripts" / "file-types.json")
    if problems:
        return {}, problems
    try:
        rules = json.loads(source)
    except (json.JSONDecodeError, ValueError) as exc:
        return {}, [f"file-types.json does not parse: {exc}"]
    if not isinstance(rules, dict):
        return {}, ["file-types.json is not a JSON object"]
    return rules, []


def self_check() -> int:
    """Check the rules table against `CHECKERS`, with a positive and a negative sample each.

    Registered in `SELFCHECK_ENTRIES`, so this is what makes the pack's own
    "every package has a one-command self-check" rule true for skill-inspect too.

    Exit 2 when the self-check cannot run at all (rules table missing, unparseable
    or empty); 1 for an ordinary failing finding; 0 when everything passes.
    """
    package = Path(__file__).resolve().parent.parent
    rules, problems = _rules_table(package)
    if problems:
        print(f"skill-inspect self-check: cannot run — {problems[0]}")
        return 2
    results: list[tuple[bool, str]] = []
    _check(
        not problems,
        f"file-types.json parses ({problems[0] if problems else 'ok'})",
        results,
    )

    types = rules.get("types") or []
    if not types:
        print("skill-inspect self-check: cannot run — rules table defines no types")
        return 2
    checks = [ref.get("check") for ref in rules.get("package_checks") or []]
    for block in types:
        checks.extend(ref.get("check") for ref in block.get("builtins") or [])
    unknown = sorted({str(name) for name in checks if name not in CHECKERS})
    _check(
        not unknown,
        f"every referenced checker exists ({', '.join(unknown) or 'ok'})",
        results,
    )

    ids = [block.get("id") for block in types]
    _check(
        bool(ids) and len(ids) == len(set(ids)),
        f"type ids are unique ({len(ids)} types)",
        results,
    )

    bad_suffix = [
        suffix
        for block in types
        for suffix in block.get("suffixes") or []
        if not suffix.startswith(".") or suffix != suffix.lower()
    ]
    _check(
        not bad_suffix,
        f"suffixes are lowercase and dot-prefixed ({bad_suffix or 'ok'})",
        results,
    )

    owners: dict[str, str] = {}
    clashes: list[str] = []
    for block in types:
        for suffix in block.get("suffixes") or []:
            if suffix in owners and owners[suffix] != block.get("id"):
                clashes.append(f"{suffix}: {owners[suffix]} vs {block.get('id')}")
            owners[suffix] = str(block.get("id"))
    _check(
        not clashes,
        f"no suffix is claimed twice ({'; '.join(clashes) or 'ok'})",
        results,
    )

    own = package / "SKILL.md"
    _check(
        skill_frontmatter(own) == [],
        "this pack's SKILL.md passes its own frontmatter rule",
        results,
    )

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        wrong = work / "some-other-name"
        wrong.mkdir()
        (wrong / "SKILL.md").write_text(
            "---\nname: not-the-directory\ndescription: d\ntheme: dark\n---\nbody\n",
            encoding="utf-8",
        )
        found = skill_frontmatter(wrong / "SKILL.md")
        _check(
            any("does not match" in item for item in found)
            and any("'theme'" in item for item in found),
            "a wrong name and an extra key are both flagged",
            results,
        )

        bom_pack = work / "bom-pack"
        bom_pack.mkdir()
        (bom_pack / "SKILL.md").write_bytes(
            b"\xef\xbb\xbf"
            + (
                '---\nname: bom-pack\ndescription: "d. Trigger: do x."\n---\n'
                "\n# X\n\n**Skill type**: process (流程型).\n"
            ).encode()
        )
        _check(
            skill_frontmatter(bom_pack / "SKILL.md") == []
            and skill_trigger_branches(bom_pack / "SKILL.md") == []
            and skill_type_declared(bom_pack / "SKILL.md") == [],
            "a UTF-8 BOM still yields a readable frontmatter and body",
            results,
        )

        dots_pack = work / "dots-pack"
        dots_pack.mkdir()
        (dots_pack / "SKILL.md").write_text(
            '---\nname: dots-pack\ndescription: "d. Trigger: do x."\n...\n'
            "\n# X\n\n**Skill type**: process (流程型).\n",
            encoding="utf-8",
        )
        _check(
            skill_frontmatter(dots_pack / "SKILL.md") == []
            and skill_trigger_branches(dots_pack / "SKILL.md") == []
            and skill_type_declared(dots_pack / "SKILL.md") == [],
            "a `...` closer yields a readable frontmatter and body",
            results,
        )

        false_closer = work / "false-closer"
        false_closer.mkdir()
        (false_closer / "SKILL.md").write_text(
            "---\nname: false-closer\ndescription: d\n----\nmore\n",
            encoding="utf-8",
        )
        _check(
            any(
                "not closed" in item
                for item in skill_frontmatter(false_closer / "SKILL.md")
            ),
            "a `----` divider is not accepted as a closer",
            results,
        )

        yaml_plain = work / "yaml-plain"
        yaml_plain.mkdir()
        (yaml_plain / "SKILL.md").write_text(
            "---\nname: yaml-plain\n"
            "description: Audit files. Trigger words: audit, check.\n---\nbody\n",
            encoding="utf-8",
        )
        _check(
            any(
                "unquoted YAML scalar" in item
                for item in skill_frontmatter(yaml_plain / "SKILL.md")
            ),
            "an unquoted description with ': ' is flagged",
            results,
        )

        yaml_quoted = work / "yaml-quoted"
        yaml_quoted.mkdir()
        (yaml_quoted / "SKILL.md").write_text(
            "---\nname: yaml-quoted\n"
            'description: "Audit files. Trigger words: audit, check."\n---\nbody\n',
            encoding="utf-8",
        )
        _check(
            skill_frontmatter(yaml_quoted / "SKILL.md") == [],
            "a quoted description with ': ' passes",
            results,
        )

        yaml_folded = work / "yaml-folded"
        yaml_folded.mkdir()
        (yaml_folded / "SKILL.md").write_text(
            "---\nname: yaml-folded\n"
            "description: >\n  Audit files. Trigger words: audit, check.\n---\nbody\n",
            encoding="utf-8",
        )
        _check(
            skill_frontmatter(yaml_folded / "SKILL.md") == [],
            "a folded description with ': ' passes",
            results,
        )

        yaml_comment = work / "yaml-comment"
        yaml_comment.mkdir()
        (yaml_comment / "SKILL.md").write_text(
            "---\nname: yaml-comment\n"
            "description: Audit files # note: here\n---\nbody\n",
            encoding="utf-8",
        )
        _check(
            skill_frontmatter(yaml_comment / "SKILL.md") == [],
            "a trailing comment with ': ' is not a mapping separator",
            results,
        )

        broken = work / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        _check(json_parse(broken) != [], "malformed JSON is flagged", results)
        good = work / "good.json"
        good.write_text('{"a": 1}', encoding="utf-8")
        _check(json_parse(good) == [], "valid JSON passes", results)

        broken_py = work / "broken.py"
        broken_py.write_text("def oops(:\n    pass\n", encoding="utf-8")
        _check(
            python_syntax(broken_py) != [],
            "a syntactically invalid Python file is flagged",
            results,
        )
        valid_py = work / "valid.py"
        valid_py.write_text("def ok():\n    return 1\n", encoding="utf-8")
        _check(python_syntax(valid_py) == [], "valid Python passes", results)

        leaky = work / "leaky.md"
        leaky.write_text(f"see {Path.home()}/notes", encoding="utf-8")
        _check(
            no_local_paths(leaky) != [], "this machine's home path is flagged", results
        )
        portable = work / "portable.md"
        portable.write_text("see <this skill dir>/scripts", encoding="utf-8")
        _check(no_local_paths(portable) == [], "the placeholder is accepted", results)

        good_skill = work / "good-skill"
        good_skill.mkdir()
        (good_skill / "SKILL.md").write_text(
            "---\nname: good-skill\n"
            "description: >\n  Do X. Triggers: do x, 做 X.\n"
            "agent_created: true\n---\n\n# X\n\n"
            "**Skill type**: process (流程型).\n",
            encoding="utf-8",
        )
        bad_skill = work / "bad-skill"
        bad_skill.mkdir()
        (bad_skill / "SKILL.md").write_text(
            "---\nname: bad-skill\ndescription: A sentence with no branch.\n---\n"
            "\n# X\n\nSome prose.\n",
            encoding="utf-8",
        )
        _check(
            skill_trigger_branches(good_skill / "SKILL.md") == []
            and skill_trigger_branches(bad_skill / "SKILL.md") != [],
            "a folded trigger description passes and a branchless one is flagged",
            results,
        )
        _check(
            skill_type_declared(good_skill / "SKILL.md") == []
            and skill_type_declared(bad_skill / "SKILL.md") != [],
            "a declared skill type passes and a missing one is flagged",
            results,
        )

        pack = work / "ref-pack"
        refs = pack / "references"
        refs.mkdir(parents=True)
        (refs / "orphan.md").write_text("orphan", encoding="utf-8")
        (pack / "empty").mkdir()
        skill = pack / "SKILL.md"
        skill.write_text(
            "---\nname: ref-pack\ndescription: d\n---\n\n# X\n\n"
            "Read references/orphan.md.\n",
            encoding="utf-8",
        )
        _check(references_index(skill) == [], "a referenced file passes", results)
        (refs / "stray.md").write_text("stray", encoding="utf-8")
        _check(
            references_index(skill) != [],
            "an unreferenced references file is flagged",
            results,
        )
        _check(
            no_empty_dirs(skill) != [], "an empty package directory is flagged", results
        )
        (pack / "empty" / "placeholder.md").write_text("x", encoding="utf-8")
        _check(no_empty_dirs(skill) == [], "a filled directory passes", results)

        scripts = pack / "scripts"
        scripts.mkdir()
        (scripts / "good.py").write_text("import json\n", encoding="utf-8")
        (scripts / "bad.py").write_text("import numpy\n", encoding="utf-8")
        imports = script_stdlib_only(skill)
        _check(
            any("bad.py" in item for item in imports)
            and not any("good.py" in item for item in imports),
            "third-party imports are flagged while stdlib passes",
            results,
        )

        fake = work / "fake.png"
        fake.write_bytes(b"not a png")
        _check(png_integrity(fake) != [], "a non-PNG is flagged", results)

        # 失败原语的边界：收集到 `fails` 里算数，返回 `problems` 的辅助函数不算。
        # 这两个样本是这条规则的正反两面，缺一面就会往任意一个方向漂。
        collector = work / "collector.py"
        collector.write_text(
            "def main():\n"
            "    fails = []\n"
            "    fails.append('x')\n"
            "    print('ok')\n"
            "    return 1 if fails else 0\n"
            "\n\n"
            "if __name__ == '__main__':\n"
            "    raise SystemExit(main())\n",
            encoding="utf-8",
        )
        _check(
            _failure_form(collector) != "",
            "a `fails.append` collector counts as a failure primitive",
            results,
        )
        _check(_has_main_guard(collector), "a `__main__` guard is recognised", results)

        helper = work / "helper.py"
        helper.write_text(
            "def collect(problems):\n    problems.append('x')\n    return problems\n",
            encoding="utf-8",
        )
        _check(
            _failure_form(helper) == "",
            "a `problems.append` helper is not a failure primitive",
            results,
        )
        _check(
            not _has_main_guard(helper),
            "a script without a `__main__` guard is flagged",
            results,
        )

        # 三条新规则各带正反两面。没有反例的检查器等于没有检查器：它会一直返回空，
        # 看起来像「全包通过」，实际什么都没判。
        pinned = work / "pinned-pack"
        pinned.mkdir()
        (pinned / "references").mkdir()
        (pinned / "SKILL.md").write_text(
            "---\nname: pinned-pack\ndescription: d\n---\n\n# X\n\n"
            "本仓用 ruff 0.14.2 跑一遍。\n",
            encoding="utf-8",
        )
        hits = no_tool_versions(pinned / "SKILL.md")
        _check(
            any("ruff 0.14.2" in item for item in hits),
            "a pinned tool version in prose is flagged",
            results,
        )
        (pinned / "SKILL.md").write_text(
            "---\nname: pinned-pack\ndescription: d\n---\n\n# X\n\n"
            "需要 ruff 0.14 以上，版本用 `ruff --version` 现取。\n",
            encoding="utf-8",
        )
        _check(
            no_tool_versions(pinned / "SKILL.md") == [],
            "a version floor resolved at run time is not a pin",
            results,
        )

        (pack / "SKILL.md").write_text(
            (pack / "SKILL.md").read_text(encoding="utf-8")
            + "\nNamed: `good.py`, `bad.py`, `helpers.py` and `orphan.png`.\n",
            encoding="utf-8",
        )
        (pack / "scripts" / "helpers.py").write_text("x = 1\n", encoding="utf-8")
        (pack / "assets").mkdir()
        (pack / "assets" / "orphan.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        _check(
            package_index(pack / "SKILL.md") == [],
            "a named script and a named asset pass the index rule",
            results,
        )
        (pack / "scripts" / "unlisted.py").write_text("x = 2\n", encoding="utf-8")
        (pack / "assets" / "unused.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        orphans = package_index(pack / "SKILL.md")
        _check(
            any("unlisted.py" in item for item in orphans)
            and any("unused.png" in item for item in orphans),
            "an unnamed script and an unread asset are both flagged",
            results,
        )

        claims = work / "claims-pack"
        claims.mkdir()
        (claims / "SKILL.md").write_text(
            "---\nname: claims-pack\ndescription: d\n---\n\n# X\n\n本文档 999 行 / 99 KB。\n",
            encoding="utf-8",
        )
        wrong = self_size_claim(claims / "SKILL.md")
        _check(
            any("999 行" in item for item in wrong)
            and any("99.0 KB" in item for item in wrong),
            "a self-measuring line that disagrees with the file is flagged",
            results,
        )
        real = len((claims / "SKILL.md").read_text(encoding="utf-8").splitlines())
        kb = round(len((claims / "SKILL.md").read_bytes()) / 1024, 1)
        (claims / "SKILL.md").write_text(
            "---\nname: claims-pack\ndescription: d\n---\n\n# X\n\n"
            f"本文档 {real} 行 / {kb} KB。\n",
            encoding="utf-8",
        )
        _check(
            self_size_claim(claims / "SKILL.md") == [],
            "a recomputed length claim passes",
            results,
        )

        bare = work / "bare-pack"
        bare.mkdir()
        (bare / "SKILL.md").write_text(
            "---\nname: bare-pack\ndescription: d\n---\n\n# X\n", encoding="utf-8"
        )
        _check(
            any(
                "no scripts/ directory" in item
                for item in package_selfcheck(bare / "SKILL.md")
            ),
            "a package with no scripts/ is flagged, not skipped",
            results,
        )
        (bare / "scripts").mkdir()
        (bare / "scripts" / "tools.py").write_text("x = 1\n", encoding="utf-8")
        _check(
            any(
                "no registered self-check" in item
                for item in package_selfcheck(bare / "SKILL.md")
            ),
            "a scripts/ folder without a self-check entry is flagged",
            results,
        )
        (bare / "scripts" / "selfcheck.py").write_text(
            "def main():\n    fails = []\n    fails.append('x')\n"
            "    print(f'{len(fails)} failure(s)')\n    return 1 if fails else 0\n\n\n"
            "if __name__ == '__main__':\n    raise SystemExit(main())\n",
            encoding="utf-8",
        )
        # Shape only: under --run-selfchecks this 5-line fixture would really run and
        # exit non-zero on purpose, so hold the opt-in flag off for this assertion.
        saved = os.environ.pop("SKILL_INSPECT_RUN_SELFCHECKS", None)
        bare_audit = package_selfcheck(bare / "SKILL.md")
        if saved is not None:
            os.environ["SKILL_INSPECT_RUN_SELFCHECKS"] = saved
        _check(
            bare_audit == [],
            "a registered entry with a failure primitive passes in audit mode",
            results,
        )

        # except 子句的两条判据各带正反两面：脆弱形态只在仓库当前的 ruff target-version
        # 下会被改写，无括号形态在任何配置下都是 3.14+ 语法，所以两边都得留在盘上验。
        (work / "pyproject.toml").write_text(
            '[tool.ruff]\ntarget-version = "py314"\n', encoding="utf-8"
        )
        legacy = work / "py313"
        legacy.mkdir()
        (legacy / "pyproject.toml").write_text(
            '[tool.ruff]\ntarget-version = "py313"\n', encoding="utf-8"
        )
        for name, clause in (
            ("tuple-pack", "except (OSError, ValueError):"),
            ("bare-pack-758", "except OSError, ValueError:"),
        ):
            pack = legacy / name
            (pack / "scripts").mkdir(parents=True)
            (pack / "SKILL.md").write_text(
                f"---\nname: {name}\ndescription: d\n---\n\n# X\n", encoding="utf-8"
            )
            (pack / "scripts" / "clause.py").write_text(
                f"try:\n    x = 1\n{clause}\n    pass\n", encoding="utf-8"
            )
        _check(
            except_clause_compat(legacy / "tuple-pack" / "SKILL.md") == [],
            "a tuple clause passes while the formatter still keeps its parentheses",
            results,
        )
        _check(
            any(
                "clause.py:3" in item
                for item in except_clause_compat(legacy / "bare-pack-758" / "SKILL.md")
            ),
            "the paren-less form is flagged even below the rewriting target",
            results,
        )

        modern = work / "modern-pack"
        (modern / "scripts").mkdir(parents=True)
        (modern / "references").mkdir()
        (modern / "SKILL.md").write_text(
            "---\nname: modern-pack\ndescription: d\n---\n\n# X\n\n"
            "```text\nexcept (TypeError, ValueError):\n```\n",
            encoding="utf-8",
        )
        (modern / "references" / "flow.md").write_text(
            "# Flow\n\n```python\ntry:\n    x = 1\n"
            "except (TypeError, ValueError):\n    pass\n```\n",
            encoding="utf-8",
        )
        (modern / "scripts" / "bound.py").write_text(
            "try:\n    x = 1\nexcept (TypeError, ValueError) as exc:\n    print(exc)\n",
            encoding="utf-8",
        )
        (modern / "scripts" / "quoted.py").write_text(
            'SAMPLE = """\nexcept OSError, ValueError:\n"""\n', encoding="utf-8"
        )
        clause_hits = except_clause_compat(modern / "SKILL.md")
        _check(
            any("flow.md:6" in item for item in clause_hits),
            "a tuple clause inside a python fence is flagged at the fence's real line",
            results,
        )
        _check(
            not any("bound.py" in item for item in clause_hits),
            "a clause that binds the exception is not rewritten, so it passes",
            results,
        )
        _check(
            not any("quoted.py" in item for item in clause_hits),
            "the pattern inside a string literal is not an `except` clause",
            results,
        )
        _check(
            len(clause_hits) == 1,
            f"a `text` fence is prose, not code ({'; '.join(clause_hits)})",
            results,
        )

        # uv 口径检查器的正反两面。样本里的字面命令必须带同行标记，否则本包过不了
        # 自己的门禁：判据是「命令前面最近的标记词决定极性」，注释救不了后置的否认。
        pip_pack = work / "pip-pack"
        (pip_pack / "scripts").mkdir(parents=True)
        (pip_pack / "references").mkdir()
        (pip_pack / "SKILL.md").write_text(
            "---\nname: pip-pack\ndescription: d\n---\n\n# X\n\n"
            "安装依赖需要使用 `python -m pip install openpyxl`，"  # 反例，不得照抄
            "不直接调用裸命令。\n\n"
            "依赖一次装好：`python -m pip install python-docx reportlab`，"  # 反例，不得照抄
            "没装也能跑，只是没有侧边书签。\n",
            encoding="utf-8",
        )
        (pip_pack / "scripts" / "hints.py").write_text(
            "print('缺少 openpyxl：pip install openpyxl')\n",  # 反例，不得照抄
            encoding="utf-8",
        )
        pip_hits = no_bare_pip(pip_pack / "SKILL.md")
        _check(
            any("SKILL.md:8" in item for item in pip_hits)
            and any("SKILL.md:10" in item for item in pip_hits)
            and any("hints.py:1" in item for item in pip_hits),
            "a commanded install, an unmarked install, and a pip hint string are flagged",
            results,
        )
        _check(
            any("uv pip install --system" in item for item in pip_hits)
            and any("uv add" in item for item in pip_hits),
            "a finding names the uv routes to use instead",
            results,
        )

        (pip_pack / "SKILL.md").write_text(
            "---\nname: pip-pack\ndescription: d\n---\n\n# X\n\n"
            "Python 包只用 uv：工程走 `uv add` / `uv sync`，无项目文件的宿主解释器"
            "才用 `uv pip install --system openpyxl`；两条都不通就报告并停下，"
            "绝不回退 `python -m pip install openpyxl`。\n",
            encoding="utf-8",
        )
        (pip_pack / "scripts" / "hints.py").write_text(
            "print('缺少 openpyxl：uv pip install --system openpyxl')\n"
            "run(['python', '-m', 'venv', '--without-pip', '.venv'])\n",
            encoding="utf-8",
        )
        (pip_pack / "references" / "flow.md").write_text(
            "# Flow\n\n```bash\npip install openpyxl\n```\n\n"  # 反例，不得照抄
            "踩坑记录：已禁用老文档里的 `pip install` 写法。\n",
            encoding="utf-8",
        )
        fence_hits = no_bare_pip(pip_pack / "SKILL.md")
        _check(
            any("flow.md:4" in item for item in fence_hits) and len(fence_hits) == 1,
            "a fenced command stays a finding while prose denial and uv spellings pass",
            results,
        )

    failed = [label for ok, label in results if not ok]
    print(
        f"skill-inspect self-check: {len(results) - len(failed)}/{len(results)} passed"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(self_check())
