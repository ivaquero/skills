"""一次跑完 data/ 与 scripts/ 的全部不变式。

    python scripts/selfcheck.py
    python scripts/selfcheck.py --json

七段，顺序从底向上：id 闭合 → 计划不变式 → 钠折算 → 价格表 → 保鲜期 → 水果表 → 重建一致。
前两段在本文件里算，后四段分别调 `price.check()`、`shelf.check()`、`fruit.check()`，
以及起子进程跑 `gen.py --check` 与 `build_plan.py --check`——判据写在各自脚本里，
这里不复制一份，否则两处必然走样。

退出码：0 全过，1 有条目未过。改数据，不要改判据。
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
from collections.abc import Callable
from typing import TypedDict

import fruit
import price
import query
import rules
import shelf

WEEK_CHECK_KEYS = ("sodiumWithinBudget", "weakMains", "semiAllowed")
SODIUM_TOLERANCE_MG = 1.0


class StageResult(TypedDict):
    stage: str
    ok: bool
    detail: str
    errors: list[str]


def _ingredients():
    d = query.load("ingredients.json")
    return d, {i["id"] for i in d["items"]}, {i["id"] for i in d["pantry"]}


def check_ids():
    """跨文件的 id 引用必须可解析。悬空引用是改数据后最常见的破法。"""
    _, items, pantry = _ingredients()
    names = items | pantry
    errs: list[str] = []

    recipes = query.load("recipes.json")
    plan = query.load("plan.json")
    overseas = query.load("overseas.json")
    sodium = query.load("sodium.json")
    equip = query.load("equipment.json")

    recipe_ids = {r["id"] for r in recipes["items"]}

    def need(ref, where):
        if ref not in names:
            errs.append(f"{where} 引用了不存在的食材 {ref}")

    for r in recipes["items"]:
        for g in r["ingredients"]:
            need(g["id"], f"recipes[{r['id']}].ingredients")
        for s in r["seasoning"]:
            need(s, f"recipes[{r['id']}].seasoning")

    for w in plan["weeks"]:
        for row in w.get("purchase") or []:
            need(row["item"], f"plan.weeks[{w['week']}].purchase")
        errs.extend(
            f"plan.weeks[{w['week']}] 引用了不存在的菜 {rid}"
            for rid in w.get("recipes") or []
            if rid not in recipe_ids
        )

    for o in overseas["ingredients"]:
        ref = o.get("refId")
        if ref:
            need(ref, f"overseas.ingredients[{o['id']}]")

    for s in overseas["seasonings"]:
        for ref in [s.get("refId"), *(s.get("replacedBy") or [])]:
            if ref:
                need(ref, f"overseas.seasonings[{s.get('id')}]")

    for p in overseas["semiProducts"]:
        errs.extend(
            f"overseas.semiProducts[{p.get('id')}] 引用了不存在的菜 {rid}"
            for rid in p.get("recipeIds") or []
            if rid not in recipe_ids
        )

    for s in sodium["items"]:
        if s.get("pantryId"):
            need(s["pantryId"], f"sodium[{s['id']}].pantryId")

    season_ids = {s["id"] for s in overseas["seasonings"]}
    errs.extend(
        f"sodium[{s['id']}].overseasId 指向不存在的对照 {s.get('overseasId')}"
        for s in sodium["items"]
        if s.get("overseasId") and s["overseasId"] not in season_ids
    )

    batch_ids = {b["id"] for b in equip["batches"]}
    errs.extend(
        f"plan.weeks[{w['week']}] 引用了不存在的厨具批次 {bid}"
        for w in plan["weeks"]
        for bid in w.get("equipmentBatches") or []
        if bid not in batch_ids
    )

    detail = (
        f"{len(items)} 项食材 + {len(pantry)} 项调料、"
        f"{len(recipe_ids)} 道菜、{len(plan['weeks'])} 周采购，已逐条回查"
    )
    return errs, detail


def check_plan():
    """周计划的骨架约束：周号连续、每周达标、半成品不提前出现。"""
    plan = query.load("plan.json")
    recipes = query.load("recipes.json")
    std = plan["standards"]
    by_id = {r["id"]: r for r in recipes["items"]}
    weeks = plan["weeks"]
    errs: list[str] = []

    ing = query.load("ingredients.json")
    base_rows = (ing.get("weeklyBaseline") or {}).get("items") or []
    base_ids = [b["item"] for b in base_rows]
    item_ids = {i["id"] for i in ing["items"]}
    if not base_ids:
        # 空基线会让「每周固定周转」这条判据永远通过——等于没有这一层
        errs.append("ingredients.weeklyBaseline.items 为空：固定周转层不能空着")
    errs.extend(
        f"weeklyBaseline 引用了不存在的食材 {b['item']}"
        for b in base_rows
        if b["item"] not in item_ids
    )

    numbers = [w["week"] for w in weeks]
    if numbers != list(range(len(weeks))):
        errs.append(f"周号应连续 0..{len(weeks) - 1}，实为 {numbers}")

    if weeks and weeks[0].get("recipes"):
        errs.append("第 0 周是铺料周，不应排菜谱")

    for w in weeks:
        n = w["week"]
        chk = w.get("checks") or {}
        dishes = w.get("recipes") or []

        errs.extend(
            f"第 {n} 周缺 checks.{key}" for key in WEEK_CHECK_KEYS if key not in chk
        )
        if chk.get("sodiumWithinBudget") is not True:
            errs.append(f"第 {n} 周有菜超过单菜钠上限 {std['sodiumMaxPerDishMg']} mg")
        if chk.get("semiAllowed") is not True:
            errs.append(f"第 {n} 周的半成品时点不合规（semiAllowed=false）")

        weak = chk.get("weakMains")
        if not isinstance(weak, int) or weak < 0 or weak > len(dishes):
            errs.append(
                f"第 {n} 周 checks.weakMains={weak!r} 不是 0–{len(dishes)} 的整数"
            )

        if len(dishes) > std["maxRecipesPerWeek"]:
            errs.append(
                f"第 {n} 周 {len(dishes)} 道菜，超过上限 {std['maxRecipesPerWeek']}"
            )

        stats = w.get("stats") or {}
        if stats and stats.get("dishes") != len(dishes):
            errs.append(
                f"第 {n} 周 stats.dishes={stats.get('dishes')} 与菜谱数 {len(dishes)} 不符"
            )
        if stats and stats.get("weakMains") != weak:
            errs.append(f"第 {n} 周 stats.weakMains 与 checks.weakMains 不符")

        errs.extend(
            f"第 {n} 周采购 {row['item']} 的 units 不是正整数：{row.get('units')!r}"
            for row in w.get("purchase") or []
            if not isinstance(row.get("units"), int) or row["units"] < 1
        )

        purchase = w.get("purchase") or []
        if n >= 1:
            # 采购不能被当周练习集「抽到什么买什么」：基线项必须每周都在
            have = {row["item"] for row in purchase}
            lacking = [i for i in base_ids if i not in have]
            if lacking:
                errs.append(
                    f"第 {n} 周采购缺固定周转项：{'、'.join(lacking)}"
                    "（基线独立于当周菜谱，不能只由练习集推出来）"
                )
        errs.extend(
            f"第 {n} 周 {row['item']} 的 units {row['units']} 小于基线 "
            f"{row['baselineUnits']}"
            for row in purchase
            if row.get("baselineUnits") and row["units"] < row["baselineUnits"]
        )

        if n < std["semiFromWeek"]:
            errs.extend(
                f"第 {n} 周早于半成品起始周 {std['semiFromWeek']}，却排了 {rid}"
                for rid in dishes
                if rid in by_id and by_id[rid]["line"] == "semi"
            )

    total = sum(len(w.get("recipes") or []) for w in weeks)
    weak = sum((w.get("checks") or {}).get("weakMains") or 0 for w in weeks)
    cap = std.get("weakMainsMax")
    if not isinstance(cap, int):
        # 没有上限的「已知项」会一直涨下去：12 道是已知，30 道也会被当成已知
        errs.append("standards 缺 weakMainsMax：主菜蛋白的门槛没有上限就不是门槛")
    elif weak > cap:
        errs.append(
            f"主菜蛋白不足的条目 {weak} 道，超过上限 {cap}：新菜要么补到 "
            f"{std['proteinMinPerDishG']:g} g 蛋白以上，要么改大 weakMainsMax 并写明理由"
        )
    detail = (
        f"{len(weeks)} 周 / {total} 道菜，单菜钠全部在 "
        f"{std['sodiumMaxPerDishMg']} mg 内，每周含 {len(base_ids)} 项固定周转"
    )
    if weak:
        detail += (
            f"；{weak} 道主菜蛋白低于 {std['proteinMinPerDishG']:g} g"
            f"（上限 {cap if isinstance(cap, int) else '?'}，集中在鸡蛋与半成品主题）"
        )
    return errs, detail


def check_sodium():
    """钠的折算是线性的：1 g 盐 = 400 mg 钠。三处写同一个数，必须对得上。"""
    sodium = query.load("sodium.json")
    plan = query.load("plan.json")
    std = plan["standards"]
    conv = sodium.get("conversion") or {}
    errs: list[str] = []

    if conv.get("saltGToSodiumMg") != rules.SALT_TO_SODIUM:
        errs.append(
            f"sodium.conversion.saltGToSodiumMg={conv.get('saltGToSodiumMg')} "
            f"与 rules.SALT_TO_SODIUM={rules.SALT_TO_SODIUM} 不一致"
        )
    if conv.get("dailySodiumLimitMg") != std["sodiumMgPerDay"]:
        errs.append(
            f"sodium.conversion.dailySodiumLimitMg={conv.get('dailySodiumLimitMg')} "
            f"与 standards.sodiumMgPerDay={std['sodiumMgPerDay']} 不一致"
        )
    want_daily = rules.salt_to_sodium(std["saltGPerDay"])
    if want_daily != std["sodiumMgPerDay"]:
        errs.append(
            f"每日盐 {std['saltGPerDay']} g 折合 {want_daily} mg，"
            f"与 standards.sodiumMgPerDay={std['sodiumMgPerDay']} 不一致"
        )

    daily = std["sodiumMgPerDay"]
    for it in sodium["items"]:
        lo, hi = it["sodiumMg"]
        want = [round(lo / daily * 100), round(hi / daily * 100)]
        if want != it["percentOfDailyLimit"]:
            errs.append(
                f"sodium[{it['id']}].percentOfDailyLimit={it['percentOfDailyLimit']}，"
                f"按 {daily} mg 应为 {want}"
            )
        for mg in (lo, hi):
            back = rules.sodium_to_salt(mg) * rules.SALT_TO_SODIUM
            if abs(back - mg) > SODIUM_TOLERANCE_MG:
                errs.append(
                    f"sodium[{it['id']}] 盐钠往返偏差：{mg} mg 折回 {back:.1f} mg"
                )

    return (
        errs,
        f"{len(sodium['items'])} 项调料，按 1 g 盐 = {rules.SALT_TO_SODIUM} mg 钠往返核对",
    )


def check_price():
    """价格表与采购表的闭合，判据在 price.py 里。"""
    errs = price.check()
    if errs:
        return errs, "价格表未闭合，跳过统计"
    _, priced, _ = price.indexes()
    m = price.load()
    return (
        errs,
        f"{len(priced)} 项价格、{len(m['classes'])} 个品类的渠道 / 季节 / 天气系数",
    )


def check_shelf():
    """保鲜期字段的闭合，判据在 shelf.py 里。"""
    errs = shelf.check()
    if errs:
        return errs, "保鲜期字段未闭合，跳过统计"
    d = shelf.load()
    b = shelf.basis(d)
    need = sum(
        1
        for it in d["items"]
        if shelf.effective_days(it, b) < b["weeklyWindowDays"] and shelf.freezeable(it)
    )
    return (
        errs,
        f"{len(d['items'])} 项温区、{len(shelf.RISKS)} 档风险折价，{need} 项撑不到下轮采购",
    )


def check_fruit():
    """水果品种表的闭合，判据在 fruit.py 里。"""
    errs = fruit.check()
    if errs:
        return errs, "水果品种表未闭合，跳过统计"
    d = fruit.load()
    vs = d["varieties"]
    backbone = sum(1 for v in vs if v["role"] == "backbone")
    b = fruit.basis(d)
    detail = f"{len(vs)} 个品种，骨架 {backbone} 项，12 个月都有可行组合"
    return errs, f"{detail}，每日 {b['dailyG']} g"


def check_rebuild():
    """JSON 必须能由 `gen.py` 与 `build_plan.py` 重建。

    判据在两个生成器自己的 `--check` 里（逐字节比、不写盘），这里只起子进程并把
    结论转述出来。这一段的用处是把「手工改过 JSON」与「改了 gen.py 忘了重跑」
    从「数据看着没问题」里挑出来——前六段都发现不了它们。
    """
    here = pathlib.Path(__file__).resolve().parent
    errs: list[str] = []
    outs: list[str] = []
    for script in ("gen.py", "build_plan.py"):
        proc = subprocess.run(
            [sys.executable, str(here / script), "--check"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        lines = [
            ln.strip() for ln in (proc.stdout + proc.stderr).splitlines() if ln.strip()
        ]
        if proc.returncode == 0:
            outs.append(lines[-1].removeprefix("✓ ") if lines else script)
        else:
            errs.append(
                f"{script} --check 未过（exit {proc.returncode}）：" + "；".join(lines)
            )
    if errs:
        return errs, "无法由脚本重建，先确认 JSON 不是手工改的"
    return errs, "；".join(outs)


STAGES: tuple[tuple[str, Callable[[], tuple[list[str], str]]], ...] = (
    ("id 闭合", check_ids),
    ("计划不变式", check_plan),
    ("钠折算", check_sodium),
    ("价格表", check_price),
    ("保鲜期", check_shelf),
    ("水果表", check_fruit),
    ("重建一致", check_rebuild),
)


def main(argv=None):
    ap = argparse.ArgumentParser(description="跑完全部数据不变式")
    ap.add_argument("--json", action="store_true", help="打印 JSON")
    a = ap.parse_args(argv)

    results: list[StageResult] = []
    for name, fn in STAGES:
        errs, detail = fn()
        results.append(
            {"stage": name, "ok": not errs, "detail": detail, "errors": errs}
        )

    ok = all(r["ok"] for r in results)
    if a.json:
        print(json.dumps({"ok": ok, "results": results}, ensure_ascii=False, indent=1))
        return 0 if ok else 1

    label_w = max(query.width(r["stage"]) for r in results)
    for k, r in enumerate(results, 1):
        mark = "✓" if r["ok"] else "✗"
        print(
            f"[{k}/{len(results)}] {query.pad(r['stage'], label_w)}  {mark}  {r['detail']}"
        )
        for e in r["errors"]:
            print(f"{' ' * (label_w + 10)}· {e}")

    print()
    if ok:
        print("全部通过。")
        return 0
    print("有未通过项：按上面的条目改数据，不要改判据。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
