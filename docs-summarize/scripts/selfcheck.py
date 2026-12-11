"""Package self-check for docs-summarize (stdlib only, must be able to fail)."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "SKILL.md"
REFS = ROOT / "references"
TEMPLATES = {
    "docx_to_marked_text": REFS / "docx-to-marked-text.md",
    "md_to_pdf": REFS / "md-to-pdf.md",
}
# import 名 -> PyPI 发行名的差异项，其余按同名处理
ALIASES = {"python-docx": "docx", "pillow": "PIL", "beautifulsoup4": "bs4", "pyyaml": "yaml"}
STDLIB_NOTE = "本自检只用标准库"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    block = m.group(1) if m else ""
    out = {}
    for key, style, rest in re.findall(r"^([a-z_]+):\s*(>-|>|\||\"|')?(.*)$", block, re.MULTILINE):
        if style in {">-", ">", "|-", "|"}:
            tail = block.split(f"{key}: {style}", 1)[1]
            body = " ".join(x.strip() for x in tail.splitlines() if x.startswith("  ")).strip()
        else:
            body = rest.strip("\"'")
        out[key] = body
    return out


def python_fence(path: Path) -> str:
    """Pull the single ```python block out of a template document."""
    m = re.search(r"```python\r?\n(.*?)```", read(path), re.DOTALL)
    return m.group(1) if m else ""


def third_party_imports(code: str) -> set[str]:
    mods = set()
    for line in code.splitlines():
        m = re.match(r"\s*(?:try:)?\s*(?:from|import)\s+([A-Za-z_][\w.]*)", line)
        if not m:
            continue
        top = m.group(1).split(".")[0]
        if top in {"argparse", "glob", "io", "os", "re", "sys", "json", "pathlib", "tempfile", "unicodedata"}:
            continue
        mods.add(top)
    return mods


def declared_deps(text: str) -> set[str]:
    names = set()
    for line in text.splitlines():
        for m in re.finditer(r"pip install ([\w\-\. ]+)", line):
            for tok in m.group(1).split():
                names.add(ALIASES.get(tok.lower(), tok.lower()))
    return names


def cli_flags(code: str) -> set[str]:
    flags = set()
    for m in re.finditer(r"add_argument\(([^)]*)\)", code, re.DOTALL):
        flags.update(re.findall(r"(--?[a-z][a-z0-9-]*)", m.group(1)))
    return flags


def check_package(text: str, fails: list[str], tag: str = "") -> None:
    """Run every rule against a SKILL.md body; used for the real file and the broken twin."""
    fm = frontmatter(text)
    if fm.get("name") != ROOT.name:
        fails.append(f"{tag}frontmatter name={fm.get('name')!r} != directory {ROOT.name!r}")
    desc = fm.get("description", "")
    if not desc:
        fails.append(f"{tag}description 缺失")
    if desc and "触发" not in desc:
        fails.append(f"{tag}description 没有触发词分支")
    if desc and len(desc) > 300:
        fails.append(f"{tag}description {len(desc)} 字符，超 300 软门槛")
    if not re.search(r"\*\*(技能类型|Skill type)\*\*", text):
        fails.append(f"{tag}正文未声明技能类型")

    # 指针与索引：盘上的参考文件都要被正文指向，正文指向的参考文件都要在盘上
    for ref in sorted(REFS.glob("*.md")):
        if ref.name not in text:
            fails.append(f"{tag}references/{ref.name} 没被正文指向")
    for tok in set(re.findall(r"references/[\w\-]+\.md", text)):
        if not (ROOT / tok).is_file():
            fails.append(f"{tag}正文指向的 {tok} 不在盘上")
    for script in sorted((ROOT / "scripts").glob("*.py")):
        if script.name not in text:
            fails.append(f"{tag}scripts/{script.name} 没被正文指向")

    # 围栏块必须带语言，否则 rumdl 报 MD040：奇数个前置标记说明本行是开栏
    for doc in [SKILL, *sorted(REFS.glob("*.md"))]:
        body = text if doc == SKILL else read(doc)
        lines = body.splitlines()
        markers = 0
        for i, line in enumerate(lines, 1):
            if re.match(r"^\s*(```|~~~)", line):
                if markers % 2 == 0 and not line.strip("`~ ").strip():
                    fails.append(f"{tag}{doc.name}:{i} 开栏缺语言标注（MD040）")
                markers += 1

    # 模板可还原：references 里的 python 围栏必须能编译
    for key, doc in TEMPLATES.items():
        if not doc.is_file():
            fails.append(f"{tag}缺少模板文档 references/{doc.name}")
            continue
        code = python_fence(doc)
        if not code:
            fails.append(f"{tag}references/{doc.name} 没有 python 围栏")
            continue
        try:
            compile(code, doc.name, "exec")
        except SyntaxError as exc:
            fails.append(f"{tag}references/{doc.name} 的模板脚本编译失败：{exc}")

    # CLI 契约：正文写到的每个长开关都必须真存在于某个模板的 argparse 里
    available = set()
    for doc in TEMPLATES.values():
        if doc.is_file():
            available |= cli_flags(python_fence(doc))
    for flag in sorted(set(re.findall(r"--[a-z][a-z0-9-]+", text))):
        if flag.startswith("--") and flag not in available and flag not in {"--fix", "--run-selfchecks"}:
            fails.append(f"{tag}正文写到 {flag}，模板脚本的 argparse 里没有这个开关")

    # 依赖清单：模板里的第三方 import 必须在安装行里出现过
    used = set()
    for doc in TEMPLATES.values():
        used |= third_party_imports(python_fence(doc))
    declared = declared_deps(text)
    for mod in sorted(used):
        if mod.lower() not in declared and mod.lower() not in {v.lower() for v in ALIASES.values()}:
            fails.append(f"{tag}模板 import 了 {mod}，但正文的 pip install 行没有声明它")

    # 路径卫生
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(r"[A-Za-z]:\\\\Users\\\\|/home/\w+/|/Users/\w+/", line):
            fails.append(f"{tag}SKILL.md:{i} 含机器本地绝对路径")


def main() -> int:
    fails: list[str] = []
    text = read(SKILL)
    check_package(text, fails)
    if not (ROOT / "references").is_dir() or not any(REFS.glob("*.md")):
        fails.append("references/ 缺失或为空")
    for d in ROOT.rglob("*"):
        if d.is_dir() and not any(d.iterdir()):
            fails.append(f"空目录：{d.relative_to(ROOT)}")
    for path in list((ROOT / "scripts").glob("*.py")) + [SKILL, *REFS.glob("*.md")]:
        body = read(path)
        if re.search(r"[A-Za-z]:\\\\Users\\\\", body) or re.search(r'(?m)^\s*/Users/', body):
            fails.append(f"{path.name} 含机器本地绝对路径")

    # 自证：这套规则必须能红。造一个写坏的副本，逐项破坏后确认每条都能被抓。
    with tempfile.TemporaryDirectory() as td:
        twin = Path(td) / "SKILL.md"
        broken = text.replace("**技能类型**", "**类型**", 1)
        broken = re.sub(r"references/[\w\-]+\.md", "references/nope.md", broken, count=1)
        broken = broken.replace("--peek", "--peek-nonexistent", 1)
        twin.write_text(broken, encoding="utf-8")
        probe: list[str] = []
        check_package(read(twin), probe, tag="反例：")
        for kind in ("未声明技能类型", "不在盘上", "argparse 里没有这个开关"):
            if not any(kind in item for item in probe):
                fails.append(f"自检失效：反例没有被「{kind}」抓到")

    for item in fails:
        print(f"FAIL {item}")
    print(f"docs-summarize self-check: {len(fails)} failure(s); {STDLIB_NOTE}")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
