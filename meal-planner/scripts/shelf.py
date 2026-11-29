"""把保鲜期换算成「什么时候必须动它」。

    python scripts/shelf.py                       # 自检
    python scripts/shelf.py week --week 5         # 本周采购的处理时限
    python scripts/shelf.py split --week 5        # 只列必须分装的项
    python scripts/shelf.py week --dishes 煎鸡胸,焯西兰花,拍黄瓜
    python scripts/shelf.py week --week 5 --json

温区天数与风险档全在 `data/ingredients.json` 的 `storage` 与 `storageBasis` 里，
本文件只做折算与排序，不写任何天数常数——与 `rules.py`、`price.py` 的分工一致。

核心换算只有一步：**有效天数 = 标称保鲜期 × 风险折价**。
标称值是「通常能放多久」，有效值是「按它排程不会被最后一两天坑到」。
两人食可以贴着标称值安排，一人食一次买一周，必须留余量。

`--week` 与 `--dishes` 两条入口共用同一段折算：组完一餐就想问「先吃哪个」，
不必等它排进周计划。
"""

from __future__ import annotations

import argparse
import json
import math
import sys

import query
import rules

TEMPERATURES = ("room", "fridge", "freezer")
TEMP_OF_METHOD = {
    "room": "room",
    "cool-dry": "room",
    "fridge": "fridge",
    "freeze": "freezer",
}
RISKS = ("high", "medium", "low")

TEMP_LABEL = {"room": "常温", "fridge": "冷藏", "freezer": "冷冻"}
METHOD_LABEL = {"room": "常温", "cool-dry": "阴凉", "fridge": "冷藏", "freeze": "冷冻"}


def load():
    """读 ingredients.json。导入本模块不产生副作用，只在调用时读盘。"""
    return query.load("ingredients.json")


def basis(data=None):
    """风险折价与采购周期窗口。缺了就当数据坏了，不静默取默认值。"""
    d = data or load()
    b = d.get("storageBasis")
    if not isinstance(b, dict):
        raise KeyError("ingredients.json 缺 storageBasis")
    return b


def main_temp(item):
    """该项的主温区：method 决定买回来后放在哪，cool-dry 归到常温。"""
    return TEMP_OF_METHOD[item["storage"]["method"]]


def shelf_days(item, temp=None):
    """标称保鲜期。temp 缺省取主温区。"""
    st = item["storage"]
    return st["shelfLife"][temp or main_temp(item)]


def effective_days(item, b=None):
    """有效天数：标称值按风险折价，向下取整且至少 1 天。

    high 折 0.7 不是保守估计，是因为一人食的一份菜常在冰箱里躺到最后一天；
    low（干货、冷冻半成品）不打折，它们坏不坏跟排程无关。
    """
    bb = b or basis()
    return max(
        1, math.floor(shelf_days(item) * bb["riskFactor"][item["storage"]["risk"]])
    )


def freezeable(item):
    """能否靠冷冻把时限拉过一周。冷冻本身不改天数，是把时间轴按下暂停。"""
    return (item["storage"]["shelfLife"].get("freezer") or 0) > 7


def action(item, eff, window):
    """按有效天数给动作。动作按代价排：先吃 < 分装 < 照常，换菜是最后一步。"""
    if eff <= 2:
        return "今明两天用完"
    if eff <= window:
        if freezeable(item):
            return f"{window} 天内用完，可先分装冷冻"
        return f"{window} 天内用完"
    return f"{METHOD_LABEL[item['storage']['method']]}存放"


def check():
    """数据侧的全部不变式。返回错误列表，空列表即通过。"""
    d = load()
    errs: list[str] = []
    b = d.get("storageBasis") or {}
    factors = b.get("riskFactor") or {}
    window = b.get("weeklyWindowDays")

    if set(factors) != set(RISKS):
        errs.append(
            f"storageBasis.riskFactor 应恰好覆盖 {RISKS}，实为 {sorted(factors)}"
        )
    if not isinstance(window, int) or window < 1:
        errs.append("storageBasis.weeklyWindowDays 缺失或非正整数")

    for it in d["items"]:
        i = it["id"]
        st = it.get("storage")
        if not isinstance(st, dict):
            errs.append(f"{i}: 缺 storage")
            continue
        shelf = st.get("shelfLife")
        if not isinstance(shelf, dict) or set(shelf) != set(TEMPERATURES):
            errs.append(f"{i}: shelfLife 应恰好含 {TEMPERATURES}，实为 {shelf}")
            continue
        main = TEMP_OF_METHOD.get(st.get("method"))
        if not main:
            errs.append(f"{i}: method 非法 {st.get('method')!r}")
            continue
        if shelf.get(main) is None:
            errs.append(f"{i}: 主温区 {main} 为 null，等于没有保鲜期")
        known = [v for v in (shelf[t] for t in TEMPERATURES) if v is not None]
        if known != sorted(known):
            errs.append(f"{i}: 温区天数未随温度单调递增 {shelf}")
        if st.get("risk") not in RISKS:
            errs.append(f"{i}: risk 非法 {st.get('risk')!r}")
        for temp, days in (st.get("afterOpen") or {}).items():
            if temp not in TEMPERATURES:
                errs.append(f"{i}: afterOpen 温区非法 {temp!r}")
            elif shelf.get(temp) is not None and days > shelf[temp]:
                errs.append(
                    f"{i}: afterOpen.{temp}={days} 超过 shelfLife.{temp}={shelf[temp]}"
                )

    plan = query.load("plan.json")
    ids = {it["id"] for it in d["items"]}
    for w in plan["weeks"]:
        errs.extend(
            f"第 {w['week']} 周采购的 {row['item']} 不在 items 里"
            for row in w.get("purchase") or []
            if row["item"] not in ids
        )
    return errs


def _crops(n, data, dishes=None):
    """要做时限分析的那批采购行，返回 (标题, 行)。

    两条入口同一个下游：`--week` 读 `plan.json` 的周采购表，`--dishes` 用
    `rules.purchase_of()` 从菜谱现算。所以「刚组出来的这一餐先吃哪个」不必等到
    排进周计划之后才能问。
    """
    ing = data or load()
    if dishes:
        crops = rules.purchase_of(dishes, query.load("recipes.json"), ing)
        return f"自选 {len(dishes)} 道菜", crops
    plan = query.load("plan.json")
    w = next((x for x in plan["weeks"] if x["week"] == n), None)
    if w is None:
        raise KeyError(f"没有第 {n} 周（plan.json 共 {len(plan['weeks'])} 周）")
    return f"第 {n} 周 · {w['theme']}", w.get("purchase") or []


def week(n, data=None, dishes=None):
    """某一周（或某几道菜）的处理时限，按紧迫度排序。"""
    d = data or load()
    b = basis(d)
    items = {it["id"]: it for it in d["items"]}
    label, crops = _crops(n, d, dishes)

    window = b["weeklyWindowDays"]
    rows = []
    for row in crops:
        it = items[row["item"]]
        st = it["storage"]
        eff = effective_days(it, b)
        opened = (st.get("afterOpen") or {}).get(main_temp(it))
        rows.append(
            {
                "id": it["id"],
                "name": it["name"],
                "method": st["method"],
                "methodName": METHOD_LABEL[st["method"]],
                "units": row.get("units", 1),
                "risk": st["risk"],
                "shelfDays": shelf_days(it),
                "effectiveDays": eff,
                "afterOpenDays": opened,
                "freezeable": freezeable(it),
                "action": action(it, eff, window),
                "note": row.get("note", ""),
            }
        )
    rows.sort(key=lambda r: (r["effectiveDays"], r["name"]))
    return {"week": n, "label": label, "window": window, "rows": rows}


def split(n, data=None, dishes=None):
    """只列「有效天数撑不到下轮采购、且冻得住」的项，并给分装袋数。

    这是分装义务的可执行清单：不在表里的不用动，在表里的拆完再进冰箱。
    """
    d = data or load()
    b = basis(d)
    items = {it["id"]: it for it in d["items"]}
    label, crops = _crops(n, d, dishes)

    window = b["weeklyWindowDays"]
    rows = []
    for row in crops:
        it = items[row["item"]]
        eff = effective_days(it, b)
        if eff >= window or not freezeable(it):
            continue
        units = row.get("units", 1)
        lo, hi = it["mealsPerPack"]
        rows.append(
            {
                "id": it["id"],
                "name": it["name"],
                "units": units,
                "meals": [units * lo, units * hi],
                "shelfDays": shelf_days(it),
                "effectiveDays": eff,
                "freezerDays": it["storage"]["shelfLife"]["freezer"],
                "note": row.get("note", ""),
            }
        )
    rows.sort(key=lambda r: (r["effectiveDays"], r["name"]))
    return {"week": n, "label": label, "window": window, "rows": rows}


def _table(head, cells, right=()):
    """按显示宽度补空格打表。中日韩字符占两格，不能用 str.ljust。"""
    rows = [head, *cells]
    widths = [max(query.width(c[i]) for c in rows) for i in range(len(head))]
    out = []
    for k, c in enumerate(rows):
        out.append(
            "  ".join(
                query.pad(x, widths[i], right=i in right) for i, x in enumerate(c)
            )
        )
        if k == 0:
            out.append("  ".join("-" * w for w in widths))
    return out


def render_week(w):
    out = [
        f"{w['label']}：按处理时限排，{w['window']} 天是下轮采购线",
        "",
    ]
    if not w["rows"]:
        out.append("本周无采购项。")
        return "\n".join(out)
    cells = [
        (
            r["name"],
            r["methodName"],
            f"{r['shelfDays']} 天",
            f"{r['effectiveDays']} 天",
            r["action"],
        )
        for r in w["rows"]
    ]
    out += _table(("食材", "存放", "标称", "有效", "动作"), cells, right=(2, 3))
    tight = [r for r in w["rows"] if r["effectiveDays"] <= 2]
    if tight:
        out += ["", f"先动这 {len(tight)} 项：" + "、".join(r["name"] for r in tight)]
    return "\n".join(out)


def render_split(s):
    out = [f"{s['label']}：必须分装的 {len(s['rows'])} 项", ""]
    if not s["rows"]:
        out.append("本周没有撑不到下轮的项，整包直接进冰箱即可。")
        return "\n".join(out)
    cells = [
        (
            r["name"],
            f"{r['units']} 包",
            f"{r['meals'][0]}–{r['meals'][1]} 餐",
            f"{r['effectiveDays']} 天",
            f"冻后 {r['freezerDays']} 天",
        )
        for r in s["rows"]
    ]
    out += _table(
        ("食材", "数量", "总餐数", "有效", "冷冻上限"), cells, right=(1, 2, 3, 4)
    )
    out += [
        "",
        "做法：按餐数分袋、压平排气、写上日期再冻。不写日期的袋子等于没有保鲜期——",
        "分装的目的就是让「哪天冻的」变成可查的，而不是记住。",
    ]
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description="把保鲜期换算成处理时限与分装清单")
    p.add_argument("--check", action="store_true", help="校验 storage 字段是否闭合")
    sub = p.add_subparsers(dest="cmd")

    def common(sp):
        sp.add_argument("--week", type=int, default=1, help="第几周，默认 1")
        sp.add_argument(
            "--dishes", help="按菜谱现算：菜名或 id，逗号分隔（与 --week 二选一）"
        )
        sp.add_argument("--json", action="store_true", help="打印 JSON")

    w = sub.add_parser("week", help="某一周采购的处理时限")
    common(w)

    s = sub.add_parser("split", help="必须分装冷冻的项与袋数")
    common(s)

    a = p.parse_args(argv)

    if a.check or not a.cmd:
        errs = check()
        if errs:
            print("storage 未闭合：")
            for e in errs:
                print(f"  ✗ {e}")
            return 1
        d = load()
        b = basis(d)
        items = d["items"]
        window = b["weeklyWindowDays"]
        quick = sum(1 for it in items if effective_days(it, b) <= 3)
        near = sum(1 for it in items if effective_days(it, b) <= window)
        need = [it for it in items if effective_days(it, b) < window and freezeable(it)]
        risk_count = {
            r: sum(1 for it in items if it["storage"]["risk"] == r) for r in RISKS
        }
        print(
            f"✓ {len(items)} 项保鲜期齐全，{len(TEMPERATURES)} 个温区与 {len(RISKS)} 档风险折价闭合"
        )
        print(f"✓ 有效天数 ≤3 天 {quick} 项、≤{window} 天 {near} 项")
        print(f"✓ 需分装冷冻 {len(need)} 项（撑不到下轮采购且冻得住）")
        print("✓ 风险分布：" + "、".join(f"{r} {risk_count[r]}" for r in RISKS))
        return 0

    try:
        dishes = query.resolve(a.dishes.split(","), "recipe") if a.dishes else None
        if a.cmd == "week":
            res = week(a.week, dishes=dishes)
            print(
                json.dumps(res, ensure_ascii=False, indent=1)
                if a.json
                else render_week(res)
            )
        else:
            res = split(a.week, dishes=dishes)
            print(
                json.dumps(res, ensure_ascii=False, indent=1)
                if a.json
                else render_split(res)
            )
    except query.UsageError as e:
        print(e)
        return 2
    except KeyError as e:
        print(f"参数不对：{e.args[0]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
