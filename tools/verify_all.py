"""一键闸门：把本仓库负责的检查按固定顺序跑一遍，最后给一张摘要。

为什么要有它：闸门有十来组，分散在 SKILL.md、架构文档与工作记录里。漏跑一组
不会报错，只会让「改完是绿的」变成「我记得跑过」——上一轮就漏跑过三组。
顺序固化成代码之后，一条命令给出「哪一组红了、红在哪几行」。

用法（在仓库根执行）：

    python tools/verify_all.py              # 全跑，末尾汇总
    python tools/verify_all.py --list       # 只列步骤，不执行
    python tools/verify_all.py -k ruff      # 只跑名字含 ruff 的步骤
    python tools/verify_all.py --fail-fast  # 第一处失败就停
    python tools/verify_all.py --allow-gaps # 容忍某些包没有自检入口

退出码：`0` 全通过；`1` 有失败、或有包找不到自检入口；`2` 用法错。

覆盖范围是扫出来的，不是抄的：包 = 带 `SKILL.md` 的顶层目录；自检入口按
`selfcheck.py` → `sm_selftest.py` → `check_style.py --selfcheck` → `checkers.py`
四种约定回退查找。汇总打印「自检覆盖 N/M 包」，N 掉下来说明闸门自己漏了包。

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


def _packages() -> tuple[str, ...]:
    """带 `SKILL.md` 的包目录，按名字排序。闸门覆盖以这份扫出来的清单为准。

    这里曾经写死过一份名单：仓库涨到 16 个包，名单只剩 12 个，四条自检连着几轮
    没跑过、汇总照样报「全部通过」。让清单跟着文件系统走，漏跑就成了不可能。
    """
    return tuple(
        sorted(
            path.name
            for path in ROOT.iterdir()
            if (path / "SKILL.md").is_file() and not path.name.startswith(".")
        )
    )


PACKAGES: tuple[str, ...] = _packages()

LINT_TARGETS: tuple[str, ...] = ("tools", *PACKAGES)


@dataclass(frozen=True)
class Step:
    """一个检查步骤；`cwd` 相对仓库根，`optional` 表示依赖本机工具。"""

    name: str
    cmd: tuple[str, ...]
    cwd: str = "."


# 自检入口在本仓库有四种命名约定，按顺序取第一个存在的文件。
# 新包沿用任一种就自动进闸门，不必回来改这个文件。
_SELF_CONVENTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("selfcheck.py", ()),
    ("sm_selftest.py", ()),
    ("check_style.py", ("--selfcheck",)),
    ("checkers.py", ()),
)


def selfcheck_cmd(pkg: str) -> tuple[str, ...] | None:
    """该包的自检命令；四种约定都落空时返回 `None`，由调用方亮红。"""
    for name, extra in _SELF_CONVENTIONS:
        if (ROOT / pkg / "scripts" / name).is_file():
            return (sys.executable, f"{pkg}/scripts/{name}", *extra)
    return None


def uncovered_packages() -> list[str]:
    """有 `SKILL.md` 却找不到自检入口的包。这类包必须让闸门失败，而不是静默少跑一步。"""
    return [pkg for pkg in PACKAGES if selfcheck_cmd(pkg) is None]


def _selfcheck_steps() -> tuple[Step, ...]:
    steps: list[Step] = []
    for pkg in PACKAGES:
        cmd = selfcheck_cmd(pkg)
        if cmd is not None:
            steps.append(Step(f"自检 {pkg}", cmd))
    return tuple(steps)


SELFCHECK_STEPS: tuple[Step, ...] = _selfcheck_steps()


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
        Step("篇幅门槛", (sys.executable, "tools/tokencheck.py")),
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
    parser.add_argument(
        "--allow-gaps",
        action="store_true",
        help="允许部分包没有自检入口（默认按失败处理）",
    )
    ns = parser.parse_args(argv)

    all_steps = build_steps()
    gaps = uncovered_packages()
    selfcheck_count = sum(1 for s in all_steps if s.name.startswith("自检 "))
    steps = all_steps
    if gaps:
        print(f"没有自检入口的包：{'、'.join(gaps)}", file=sys.stderr)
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
    print(f"自检覆盖 {selfcheck_count}/{len(PACKAGES)} 包")
    if failed:
        print("失败：" + "、".join(s.name for s, _, _ in failed))
        return 1
    # 带 `-k` 时只跑了部分步骤，不拿覆盖缺口判红；全量跑才把漏包当失败。
    if gaps and not ns.allow_gaps and not ns.pattern:
        print("覆盖缺口：" + "、".join(gaps) + "（加 --allow-gaps 可放行）")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
