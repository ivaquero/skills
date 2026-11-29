#!/usr/bin/env python3
"""把 anchor 引擎与 schema 从单一真源同步进每个语言包，并检查有没有人绕过它改了副本。

为什么要有这个工具
    `anchor-*` 是「整包复制即自包含」的分发形态：每个包必须自带全部脚本与 schema，
    才能在别人机器上被整体拷进技能目录就直接跑。代价是同一份文件在两个包里各存
    一份，改一个包忘了另一个，两边就悄悄分叉了 —— 而各自的审计都还是绿的，因为
    审计只看自己那个包。

    所以可共享的文件改在 `anchor_core/` 下，那是唯一可编辑的副本：

        python tools/sync_core.py            # 主源 -> 每个 anchor-* 包
        python tools/sync_core.py --check    # 只比不写，有漂移退出 1

    同步两组文件：

    - `anchor_core/scripts/corner_*.py` → `<包>/scripts/`（引擎，逐字节相同）；
    - `anchor_core/assets/*.schema.v1.json` → `<包>/assets/`（编辑器 schema，
      同样逐字节相同）。

    语言差异只允许落在各包自己的 `scripts/identity.py`（包名 / 语言键 / 配置名 /
    PDF 页眉表），引擎文件本身逐字节相同。`tools/parity_check.py` 另有一道同源比对，
    但只覆盖 `SKILL.md` 与少数文件；这里是全量引擎 + schema 的唯一同步入口。

设计取舍
    全程按字节读写，不经过文本模式 —— 引擎里 `corner_pdf.py` 是 LF、其余是 CRLF，
    schema 是 CRLF，任何一次 `read_text`/`write_text` 都会把行尾折成一种，制造出
    「内容没变但 ruff format --check 整文件 diff」的假故障。

退出码：`0` 一致（或已同步）；`1` `--check` 查出漂移；`2` 主源或包布局不可用，
工具自身跑不下去（此时「没报漂移」不代表一致）。
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MASTER = ROOT / "anchor_core" / "scripts"
MASTER_ASSETS = ROOT / "anchor_core" / "assets"
SCRIPTS = "scripts"
ASSETS = "assets"
IDENTITY = "identity.py"

# 与引擎一起分发、且必须在各包间逐字节相同的 schema。
SCHEMAS = ("corner-config.schema.v1.json", "question-bank.schema.v1.json")

# 引擎从 identity.py 读的名字。少一个就是运行时 ImportError，所以在同步这一步
# 就拦下，而不是等某个包跑审计时才炸。
IDENTITY_NAMES = (
    "SKILL_NAME",
    "LANG",
    "DEFAULT_CONFIG_NAME",
    "PDF_KICKER",
    "PDF_DEFAULT_LANG",
    "PDF_KICKER_FALLBACK",
)


class SyncError(Exception):
    """主源或包布局不成立，工具无法给出有意义的结论。"""


def engine_files() -> list[Path]:
    files = sorted(p for p in MASTER.glob("corner_*.py") if p.is_file())
    if not files:
        raise SyncError(f"主源为空或不存在：{MASTER}（应有 corner_*.py）")
    return files


def asset_files() -> list[Path]:
    """主源 schema 清单；缺一份就报 —— 少同步一份等于让各包悄悄分叉。"""
    files = [MASTER_ASSETS / name for name in SCHEMAS]
    missing = [p.name for p in files if not p.is_file()]
    if missing:
        raise SyncError(f"主源缺 schema：{missing}（{MASTER_ASSETS}）")
    return files


def pairs() -> list[tuple[Path, str]]:
    """(主源文件, 包内子目录) 清单：引擎进 scripts/，schema 进 assets/。"""
    return [(p, SCRIPTS) for p in engine_files()] + [
        (p, ASSETS) for p in asset_files()
    ]


def forks() -> list[Path]:
    found = sorted(d for d in ROOT.glob("anchor-*") if (d / SCRIPTS).is_dir())
    if not found:
        raise SyncError(f"{ROOT} 下没有找到任何 anchor-*/scripts/，无从同步")
    return found


def _rel(path: Path) -> str:
    """仓库内路径按相对路径显示；仓库外的（负样本探针会造）原样返回。

    不写成裸 `relative_to`：路径跑出 ROOT 时它抛 ValueError，一条报错会连累整次
    检查中断 —— 检查器自身崩掉和「查出漂移」必须能区分开。
    """
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def identity_problems(fork: Path) -> list[str]:
    """identity.py 缺失或缺名字 —— 引擎在运行期才会 ImportError，这里提前报。"""
    path = fork / SCRIPTS / IDENTITY
    if not path.is_file():
        return [f"{_rel(path)}: 缺失（引擎依赖它提供身份常量）"]
    text = path.read_text(encoding="utf-8")
    return [
        f"{_rel(path)}: 未定义 {name}"
        for name in IDENTITY_NAMES
        if not re.search(rf"^{name}\s*=", text, re.MULTILINE)
    ]


def check() -> list[str]:
    """返回漂移清单（空 == 一致）。只读，不写盘。"""
    problems: list[str] = []
    pairs_ = pairs()
    names = {p.name for p in engine_files()}
    schema_names = {p.name for p in asset_files()}
    for fork in forks():
        problems += identity_problems(fork)
        for src, sub in pairs_:
            dst = fork / sub / src.name
            if not dst.is_file():
                problems.append(f"{_rel(dst)}: 缺失")
            elif dst.read_bytes() != src.read_bytes():
                problems.append(f"{_rel(dst)}: 与主源 {_rel(src)} 不一致")
        extra = sorted(
            p.name for p in (fork / SCRIPTS).glob("corner_*.py") if p.name not in names
        )
        problems += [
            f"{_rel(fork / SCRIPTS / name)}: 主源没有这个引擎文件（只该改主源）"
            for name in extra
        ]
        extra_schema = sorted(
            p.name
            for p in (fork / ASSETS).glob("*.schema.v1.json")
            if p.name not in schema_names
        )
        problems += [
            f"{_rel(fork / ASSETS / name)}: 主源没有这个 schema（只该改主源）"
            for name in extra_schema
        ]
    return problems


def sync() -> list[str]:
    """把主源覆盖进每个包；返回实际改动的文件（空 == 本来一致）。"""
    changed: list[str] = []
    for fork in forks():
        for src, sub in pairs():
            dst = fork / sub / src.name
            data = src.read_bytes()
            if dst.is_file() and dst.read_bytes() == data:
                continue
            shutil.copyfile(src, dst)
            changed.append(_rel(dst))
    return changed


def _summary() -> str:
    return f"{len(engine_files())} 份引擎 + {len(asset_files())} 份 schema × {len(forks())} 个包"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sync_core", description="anchor 引擎 + schema：主源 -> 各语言包（默认写盘）"
    )
    parser.add_argument(
        "--check", action="store_true", help="只比对不写盘；有漂移退出 1"
    )
    args = parser.parse_args(argv)

    try:
        if args.check:
            problems = check()
            if problems:
                for line in problems:
                    print(f"✗ {line}")
                print(
                    f"\n{len(problems)} 处漂移：改 anchor_core/ 后跑 "
                    f"python tools/sync_core.py 同步。"
                )
                return 1
            print(f"✓ 一致：{_summary()}")
            return 0

        changed = sync()
        problems = check()
    except SyncError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2

    for line in changed:
        print(f"→ 已同步 {line}")
    if problems:  # 同步之后仍不一致 = 身份文件本身有问题
        for line in problems:
            print(f"✗ {line}")
        return 1
    if not changed:
        print(f"✓ 本来就一致：{_summary()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
