"""包自检：文档与代码是否对得上，五个修法在样本上是否都能往返。

三类断言：

1. **包一致性** —— ``name`` 等于目录名、frontmatter 只用白名单键、
   ``scripts/`` 与 ``references/`` 下的文件都在 SKILL.md 里被点名；
2. **脚本可启动** —— 每个 ``.py`` 的 ``--help`` 退出 0（能抓到语法与导入错误）；
3. **样本往返** —— 对 ``assets/sample.drawio`` 跑一遍五个修法，逐个核对病灶是否消失、
   cell 数与 id 集合是否不变，再跑第二遍确认幂等（0 改动）。

退出码：全通过 0，有失败 1。
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
ALLOWED = {"name", "description", "agent_created", "disable-model-invocation"}
RESULTS: list[tuple[bool, str]] = []


QUIET = False


def check(ok: bool, label: str, detail: str = "") -> None:
    RESULTS.append((ok, label))
    if QUIET and ok:
        return
    mark = "ok  " if ok else "FAIL"
    print(f"{mark} {label}" + (f"  ({detail})" if detail and not ok else ""))


def frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    block = text[3:end]
    meta = {}
    for line in block.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    return meta, text[end + 4 :]


def run(script: str, *args: str):
    return subprocess.run(
        [sys.executable, str(HERE / script), *args],
        capture_output=True,
        text=True,
    )


def cells_of(path: Path) -> dict[str, ET.Element]:
    return {c.get("id"): c for c in ET.parse(path).iter("mxCell")}


def main() -> int:
    skill = PKG / "SKILL.md"
    check(skill.is_file(), "SKILL.md 存在")
    if not skill.is_file():
        return 1
    meta, body = frontmatter(skill.read_text(encoding="utf-8"))
    check(
        meta.get("name") == PKG.name,
        "name 等于目录名",
        f"{meta.get('name')} vs {PKG.name}",
    )
    extra = set(meta) - ALLOWED
    check(not extra, "frontmatter 只用白名单键", f"多余 {sorted(extra)}")
    check(
        "description" in meta and "触发词" in meta.get("description", ""),
        "description 带触发词",
    )

    scripts = sorted(p.name for p in (PKG / "scripts").glob("*.py"))
    refs = sorted(p.name for p in (PKG / "references").glob("*.md"))
    for name in scripts:
        check(name in body, f"SKILL.md 点名 scripts/{name}")
    for name in refs:
        check(name in body, f"SKILL.md 点名 references/{name}")

    for name in scripts:
        if name == "__init__.py":
            continue
        proc = run(name, "--help")
        check(proc.returncode == 0, f"{name} --help", (proc.stderr or "")[-200:])

    sample = PKG / "assets" / "sample.drawio"
    check(sample.is_file(), "assets/sample.drawio 存在")
    if not sample.is_file():
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        base = work / "step0.drawio"
        base.write_bytes(sample.read_bytes())
        before = cells_of(base)

        proc = run("diag.py", "--src", str(base))
        check(
            proc.returncode == 0 and "bare edges" in proc.stdout, "diag.py 可诊断样本"
        )

        width_out = work / "step1.drawio"
        proc = run("fix_width.py", "--src", str(base), "--out", str(width_out))
        after = cells_of(width_out) if width_out.exists() else {}
        check(proc.returncode == 0 and after, "fix_width.py 产出可解析文件")
        if after:
            got = float(after["wide"].find("mxGeometry").get("width"))
            check(got < 300, "fix_width.py 收窄了过宽框", f"width={got}")
            check(set(after) == set(before), "fix_width.py 不改 cell 集合")

        ortho_out = work / "step2.drawio"
        proc = run("fix_ortho.py", "--src", str(width_out), "--out", str(ortho_out))
        check(proc.returncode == 0, "fix_ortho.py 运行")
        if ortho_out.exists():
            ortho = cells_of(ortho_out)
            arr = ortho["slanted"].find("mxGeometry").find("Array")
            check(
                arr is not None and len(arr.findall("mxPoint")) >= 1,
                "fix_ortho.py 给斜边补了折点",
            )
            proc2 = run("fix_ortho.py", "--src", str(ortho_out), "--dry-run")
            check(
                "to rewrite 0" in proc2.stdout,
                "fix_ortho.py 幂等",
                proc2.stdout.strip(),
            )

        anchor_out = work / "step3.drawio"
        proc = run("fix_anchors.py", "--src", str(ortho_out), "--out", str(anchor_out))
        check(proc.returncode == 0, "fix_anchors.py 运行")
        if anchor_out.exists():
            style = cells_of(anchor_out)["perimeter"].get("style") or ""
            check("exitPerimeter" not in style, "fix_anchors.py 去掉了 perimeter 标记")

        label_out = work / "step4.drawio"
        proc = run("fix_labels.py", "--src", str(anchor_out), "--out", str(label_out))
        check(proc.returncode == 0, "fix_labels.py 运行")
        if label_out.exists():
            style = cells_of(label_out)["label"].get("style") or ""
            check(
                "align=center" in style and "spacingLeft" not in style,
                "fix_labels.py 改为居中",
            )

        bare_out = work / "step5.drawio"
        proc = run("fix_bare_edges.py", "--src", str(label_out), "--out", str(bare_out))
        check(proc.returncode == 0, "fix_bare_edges.py 运行")
        if bare_out.exists():
            cell = cells_of(bare_out)["bare"]
            check(
                bool(cell.get("source") and cell.get("target")),
                "fix_bare_edges.py 补上了端点",
            )

        again = work / "again.drawio"
        proc = run("fix_width.py", "--src", str(bare_out), "--out", str(again))
        check("candidates 0" in proc.stdout, "fix_width.py 幂等", proc.stdout.strip())

    failed = [label for ok, label in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
