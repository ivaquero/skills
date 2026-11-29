"""按约束筛菜：从 data/recipes.json 里挑出符合条件的一批菜。

    python scripts/query.py --portability 3 --minutes 20
    python scripts/query.py --have eggs,broccoli,onion,rice --minutes 25
    python scripts/query.py --group poultry,egg --sodium-max 500 --json

筛选用的是 JSON 里的既有字段，不重新计算营养——数字只在一处生成。
`--have` 只接受非调料食材的 id：调料算常备，不算「冰箱里有」。
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import unicodedata

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE.parent / "data"


def load(name):
    """读 data/ 下的 JSON。模块顶层不读文件，导入时不产生副作用。"""
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def pantry_ids():
    """调料与常备项：不算「冰箱里现有什么」，也不进 `--have` 的判断。"""
    ing = load("ingredients.json")
    return {p["id"] for p in ing["pantry"]}


def select(
    minutes=None,
    portability=None,
    kcal_min=None,
    kcal_max=None,
    protein_min=None,
    sodium_max=None,
    groups=None,
    line=None,
    role=None,
    have=None,
    text=None,
):
    """返回符合全部条件的菜谱，按「时间短、可移植度高、id」排序。"""
    items = load("recipes.json")["items"]
    stock = {i.lower() for i in have} if have else None
    skip = pantry_ids()

    def keep(r):
        n = r["nutrition"]
        if minutes is not None and r["minutes"] > minutes:
            return False
        if portability is not None and r["portability"] < portability:
            return False
        if kcal_min is not None and n["kcal"] < kcal_min:
            return False
        if kcal_max is not None and n["kcal"] > kcal_max:
            return False
        if protein_min is not None and n["proteinG"] < protein_min:
            return False
        if sodium_max is not None and n["sodiumMg"] > sodium_max:
            return False
        if groups and not any(r["group"].startswith(g) for g in groups):
            return False
        if line is not None and r["line"] != line:
            return False
        if role is not None and r["role"] != role:
            return False
        if stock is not None:
            need = {i["id"] for i in r["ingredients"]} - skip
            if not need <= stock:
                return False
        if text is not None and text not in (r["name"] + r["key"] + r["method"]):
            return False
        return True

    rows = [r for r in items if keep(r)]
    return sorted(rows, key=lambda r: (r["minutes"], -r["portability"], r["id"]))


def width(s):
    """显示宽度：中日韩字符占两格，用来对齐表格。"""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def pad(s, n, right=False):
    """按显示宽度补空格，不能用 str.ljust（它数的是字符数）。"""
    gap = " " * max(0, n - width(s))
    return gap + s if right else s + gap


def main_table(rows):
    """把筛选结果打成表；主料列只取前三味，看细节用 --json。"""
    if not rows:
        return "没有符合全部条件的菜。先放宽时间，再放宽热量，最后才放宽钠。"
    head = ["名称", "组", "分", "移", "kcal", "蛋白", "钠"]
    cells = [head]
    for r in rows:
        n = r["nutrition"]
        cells.append([
            r["name"],
            r["group"],
            str(r["minutes"]),
            str(r["portability"]),
            str(n["kcal"]),
            f'{n["proteinG"]:g}',
            str(n["sodiumMg"]),
        ])
    widths = [max(width(c[i]) for c in cells) for i in range(len(head))]
    out = []
    for k, c in enumerate(cells):
        line = "  ".join(
            pad(x, widths[i], right=i > 1) for i, x in enumerate(c)
        )
        out.append(line)
        if k == 0:
            out.append("  ".join("-" * w for w in widths))
    out.append("")
    out.append(f"命中 {len(rows)} 道（移 = 可移植度，3 最好）")
    return "\n".join(out)


def parse(argv=None):
    p = argparse.ArgumentParser(description="按约束筛菜")
    p.add_argument("--minutes", type=int, help="最长用时（分钟）")
    p.add_argument("--portability", type=int, choices=(1, 2, 3), help="最低可移植度")
    p.add_argument("--kcal-min", type=int, help="每份热量下限")
    p.add_argument("--kcal-max", type=int, help="每份热量上限")
    p.add_argument("--protein-min", type=float, help="每份蛋白下限（g）")
    p.add_argument("--sodium-max", type=int, help="每份钠上限（mg）")
    p.add_argument("--group", help="组，逗号分隔；semi 可匹配 semi-A/B/C")
    p.add_argument("--line", choices=("raw", "semi"), help="原料做起 / 半成品")
    p.add_argument("--role", choices=("main", "side", "staple"), help="餐盘角色")
    p.add_argument("--have", help="冰箱里有的食材 id，逗号分隔")
    p.add_argument("--q", help="名称 / 关键点 / 做法里的关键词")
    p.add_argument("--limit", type=int, help="最多打印几行")
    p.add_argument("--json", action="store_true", help="打印完整 JSON")
    return p.parse_args(argv)


def main(argv=None):
    a = parse(argv)
    groups = [g.strip() for g in a.group.split(",")] if a.group else None
    have = [i.strip() for i in a.have.split(",")] if a.have else None
    rows = select(
        minutes=a.minutes,
        portability=a.portability,
        kcal_min=a.kcal_min,
        kcal_max=a.kcal_max,
        protein_min=a.protein_min,
        sodium_max=a.sodium_max,
        groups=groups,
        line=a.line,
        role=a.role,
        have=have,
        text=a.q,
    )
    if a.limit:
        rows = rows[: a.limit]
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        print(main_table(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
