"""Shared library for the scoop-main-plus skill (Python standard library only).

Layers:
    paths        skill_root / assets_dir / find_repo_root / default_repo_root / bucket_dir
    serialize    load_manifest / dumps_manifest / write_manifest (4-space indent + CRLF + trailing newline + canonical key order)
    recipes      load_recipes / recipe_by_id / build_manifest (assets/recipes.jsonc is the single source of truth)
    checkver     detect_latest (github / url+regex / url+jsonpath+regex+replace)
    hashing      sha256_url / sha256_file
    lint        RULES / lint_manifest_text / scan_line_endings
    README      parse_summary / insert_summary_row

Every public function raises SmError on failure; the CLI turns that into a readable message.
"""

from __future__ import annotations

import contextlib
import difflib
import hashlib
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from collections import OrderedDict
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

USER_AGENT = "scoop-main-plus-skill/1.0 (+https://github.com/Scoopforge/Main-Plus)"

# --------------------------------------------------------------------------
# 0. Exceptions and runtime
# --------------------------------------------------------------------------


class SmError(Exception):
    """A predictable error inside the skill; the CLI prints message and exits 1."""


def use_utf8_stdio() -> None:
    """Switch stdout/stderr to UTF-8 so non-ASCII output is not mangled on Windows.

    reconfigure is fetched through getattr because it only exists on TextIOWrapper;
    it must not raise when the console is redirected to a non-text stream.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure: Any = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            with contextlib.suppress(Exception):
                reconfigure(encoding="utf-8", errors="replace")


# --------------------------------------------------------------------------
# 1. Path resolution
# --------------------------------------------------------------------------


def skill_root() -> Path:
    """Skill package root (the parent of scripts/)."""
    return Path(__file__).resolve().parent.parent


def assets_dir() -> Path:
    return skill_root() / "assets"


def references_dir() -> Path:
    return skill_root() / "references"


#: The bucket this skill installs into when it is called from anywhere.
DEFAULT_BUCKET_NAME = "main-plus"

#: Scoop exposes its install root as $Scoop on Windows and $SCOOP elsewhere.
SCOOP_ENV_VARS = ("SCOOP", "Scoop")


def is_repo_root(path: Path) -> bool:
    """A bucket repo root holds both bucket/ and README.md."""
    return (path / "bucket").is_dir() and (path / "README.md").is_file()


def scoop_root() -> Path | None:
    """$Scoop / %SCOOP%, when it is set and points at an existing directory."""
    for name in SCOOP_ENV_VARS:
        raw = os.environ.get(name)
        if raw:
            cand = Path(raw)
            if cand.is_dir():
                return cand
    return None


def default_repo_root() -> Path | None:
    """The bucket this skill is bound to: $Scoop/buckets/main-plus.

    This is the fallback that lets a globally installed copy of the skill work
    from any working directory.  It returns None rather than raising so the
    caller can report the full resolution order in one message.
    """
    root = scoop_root()
    if root is None:
        return None
    cand = root / "buckets" / DEFAULT_BUCKET_NAME
    return cand if is_repo_root(cand) else None


def _walk_up(start: Path) -> Path | None:
    for cand in [start, *start.parents]:
        if is_repo_root(cand):
            return cand
    return None


def find_repo_root(start: Path | None = None) -> Path:
    """Locate the bucket repo root, in this order:

    1. `--repo`, walked upwards from the given path;
    2. the working directory, walked upwards -- so running inside any bucket
       keeps editing that bucket;
    3. `$Scoop/buckets/main-plus` -- the global fallback that makes an
       installed copy usable from any directory.
    """
    if start is not None:
        found = _walk_up(Path(start).resolve())
        if found is not None:
            return found
        raise SmError(
            f"no bucket repo at or above {Path(start).resolve()} "
            "(a repo root needs both bucket/ and README.md); "
            "check the --repo path."
        )

    found = _walk_up(Path.cwd().resolve())
    if found is not None:
        return found

    fallback = default_repo_root()
    if fallback is not None:
        return fallback

    scoop = scoop_root()
    if scoop is None:
        raise SmError(
            "bucket repo root not found: $Scoop is not set and the working "
            "directory is not inside a bucket. Pass --repo, or run from "
            "inside the repo."
        )
    raise SmError(
        f"bucket repo root not found: the working directory is not inside a "
        f"bucket and {scoop / 'buckets' / DEFAULT_BUCKET_NAME} is missing. "
        "Pass --repo, or clone the bucket to that path."
    )


def bucket_dir(repo_root: Path) -> Path:
    return repo_root / "bucket"


# --------------------------------------------------------------------------
# 2. Manifest serialization
# --------------------------------------------------------------------------


# Canonical key order. Shared by the top level and nested levels; architecture has its own.
CANONICAL_ORDER = [
    "##",
    "version",
    "description",
    "homepage",
    "license",
    "notes",
    "architecture",
    "url",
    "hash",
    "pre_install",
    "installer",
    "innosetup",
    "extract_dir",
    "extract_to",
    "post_install",
    "psmodule",
    "bin",
    "shortcuts",
    "persist",
    "env_set",
    "env_add_path",
    "suggest",
    "depends",
    "uninstaller",
    "pre_uninstall",
    "post_uninstall",
    "checkver",
    "autoupdate",
]

ARCH_ORDER = ["64bit", "arm64"]
ARCH_MEMBER_ORDER = [
    "url",
    "hash",
    "pre_install",
    "installer",
    "innosetup",
    "extract_dir",
    "extract_to",
    "post_install",
    "psmodule",
    "bin",
    "shortcuts",
    "persist",
]
CHECKVER_ORDER = [
    "github",
    "url",
    "sourceforge",
    "script",
    "jsonpath",
    "xpath",
    "regex",
    "replace",
    "reverse",
    "useragent",
]
AUTOUPDATE_ORDER = ["architecture", "url", "hash", "extract_dir", "bin", "shortcuts"]

# Architecture key -> parameter suffix. The 64bit slot keeps the historical
# "url64" / "hash64" spelling; arm64 uses url_arm64. 32bit is deliberately absent:
# this bucket carries none, and arch_list rejects it before any builder runs.
ARCH_PARAM = {"64bit": "url64", "arm64": "url_arm64"}
ARCH_HASH_PARAM = {"64bit": "hash64", "arm64": "hash_arm64"}

# checkver keys Scoop resolves without any url (so no regex is required for them)
CHECKVER_SELFCONTAINED = ("github", "sourceforge")


def _sorted_by(keys: list, order: list[str]) -> list:
    """Stable sort by order; keys absent from order keep their relative position at the end."""
    index = {key: i for i, key in enumerate(order)}
    return sorted(keys, key=lambda key: index.get(key, len(index)))


def order_for(parent_key: str | None) -> list[str]:
    """Canonical key order for each nesting level."""
    if parent_key == "architecture":
        return ARCH_ORDER
    if parent_key == "checkver":
        return CHECKVER_ORDER
    if parent_key == "autoupdate":
        return AUTOUPDATE_ORDER
    if parent_key in ("installer", "uninstaller"):
        return ["script", "args"]
    if parent_key == "hash":
        return ["url", "regex", "jsonpath"]
    if parent_key in ARCH_ORDER:
        return ARCH_MEMBER_ORDER
    return CANONICAL_ORDER


def place_new_keys(original, current, parent_key: str | None = None):
    """Keep existing keys where they are and only place **new** keys at their canonical spot.

    Used by update: it neither reorders a whole old file (avoiding huge diffs)
    nor lets new fields land at the end of the file.
    """
    if not isinstance(current, dict):
        return current
    order = order_for(parent_key)
    index = {key: i for i, key in enumerate(order)}
    if isinstance(original, dict):
        original_keys = set(original.keys())
        kept = [key for key in current if key in original_keys]
        added = _sorted_by([key for key in current if key not in original_keys], order)
    else:
        kept = []
        added = _sorted_by(list(current.keys()), order)

    slots: list[str] = []
    cursor = 0
    for key in kept:
        while cursor < len(added) and index.get(added[cursor], len(order)) < index.get(
            key, len(order)
        ):
            slots.append(added[cursor])
            cursor += 1
        slots.append(key)
    slots.extend(added[cursor:])

    out = OrderedDict()
    for key in slots:
        before = original.get(key) if isinstance(original, dict) else None
        out[key] = place_new_keys(before, current[key], key)
    return out


def order_tree(obj):
    """Canonical key order: reorder the top level and the architecture keys only.

    Deeper levels are left alone -- builder output is already in canonical order,
    and update goes through preserve_order=True, which never calls this function.
    """
    if not isinstance(obj, dict):
        return obj
    out = OrderedDict()
    for key in _sorted_by(list(obj.keys()), CANONICAL_ORDER):
        value = obj[key]
        if key == "architecture" and isinstance(value, dict):
            arch_out = OrderedDict()
            for arch in _sorted_by(list(value.keys()), ARCH_ORDER):
                member = value[arch]
                if isinstance(member, dict):
                    member = OrderedDict(
                        (k, member[k])
                        for k in _sorted_by(list(member.keys()), ARCH_MEMBER_ORDER)
                    )
                arch_out[arch] = member
            out[key] = arch_out
        else:
            out[key] = value
    return out


def load_manifest(path: Path) -> OrderedDict:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SmError(f"{path.name}: not valid UTF-8 ({exc})") from exc
    try:
        data = json.loads(text, object_pairs_hook=OrderedDict)
    except json.JSONDecodeError as exc:
        raise SmError(
            f"{path.name}: JSON parse failed (line {exc.lineno} column {exc.colno}: {exc.msg})"
        ) from exc
    if not isinstance(data, dict):
        raise SmError(f"{path.name}: top level must be a JSON object")
    return data


def to_crlf(text: str) -> str:
    """Normalize every line ending to CRLF, the .editorconfig standard for these repos.

    Lone CR is folded in as well, so a file that reached disk with old-Mac endings
    comes out consistent instead of half-converted.
    """
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")


def dumps_manifest(data: dict, preserve_order: bool = False) -> str:
    """Serialize in this repo's style: 4-space indent, CRLF endings, trailing newline, non-ASCII kept literal."""
    tree = data if preserve_order else order_tree(data)
    return to_crlf(json.dumps(tree, indent=4, ensure_ascii=False)) + "\r\n"


def _atomic_write(path: Path, data: bytes) -> None:
    """Write *data* through a same-directory temp file, then rename it into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as stream:
            tmp = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()


def write_manifest(path: Path, data: dict, preserve_order: bool = False) -> None:
    payload = dumps_manifest(data, preserve_order=preserve_order).encode("utf-8")
    _atomic_write(path, payload)


# --------------------------------------------------------------------------
# 3. Recipe catalog
# --------------------------------------------------------------------------


#: Parsed recipe catalog plus its id index, built once per process.
_recipes_cache: tuple[dict, dict[str, dict]] | None = None


CATALOG_KEYS = frozenset(
    {
        "bucket",
        "default_recipe",
        "param_docs",
        "readme",
        "recipes",
        "schema",
        "summary_sections",
    }
)


def _validate_catalog(data: object, source: Path) -> None:
    """Validate the recipe catalog before indexing it; *source* names errors."""
    label = str(source)
    if not isinstance(data, dict):
        raise SmError(f"recipe catalog {label}: top level must be an object")
    missing = [key for key in ("default_recipe", "recipes") if key not in data]
    if missing:
        raise SmError(
            f"recipe catalog {label}: missing required key(s): {', '.join(missing)}"
        )
    if not isinstance(data["default_recipe"], str) or not data["default_recipe"]:
        raise SmError(
            f"recipe catalog {label}: default_recipe must be a non-empty string"
        )
    if not isinstance(data["recipes"], list):
        raise SmError(f"recipe catalog {label}: recipes must be an array")
    # Older catalogs predate the optional bucket field; validate it when present.
    if "bucket" in data and not isinstance(data["bucket"], str):
        raise SmError(f"recipe catalog {label}: bucket must be a string")
    unknown = [key for key in data if key not in CATALOG_KEYS]
    if unknown:
        print(
            f"warning: recipe catalog {label}: unknown top-level key(s): "
            + ", ".join(unknown),
            file=sys.stderr,
        )
    for index, recipe in enumerate(data["recipes"]):
        if not isinstance(recipe, dict):
            raise SmError(f"recipe catalog {label}: recipes[{index}] must be an object")
        builder = recipe.get("builder")
        if not isinstance(builder, str) or builder not in BUILDERS:
            raise SmError(
                f"recipe catalog {label}: recipes[{index}] has invalid builder {builder!r}"
            )


def _load_recipes_catalog() -> tuple[dict, dict[str, dict]]:
    # The .jsonc extension is deliberate, not a typo. A Scoop bucket's CI runs
    # Import-Bucket-Tests.ps1, which validates every *changed* .json in the repo
    # against scoop's own manifest schema (Get-GitChangedFile -Include '*.json'
    # is repo-wide, its -Path only locates the git root). This catalog is not a
    # manifest, so naming it .json fails CI. The content stays plain JSON; no
    # comments are used, so json.loads() below still parses it. Do not rename it
    # back, and think twice before adding any other .json under this skill.
    global _recipes_cache
    if _recipes_cache is not None:
        return _recipes_cache
    path = assets_dir() / "recipes.jsonc"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise SmError(f"recipe catalog missing: {path}") from exc
    try:
        catalog = json.loads(text, object_pairs_hook=OrderedDict)
    except json.JSONDecodeError as exc:
        raise SmError(f"recipe catalog is invalid JSON: {path} ({exc})") from exc
    _validate_catalog(catalog, path)
    index = {item["id"]: item for item in catalog["recipes"]}
    _recipes_cache = (catalog, index)
    return _recipes_cache


def load_recipes() -> dict:
    """A fresh copy of the recipe catalog, parsed from disk only once per run.

    The deep copy preserves the long-standing contract that every call returns
    an independent, mutable structure, so a builder mutating a recipe can never
    leak into the next call -- the single cached parse is just a private source.
    """
    catalog, _ = _load_recipes_catalog()
    return deepcopy(catalog)


def recipe_by_id(recipe_id: str) -> dict:
    """Look up one recipe by id (O(1)) and return an independent copy."""
    catalog, index = _load_recipes_catalog()
    item = index.get(recipe_id)
    if item is None:
        known = ", ".join(r["id"] for r in catalog["recipes"])
        raise SmError(f"unknown recipe '{recipe_id}'. Available: {known}")
    return deepcopy(item)


# ---- builder helpers -----------------------------------------------------


def sub(text: str, mapping: dict) -> str:
    """Replace every {{token}} in template with the value from mapping."""
    out = str(text)
    for key, value in mapping.items():
        out = out.replace("{{" + key + "}}", str(value))
    leftover = re.findall(r"\{\{(\w+)\}\}", out)
    if leftover:
        raise SmError(
            f"template has unfilled placeholders: {', '.join(sorted(set(leftover)))}"
        )
    return out


def arch_list(arch_spec: str) -> list[str]:
    parts = [
        p.strip() for p in str(arch_spec).replace("+", ",").split(",") if p.strip()
    ]
    if "32bit" in parts:
        raise SmError(
            "32bit is not supported by this bucket: it ships 64bit and arm64 only. "
            "Drop it from arch, or put the 32bit download in a different bucket."
        )
    unknown = [p for p in parts if p not in ARCH_ORDER]
    if unknown:
        raise SmError(
            f"unsupported architecture {unknown}; available: {', '.join(ARCH_ORDER)}"
        )
    return parts or ["64bit"]


def _pick(spec: dict, *keys):
    for key in keys:
        value = spec.get(key)
        if value not in (None, ""):
            return value
    return None


def _autoupdate_url(url: str | None, version: str | None) -> str | None:
    """Rewrite the version hard-coded in a URL into $version."""
    if not url:
        return None
    if version and str(version) in url:
        return url.replace(str(version), "$version")
    return url


def _place_urls(
    manifest: OrderedDict, urls: dict, hashes: dict, force_arch: bool = False
) -> None:
    """Lift url/hash to the top level when there is one architecture and it is not forced."""
    if len(urls) == 1 and not force_arch:
        only = next(iter(urls))
        manifest["url"] = urls[only]
        if hashes.get(only):
            manifest["hash"] = hashes[only]
        return
    block = OrderedDict()
    for arch, url in urls.items():
        entry = OrderedDict()
        entry["url"] = url
        if hashes.get(arch):
            entry["hash"] = hashes[arch]
        block[arch] = entry
    manifest["architecture"] = block


def _apply_autoupdate(
    manifest: OrderedDict, urls: dict, spec: dict, extra: dict | None = None
) -> None:
    au = OrderedDict()
    if "architecture" in manifest:
        arch_au = OrderedDict()
        for arch, arch_url in urls.items():
            key = ARCH_PARAM[arch]
            template = _pick(spec, f"{key}_au", "url_au") or _autoupdate_url(
                arch_url, spec.get("version")
            )
            entry = OrderedDict()
            if template:
                entry["url"] = template
            if entry:
                arch_au[arch] = entry
        if arch_au:
            au["architecture"] = arch_au
    else:
        base_url = next(iter(urls.values())) if urls else manifest.get("url")
        template = _pick(spec, "url_au") or _autoupdate_url(
            base_url, spec.get("version")
        )
        if template:
            au["url"] = template
    if extra:
        au.update(extra)
    au.update(_au_hash_block(spec))
    # Keep the canonical autoupdate key order whatever sequence built it.
    manifest["autoupdate"] = OrderedDict(
        (key, au[key]) for key in _sorted_by(list(au.keys()), AUTOUPDATE_ORDER)
    )


def _first_download_url(spec: dict) -> str | None:
    """The first download URL the spec declares, whichever architecture it is.

    Used to recover `owner/repo` when a recipe was handed a download URL but no
    `repo_url`: Scoop's bare-string `github` checkver never falls back to the
    download URL, so the builder has to do it (see E012).
    """
    for key in ("url", *ARCH_PARAM.values()):
        value = spec.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _apply_checkver(manifest: OrderedDict, spec: dict) -> None:
    """Emit checkver in one of Scoop's supported shapes.

    `github` / `sourceforge` resolve the version without any url, so they need
    no regex; `url` and `script` must be paired with one. A regex on its own
    collapses to the bare string shorthand, which Scoop applies to the
    homepage.
    """
    url = spec.get("checkver_url")
    script = spec.get("checkver_script")
    sourceforge = spec.get("checkver_sourceforge")
    github = _pick(spec, "checkver_github") or (
        None if (url or script or sourceforge) else spec.get("repo_url")
    )

    block = OrderedDict()
    if github:
        block["github"] = github
    if url:
        block["url"] = url
    if sourceforge:
        block["sourceforge"] = sourceforge
    if script:
        block["script"] = script
    for key, param in (
        ("jsonpath", "checkver_jsonpath"),
        ("xpath", "checkver_xpath"),
        ("regex", "checkver_regex"),
        ("replace", "checkver_replace"),
    ):
        if spec.get(param):
            block[key] = spec[param]
    if spec.get("checkver_useragent"):
        block["useragent"] = spec["checkver_useragent"]
    if spec.get("checkver_reverse"):
        block["reverse"] = spec["checkver_reverse"]

    if not block:
        # The bare string only works when the homepage is the repository itself,
        # because that is where Scoop looks; otherwise emit the explicit form so
        # the check does not depend on `homepage` at all (see E012).
        if str(spec.get("homepage") or "").startswith("https://github.com/"):
            manifest["checkver"] = "github"
            return
        repo = github_repo_of(_first_download_url(spec))
        if not repo:
            raise SmError(
                "cannot emit checkver: the homepage is not a github.com URL and "
                "no owner/repo could be derived from the download URL -- pass "
                "--repo-url (or --checkver-github)"
            )
        manifest["checkver"] = OrderedDict([("github", f"https://github.com/{repo}")])
        return
    if list(block.keys()) == ["regex"]:
        # Scoop falls back to $json.homepage when checkver.url is absent, so a
        # bare regex string is the shorthand for "scrape the homepage".
        manifest["checkver"] = block["regex"]
        return
    manifest["checkver"] = OrderedDict(
        (key, block[key]) for key in _sorted_by(list(block.keys()), CHECKVER_ORDER)
    )


def _apply_comment(manifest: OrderedDict, spec: dict) -> None:
    """The `##` key is the documented Scoop convention for an in-manifest comment."""
    if spec.get("comment"):
        manifest["##"] = spec["comment"]


def _apply_shortcut(manifest: OrderedDict, spec: dict) -> None:
    if spec.get("shortcut_entries"):
        manifest["shortcuts"] = spec["shortcut_entries"]
        return
    exe = spec.get("shortcut_exe")
    if not exe:
        return
    name = spec.get("shortcut_name") or spec.get("app_name") or exe
    manifest["shortcuts"] = [[exe, name]]


def _apply_bin(manifest: OrderedDict, spec: dict) -> None:
    if spec.get("bin_entries"):
        manifest["bin"] = spec["bin_entries"]
        return
    exe = spec.get("bin_exe")
    if not exe:
        return
    alias = spec.get("bin_alias")
    manifest["bin"] = [[exe, alias]] if alias else [exe]


def _apply_notes(manifest: OrderedDict, spec: dict) -> None:
    if spec.get("notes"):
        manifest["notes"] = spec["notes"]


def _apply_env(manifest: OrderedDict, spec: dict) -> None:
    if spec.get("env_set"):
        manifest["env_set"] = spec["env_set"]
    if spec.get("env_add_path"):
        manifest["env_add_path"] = spec["env_add_path"]


def _apply_uninstall_hooks(manifest: OrderedDict, spec: dict) -> None:
    if spec.get("pre_uninstall"):
        manifest["pre_uninstall"] = spec["pre_uninstall"]
    if spec.get("post_uninstall"):
        manifest["post_uninstall"] = spec["post_uninstall"]


def _arch_urls(spec: dict, arches: list[str]) -> tuple[OrderedDict, OrderedDict]:
    """Per-architecture url / hash, keyed by the arch name.

    The parameter names follow Scoop's historical spelling: 64bit keeps
    `url64`; arm64 is `url_arm64`.
    """
    urls: OrderedDict = OrderedDict()
    hashes: OrderedDict = OrderedDict()
    for arch in arches:
        urls[arch] = _pick(spec, ARCH_PARAM[arch])
        hashes[arch] = _pick(spec, ARCH_HASH_PARAM[arch], "hash") or None
    return urls, hashes


def _extract_dir_au(manifest: OrderedDict, spec: dict) -> dict:
    """autoupdate.extract_dir, but only when the directory name embeds the version.

    Upstream archives are commonly named `<app>-<version>`, so the extraction
    directory moves with every release and has to be templated too.
    """
    current = manifest.get("extract_dir")
    version = spec.get("version")
    if isinstance(current, str) and version and str(version) in current:
        return {"extract_dir": current.replace(str(version), "$version")}
    return {}


def _au_hash_block(spec: dict) -> dict:
    """The `autoupdate.hash` block, when a checksum source was declared."""
    if not spec.get("au_hash_url"):
        return {}
    block = OrderedDict([("url", spec["au_hash_url"])])
    if spec.get("au_hash_regex"):
        block["regex"] = spec["au_hash_regex"]
    return {"hash": block}


NSIS_PAYLOAD_DEFAULT = "app-64.7z"
NSIS_PAYLOAD_ARM64 = "app-arm64.7z"


# ---- the builders --------------------------------------------------------


def _base(spec: dict) -> OrderedDict:
    """`##` comment plus the five fields every manifest opens with."""
    manifest = OrderedDict()
    _apply_comment(manifest, spec)
    manifest["version"] = spec["version"]
    manifest["description"] = spec["desc"]
    manifest["homepage"] = spec["homepage"]
    manifest["license"] = spec["license"]
    _apply_notes(manifest, spec)
    return manifest


def _finish(manifest: OrderedDict, urls: dict, spec: dict) -> OrderedDict:
    """Shared tail: persist / suggest / depends / env / uninstall hooks, checkver, autoupdate."""
    if spec.get("persist"):
        manifest["persist"] = spec["persist"]
    if spec.get("suggest"):
        manifest["suggest"] = spec["suggest"]
    if spec.get("depends"):
        manifest["depends"] = spec["depends"]
    _apply_env(manifest, spec)
    _apply_uninstall_hooks(manifest, spec)
    _apply_checkver(manifest, spec)
    _apply_autoupdate(manifest, urls, spec, extra=_extract_dir_au(manifest, spec))
    return order_tree(manifest)


def _b_github_portable_zip(spec: dict) -> OrderedDict:
    arches = arch_list(spec.get("arch", "64bit"))
    manifest = _base(spec)
    urls, hashes = _arch_urls(spec, arches)
    _place_urls(manifest, urls, hashes)
    if spec.get("extract_dir"):
        manifest["extract_dir"] = spec["extract_dir"]
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_github_nsis_7z(spec: dict) -> OrderedDict:
    arches = arch_list(spec.get("arch", "64bit"))
    per_arch_script = len(arches) > 1
    manifest = _base(spec)
    urls, hashes = _arch_urls(spec, arches)
    payload = spec.get("nsis_payload") or NSIS_PAYLOAD_DEFAULT
    script_tpl = '7z x $original_dir/`$PLUGINSDIR/{{payload}} -o"$original_dir"'
    if per_arch_script:
        block = OrderedDict()
        for arch in arches:
            entry = OrderedDict()
            entry["url"] = urls[arch]
            if hashes.get(arch):
                entry["hash"] = hashes[arch]
            if arch == "arm64" and not spec.get("nsis_payload"):
                entry["installer"] = OrderedDict(
                    [("script", sub(script_tpl, {"payload": NSIS_PAYLOAD_ARM64}))]
                )
            else:
                entry["installer"] = OrderedDict(
                    [("script", sub(script_tpl, {"payload": payload}))]
                )
            block[arch] = entry
        manifest["architecture"] = block
    else:
        manifest["url"] = urls[arches[0]]
        if hashes.get(arches[0]):
            manifest["hash"] = hashes[arches[0]]
        manifest["installer"] = OrderedDict(
            [("script", sub(script_tpl, {"payload": payload}))]
        )
    manifest["extract_dir"] = "$PLUGINSDIR"
    manifest["extract_to"] = "PLUGINSDIR"
    manifest["post_install"] = "Remove-Item -RECURSE $original_dir/`$PLUGINSDIR"
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_github_innosetup(spec: dict) -> OrderedDict:
    arches = arch_list(spec.get("arch", "64bit"))
    manifest = _base(spec)
    urls, hashes = _arch_urls(spec, arches)
    _place_urls(manifest, urls, hashes, force_arch=len(arches) > 1)
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    manifest["innosetup"] = True
    return _finish(manifest, urls, spec)


def _b_github_exe_installer(spec: dict) -> OrderedDict:
    manifest = _base(spec)
    urls = OrderedDict([("64bit", spec["url64"])])
    hashes = OrderedDict([("64bit", _pick(spec, "hash64", "hash") or None)])
    _place_urls(manifest, urls, hashes)
    if spec.get("pre_install"):
        manifest["pre_install"] = spec["pre_install"]
    if spec.get("installer_file"):
        block = OrderedDict([("file", spec["installer_file"])])
        if spec.get("installer_args"):
            block["args"] = spec["installer_args"]
        manifest["installer"] = block
    elif spec.get("installer_script"):
        manifest["installer"] = OrderedDict([("script", spec["installer_script"])])
    else:
        raise SmError(
            "github-exe-installer needs installer_script, "
            "or installer_file (plus installer_args)"
        )
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    if spec.get("uninstaller_script"):
        manifest["uninstaller"] = OrderedDict([("script", spec["uninstaller_script"])])
    if spec.get("post_install"):
        manifest["post_install"] = spec["post_install"]
    return _finish(manifest, urls, spec)


def _force_arch(spec: dict, arches: list[str]) -> bool:
    """Whether the output keeps an architecture block even for a single arch.

    This bucket writes a one-key `architecture.64bit` block for 19 of its 39
    manifests and only 6 top-level `url`/`hash` pairs, so the recipes that model
    its mainstream shapes ask for the block; upstream is the same way (603
    against 288). Pass `--flat-url` to force the historical collapsed form.
    """
    return len(arches) > 1 or bool(spec.get("arch_block"))


def _b_github_single_exe(spec: dict) -> OrderedDict:
    """A bare exe, optionally one per architecture: this repo ships 64bit+arm64 pairs."""
    arches = arch_list(spec.get("arch", "64bit"))
    manifest = _base(spec)
    urls, hashes = _arch_urls(spec, arches)
    _place_urls(manifest, urls, hashes, force_arch=_force_arch(spec, arches))
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_github_cli_archive(spec: dict) -> OrderedDict:
    """A CLI tool: the download holds executables and bin shims are the entire install.

    Deliberately refuses shortcuts. This bucket installs 38 of its 39 packages
    through bin alone, so a shortcut here is almost always a wrong recipe rather
    than a preference.
    """
    if spec.get("shortcut_exe") or spec.get("shortcut_entries"):
        raise SmError(
            "github-cli-archive puts nothing outside PATH: drop shortcut_exe / "
            "shortcut_entries, or use the github-portable-zip recipe"
        )
    arches = arch_list(spec.get("arch", "64bit"))
    manifest = _base(spec)
    urls, hashes = _arch_urls(spec, arches)
    _place_urls(manifest, urls, hashes, force_arch=_force_arch(spec, arches))
    if spec.get("extract_dir"):
        manifest["extract_dir"] = spec["extract_dir"]
    if spec.get("pre_install"):
        manifest["pre_install"] = spec["pre_install"]
    _apply_bin(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_toolchain_env(spec: dict) -> OrderedDict:
    """A compiler / SDK / runtime wired up through the environment instead of a shim."""
    if not (spec.get("env_add_path") or spec.get("env_set")):
        raise SmError(
            "toolchain-env installs through the environment: pass env_add_path "
            "(a directory put on PATH) or env_set (a *_HOME variable)"
        )
    arches = arch_list(spec.get("arch", "64bit"))
    manifest = _base(spec)
    urls, hashes = _arch_urls(spec, arches)
    _place_urls(manifest, urls, hashes, force_arch=_force_arch(spec, arches))
    if spec.get("pre_install"):
        manifest["pre_install"] = spec["pre_install"]
    if spec.get("extract_dir"):
        manifest["extract_dir"] = spec["extract_dir"]
    if spec.get("uninstaller_script"):
        manifest["uninstaller"] = OrderedDict([("script", spec["uninstaller_script"])])
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_webpage_regex(spec: dict) -> OrderedDict:
    arches = arch_list(spec.get("arch", "64bit"))
    manifest = _base(spec)
    urls = OrderedDict()
    hashes = OrderedDict()
    for arch in arches:
        key = "url" if arch == "64bit" else ARCH_PARAM[arch]
        urls[arch] = _pick(spec, key, "url64")
        hashes[arch] = _pick(spec, ARCH_HASH_PARAM[arch], "hash64", "hash") or None
    _place_urls(manifest, urls, hashes, force_arch=len(arches) > 1)
    if spec.get("pre_install"):
        manifest["pre_install"] = spec["pre_install"]
    if spec.get("installer_script"):
        manifest["installer"] = OrderedDict([("script", spec["installer_script"])])
    if spec.get("innosetup"):
        manifest["innosetup"] = True
    if spec.get("extract_dir"):
        manifest["extract_dir"] = spec["extract_dir"]
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_api_jsonpath(spec: dict) -> OrderedDict:
    manifest = _base(spec)
    urls = OrderedDict([("64bit", spec["url"])])
    hashes = OrderedDict([("64bit", _pick(spec, "hash64", "hash") or None)])
    _place_urls(manifest, urls, hashes)
    if spec.get("installer_script"):
        manifest["installer"] = OrderedDict([("script", spec["installer_script"])])
    if spec.get("uninstaller_script"):
        manifest["uninstaller"] = OrderedDict([("script", spec["uninstaller_script"])])
    if spec.get("extract_dir"):
        manifest["extract_dir"] = spec["extract_dir"]
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_redirect_arch(spec: dict) -> OrderedDict:
    """A permanent redirect URL carries no version, so neither does autoupdate."""
    arches = arch_list(spec.get("arch", "64bit+arm64"))
    manifest = _base(spec)
    urls, _ = _arch_urls(spec, arches)
    hashes = OrderedDict((arch, None) for arch in arches)
    _place_urls(manifest, urls, hashes)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_github_git_clone(spec: dict) -> OrderedDict:
    manifest = _base(spec)
    urls = OrderedDict([("64bit", spec["url"])])
    hashes = OrderedDict([("64bit", _pick(spec, "hash64", "hash") or None)])
    _place_urls(manifest, urls, hashes)
    manifest["installer"] = OrderedDict([("script", spec["installer_script"])])
    if spec.get("uninstaller_script"):
        manifest["uninstaller"] = OrderedDict([("script", spec["uninstaller_script"])])
    if spec.get("extract_dir"):
        manifest["extract_dir"] = spec["extract_dir"]
    return _finish(manifest, urls, spec)


def _b_github_asset_jsonpath(spec: dict) -> OrderedDict:
    """Version comes from the GitHub API asset list, so autoupdate needs $match* placeholders."""
    arches = arch_list(spec.get("arch", "64bit"))
    manifest = _base(spec)
    urls, hashes = _arch_urls(spec, arches)
    _place_urls(manifest, urls, hashes)
    if spec.get("extract_dir"):
        manifest["extract_dir"] = spec["extract_dir"]
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_github_source_archive(spec: dict) -> OrderedDict:
    """Source tag archive; extract_dir normally embeds the version, so autoupdate re-templates it."""
    arches = arch_list(spec.get("arch", "64bit"))
    manifest = _base(spec)
    urls, hashes = _arch_urls(spec, arches)
    _place_urls(manifest, urls, hashes)
    if spec.get("pre_install"):
        manifest["pre_install"] = spec["pre_install"]
    if spec.get("extract_dir"):
        manifest["extract_dir"] = spec["extract_dir"]
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _msi_on_disk_name(spec: dict, default: str) -> str:
    """The file name the `#/` fragment gives the MSI; the trailing `_` keeps Scoop from unpacking it."""
    url = str(spec.get("url64") or "")
    if "#" in url:
        return url.rsplit("#", 1)[1].split("/")[-1]
    return default


def _b_github_msi(spec: dict) -> OrderedDict:
    mode = str(spec.get("msi_mode") or "extract").lower()
    if mode not in ("extract", "install"):
        raise SmError(f"msi_mode must be 'extract' or 'install', got '{mode}'")
    manifest = _base(spec)
    urls = OrderedDict([("64bit", spec["url64"])])
    hashes = OrderedDict([("64bit", _pick(spec, "hash64", "hash") or None)])
    _place_urls(manifest, urls, hashes)
    name = _msi_on_disk_name(spec, "dl.msi_" if mode == "extract" else "setup.msi_")
    if mode == "extract":
        manifest["pre_install"] = [
            f'Expand-MsiArchive "$dir\\{name}" "$dir" | Out-Null',
            f'Remove-Item "$dir\\{name}"',
        ]
    else:
        admin = 'if (!(is_admin)) { error "$app requires admin rights to $cmd"; break }'
        flags = ", ".join(
            f"'{flag}'" for flag in (spec.get("msi_args") or ["/qn", "/norestart"])
        )
        target = f'"`"$dir\\{name}`""'
        manifest["pre_install"] = [
            admin,
            f"Start-Process msiexec -ArgumentList @('/i', {target}, {flags}) -Wait -Verb RunAs",
        ]
        manifest["pre_uninstall"] = [
            admin,
            f"Start-Process msiexec -ArgumentList @('/x', {target}, {flags}) -Wait -Verb RunAs",
        ]
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_powershell_gallery(spec: dict) -> OrderedDict:
    manifest = _base(spec)
    urls = OrderedDict([("64bit", spec["url"])])
    hashes = OrderedDict([("64bit", _pick(spec, "hash64", "hash") or None)])
    _place_urls(manifest, urls, hashes)
    if spec.get("pre_install"):
        manifest["pre_install"] = spec["pre_install"]
    else:
        manifest["pre_install"] = [
            'Remove-Item "$dir\\_rels", "$dir\\package" -Force -Recurse',
            'Remove-Item "$dir\\*Content*.xml" -Force',
        ]
    module = OrderedDict([("name", spec["psmodule_name"])])
    if spec.get("psmodule_path"):
        module["path"] = spec["psmodule_path"]
    manifest["psmodule"] = module
    return _finish(manifest, urls, spec)


def _b_non_github_single(spec: dict) -> OrderedDict:
    """One download URL from a non-GitHub source (web page, SourceForge, or a script-probed page)."""
    manifest = _base(spec)
    urls = OrderedDict([("64bit", _pick(spec, "url", "url64"))])
    hashes = OrderedDict([("64bit", _pick(spec, "hash64", "hash") or None)])
    _place_urls(manifest, urls, hashes)
    if spec.get("pre_install"):
        manifest["pre_install"] = spec["pre_install"]
    if spec.get("extract_dir"):
        manifest["extract_dir"] = spec["extract_dir"]
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    return _finish(manifest, urls, spec)


def _b_portable_multifile(spec: dict) -> OrderedDict:
    """A portable package made of a main archive plus sidecar files, so url/hash become arrays."""
    manifest = _base(spec)
    main_url = _pick(spec, "url64", "url")
    main_hash = _pick(spec, "hash64", "hash")
    extra_urls = list(spec.get("extra_urls") or [])
    extra_hashes = list(spec.get("extra_hashes") or [])
    if len(extra_urls) != len(extra_hashes):
        raise SmError(
            f"extra_urls has {len(extra_urls)} entries but extra_hashes has "
            f"{len(extra_hashes)}; they must correspond"
        )
    manifest["url"] = [main_url, *extra_urls]
    manifest["hash"] = [main_hash, *extra_hashes]
    if spec.get("extract_dir"):
        manifest["extract_dir"] = spec["extract_dir"]
    _apply_bin(manifest, spec)
    _apply_shortcut(manifest, spec)
    # autoupdate only tracks the main download; Scoop cannot re-derive a sidecar URL.
    urls = OrderedDict([("64bit", main_url)])
    return _finish(manifest, urls, spec)


BUILDERS = {
    "github_portable_zip": _b_github_portable_zip,
    "github_cli_archive": _b_github_cli_archive,
    "toolchain_env": _b_toolchain_env,
    "github_nsis_7z": _b_github_nsis_7z,
    "github_innosetup": _b_github_innosetup,
    "github_exe_installer": _b_github_exe_installer,
    "github_single_exe": _b_github_single_exe,
    "webpage_regex": _b_webpage_regex,
    "api_jsonpath": _b_api_jsonpath,
    "redirect_arch": _b_redirect_arch,
    "github_git_clone": _b_github_git_clone,
    "github_asset_jsonpath": _b_github_asset_jsonpath,
    "github_source_archive": _b_github_source_archive,
    "github_msi": _b_github_msi,
    "powershell_gallery": _b_powershell_gallery,
    "non_github_single": _b_non_github_single,
    "portable_multifile": _b_portable_multifile,
}


def build_manifest(spec: dict) -> OrderedDict:
    """Build a manifest from spec['recipe']. recipe may be omitted, defaulting to default_recipe."""
    catalog = load_recipes()
    raw_id = spec.get("recipe") or catalog.get("default_recipe")
    if not isinstance(raw_id, str):
        raise SmError(
            "no recipe given: pass spec['recipe'], or set default_recipe in recipes.jsonc"
        )
    recipe_id = raw_id
    recipe = recipe_by_id(recipe_id)
    merged = dict(recipe.get("defaults") or {})
    merged.update({k: v for k, v in spec.items() if v is not None})
    merged.setdefault("app_name", spec.get("name"))
    missing = [k for k in recipe.get("required", []) if merged.get(k) in (None, "")]
    if missing:
        docs = catalog.get("param_docs", {})
        lines = [f"recipe '{recipe_id}' is missing required parameters:"]
        lines.extend(f"  - {key}: {docs.get(key, '')}" for key in missing)
        raise SmError("\n".join(lines))
    builder = BUILDERS.get(recipe["builder"])
    if builder is None:
        raise SmError(
            f"recipe '{recipe_id}' has no implementation for builder '{recipe['builder']}'"
        )
    return builder(merged)


# --------------------------------------------------------------------------
# 4. HTTP / hashing
# --------------------------------------------------------------------------


def _request_headers(url: str) -> dict[str, str]:
    """User-Agent, plus a GitHub token when one sits in the environment.

    Unauthenticated api.github.com calls are capped at 60 requests per hour,
    which a `--all --checkver` sweep blows through; past the cap every
    GitHub-backed manifest reports "GitHub API returned 403" and looks broken.
    GITHUB_TOKEN / GH_TOKEN lift the cap and cost nothing when unset.
    """
    headers = {"User-Agent": USER_AGENT}
    if urlsplit(url).hostname == "api.github.com":
        for name in ("GITHUB_TOKEN", "GH_TOKEN"):
            token = os.environ.get(name, "").strip()
            if token:
                headers["Authorization"] = f"token {token}"
                break
    return headers


def http_get(url: str, timeout: int = 30) -> bytes:
    request = urllib.request.Request(url, headers=_request_headers(url))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def sha256_url(url: str, timeout: int = 120) -> str:
    """Stream the download and compute sha256; the #/fragment anchor is dropped."""
    clean = url.split("#", 1)[0]
    request = urllib.request.Request(clean, headers=_request_headers(clean))
    digest = hashlib.sha256()
    with urllib.request.urlopen(request, timeout=timeout) as response:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --------------------------------------------------------------------------
# 5. checkver engine
# --------------------------------------------------------------------------


def github_repo_of(url: str | None) -> str | None:
    if not url:
        return None
    match = re.search(r"github\.com[/:]([^/]+)/([^/#?]+)", url)
    if not match:
        return None
    return f"{match.group(1)}/{match.group(2).removesuffix('.git')}"


def _all_urls(manifest: dict) -> list[str]:
    found: list[str] = []
    if isinstance(manifest.get("url"), str):
        found.append(manifest["url"])
    elif isinstance(manifest.get("url"), list):
        found.extend(u for u in manifest["url"] if isinstance(u, str))
    found.extend(
        entry["url"]
        for entry in (manifest.get("architecture") or {}).values()
        if isinstance(entry, dict) and isinstance(entry.get("url"), str)
    )
    return found


def _repo_from_manifest(manifest: dict) -> str | None:
    for url in _all_urls(manifest):
        repo = github_repo_of(url)
        if repo:
            return repo
    return github_repo_of(manifest.get("homepage"))


def _reverse_flag(value) -> bool:
    """`checkver.reverse` is spelled either "true" or a JSON boolean; accept both."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() == "true"
    return bool(value)


def _py_pattern(pattern: str) -> str:
    """Translate .NET named groups (?<name>...) into Python's (?P<name>...).

    Scoop manifests and this package's docs use the .NET spelling, which re
    rejects. Lookbehind (?<=...) and (?<!...) are left alone.
    """
    return re.sub(r"\(\?<(?![=!])([A-Za-z_]\w*)>", r"(?P<\1>", pattern)


def _regex_match(pattern: str, text: str, reverse: bool = False):
    """The first match, or Scoop's last one when `checkver.reverse` is set.

    Scoop applies the same flag to the regex stage, so a manifest listing many
    candidates newest-last needs the last match to describe the real version.
    """
    pattern = _py_pattern(pattern)
    if reverse:
        matches = list(re.finditer(pattern, text))
        return matches[-1] if matches else None
    return re.search(pattern, text)


def _regex_version(pattern: str, text: str, reverse: bool = False) -> str | None:
    match = _regex_match(pattern, text, reverse)
    if not match:
        return None
    if "version" in match.re.groupindex:
        return match.group("version")
    if match.groups():
        return match.group(1)
    return match.group(0)


def jsonpath_get(data, path: str):
    """Minimal jsonpath: supports $.a.b, $.a[0].b, $.a[*].b."""
    path = path.removeprefix("$")
    tokens = re.findall(r"\.([^.\[]+)|\[(\d+|\*)\]", path)
    current = data
    for name, index in tokens:
        if name:
            if not isinstance(current, dict) or name not in current:
                return None
            current = current[name]
        elif index == "*":
            if not isinstance(current, list) or not current:
                return None
            current = current[0]
        else:
            if not isinstance(current, list) or int(index) >= len(current):
                return None
            current = current[int(index)]
    return current


def detect_latest(manifest: dict, name: str = "") -> tuple[str | None, str]:
    """Return (latest version, note). version is None when detection fails."""
    checkver = manifest.get("checkver")
    if checkver is None:
        return None, "manifest declares no checkver"
    if isinstance(checkver, str) and checkver.lower() != "github":
        # Regex shorthand: Scoop scrapes the homepage with it.
        homepage = manifest.get("homepage")
        if not homepage:
            return None, "bare-string checkver needs a homepage to scrape"
        checkver = OrderedDict([("url", homepage), ("regex", checkver)])
    bare_github_mismatch = ""
    if isinstance(checkver, str):
        repo = _repo_from_manifest(manifest)
        if not repo:
            return (
                None,
                "checkver is github but no repo can be derived from url/homepage",
            )
        # This emulation is deliberately more forgiving than Scoop, which refuses
        # to derive the repo from the download URL -- so say so out loud, or the
        # probe reports "up to date" for a manifest whose CI job still fails.
        if not str(manifest.get("homepage") or "").startswith("https://github.com/"):
            bare_github_mismatch = (
                "; but checkver is the bare string 'github' while homepage is not "
                "github.com, so bin/checkver.ps1 fails on this manifest -- the repo "
                "above came from the download URL, which Scoop does not use (E012)"
            )
        checkver = OrderedDict([("github", f"https://github.com/{repo}")])
    if not isinstance(checkver, dict):
        return None, "checkver structure is invalid"

    if checkver.get("script"):
        return (
            None,
            "checkver uses the script form and needs a Scoop environment (bin/checkver.ps1) to probe",
        )

    target = checkver.get("github") or checkver.get("url")
    if not target:
        return None, "checkver has neither github nor url"
    if checkver.get("github"):
        repo = github_repo_of(checkver["github"]) or _repo_from_manifest(manifest)
        if not repo:
            return None, "cannot derive owner/repo from checkver.github"
        api = f"https://api.github.com/repos/{repo}/releases?per_page=30"
        try:
            payload = json.loads(http_get(api).decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            return None, f"GitHub API returned {exc.code} ({api})"
        except Exception as exc:  # noqa: BLE001
            return None, f"GitHub API request failed: {exc}"
        if not isinstance(payload, list):
            return None, "GitHub API response is not a release list"

        def _version_key(tag: str) -> tuple[int, ...]:
            parts = re.findall(r"\d+", tag.lstrip("vV"))
            return tuple(int(part) for part in parts) if parts else (0,)

        tags = []
        for release in payload:
            if release.get("draft") or release.get("prerelease"):
                continue
            tags.append(release.get("tag_name") or "")
        if not tags:
            return None, f"{repo} has no usable stable release"
        tag = max(tags, key=_version_key)
        return tag.lstrip("vV"), f"github releases of {repo}{bare_github_mismatch}"

    try:
        body = http_get(target).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return None, f"request to {target} returned {exc.code}"
    except Exception as exc:  # noqa: BLE001
        return None, f"request to {target} failed: {exc}"

    if checkver.get("jsonpath"):
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as exc:
            return None, f"checkver.url response is not valid JSON: {exc}"
        value = jsonpath_get(payload, checkver["jsonpath"])
        if value is None:
            return None, f"jsonpath {checkver['jsonpath']} matched nothing"
        body = str(value)

    reverse = _reverse_flag(checkver.get("reverse"))

    version = None
    if checkver.get("regex"):
        version = _regex_version(checkver["regex"], body, reverse)
        if version is None:
            return None, f"regex {checkver['regex']} matched nothing"
    else:
        version = body.strip()

    if checkver.get("replace"):
        template = checkver["replace"]
        match = (
            _regex_match(checkver["regex"], body, reverse)
            if checkver.get("regex")
            else None
        )
        if match and match.groupdict():
            for key, value in match.groupdict().items():
                template = template.replace("${" + key + "}", value or "")
        version = template
    return version, f"checkver {target}"


# --------------------------------------------------------------------------
# 6. lint engine
# --------------------------------------------------------------------------


RULES = OrderedDict(
    [
        ("E001", ("error", "manifest is not valid JSON / top level is not an object")),
        ("E002", ("error", "file is not UTF-8, or contains a BOM")),
        (
            "E003",
            (
                "error",
                "missing required field (version/description/homepage/license/checkver/autoupdate)",
            ),
        ),
        ("E004", ("error", "version is missing or not a string")),
        ("E005", ("error", "checkver structure is invalid")),
        (
            "E006",
            ("error", "autoupdate has neither a top-level url nor architecture.url"),
        ),
        ("E007", ("error", "architecture exists but has no 64bit entry")),
        ("E008", ("error", "shortcut entry does not start with [exe, name]")),
        ("E009", ("error", "file name does not match ^[a-z0-9][a-z0-9-]*$")),
        (
            "E010",
            (
                "error",
                "script matches a dangerous pattern (Invoke-Expression / -EncodedCommand / plaintext credentials, etc.)",
            ),
        ),
        (
            "E011",
            (
                "error",
                "hash is not a 64-char lowercase sha256 and no autoupdate hash source is given",
            ),
        ),
        (
            "E012",
            (
                "error",
                "checkver is the bare string 'github' but homepage is not a github repository",
            ),
        ),
        ("E013", ("error", "a checkver field has a type Scoop's schema rejects")),
        (
            "W101",
            (
                "warning",
                "description ends with a period / exceeds 120 chars / starts lowercase",
            ),
        ),
        ("W102", ("warning", "download URL uses plaintext http://")),
        (
            "W103",
            (
                "warning",
                "architecture exists but autoupdate does not cover per-architecture URLs",
            ),
        ),
        (
            "W104",
            (
                "warning",
                "version hard-coded in the URL does not match the version field",
            ),
        ),
        (
            "W105",
            (
                "warning",
                "app is missing from the README summary table / listed more than once",
            ),
        ),
        (
            "W106",
            (
                "warning",
                "license is neither an SPDX identifier nor an {identifier,url} object",
            ),
        ),
        (
            "W107",
            (
                "warning",
                "version contains non-numeric characters, autoupdate may misbehave",
            ),
        ),
        (
            "W108",
            ("warning", "top-level url and architecture coexist; redundant field"),
        ),
        (
            "W109",
            (
                "warning",
                "formatting does not match .editorconfig (indentation / CRLF / trailing newline)",
            ),
        ),
        (
            "W110",
            (
                "warning",
                "autoupdate URL has no $version, so the download URL stays stale after a bump",
            ),
        ),
        (
            "W111",
            (
                "warning",
                "checkver.github points at api.github.com, which Scoop turns into a 404",
            ),
        ),
        (
            "W112",
            (
                "warning",
                "a text file in the repo is not CRLF (.editorconfig requires crlf)",
            ),
        ),
    ]
)

SPDX_LIKE = re.compile(r"^[A-Za-z0-9.+\-]+$")
DANGEROUS = [
    (
        re.compile(r"Invoke-Expression|\biex\b", re.IGNORECASE),
        "Invoke-Expression / iex",
    ),
    (re.compile(r"-EncodedCommand", re.IGNORECASE), "-EncodedCommand"),
    (re.compile(r"IEX\s*\(", re.IGNORECASE), "IEX("),
    (re.compile(r"\| *(powershell|pwsh)\b", re.IGNORECASE), "piped into powershell"),
    (
        re.compile(
            r"(?i)(password|passwd|api[_-]?key|secret|token)\s*=\s*[\"'][^\"'$]{6,}[\"']"
        ),
        "looks like a plaintext credential",
    ),
    (
        re.compile(r"(?i)Set-ExecutionPolicy\s+Unrestricted"),
        "Set-ExecutionPolicy Unrestricted",
    ),
    (
        re.compile(r"(?i)Remove-Item\s+.*-Recurse\s+.*[A-Za-z]:\\"),
        "recursive delete of C:\\",
    ),
]
HTTP_ALLOW_HOSTS = ("mirror.ctan.org",)
REQUIRED_FIELDS = [
    "version",
    "description",
    "homepage",
    "license",
    "checkver",
    "autoupdate",
]


class Finding:
    __slots__ = ("key", "message", "rule", "severity")

    def __init__(self, rule: str, message: str, key: str = ""):
        self.rule = rule
        self.severity = RULES.get(rule, ("error", ""))[0]
        self.message = message
        self.key = key

    @property
    def title(self) -> str:
        return RULES.get(self.rule, ("", ""))[1]

    def as_dict(self) -> dict:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "message": self.message,
            "key": self.key,
        }


def _iter_urls(node, path=""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _iter_urls(value, f"{path}.{key}" if path else key)
    elif isinstance(node, str) and re.match(r"^https?://", node):
        yield path, node
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _iter_urls(value, f"{path}[{index}]")


def _script_texts(manifest: dict) -> list[str]:
    texts: list[str] = []
    for key in ("pre_install", "post_install", "pre_uninstall", "post_uninstall"):
        value = manifest.get(key)
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, list):
            texts.extend(v for v in value if isinstance(v, str))
    for key in ("installer", "uninstaller"):
        block = manifest.get(key)
        if isinstance(block, dict):
            script = block.get("script")
            if isinstance(script, str):
                texts.append(script)
            elif isinstance(script, list):
                texts.extend(v for v in script if isinstance(v, str))
    for entry in (manifest.get("architecture") or {}).values():
        if not isinstance(entry, dict):
            continue
        for key in ("installer", "post_install", "pre_install"):
            block = entry.get(key)
            if isinstance(block, dict) and isinstance(block.get("script"), str):
                texts.append(block["script"])
            elif isinstance(block, str):
                texts.append(block)
    return texts


def _hash_entries(manifest: dict) -> list[tuple[str, object]]:
    entries: list[tuple[str, object]] = []
    if "hash" in manifest:
        entries.append(("hash", manifest["hash"]))
    for arch, value in (manifest.get("architecture") or {}).items():
        if isinstance(value, dict) and "hash" in value:
            entries.append((f"architecture.{arch}.hash", value["hash"]))
    return entries


class _LintState:
    """Mutable state shared by the lint rules; ordering of findings is the API."""

    __slots__ = (
        "autoupdate",
        "checkver",
        "findings",
        "manifest",
        "name",
        "raw",
        "readme_text",
        "text",
        "version",
    )

    def __init__(self, text: str, name: str, readme_text: str | None) -> None:
        self.findings: list[Finding] = []
        self.text = text
        self.raw = text.replace("\ufeff", "")
        self.name = name
        self.readme_text = readme_text
        self.manifest: OrderedDict | None = None
        self.version: str | None = None
        self.checkver: object = None
        self.autoupdate: object = None

    def add(self, rule: str, message: str, key: str = "") -> None:
        self.findings.append(Finding(rule, message, key))


def _rule_E001(state: _LintState) -> bool:
    """Parse the document; False stops the remaining rules."""
    try:
        manifest = json.loads(state.raw, object_pairs_hook=OrderedDict)
    except json.JSONDecodeError as exc:
        state.add(
            "E001",
            f"JSON parse failed: line {exc.lineno} column {exc.colno} {exc.msg}",
        )
        return False
    if not isinstance(manifest, dict):
        state.add("E001", "top level is not a JSON object")
        return False
    state.manifest = manifest
    state.checkver = manifest.get("checkver")
    state.autoupdate = manifest.get("autoupdate")
    return True


def _rule_E002(state: _LintState) -> None:
    if state.text.startswith("\ufeff"):
        state.add("E002", "file has a BOM (should be UTF-8 without BOM)")


def _rule_W109(state: _LintState) -> None:
    raw = state.raw
    formatting: list[str] = []
    if "\r\n" not in raw and "\n" in raw:
        formatting.append("line endings are LF, expected CRLF")
    if raw and not raw.endswith("\n"):
        formatting.append("missing trailing newline")
    if re.search(r"^\{\n {2,3}\"", raw, re.MULTILINE) or re.search(
        r"^\{\n {5,}\"", raw, re.MULTILINE
    ):
        formatting.append("indent is not 4 spaces")
    if formatting:
        state.add("W109", "; ".join(formatting))


def _rule_E003(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    missing = [field for field in REQUIRED_FIELDS if field not in manifest]
    if missing:
        state.add("E003", "missing required fields: " + ", ".join(missing))


def _rule_E004(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    version = manifest.get("version")
    if not isinstance(version, str) or not version.strip():
        state.add("E004", f"invalid version: {version!r}", "version")
        version = None
    state.version = version


def _rule_W101(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    desc = manifest.get("description")
    if not isinstance(desc, str):
        return
    problems = []
    if desc.rstrip().endswith("."):
        problems.append("ends with a period")
    if len(desc) > 120:
        problems.append(f"length {len(desc)} > 120")
    if desc and desc[0].islower():
        problems.append("starts lowercase")
    if problems:
        state.add("W101", "description " + "; ".join(problems), "description")


def _rule_W106(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    license_value = manifest.get("license")
    if license_value is None:
        return
    if isinstance(license_value, str):
        if not SPDX_LIKE.match(license_value):
            state.add(
                "W106",
                f"license '{license_value}' does not look like an SPDX identifier",
                "license",
            )
        return
    if isinstance(license_value, dict):
        if not (license_value.get("identifier") or license_value.get("url")):
            state.add("W106", "license object lacks identifier / url", "license")
        return
    state.add(
        "W106",
        f"unexpected license type: {type(license_value).__name__}",
        "license",
    )


def _rule_W107(state: _LintState) -> None:
    version = state.version
    if version and not re.fullmatch(r"[\d.]+", version):
        state.add(
            "W107",
            f"version '{version}' has non-numeric characters, autoupdate may misbehave",
            "version",
        )


def _rule_E007(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    if "architecture" not in manifest:
        return
    arches = manifest["architecture"]
    if not isinstance(arches, dict) or not arches:
        state.add("E007", "architecture is empty or of the wrong type", "architecture")
    elif "64bit" not in arches:
        state.add(
            "E007",
            f"architecture has no 64bit entry (present: {', '.join(arches)})",
            "architecture",
        )


def _check_shortcuts(state: _LintState, node, label: str) -> None:
    if node is None:
        return
    if not isinstance(node, list):
        state.add("E008", f"{label} should be an array", "shortcuts")
        return
    for index, item in enumerate(node):
        if (
            not isinstance(item, list)
            or len(item) < 2
            or not isinstance(item[0], str)
            or not isinstance(item[1], str)
        ):
            state.add(
                "E008",
                f"{label}[{index}] should start with [exe, name]: {item!r}",
                "shortcuts",
            )


def _rule_E008(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    _check_shortcuts(state, manifest.get("shortcuts"), "shortcuts")
    for arch, entry in (manifest.get("architecture") or {}).items():
        if isinstance(entry, dict):
            _check_shortcuts(
                state, entry.get("shortcuts"), f"architecture.{arch}.shortcuts"
            )


def _rule_E012(state: _LintState, checkver: str) -> None:
    # Scoop reads the bare string as "the homepage is the repository": it
    # refuses to fall back to the download URL, so a non-github homepage makes
    # it probe <homepage>/releases/latest instead.
    manifest = state.manifest
    if manifest is None:
        return
    if not str(manifest.get("homepage") or "").startswith("https://github.com/"):
        state.add(
            "E012",
            "checkver is the bare string 'github' but homepage is not a "
            "github repository; Scoop reports 'checkver expects the "
            "homepage to be a github repository' and then scrapes "
            "<homepage>/releases/latest -- use "
            '{"github": "https://github.com/<owner>/<repo>"}',
            "checkver",
        )


def _rule_E013(state: _LintState, checkver: dict) -> None:
    string_fields = (
        "github",
        "url",
        "jsonpath",
        "xpath",
        "regex",
        "replace",
        "useragent",
    )
    for key in string_fields:
        if key in checkver and not isinstance(checkver[key], str):
            state.add(
                "E013",
                f"checkver.{key} must be a string, found "
                f"{type(checkver[key]).__name__}",
                "checkver",
            )
    if "sourceforge" in checkver and not isinstance(
        checkver["sourceforge"], (str, dict)
    ):
        state.add(
            "E013",
            "checkver.sourceforge must be a string or an object",
            "checkver",
        )
    if "script" in checkver:
        script_value = checkver["script"]
        if not (
            isinstance(script_value, str)
            or (
                isinstance(script_value, list)
                and all(isinstance(line, str) for line in script_value)
            )
        ):
            state.add(
                "E013",
                "checkver.script must be a string or a list of strings",
                "checkver",
            )
    if "reverse" in checkver and not isinstance(checkver["reverse"], bool):
        state.add(
            "E013",
            "checkver.reverse must be a JSON boolean -- the string 'true' "
            "behaves at runtime but the schema gate rejects it",
            "checkver",
        )


def _rule_E005(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    checkver = state.checkver
    if isinstance(checkver, str):
        if checkver.lower() == "github":
            _rule_E012(state, checkver)
        elif not manifest.get("homepage"):
            # Any other string is the regex shorthand, which Scoop runs against
            # the homepage -- so without one there is nothing to scrape.
            state.add(
                "E005", "bare-string checkver needs a homepage to scrape", "checkver"
            )
        return
    if isinstance(checkver, dict):
        if not checkver:
            state.add("E005", "checkver is an empty object", "checkver")
        known = set(CHECKVER_ORDER)
        unknown = [k for k in checkver if k not in known]
        if unknown:
            state.add(
                "E005", "checkver has unknown keys: " + ", ".join(unknown), "checkver"
            )
        _rule_E013(state, checkver)
        if not (
            checkver.get("github")
            or checkver.get("url")
            or checkver.get("script")
            or checkver.get("sourceforge")
        ):
            state.add(
                "E005",
                "checkver lacks github / url / sourceforge / script",
                "checkver",
            )
        if checkver.get("github") or checkver.get("sourceforge"):
            return  # these two resolve the version themselves, need no regex
        if checkver.get("script"):
            if not checkver.get("regex"):
                state.add(
                    "E005", "checkver using script must also provide regex", "checkver"
                )
        elif not checkver.get("regex"):
            state.add("E005", "checkver using url must also provide regex", "checkver")
        return
    if checkver is not None:
        state.add(
            "E005",
            f"unexpected checkver type: {type(checkver).__name__}",
            "checkver",
        )


def _rule_W111(state: _LintState) -> None:
    checkver = state.checkver
    if not isinstance(checkver, dict):
        return
    github_value = checkver.get("github")
    if isinstance(github_value, str) and "api.github.com" in github_value:
        state.add(
            "W111",
            "checkver.github is an api.github.com URL, but Scoop appends "
            "'/releases/latest' to it, so the request 404s and the version "
            "is never detected -- put the API endpoint in checkver.url instead",
            "checkver",
        )


def _rule_E006(state: _LintState) -> None:
    autoupdate = state.autoupdate
    if isinstance(autoupdate, dict):
        has_url = bool(autoupdate.get("url")) or bool(
            isinstance(autoupdate.get("architecture"), dict)
            and any(
                isinstance(v, dict) and v.get("url")
                for v in autoupdate["architecture"].values()
            )
        )
        if not has_url:
            state.add(
                "E006",
                "autoupdate has neither a top-level url nor architecture.url",
                "autoupdate",
            )
        unknown_au = [k for k in autoupdate if k not in AUTOUPDATE_ORDER]
        if unknown_au:
            state.add(
                "E006",
                "autoupdate has unknown keys (possible typo): " + ", ".join(unknown_au),
                "autoupdate",
            )
    elif autoupdate is not None:
        state.add("E006", "autoupdate should be an object", "autoupdate")


def _rule_W103(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    autoupdate = state.autoupdate
    if (
        isinstance(autoupdate, dict)
        and "architecture" in manifest
        and "architecture" not in autoupdate
    ):
        state.add(
            "W103",
            "manifest uses architecture but autoupdate only has a flat url; "
            "Excavator will not update per-architecture URLs",
            "autoupdate",
        )


def _hash_ok(value) -> bool:
    if isinstance(value, str):
        return bool(re.fullmatch(r"[0-9a-f]{64}", value)) or value.startswith("$")
    if isinstance(value, list):
        return bool(value) and all(
            isinstance(item, str) and re.fullmatch(r"[0-9a-f]{64}", item)
            for item in value
        )
    return isinstance(value, dict)


def _rule_E011(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    autoupdate = state.autoupdate
    au_has_hash = isinstance(autoupdate, dict) and bool(autoupdate.get("hash"))
    for key, value in _hash_entries(manifest):
        if _hash_ok(value) or au_has_hash:
            continue
        state.add(
            "E011",
            f"{key} is not a 64-char lowercase sha256 ({type(value).__name__}); "
            "add autoupdate.hash if Excavator should fill it",
            key,
        )
    if (
        isinstance(manifest.get("url"), list)
        and isinstance(manifest.get("hash"), list)
        and len(manifest["url"]) != len(manifest["hash"])
    ):
        state.add(
            "E011",
            f"url has {len(manifest['url'])} entries but hash has "
            f"{len(manifest['hash'])}; they must correspond",
            "hash",
        )


def _rule_W110(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    autoupdate = state.autoupdate
    if not (isinstance(autoupdate, dict) and state.version):
        return
    au_urls: list[str] = []
    if isinstance(autoupdate.get("url"), str):
        au_urls.append(autoupdate["url"])
    au_urls.extend(
        entry["url"]
        for entry in (autoupdate.get("architecture") or {}).values()
        if isinstance(entry, dict) and isinstance(entry.get("url"), str)
    )
    current_urls = _all_urls(manifest)
    if (
        au_urls
        and any(re.search(r"\d+\.\d+", url) for url in current_urls)
        and not any("$version" in url for url in au_urls)
    ):
        state.add(
            "W110",
            "the download URL carries a version but the autoupdate URL has no "
            "$version -- it will not follow a bump",
            "autoupdate",
        )


def _rule_E009(state: _LintState) -> None:
    name = state.name
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        state.add("E009", f"file name '{name}' does not match ^[a-z0-9][a-z0-9-]*$")


def _rule_E010(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    for script in _script_texts(manifest):
        for pattern, label in DANGEROUS:
            if pattern.search(script):
                state.add("E010", f"script matches a dangerous pattern: {label}")


def _rule_W102(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    for path, url in _iter_urls(manifest):
        if url.startswith("http://") and not any(
            host in url for host in HTTP_ALLOW_HOSTS
        ):
            state.add("W102", f"{path or 'url'} uses plaintext http: {url[:70]}", path)


def _rule_W104(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    version = state.version
    if not version:
        return
    for path, url in _iter_urls(manifest):
        if path.startswith("autoupdate"):
            continue
        found = re.findall(r"\d+\.\d+(?:\.\d+)*", url)
        if not found:
            continue
        if version not in url and not any(version.startswith(f) for f in found):
            state.add(
                "W104",
                f"version {found[0]} in {path} does not match the version field {version}",
                path,
            )


def _rule_W108(state: _LintState) -> None:
    manifest = state.manifest
    if manifest is None:
        return
    if "url" in manifest and "architecture" in manifest:
        state.add(
            "W108", "top-level url and architecture coexist; redundant field", "url"
        )


def _rule_W105(state: _LintState) -> None:
    readme_text = state.readme_text
    if readme_text is None or not parse_summary(readme_text):
        return
    name = state.name
    occurrences = len(re.findall(rf"\[{re.escape(name)}\]\(", readme_text))
    if occurrences == 1:
        return
    if occurrences == 0:
        documented = readme_app_names(readme_text)
        close = difflib.get_close_matches(name, documented, n=1, cutoff=0.75)
        hint = (
            f"; the README seems to spell it '{close[0]}' (spelling mismatch)"
            if close
            else ""
        )
        state.add("W105", f"{name} is missing from the README summary table{hint}")
    else:
        state.add(
            "W105",
            f"{name} appears {occurrences} times in the README summary table",
        )


# Finding order is observable (CLI output and selftest baselines), so the
# dispatch order below mirrors the original function body rather than RULES order.
LINT_RULES = OrderedDict(
    [
        ("E002", _rule_E002),
        ("W109", _rule_W109),
        ("E001", _rule_E001),
        ("E003", _rule_E003),
        ("E004", _rule_E004),
        ("W101", _rule_W101),
        ("W106", _rule_W106),
        ("W107", _rule_W107),
        ("E007", _rule_E007),
        ("E008", _rule_E008),
        ("E005", _rule_E005),
        ("W111", _rule_W111),
        ("E006", _rule_E006),
        ("W103", _rule_W103),
        ("E011", _rule_E011),
        ("W110", _rule_W110),
        ("E009", _rule_E009),
        ("E010", _rule_E010),
        ("W102", _rule_W102),
        ("W104", _rule_W104),
        ("W108", _rule_W108),
        ("W105", _rule_W105),
    ]
)


def lint_manifest_text(
    text: str, name: str, readme_text: str | None = None
) -> list[Finding]:
    """Run every lint rule through the dispatch table, in the historical order."""
    state = _LintState(text, name, readme_text)
    for rule in LINT_RULES.values():
        if rule(state) is False:
            break
    return state.findings


# Directories that never hold repo content: VCS metadata, tool caches and agent
# scratch space. .editorconfig's [*] covers them in principle, but they are
# generated, git-ignored, and not this skill's to police, so the scan prunes them
# rather than reporting noise nobody would act on.
REPO_SCAN_EXCLUDE_DIRS = frozenset(
    {
        ".git",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".workbuddy",
        "__pycache__",
        "node_modules",
    }
)


def _read_text_bytes(path: Path) -> bytes | None:
    """Bytes of a UTF-8, NUL-free text file; None if unreadable or not text.

    Classifies the file and returns its content in a single read, so callers
    that need the bytes (the line-ending scan) never pay for a second read the
    way ``_is_text_file`` + ``read_bytes`` did.
    """
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data:
        return None
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return data


def scan_line_endings(repo_root: Path) -> list[Finding]:
    """W112: report every text file in the repo whose line endings are not CRLF.

    .editorconfig sets end_of_line = crlf for [*] and .gitattributes normalizes
    the working tree to match, so a bare LF on disk means something wrote around
    both. The scan is read-only by design: it ranges over paths this skill does
    not own (bin/, scripts/, .github/), so those are reported rather than
    rewritten. Only the files the skill itself writes -- bucket/*.json and
    README.md -- are eligible for --fix-format.
    """
    findings: list[Finding] = []
    for current, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(d for d in dirnames if d not in REPO_SCAN_EXCLUDE_DIRS)
        for filename in sorted(filenames):
            path = Path(current) / filename
            raw = _read_text_bytes(path)
            if raw is None:
                continue
            crlf = raw.count(b"\r\n")
            bare_lf = raw.count(b"\n") - crlf
            if not bare_lf:
                continue
            rel = path.relative_to(repo_root).as_posix()
            detail = (
                f"mixed CRLF and LF ({crlf} CRLF, {bare_lf} LF)"
                if crlf
                else f"{bare_lf} LF line ending(s), expected CRLF"
            )
            findings.append(Finding("W112", f"{rel}: {detail}", rel))
    return findings


# --------------------------------------------------------------------------
# 7. README summary table sync
# --------------------------------------------------------------------------


APP_COLUMN = "app"
LANGUAGE_COLUMN = "language"
AUTO_COLUMN = "auto"
NOTE_COLUMN = "note"


def column_kinds(header: list[str]) -> dict[int, str]:
    """Map each README column onto the semantic slot the CLI fills in.

    The header is read from the file instead of assumed, because buckets label
    the same three cells differently: Extras-Plus writes
    `App / Auto-Update ? / Note`, Main-Plus writes `App / Language / Auto-Update ?`.
    A column that matches nothing is left exactly as it was.
    """
    kinds: dict[int, str] = {}
    for index, cell in enumerate(header):
        label = cell.strip().lower()
        if index == 0 or label == "app":
            kinds[index] = APP_COLUMN
        elif label == "language":
            kinds[index] = LANGUAGE_COLUMN
        elif "auto" in label:
            kinds[index] = AUTO_COLUMN
        elif label == "note":
            kinds[index] = NOTE_COLUMN
    return kinds


def _pad_rows(rows: list[list[str]], size: int) -> list[list[str]]:
    return [row + [""] * (size - len(row)) if len(row) < size else row for row in rows]


def _split_row(line: str) -> list[str]:
    body = line.strip().removeprefix("|").removesuffix("|")
    return [cell.strip() for cell in body.split("|")]


def _center(text: str, width: int) -> str:
    pad = max(width - len(text), 0)
    left = pad // 2
    return " " * left + text + " " * (pad - left)


def _render_table(
    header: list[str], rows: list[list[str]], widths: list[int]
) -> list[str]:
    def line(cells: list[str]) -> str:
        return (
            "| "
            + " | ".join(_center(cell, widths[i]) for i, cell in enumerate(cells))
            + " |"
        )

    out = [line(header)]
    out.append(
        "| "
        + " | ".join(
            ":" + "-" * max(widths[i] - 2, 1) + ":" for i in range(len(header))
        )
        + " |"
    )
    out.extend(line(row) for row in rows)
    return out


class SummaryTable:
    """One app table in the README, under whatever heading this repo uses."""

    def __init__(
        self,
        section: str,
        header: list[str],
        rows: list[list[str]],
        widths: list[int],
        level: int = 2,
    ):
        self.section = section
        self.header = header
        self.rows = _pad_rows(rows, len(header))
        self.widths = widths
        self.level = level
        self.kinds = column_kinds(header)

    def find(self, name: str) -> int | None:
        for index, row in enumerate(self.rows):
            match = re.match(r"\[([^\]]+)\]\(", row[0])
            if match and match.group(1) == name:
                return index
        return None


def readme_app_names(readme_text: str) -> list[str]:
    """Every app name that appears in a summary table."""
    names: list[str] = []
    for table in parse_summary(readme_text):
        for row in table.rows:
            match = re.match(r"\[([^\]]+)\]\(", row[0])
            if match:
                names.append(match.group(1))
    return names


_parse_summary_memo: OrderedDict[str, list[SummaryTable]] = OrderedDict()
_PARSE_SUMMARY_MEMO_MAX = 8


def parse_summary(readme_text: str) -> list[SummaryTable]:
    """Every app table in the README, with the heading it sits under.

    A table counts when its first header cell reads "App". The heading may be at
    any level: Extras-Plus nests one `###` table per section inside a `##` block,
    Main-Plus puts a single table straight under `## ⭐️ Summary`.

    The parse is pure but O(README lines), and `cmd_lint` hands the same README text
    to every manifest, so the result is memoized by that string. Each call still
    returns a deepcopy, keeping the fresh, independently mutable objects an uncached
    parse would hand out; the memo keeps its own copy and never leaks it.
    """
    cached = _parse_summary_memo.get(readme_text)
    if cached is not None:
        _parse_summary_memo.move_to_end(readme_text)
        return deepcopy(cached)
    tables = _build_summary_tables(readme_text)
    _parse_summary_memo[readme_text] = tables
    if len(_parse_summary_memo) > _PARSE_SUMMARY_MEMO_MAX:
        _parse_summary_memo.popitem(last=False)
    return deepcopy(tables)


def _build_summary_tables(readme_text: str) -> list[SummaryTable]:
    """The uncached parse behind ``parse_summary``."""
    lines = readme_text.splitlines()
    tables: list[SummaryTable] = []
    section = ""
    level = 2
    index = 0
    while index < len(lines):
        line = lines[index]
        heading = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
        if heading:
            section = heading.group(2)
            level = len(heading.group(1))
            index += 1
            continue
        if line.strip().startswith("|"):
            block: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                block.append(lines[index])
                index += 1
            if len(block) >= 3:
                header = _split_row(block[0])
                if len(header) >= 2 and header[0].lower() == "app":
                    separator = _split_row(block[1])
                    widths = [len(cell) for cell in separator]
                    rows = [_split_row(row) for row in block[2:]]
                    tables.append(SummaryTable(section, header, rows, widths, level))
            continue
        index += 1
    return tables


def app_cell(name: str, homepage: str) -> str:
    """The first cell of a summary row: a markdown link to the upstream page."""
    return f"[{name}]({homepage})"


def _locate_summary_table(
    lines: list[str], section: str
) -> tuple[int, int, int] | None:
    """Return (header row, separator row, end row) of the app table under a heading."""
    want = section.strip()
    head_index = None
    for index, line in enumerate(lines):
        heading = re.match(r"^#{1,6}\s+(.*?)\s*$", line)
        if heading and heading.group(1) == want:
            head_index = index
            break
    if head_index is None:
        return None
    start = None
    for index in range(head_index + 1, len(lines)):
        stripped = lines[index].strip()
        if stripped.startswith("#"):
            break
        if stripped.startswith("|"):
            start = index
            break
    if start is None or start + 1 >= len(lines):
        return None
    end = start
    while end < len(lines) and lines[end].strip().startswith("|"):
        end += 1
    return start, start + 1, end


def insert_summary_row(
    readme_text: str, section: str, values: Mapping[str, str | None]
) -> tuple[str, str]:
    """Insert or update a row of a section's app table, keeping it alphabetical.

    `values` is keyed by semantic slot -- "app", "language", "auto", "note". A
    slot that is absent or None keeps whatever the existing row already holds, so
    a repo without a Note column is never disturbed and a re-run after a version
    bump cannot wipe the language cell. Returns (new text, note).
    """
    lines = readme_text.splitlines()
    found = _locate_summary_table(lines, section)
    if found is None:
        known = ", ".join(t.section for t in parse_summary(readme_text))
        return (
            readme_text,
            f"no summary table found for section '{section}' (present: {known}); README untouched",
        )

    start, separator_index, end = found
    header = _split_row(lines[start])
    kinds = column_kinds(header)
    widths = [len(cell) for cell in _split_row(lines[separator_index])]
    rows = _pad_rows(
        [_split_row(row) for row in lines[separator_index + 1 : end]], len(header)
    )

    linked = values.get(APP_COLUMN)
    if not linked:
        return readme_text, "no app cell given; README untouched"
    match = re.match(r"\[([^\]]+)\]", linked)
    label = match.group(1) if match else linked

    position = None
    for index, existing in enumerate(rows):
        existing_match = re.match(r"\[([^\]]+)\]\(", existing[0])
        if existing_match and existing_match.group(1) == label:
            position = index
            break

    previous = rows[position] if position is not None else [""] * len(header)
    row = []
    for index in range(len(header)):
        value = values.get(kinds.get(index, ""))
        row.append(value if value is not None else previous[index])

    if position is None:
        insert_at = len(rows)
        for index, existing in enumerate(rows):
            existing_match = re.match(r"\[([^\]]+)\]\(", existing[0])
            if existing_match and existing_match.group(1) > label:
                insert_at = index
                break
        rows.insert(insert_at, row)
        action = "inserted"
    else:
        rows[position] = row
        action = "updated"

    for i in range(len(header)):
        widest = max(len(r[i]) for r in [header, *rows]) if rows else widths[i]
        widths[i] = max(widths[i], widest)

    rendered = _render_table(header, rows, widths)
    out = lines[:start] + rendered + lines[end:]
    newline = "\r\n" if "\r\n" in readme_text else "\n"
    return (
        newline.join(out) + newline,
        f"{action} README row in section '{section}': {label}",
    )
