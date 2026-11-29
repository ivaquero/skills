# ruff: noqa: S314
# 门控内联抑制：解析对象是本包自己修的本地 .drawio / .svg（svg2drawio 的产物），
# 不是不可信网络输入；包内只用标准库、不能引入 defusedxml，故 S314 不适用。
# 理由与实测见 SKILL.md「踩坑点」第 13 条。
"""包自检：文档与代码是否对得上，七个修法在样本上是否都能往返。

三类断言：

1. **包一致性** —— ``name`` 等于目录名、frontmatter 只用白名单键、
   ``scripts/`` 与 ``references/`` 下的文件都在 SKILL.md 里被点名；
2. **脚本可启动** —— 每个 ``.py`` 的 ``--help`` 退出 0（能抓到语法与导入错误）；
   ``selfcheck.py`` 自己除外，否则会自我递归；
3. **样本往返** —— 对 ``assets/sample.drawio`` 跑一遍七个修法，逐个核对病灶是否消失、
   cell 数与 id 集合是否不变，再跑第二遍确认幂等（0 改动）。

退出码：全通过 0，有失败 1。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
ALLOWED = {"name", "description", "agent_created", "disable-model-invocation"}
SELF = "selfcheck.py"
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
    meta = {}
    for line in text[3:end].splitlines():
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
        check=False,
    )


def cells_of(path: Path) -> dict[str, ET.Element]:
    return {c.get("id") or "": c for c in ET.parse(path).iter("mxCell")}


def check_docs() -> bool:
    skill = PKG / "SKILL.md"
    check(skill.is_file(), "SKILL.md 存在")
    if not skill.is_file():
        return False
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
    for path in sorted((PKG / "scripts").glob("*.py")):
        check(f"scripts/{path.name}" in body, f"SKILL.md 点名 scripts/{path.name}")
    for path in sorted((PKG / "references").glob("*.md")):
        check(
            f"references/{path.name}" in body, f"SKILL.md 点名 references/{path.name}"
        )
    return True


def check_help() -> None:
    for path in sorted((PKG / "scripts").glob("*.py")):
        if path.name == SELF:
            continue
        proc = run(path.name, "--help")
        check(proc.returncode == 0, f"{path.name} --help", (proc.stderr or "")[-200:])


def check_sample() -> None:
    sample = PKG / "assets" / "sample.drawio"
    check(sample.is_file(), "assets/sample.drawio 存在")
    if not sample.is_file():
        return
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        base = work / "s0.drawio"
        base.write_bytes(sample.read_bytes())
        before = cells_of(base)

        proc = run("diag.py", "--src", str(base))
        check(
            proc.returncode == 0 and "bare edges" in proc.stdout, "diag.py 可诊断样本"
        )

        width = work / "s1.drawio"
        proc = run("fix_width.py", "--src", str(base), "--out", str(width))
        step = cells_of(width) if width.exists() else {}
        check(proc.returncode == 0 and bool(step), "fix_width.py 产出可解析文件")
        if step:
            wide = step["wide"].find("mxGeometry")
            got = float(wide.get("width") or 0) if wide is not None else 0.0
            check(got < 300, "fix_width.py 收窄了过宽框", f"width={got}")
            check(set(step) == set(before), "fix_width.py 不改 cell 集合")

        tall = work / "s1h.drawio"
        proc = run("fix_height.py", "--src", str(base), "--out", str(tall))
        step = cells_of(tall) if tall.exists() else {}
        check(proc.returncode == 0 and bool(step), "fix_height.py 产出可解析文件")
        if step:
            geom = step["talltext"].find("mxGeometry")
            got = float(geom.get("height") or 0) if geom is not None else 0.0
            top = float(geom.get("y") or 0) if geom is not None else 0.0
            check(got > 32, "fix_height.py 给装不下文字的框加高", f"height={got}")
            check(top < 520, "加高时中心不动（y 上移一半）", f"y={top}")
            check(set(step) == set(before), "fix_height.py 不改 cell 集合")
            again = run("fix_height.py", "--src", str(tall), "--dry-run")
            check(
                "growable                      0" in again.stdout,
                "fix_height.py 幂等",
                again.stdout.strip(),
            )

        ortho = work / "s2.drawio"
        proc = run("fix_ortho.py", "--src", str(width), "--out", str(ortho))
        check(proc.returncode == 0, "fix_ortho.py 运行")
        if ortho.exists():
            geom = cells_of(ortho)["slanted"].find("mxGeometry")
            arr = geom.find("Array") if geom is not None else None
            check(
                arr is not None and len(arr.findall("mxPoint")) >= 1,
                "fix_ortho.py 给斜边补了折点",
            )
            again = run("fix_ortho.py", "--src", str(ortho), "--dry-run")
            check(
                "to rewrite 0" in again.stdout,
                "fix_ortho.py 幂等",
                again.stdout.strip(),
            )

        anchors = work / "s3.drawio"
        proc = run("fix_anchors.py", "--src", str(ortho), "--out", str(anchors))
        check(proc.returncode == 0, "fix_anchors.py 运行")
        if anchors.exists():
            style = cells_of(anchors)["perimeter"].get("style") or ""
            check("exitPerimeter" not in style, "fix_anchors.py 去掉了 perimeter 标记")

        labels = work / "s4.drawio"
        proc = run("fix_labels.py", "--src", str(anchors), "--out", str(labels))
        check(proc.returncode == 0, "fix_labels.py 运行")
        if labels.exists():
            style = cells_of(labels)["label"].get("style") or ""
            check(
                "align=center" in style and "spacingLeft" not in style,
                "fix_labels.py 改为居中",
            )

        bare = work / "s5.drawio"
        proc = run("fix_bare_edges.py", "--src", str(labels), "--out", str(bare))
        check(proc.returncode == 0, "fix_bare_edges.py 运行")
        if bare.exists():
            cell = cells_of(bare)["bare"]
            check(
                bool(cell.get("source") and cell.get("target")),
                "fix_bare_edges.py 补上了端点",
            )

        zorder = work / "s5z.drawio"
        proc = run("fix_zorder.py", "--src", str(bare), "--out", str(zorder))
        check(proc.returncode == 0, "fix_zorder.py 运行")
        if zorder.exists():
            ids = [c.get("id") for c in ET.parse(zorder).iter("mxCell")]
            check(
                ids.index("zorder") < ids.index("zbox"),
                "fix_zorder.py 把边移到框之前",
                str(ids[-4:]),
            )
            again = run("fix_zorder.py", "--src", str(zorder), "--dry-run")
            check("moved 0" in again.stdout, "fix_zorder.py 幂等", again.stdout.strip())

        repeat = work / "s6.drawio"
        proc = run("fix_width.py", "--src", str(bare), "--out", str(repeat))
        check("candidates 0" in proc.stdout, "fix_width.py 幂等", proc.stdout.strip())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quiet", action="store_true", help="只打印失败项")
    args = ap.parse_args()
    global QUIET
    QUIET = args.quiet

    if not check_docs():
        return 1
    check_help()
    check_sample()

    failed = [label for ok, label in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
