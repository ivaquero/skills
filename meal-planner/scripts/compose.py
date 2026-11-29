"""按餐盘公式组一餐，并把热量、蛋白、钠算到克。

    python scripts/compose.py --protein 40 --sodium-max 800 --minutes 25
    python scripts/compose.py --kcal 565 --protein 40
    python scripts/compose.py --have 鸡蛋,西兰花,洋葱,大米 --allow-semi

组合规则来自 references/menu.md：1 份蛋白 + 2 份蔬菜（一熟一生）+ 1 份主食 + 1 个酱汁。
主料里已经带蛋白的 staple（如烤盘鸡腿蔬菜）不参与拼餐——它本身就是一餐，
再拼一份蛋白就是两顿饭的量。判定靠 ingredients 的 category，不靠菜名。

`--kcal` 不给时按菜库的中位组合定目标（`default_target()`），不给死 565：
565 是餐盘模型的锚点，库里每份菜的份量比它大，拿它当目标等于每次都判超标。
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import statistics
import sys

import query

PROTEIN_GROUPS = {"egg", "poultry", "red-meat", "fish"}


def pools(allow_semi=False):
    """三个候选池：蛋白、蔬菜、主食。半成品只在 --allow-semi 时进蛋白池。"""
    items = query.load("recipes.json")["items"]
    cat = {i["id"]: i["category"] for i in query.load("ingredients.json")["items"]}

    def complete(r):
        return any(cat.get(i["id"]) == "protein" for i in r["ingredients"])

    protein = [r for r in items if r["group"] in PROTEIN_GROUPS and r["role"] == "main"]
    if allow_semi:
        protein += [r for r in items if r["line"] == "semi" and r["role"] == "main"]
    veg = [r for r in items if r["role"] == "side" and r["group"] == "vegetable"]
    staple = [r for r in items if r["role"] == "staple" and not complete(r)]
    return protein, veg, staple


def default_target(allow_semi=False):
    """默认目标热量：蛋白中位 + 2 × 蔬菜中位 + 主食中位。

    这才是「从库里随便抓四道菜」的真实热量，也是 `judge()` 该比的基准。
    菜库变了它跟着变，不需要谁去手改一个常数。
    """
    protein, veg, staple = pools(allow_semi)
    med = statistics.median
    return round(
        med(r["nutrition"]["kcal"] for r in protein)
        + 2 * med(r["nutrition"]["kcal"] for r in veg)
        + med(r["nutrition"]["kcal"] for r in staple)
    )


def is_raw(r):
    """生菜还是熟菜：靠做法判，不靠菜名。拌与生食算生，焯 / 蒸 / 烤 / 干煸算熟。"""
    return "生" in r["method"] or "拌" in r["method"]


def totals(dishes):
    """一餐的合计。用时取最长那道，不求和——灶上是一起做的。"""
    return {
        "kcal": sum(r["nutrition"]["kcal"] for r in dishes),
        "proteinG": round(sum(r["nutrition"]["proteinG"] for r in dishes), 1),
        "sodiumMg": sum(r["nutrition"]["sodiumMg"] for r in dishes),
        "servingG": sum(r["nutrition"]["servingG"] for r in dishes),
        "minutes": max(r["minutes"] for r in dishes),
        "maxDishSodium": max(r["nutrition"]["sodiumMg"] for r in dishes),
    }


def stock_ok(r, stock):
    """冰箱限制：菜里除调料外的每味都要有。stock 为 None 表示不限。"""
    if stock is None:
        return True
    skip = query.pantry_ids()
    return {i["id"] for i in r["ingredients"]} - skip <= stock


def compose(
    target_kcal,
    protein_min,
    sodium_per_dish,
    sodium_meal_cap,
    max_minutes,
    have=None,
    allow_semi=False,
):
    """返回 (最佳组合, 用了哪一档放宽, 统计)。

    优先级：不超时 → 单菜钠不超 → 蛋白达标 → 热量最接近目标。
    只放宽用时这一档：热量与蛋白是这一餐的性质，单菜钠上限也不动。
    钠那档放不动——库里每道菜是 1 g 盐（400 mg），把单餐总额度放大 20%，
    单菜上限仍是 400，一道都过不了，摆着只会让人以为「放宽了还不行」。
    """
    protein, veg, staple = pools(allow_semi)
    stock = {i.lower() for i in have} if have else None
    protein = [r for r in protein if stock_ok(r, stock)]
    veg = [r for r in veg if stock_ok(r, stock)]
    staple = [r for r in staple if stock_ok(r, stock)]

    # 只用两档：按时做完，或放弃用时。蛋白与单菜钠上限不进放宽链
    stages = (
        ("strict", max_minutes, sodium_meal_cap),
        ("time", None, sodium_meal_cap),
    )
    best = None
    for relax, minutes_cap, meal_cap in stages:
        # 一熟一生是公式的一部分，先按它筛；实在凑不出才允许两道同类蔬菜
        for mixed in (True, False):
            for p, v1, v2, s in itertools.product(protein, veg, veg, staple):
                if v1["id"] >= v2["id"]:
                    continue
                if mixed and is_raw(v1) == is_raw(v2):
                    continue
                t = totals([p, v1, v2, s])
                if minutes_cap is not None and t["minutes"] > minutes_cap:
                    continue
                if t["maxDishSodium"] > sodium_per_dish or t["sodiumMg"] > meal_cap:
                    continue
                if t["proteinG"] < protein_min:
                    continue
                key = (
                    abs(t["kcal"] - target_kcal),
                    t["sodiumMg"],
                    p["id"],
                    v1["id"],
                    v2["id"],
                )
                if best is None or key < best[0]:
                    best = (key, [p, v1, v2, s], t, relax)
            if best is not None:
                break
        if best is not None:
            break
    if best is None:
        return None, "impossible", {}
    return best[1], best[3], best[2]


def pick_sauce(dishes):
    """从 plan.json 的 sauces 里挑配这一餐的，按 pair 里的词命中菜名的个数。"""
    sauces = query.load("plan.json")["sauces"]
    best, hits = sauces[0], -1
    for sauce in sauces:
        words = [w.strip() for w in re.split(r"[、，,]", sauce["pair"]) if w.strip()]
        score = sum(1 for d in dishes for w in words if w in d["name"])
        if score > hits:
            best, hits = sauce, score
    return best


def sodium_cell(r):
    """半成品的钠记 0 是「没计入」，不是「没有」——印成 0 mg 会被当成低盐餐。

    数据里只算自己加的那 1 g 盐（`recipes.json` 的 `_notes` 写明），
    包装自带的钠只能读标签，所以这里不折算、只标注。
    """
    if r["line"] == "semi":
        return "未计（读标签）"
    return f"{r['nutrition']['sodiumMg']:>4} mg"


def render(dishes, t, target_kcal, protein_min, sodium_per_dish, sodium_meal_cap, note):
    """一餐的表格 + 三行核算 + 一句判断。"""
    rows = [
        ("蛋白", dishes[0]),
        ("生菜" if is_raw(dishes[1]) else "熟菜", dishes[1]),
        ("生菜" if is_raw(dishes[2]) else "熟菜", dishes[2]),
        ("主食", dishes[3]),
    ]
    w_name = max(query.width(r["name"]) for _, r in rows)
    lines = []
    for label, r in rows:
        n = r["nutrition"]
        qty = "、".join(i["qty"] for i in r["ingredients"][:2])
        lines.append(
            f"  {label}  {query.pad(r['name'], w_name)}  {query.pad(qty, 16)}"
            f"  {r['minutes']:>2} 分  {n['kcal']:>4} kcal"
            f"  蛋白 {n['proteinG']:>4.1f} g  钠 {sodium_cell(r)}"
        )
    sauce = pick_sauce(dishes)
    lines.append(f"  酱汁  {sauce['name']}：{sauce['ratio']}")
    lines.append("")
    lines.append(
        f"  合计 {t['servingG']} g · {t['kcal']} kcal · 蛋白 {t['proteinG']} g"
        f" · 钠 {t['sodiumMg']} mg（日上限 {round(t['sodiumMg'] / sodium_meal_cap * 100)}%）"
        f" · 最长一道 {t['minutes']} 分钟"
    )
    semi = [r["name"] for r in dishes if r["line"] == "semi"]
    if semi:
        lines.append(
            f"  注意：{'、'.join(semi)} 是半成品，包装自带的钠与热量未计入上面的合计，"
            "只能按标签补——半份上桌时把标签值折半加上去"
        )
    lines.append(
        f"  {judge(t, dishes, target_kcal, protein_min, sodium_per_dish, sodium_meal_cap)}"
    )
    if note:
        lines.append(f"  注意：{note}")
    return "\n".join(lines)


def judge(t, dishes, target_kcal, protein_min, sodium_per_dish, sodium_meal_cap):
    """按 menu.md 的判据给一句处理方式，不写通用建议。"""
    parts = []
    dev = round((t["kcal"] - target_kcal) / target_kcal * 100)
    if abs(dev) > 15:
        top = max(dishes, key=lambda r: r["nutrition"]["kcal"])
        n = top["nutrition"]
        why = f"其中油 {n['oilMl']:g} ml" if n["oilMl"] >= 10 else "问题在主料不在油"
        parts.append(
            f"热量偏{dev:+d}%（{t['kcal']} vs 目标 {target_kcal}），最大一项是"
            f"{top['name']} {n['kcal']} kcal，{why}",
        )
    if t["proteinG"] < protein_min:
        parts.append(f"蛋白差 {protein_min - t['proteinG']:.1f} g，补一枚蛋而不是补饭")
    if t["maxDishSodium"] > sodium_per_dish:
        parts.append(
            f"单菜钠 {t['maxDishSodium']} mg 超上限，按减油 → 换主食 → 减芝士调"
        )
    if not parts:
        parts.append("热量在目标 15% 内、蛋白达标、单菜钠未超")
    share = round(t["sodiumMg"] / sodium_meal_cap * 100)
    if share > 60:
        parts.append(f"这一餐已吃掉 {share}% 的日钠额度，其余两餐不放盐")
    return "判断：" + "；".join(parts)


def diagnose(have, allow_semi):
    """凑不出一餐时指出是哪个池空了，比一句「放宽条件」有用。"""
    protein, veg, staple = pools(allow_semi)
    stock = {i.lower() for i in have} if have else None
    empty = [
        name
        for name, pool in (("蛋白", protein), ("蔬菜", veg), ("主食", staple))
        if not any(stock_ok(r, stock) for r in pool)
    ]
    if empty:
        # 一格空说「这一格」，两格以上说「这几格」——「主食这几格」是明显的语病
        which = "这一格" if len(empty) == 1 else "这几格"
        return f"{'、'.join(empty)}{which}凑不出来——冰箱里的食材不够，先换一格或去采购"
    return (
        "三格都有菜，但组合过不了判据：先放宽用时；仍不行就是钠或蛋白卡住了——"
        "库里每道菜的钠是 1 g 盐（400 mg），--sodium-max 低于它必然无解，"
        "蛋白下限也要看最强的单道菜够不够"
    )


def main(argv=None):
    p = argparse.ArgumentParser(description="组一餐并核算")
    p.add_argument("--kcal", type=int, help="目标热量；不给则按菜库中位组合推导")
    p.add_argument("--protein", type=float, default=30, help="蛋白下限（g），默认 30")
    p.add_argument("--sodium-max", type=int, help="单菜钠上限（mg），默认取 standards")
    p.add_argument("--minutes", type=int, default=30, help="最长单菜用时，默认 30")
    p.add_argument("--have", help="冰箱里有的食材：id 或中文名，逗号分隔")
    p.add_argument("--allow-semi", action="store_true", help="允许半成品当蛋白项")
    p.add_argument("--json", action="store_true", help="打印 JSON")
    a = p.parse_args(argv)

    standards = query.load("plan.json")["standards"]
    per_dish = a.sodium_max or standards["sodiumMaxPerDishMg"]
    # 一餐最多吃掉一天的全部钠额度：这套菜单菜就是 400 mg，四道菜已接近上限
    meal_cap = standards["sodiumMgPerDay"]
    try:
        have = query.resolve(a.have.split(",")) if a.have else None
    except query.UsageError as e:
        print(e)
        return 2

    target = a.kcal or default_target(a.allow_semi)
    dishes, relax, t = compose(
        target, a.protein, per_dish, meal_cap, a.minutes, have, a.allow_semi
    )
    if not dishes:
        print(f"凑不出一餐：{diagnose(have, a.allow_semi)}")
        return 1
    note = {
        "strict": "",
        "time": "库里没有能按时做完的组合，已放宽用时，实际最长一道超了",
    }[relax]
    if a.json:
        print(
            json.dumps(
                {"dishes": dishes, "totals": t, "relax": relax, "targetKcal": target},
                ensure_ascii=False,
                indent=1,
            )
        )
    else:
        print(render(dishes, t, target, a.protein, per_dish, meal_cap, note))
    return 0


if __name__ == "__main__":
    sys.exit(main())
