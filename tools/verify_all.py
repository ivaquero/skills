"""一键闸门：把各包的检查按固定顺序跑一遍，最后给一张摘要。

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
PACKAGES = ("anchor-french", "anchor-spanish")
MD_SUFFIXES = (
    "SKILL.md",
    "references/corner-architecture.md",
    "references/field-visit.md",
)
# ruff / ty 只跑与各包有关的目录。仓库里还有别的包在并行改动，全仓 lint 会把
# 那边的中途状态算进来，红灯就失去指向性；它们的门禁由各自的维护流程负责。
LINT_TARGETS = ("anchor_core", *PACKAGES, "meal-planner", "tools")


@dataclass(frozen=True)
class Step:
    """一个检查步骤；`cwd` 相对仓库根，`optional` 表示依赖本机工具。"""

    name: str
    cmd: tuple[str, ...]
    cwd: str = "."


def _package_steps() -> list[Step]:
    out: list[Step] = []
    for pkg in PACKAGES:
        out += [
            Step(f"{pkg} 配置", (sys.executable, "scripts/corner_config.py"), pkg),
            Step(
                f"{pkg} 题库", (sys.executable, "scripts/corner_bank.py", "check"), pkg
            ),
            Step(f"{pkg} 审计", (sys.executable, "scripts/corner_audit.py"), pkg),
            Step(
                f"{pkg} 自检",
                (sys.executable, "scripts/corner_skill.py", "selftest"),
                pkg,
            ),
        ]
    return out


# 不走 corner_* 那套的包：自检入口就一个脚本，逐个列。不塞进 PACKAGES——
# 那个元组同时决定「哪些包有 corner_config.py」，混进去会直接报文件不存在。
SELFCHECK_STEPS = (
    Step("meal-planner 自检", (sys.executable, "scripts/selfcheck.py"), "meal-planner"),
)


def _table_files() -> tuple[str, ...]:
    """要查表格对齐的包内 md。anchor* 的文件集合固定，meal-planner 的 references 得现扫。"""
    out = [f"{pkg}/{name}" for pkg in PACKAGES for name in MD_SUFFIXES]
    pkg = ROOT / "meal-planner"
    if pkg.is_dir():
        out.append("meal-planner/SKILL.md")
        out += [str(p.relative_to(ROOT)) for p in sorted(pkg.glob("references/*.md"))]
    return tuple(out)


def build_steps() -> list[Step]:
    out = [
        Step("引擎同步", (sys.executable, "tools/sync_core.py", "--check")),
        Step("双生包一致性", (sys.executable, "tools/parity_check.py")),
        *_package_steps(),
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
        # 故拆成两步。
        out.append(Step("表格 docs/", (sys.executable, str(tablecheck))))
        out.append(
            Step(
                "表格 包内",
                (sys.executable, str(tablecheck), *_table_files()),
            )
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
