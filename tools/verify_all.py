"""一键闸门：把本仓库负责的检查按固定顺序跑一遍，最后给一张摘要。

为什么要有它：闸门有十来组，分散在 SKILL.md、架构文档与工作记录里。漏跑一组
不会报错，只会让「改完是绿的」变成「我记得跑过」——上一轮就漏跑过三组。
顺序固化成代码之后，一条命令给出「哪一组红了、红在哪几行」。

用法（在仓库根执行）：

    python tools/verify_all.py              # 全跑，末尾汇总
    python tools/verify_all.py --list       # 只列步骤，不执行
    python tools/verify_all.py -k ruff      # 只跑名字含 ruff 的步骤
    python tools/verify_all.py --fail-fast  # 第一处失败就停

退出码：`0` 全通过；`1` 有失败；`2` 用法错。

`.workbuddy/tools/` 下的 eolcheck / tablecheck 属工作区私有工具，缺席时这两步
自动跳过而不是报错 —— 仓库克隆出去不该因为少一个本地脚本就红灯。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINT_TARGETS = (
    "tools",
    "article-scraper",
    "drawio2vsdx",
    "media-merge",
    "project-py",
    "project-tex",
    "project-typ",
    "skill-inspect",
    "svg2drawio",
    "typ2drawio",
    "scoop-main-plus",
    "scoop-extras-plus",
    "scoop-extras-cn",
)


@dataclass(frozen=True)
class Step:
    """一个检查步骤；`cwd` 相对仓库根，`optional` 表示依赖本机工具。"""

    name: str
    cmd: tuple[str, ...]
    cwd: str = "."


SELFCHECK_STEPS: tuple[Step, ...] = (
    Step(
        "自检 article-scraper", (sys.executable, "article-scraper/scripts/selfcheck.py")
    ),
    Step("自检 drawio2vsdx", (sys.executable, "drawio2vsdx/scripts/selfcheck.py")),
    Step("自检 media-merge", (sys.executable, "media-merge/scripts/selfcheck.py")),
    Step("自检 project-py", (sys.executable, "project-py/scripts/selfcheck.py")),
    Step(
        "自检 project-tex",
        (sys.executable, "project-tex/scripts/check_style.py", "--selfcheck"),
    ),
    Step("自检 project-typ", (sys.executable, "project-typ/scripts/selfcheck.py")),
    Step(
        "自检 scoop-main-plus",
        (sys.executable, "scoop-main-plus/scripts/sm_selftest.py"),
    ),
    Step(
        "自检 scoop-extras-plus",
        (sys.executable, "scoop-extras-plus/scripts/sm_selftest.py"),
    ),
    Step(
        "自检 scoop-extras-cn",
        (sys.executable, "scoop-extras-cn/scripts/sm_selftest.py"),
    ),
    Step("自检 skill-inspect", (sys.executable, "skill-inspect/scripts/checkers.py")),
    Step("自检 svg2drawio", (sys.executable, "svg2drawio/scripts/selfcheck.py")),
    Step("自检 typ2drawio", (sys.executable, "typ2drawio/scripts/selfcheck.py")),
)


def _table_files() -> tuple[str, ...]:
    """要查表格对齐的包内 md。没有包内 md 时返回空，调用方据此跳过该步。"""
    files: list[str] = []
    for skill_md in sorted(ROOT.glob("*/SKILL.md")):
        pkg = skill_md.parent
        candidates = [skill_md, *sorted((pkg / "references").glob("*.md"))]
        files.extend(
            path.relative_to(ROOT).as_posix() for path in candidates if path.is_file()
        )
    return tuple(files)


def build_steps() -> list[Step]:
    out = [
        Step("双生包一致性", (sys.executable, "tools/parity_check.py")),
        *SELFCHECK_STEPS,
        # `ruff check` 必须带 --no-fix-only：根 pyproject 同时设了 fix 与 fix-only，
        # 只写 --no-fix 仍会静默改文件（见 memory 里的踩坑记录）。
        Step(
            "ruff check",
            ("ruff", "check", "--no-cache", "--no-fix", "--no-fix-only", *LINT_TARGETS),
        ),
        Step("ruff format", ("ruff", "format", "--check", *LINT_TARGETS)),
        Step("ty check", ("ty", "check", *LINT_TARGETS)),
        Step("rumdl check", ("rumdl", "check")),
        Step("rumdl fmt", ("rumdl", "fmt", "--check")),
    ]
    tools_dir = ROOT / ".workbuddy" / "tools"
    if (tools_dir / "eolcheck.py").is_file():
        out.append(Step("行尾", (sys.executable, str(tools_dir / "eolcheck.py"))))
    tablecheck = tools_dir / "tablecheck.py"
    if tablecheck.is_file():
        # 无参只扫 docs/（给目录会当文件读，直接 PermissionError）；包内 md 要显式点名，
        # 故拆成两步。没有包内 md 时第二步无参，会退化成重扫 docs/，所以要跳过。
        out.append(Step("表格 docs/", (sys.executable, str(tablecheck))))
        table_files = _table_files()
        if table_files:
            out.append(
                Step("表格 包内", (sys.executable, str(tablecheck), *table_files))
            )
    return out


def run(step: Step) -> tuple[str, str]:
    """跑一步，返回 (状态, 摘要)。状态取 ok / fail / skip。"""
    exe = step.cmd[0]
    if exe != sys.executable and shutil.which(exe) is None:
        return ("skip", f"未安装 {exe}")
    proc = subprocess.run(
        step.cmd,
        cwd=ROOT / step.cwd,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    lines = [ln for ln in (proc.stdout + proc.stderr).splitlines() if ln.strip()]
    if proc.returncode == 0:
        return ("ok", lines[-1].strip() if lines else "")
    return ("fail", "\n".join(ln.rstrip() for ln in lines[-8:]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="verify_all.py", allow_abbrev=False)
    parser.add_argument("--list", action="store_true", help="只列步骤")
    parser.add_argument("-k", dest="pattern", help="只跑名字含该子串的步骤")
    parser.add_argument("--fail-fast", action="store_true", help="第一处失败就停")
    ns = parser.parse_args(argv)

    steps = build_steps()
    if ns.pattern:
        steps = [s for s in steps if ns.pattern in s.name]
        if not steps:
            print(f"没有名字含 {ns.pattern!r} 的步骤；用 --list 看全部")
            return 2
    if ns.list:
        for i, s in enumerate(steps, 1):
            where = "" if s.cwd == "." else f"  (cwd={s.cwd})"
            print(f"{i:2d}. {s.name}{where}")
        return 0

    results: list[tuple[Step, str, str]] = []
    for i, step in enumerate(steps, 1):
        status, detail = run(step)
        mark = {"ok": "✓", "fail": "✗", "skip": "—"}[status]
        suffix = f"  {detail}" if status == "skip" else ""
        print(f"[{i:2d}/{len(steps)}] {step.name} … {mark}{suffix}")
        results.append((step, status, detail))
        if status == "fail":
            for ln in detail.splitlines():
                print(f"        {ln}")
            if ns.fail_fast:
                break

    failed = [r for r in results if r[1] == "fail"]
    skipped = [r for r in results if r[1] == "skip"]
    passed = [r for r in results if r[1] == "ok"]
    print(
        f"\n通过 {len(passed)} · 失败 {len(failed)} · 跳过 {len(skipped)}"
        f"（共 {len(results)} 步）"
    )
    if failed:
        print("失败：" + "、".join(s.name for s, _, _ in failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
