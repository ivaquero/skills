"""按约束筛菜：从 data/recipes.json 里挑出符合条件的一批菜。

    python scripts/query.py --portability 3 --minutes 20
    python scripts/query.py --have 鸡蛋,西兰花,洋葱,大米 --minutes 25
    python scripts/query.py --group poultry,egg --sodium-max 500 --json
    python scripts/query.py --list

筛选用的是 JSON 里的既有字段，不重新计算营养——数字只在一处生成。
`--have` 接受 id 或中文名（`resolve()` 负责解析），但只收非调料食材：调料算常备，
不算「冰箱里有」。解析不出来就 exit 2 并列出没找到的名字，不退化成「没有符合的菜」。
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


class UsageError(ValueError):
    """用户报的名字在库里找不到。与 argparse 的用法错同一档，走 exit 2。

    不能退化成「没有符合全部条件的菜」：那会把「你打错了」报成「库里没有这道菜」，
    用户接着去放宽条件，越放宽越空。
    """


def pantry_ids():
    """调料与常备项：不算「冰箱里现有什么」，也不进 `--have` 的判断。"""
    ing = load("ingredients.json")
    return {p["id"] for p in ing["pantry"]}


def _names(kind):
    """id → 中文名。kind 取 item（食材，含 pantry）或 recipe（菜谱）。"""
    if kind == "item":
        d = load("ingredients.json")
        rows = [*d["items"], *d["pantry"]]
    else:
        rows = load("recipes.json")["items"]
    return {r["id"]: r["name"] for r in rows}


def resolve(tokens, kind="item"):
    """把 id 或中文名解析成 id 列表；解析不出来就一次报全，不猜。

    三级匹配：id > 全名 > 括号前的主名 > 全库唯一的子串。第二级是必需的——
    「叶菜（青菜 / 菠菜 / 娃娃菜）」这种名字，人只会报「叶菜」；第三级留给
    「鸡胸」这类简称，命中多处就报歧义，因为猜错会让 `--have` 静默返回空结果。
    """
    idx = _names(kind)
    label = "食材" if kind == "item" else "菜谱"
    out: list[str] = []
    bad: list[str] = []
    for raw in tokens:
        t = raw.strip()
        if not t:
            continue
        low = t.lower()
        hit = next((i for i in idx if i.lower() == low), None)
        if hit is None:
            hit = next((i for i, n in idx.items() if n == t), None)
        if hit is None:
            hit = next((i for i, n in idx.items() if n.split("（")[0] == t), None)
        if hit is None:
            cands = [i for i, n in idx.items() if t in n]
            if len(cands) == 1:
                hit = cands[0]
            elif cands:
                bad.append(f"{t}（有歧义：{' / '.join(cands)}）")
                continue
        if hit is None:
            bad.append(t)
        else:
            out.append(hit)
    if bad:
        flag = "--list" if kind == "item" else "--list recipes"
        raise UsageError(
            f"库里没有这些{label}：{'、'.join(bad)}。"
            f"先跑 python scripts/query.py {flag} 看可用 id 与中文名"
        )
    # 去重但保序：重复报同一味不该让采购算两遍
    return list(dict.fromkeys(out))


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
        return text is None or text in (r["name"] + r["key"] + r["method"])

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
        return (
            "没有符合全部条件的菜。先放宽时间，再放宽热量；"
            "钠别再往下调——库里每道菜按 1 g 盐（400 mg）记，低于它的上限必然无解。"
        )
    head = ["名称", "组", "分", "移", "kcal", "蛋白", "钠"]
    cells = [head]
    for r in rows:
        n = r["nutrition"]
        cells.append(
            [
                r["name"],
                r["group"],
                str(r["minutes"]),
                str(r["portability"]),
                str(n["kcal"]),
                f"{n['proteinG']:g}",
                str(n["sodiumMg"]),
            ]
        )
    widths = [max(width(c[i]) for c in cells) for i in range(len(head))]
    out = []
    for k, c in enumerate(cells):
        line = "  ".join(pad(x, widths[i], right=i > 1) for i, x in enumerate(c))
        out.append(line)
        if k == 0:
            out.append("  ".join("-" * w for w in widths))
    out.append("")
    out.append(f"命中 {len(rows)} 道（移 = 可移植度，3 最好）")
    return "\n".join(out)


def id_list(kind="items"):
    """能当 `--have` / `--dishes` 参数报的 id 与中文名，给校对拼写用。"""
    if kind == "recipes":
        rows = [(r["id"], r["name"], r["role"]) for r in load("recipes.json")["items"]]
        head = ("id", "菜名", "餐盘角色")
        tail = f"{len(rows)} 道菜；--dishes 与 --have 都接受 id 或中文名"
    else:
        d = load("ingredients.json")
        rows = [(i["id"], i["name"], i["category"]) for i in d["items"]]
        head = ("id", "名称", "品类")
        tail = f"{len(rows)} 项食材；调料与常备项见 ingredients.json 的 pantry[]，不进 --have"
    widths = [max(width(c[k]) for c in [head, *rows]) for k in range(3)]
    out = []
    for k, c in enumerate([head, *rows]):
        out.append("  ".join(pad(x, widths[i]) for i, x in enumerate(c)))
        if k == 0:
            out.append("  ".join("-" * w for w in widths))
    out += ["", tail]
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
    p.add_argument("--have", help="冰箱里有的食材：id 或中文名，逗号分隔")
    p.add_argument("--q", help="名称 / 关键点 / 做法里的关键词")
    p.add_argument("--limit", type=int, help="最多打印几行")
    p.add_argument(
        "--list",
        nargs="?",
        const="items",
        choices=("items", "recipes"),
        help="列出可用的食材或菜谱（id 与中文名）",
    )
    p.add_argument("--json", action="store_true", help="打印完整 JSON")
    return p.parse_args(argv)


def main(argv=None):
    a = parse(argv)
    if a.list:
        print(id_list(a.list))
        return 0
    groups = [g.strip() for g in a.group.split(",")] if a.group else None
    try:
        have = resolve(a.have.split(",")) if a.have else None
    except UsageError as e:
        print(e)
        return 2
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
