"""Package self-check for docs-summarize (stdlib only, must be able to fail)."""

import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "SKILL.md"
REFS = ROOT / "references"
TEMPLATES = (REFS / "docx-to-marked-text.md", REFS / "md-to-pdf.md")
# import 名与 PyPI 发行名不一致的差异项，其余按同名处理
ALIASES = {
    "python-docx": "docx",
    "pillow": "PIL",
    "beautifulsoup4": "bs4",
    "pyyaml": "yaml",
}
STDLIB = {
    "argparse",
    "glob",
    "io",
    "os",
    "re",
    "sys",
    "json",
    "pathlib",
    "tempfile",
    "subprocess",
    "unicodedata",
}
# 正文会出现、但不属于本包脚本的开关（`--fix` / `--run-selfchecks` 是审查工具的，
# `--system` / `--with` 来自 uv 口径那句安装说明）
FOREIGN_FLAGS = {"--fix", "--run-selfchecks", "--system", "--with"}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    block = m.group(1) if m else ""
    out = {}
    for key, style, rest in re.findall(
        r"^([a-z_]+):\s*(>-|>|\||\"|')?(.*)$", block, re.MULTILINE
    ):
        if style in {">-", ">", "|-", "|"}:
            tail = block.split(f"{key}: {style}", 1)[1]
            out[key] = " ".join(
                x.strip() for x in tail.splitlines() if x.startswith("  ")
            ).strip()
        else:
            out[key] = rest.strip("\"'")
    return out


def python_fence(path: Path) -> str:
    """Pull the single ```python block out of a template document."""
    m = re.search(r"```python\r?\n(.*?)```", read(path), re.DOTALL)
    return m.group(1) if m else ""


def third_party_imports(code: str) -> set[str]:
    mods = set()
    for line in code.splitlines():
        m = re.match(r"\s*(?:try:)?\s*(?:from|import)\s+([A-Za-z_][\w.]*)", line)
        if m:
            top = m.group(1).split(".")[0]
            if top not in STDLIB:
                mods.add(top)
    return mods


# 安装行只认 uv 的两种写法：本包两个模板脚本落地后由 PATH 上的 python 直接跑，属宿主
# 解释器那条入口（`uv pip install --system`）；带 pyproject.toml 的工程仓库用 `uv add`。
DEP_LINE = re.compile(
    r"uv\s+(?:pip\s+install\s+--system|add)\s+([\w.\-]+(?:\s+[\w.\-]+)*)"
)


def declared_deps(text: str) -> set[str]:
    names = set()
    for m in DEP_LINE.finditer(text):
        names.update(
            ALIASES.get(tok.lower(), tok.lower())
            for tok in m.group(1).split()
            if not tok.startswith("-")
        )
    return names


def cli_flags(code: str) -> set[str]:
    flags = set()
    for m in re.finditer(r"add_argument\(([^)]*)\)", code, re.DOTALL):
        flags.update(re.findall(r"(--?[a-z][a-z0-9-]*)", m.group(1)))
    return flags


def fence_violations(body: str, where: str, tag: str) -> list[str]:
    """A bare ``` that opens a block (even number of markers before it) lacks a language tag."""
    out = []
    markers = 0
    for i, line in enumerate(body.splitlines(), 1):
        if re.match(r"^\s*(```|~~~)", line):
            if markers % 2 == 0 and not line.strip("`~ ").strip():
                out.append(f"{tag}{where}:{i} 开栏缺语言标注（MD040）")
            markers += 1
    return out


# 模板围栏里踩实过的契约：写回出问题的旧写法必须被这份自检抓住
CONTRACTS = (
    (
        TEMPLATES[0],
        "--index 要按输出文件的真实行号打印",
        lambda c: "enumerate(body.splitlines(), start=1)" in c,
        ("enumerate(body.splitlines(), start=1)", "enumerate(per_file[f], start=1)"),
    ),
    (
        TEMPLATES[0],
        "输入文件不存在时要干净退出",
        lambda c: "找不到输入" in c,
        ('sys.exit(f"找不到输入: {p}")', "pass  # 存在性检查被删掉了"),
    ),
    (
        TEMPLATES[0],
        "文本框内容要补成 [框] 行，不能随 .text 一起漏掉",
        lambda c: "w:txbxContent" in c and "box_lines(block._p)" in c,
        ("box_lines(block._p)", "[]"),
    ),
    (
        TEMPLATES[0],
        "单元格里的嵌套表要作为独立表块补出",
        lambda c: (
            "for sub in cell.tables:" in c and "nested_lines(block, notes, cmts)" in c
        ),
        ("nested_lines(block, notes, cmts)", "[]"),
    ),
    (
        TEMPLATES[0],
        "OMML 公式要线性化输出，不能因 .text 读不到就消失",
        lambda c: "m:oMath" in c and "formula_lines(block._p)" in c,
        ("formula_lines(block._p)", "[]"),
    ),
    (
        TEMPLATES[0],
        "批注要从 comments part 回填并标成批注",
        lambda c: "w:commentReference" in c and "comment_lines(block._p, cmts)" in c,
        ("comment_lines(block._p, cmts)", "[]"),
    ),
    (
        TEMPLATES[0],
        "脚注尾注要从独立 part 回填到被引用处",
        lambda c: (
            "part_related_by" in c
            and "footnoteReference" in c
            and "note_lines(block._p, notes)" in c
        ),
        ("note_lines(block._p, notes)", "[]"),
    ),
    (
        TEMPLATES[0],
        "--peek 要报出段落之外的内容计数并提示",
        lambda c: "文本框:" in c and "提示: 正文段落之外还有内容" in c,
        ("提示: 正文段落之外还有内容", "（这里没有提示行）"),
    ),
    (
        TEMPLATES[1],
        "有序列表要把编号拼回正文",
        lambda c: "bullet = content if" not in c and 'f"{marker} {content}"' in c,
        ('f"{marker} {content}"', "content"),
    ),
    (
        TEMPLATES[1],
        "缩进档位按两个空格计一档",
        lambda c: "m.group(1)) // 2" in c,
        ("m.group(1)) // 2", "m.group(1)) // 3"),
    ),
    (
        TEMPLATES[1],
        "「目录」标题不得复用会进书签的 H1 样式",
        lambda c: 'Paragraph("目录", S["H1"])' not in c,
        ('Paragraph("目录", toc_head)', 'Paragraph("目录", S["H1"])'),
    ),
)


def check_templates(fails: list[str], tag: str = "") -> None:
    """Guard the template contracts, and prove each guard still bites on the old shape."""
    for doc, label, holds, revert in CONTRACTS:
        code = python_fence(doc)
        if not code:
            fails.append(f"{tag}references/{doc.name} 没有 python 围栏")
            continue
        if not holds(code):
            fails.append(f"{tag}references/{doc.name} 契约失效：{label}")
            continue
        broken = code.replace(revert[0], revert[1], 1)
        if broken == code or holds(broken):
            fails.append(f"{tag}自检失效：{doc.name} 的「{label}」改回旧写法也没被抓到")


def check_package(text: str, fails: list[str], tag: str = "") -> None:
    """Run every rule against a SKILL.md body; used for the real file and the broken twin."""
    fm = frontmatter(text)
    if fm.get("name") != ROOT.name:
        fails.append(
            f"{tag}frontmatter name={fm.get('name')!r} != 目录名 {ROOT.name!r}"
        )
    desc = fm.get("description", "")
    if not desc:
        fails.append(f"{tag}description 缺失")
    if desc and "触发" not in desc:
        fails.append(f"{tag}description 没有触发词分支")
    if len(desc) > 300:
        fails.append(f"{tag}description {len(desc)} 字符，超 300 软门槛")
    if not re.search(r"\*\*(技能类型|Skill type)\*\*", text):
        fails.append(f"{tag}正文未声明技能类型")

    # 指针与索引：盘上的资源都要被正文指向，正文指向的资源都要在盘上
    fails.extend(
        f"{tag}references/{ref.name} 没被正文指向"
        for ref in sorted(REFS.glob("*.md"))
        if ref.name not in text
    )
    fails.extend(
        f"{tag}正文指向的 {tok} 不在盘上"
        for tok in set(re.findall(r"references/[\w\-]+\.md", text))
        if not (ROOT / tok).is_file()
    )
    fails.extend(
        f"{tag}scripts/{script.name} 没被正文指向"
        for script in sorted((ROOT / "scripts").glob("*.py"))
        if script.name not in text
    )
    fails.extend(fence_violations(text, "SKILL.md", tag))
    for doc in sorted(REFS.glob("*.md")):
        fails.extend(fence_violations(read(doc), doc.name, tag))

    # 模板可还原 + CLI 契约 + 依赖清单：三者都以 references 的 python 围栏为唯一真源
    available: set[str] = set()
    used: set[str] = set()
    for doc in TEMPLATES:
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
        available |= cli_flags(code)
        used |= third_party_imports(code)
    prose_flags = {
        f for f in re.findall(r"--[a-z][a-z0-9-]+", text) if not f.startswith("--run")
    }
    fails.extend(
        f"{tag}正文写到 {flag}，模板脚本的 argparse 里没有这个开关"
        for flag in sorted(prose_flags - available - FOREIGN_FLAGS)
    )
    alias_targets = {v.lower() for v in ALIASES.values()}
    declared = declared_deps(text)
    fails.extend(
        f"{tag}模板 import 了 {mod}，但正文的 uv 安装行没有声明它"
        for mod in sorted(used)
        if mod.lower() not in declared and mod.lower() not in alias_targets
    )


def main() -> int:
    fails: list[str] = []
    text = read(SKILL)
    check_package(text, fails)
    check_templates(fails)
    fails.extend(
        f"空目录：{d.relative_to(ROOT)}"
        for d in ROOT.rglob("*")
        if d.is_dir() and not any(d.iterdir())
    )
    for path in [*(ROOT / "scripts").glob("*.py"), SKILL, *REFS.glob("*.md")]:
        body = read(path)
        if re.search(r"[A-Za-z]:\\+Users\\+", body) or re.search(
            r"(?m)^\s*/Users/", body
        ):
            fails.append(f"{path.name} 含机器本地绝对路径")

    # 自证：这套规则必须能红。造一个写坏的副本，逐项破坏后确认每条都能被抓。
    with tempfile.TemporaryDirectory() as td:
        broken = text.replace("**技能类型**", "**类型**", 1)
        broken = re.sub(
            r"references/[\w\-]+\.md", "references/nope.md", broken, count=1
        )
        broken = broken.replace("--peek", "--peek-nonexistent", 1)
        twin = Path(td) / "SKILL.md"
        twin.write_text(broken, encoding="utf-8")
        probe: list[str] = []
        check_package(read(twin), probe, tag="反例：")
        fails.extend(
            f"自检失效：反例没有被「{kind}」抓到"
            for kind in ("未声明技能类型", "不在盘上", "argparse 里没有这个开关")
            if not any(kind in item for item in probe)
        )

    for item in fails:
        print(f"FAIL {item}")
    print(f"docs-summarize self-check: {len(fails)} failure(s)，只用标准库")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
