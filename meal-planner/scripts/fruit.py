"""把这周的 1400 g 可食部拆成「买哪几种、各买多少、先吃哪个」。

水果不属于任何一道菜，purchase_of 推不出来，所以单独立表、单独计算。
价格不在这里算：品种间的斤价只用于排序，账单按 market.json 的 fruit 品类走。
"""

import argparse
import datetime
import json
import math
import sys
from functools import lru_cache
from typing import Any

import query

# 与 build_plan.FRUIT_EDIBLE 对应：12 个月组合的加权可食率应落在
# 这个区间内，否则采购表的 units 与 fruit.py 的毛重会打架。
PLAN_EDIBLE = 0.78
PLAN_EDIBLE_TOL = 0.05


def load():
    return query.load("fruit.json")


def now_month():
    """本地月份。用带时区的 now 取，date.today() 会被 DTZ 规则拦。"""
    return datetime.datetime.now(tz=datetime.UTC).astimezone().month


def basis(d=None):
    """每天可食部、覆盖天数、以及折算出的周可食部。"""
    dd = d or load()
    daily = dd["dailyBasisG"][0]
    days = dd["weekDays"]
    return {"dailyG": daily, "weekDays": days, "weekG": daily * days}


def mid(pair):
    return (pair[0] + pair[1]) / 2


def in_season(v, month):
    return month in v["months"]


def obtainable(v, month):
    """正季能买；yearRound 常年可得，只是正季外要付溢价。"""
    return v["supply"] == "yearRound" or in_season(v, month)


def season_score(v, month):
    if in_season(v, month):
        return 1.0
    return 0.5 if v["supply"] == "yearRound" else 0.0


def shelf_days(v):
    """整只摆着能放几天：两个温区取大值。决定先吃谁，不决定切开后能放多久。"""
    return max(v["shelfLife"]["room"], v["shelfLife"]["fridge"])


def after_open(v):
    """切开或拆封后同温区的天数；没有这项就返回 None。"""
    return (v.get("afterOpen") or {}).get("fridge")


@lru_cache(maxsize=1)
def market():
    """market.json 的水果品类系数。品种相同、月份不同时，靠它区分贵贱。"""
    return query.load("market.json")


def season_index(month):
    """该月水果品类价格系数与它在 12 个月里的位置。"""
    arr = market()["seasons"]["fruit"]
    pair = arr[month - 1]
    rank = sorted(x[0] for x in arr).index(pair[0]) + 1
    return {"range": pair, "cheapRank": rank, "months": len(arr)}


def price_mid(v):
    return mid(v["pricePer500g"])


def piece_text(v, gross):
    """毛重折合几个。按单件重量的上下界各算一次，得区间而不是一个数。

    西瓜这类单只 3–5 kg 的，按分数只报，不硬凑成「半只 780 g」这种不存在的东西。
    """
    unit = v["pieceUnit"]
    lo_g, hi_g = v["pieceG"]
    if mid(v["pieceG"]) >= 2000:
        frac = gross / mid(v["pieceG"])
        if frac < 0.3:
            return f"1/4 {unit}"
        return f"半{unit}" if frac < 0.6 else f"1 {unit}"
    lo = max(1, round(gross / hi_g))
    hi = max(1, round(gross / lo_g))
    return f"{lo} {unit}" if lo == hi else f"{lo}–{hi} {unit}"


def compose(month, days=None, d=None):
    """给某个月配一周的品种与毛重。

    第三位（周需求的 1/3）有个先后：本季有西瓜、柚子这类大件时，先按「1/4 只」
    给定一个整件量，骨架再吸收剩下的；否则给一个短保品种。大件不能按比例平摊——
    1/4 只西瓜就有 600 g 可食部，按 1/3 摊只会算出「1/5 只」这种买不到的量。
    """
    dd = d or load()
    b = basis(dd)
    days = b["weekDays"] if days is None else days
    if days < 1:
        # `days or weekDays` 会把 0 静默当成 7 天——宁可不回答，也不给一个假的周方案
        raise ValueError(f"--days 必须 ≥ 1，实为 {days}")
    target = b["dailyG"] * days

    vs = [v for v in dd["varieties"] if obtainable(v, month)]
    bb = [v for v in vs if v["role"] == "backbone"]
    bb.sort(
        key=lambda v: (-season_score(v, month), -v["shelfLife"]["room"], price_mid(v))
    )
    bb = bb[:2]

    big = [
        v
        for v in vs
        if v["role"] == "short" and mid(v["pieceG"]) >= 2000 and in_season(v, month)
    ]
    sh = [v for v in vs if v["role"] == "short" and mid(v["pieceG"]) < 2000]
    sh.sort(key=lambda v: (-season_score(v, month), price_mid(v), -shelf_days(v)))

    chosen: list[
        tuple[dict[str, Any], float, float | None]
    ] = []  # (品种, 可食部 g, 固定毛重)
    if big:
        v = big[0]
        # 大件最多占 60% 可食部，给骨架留出至少两种的余地。
        # 不设上限时，缩短了 days 的调用会让骨架分到 0 g。
        cap = target * 0.6 / v["edibleRatio"]
        unit = min(1000.0, mid(v["pieceG"]) / 4, cap)
        chosen.append((v, unit * v["edibleRatio"], unit))
    elif sh:
        chosen.append((sh[0], target / 3, None))
    if not bb:
        raise KeyError(f"{month} 月没有可得的骨架品种")

    used = sum(c[1] for c in chosen)
    chosen += [(v, (target - used) / len(bb), None) for v in bb]

    rows: list[dict[str, Any]] = []
    for v, edible, gross_fixed in chosen:
        gross = gross_fixed or math.ceil(edible / v["edibleRatio"] / 10) * 10
        rows.append(
            {
                "id": v["id"],
                "name": v["name"],
                "role": v["role"],
                "roleName": dd["roles"][v["role"]],
                "season": in_season(v, month),
                "share": round(edible / target, 3),
                "edibleG": round(edible),
                "grossG": round(gross),
                "pieces": piece_text(v, gross),
                "keepDays": shelf_days(v),
                "afterOpenDays": after_open(v),
                "roomDays": v["shelfLife"]["room"],
                "fridgeDays": v["shelfLife"]["fridge"],
                "pieceUnit": v["pieceUnit"],
                "pricePer500g": v["pricePer500g"],
                "costCNY": [
                    round(gross / 500 * v["pricePer500g"][0], 1),
                    round(gross / 500 * v["pricePer500g"][1], 1),
                ],
                "note": v.get("note", ""),
            }
        )

    # 食用窗口：先吃撑不住的，后吃耐放的。窗口是顺序建议，不是硬排期。
    order = sorted(rows, key=lambda r: r["keepDays"])
    cum = 0.0
    for r in order:
        start = min(days, 1 + round(cum))
        cum += r["share"] * days
        end = min(days, max(start, round(cum)))
        r["window"] = [start, end]
    rows.sort(key=lambda r: r["window"][0])

    total_gross = sum(r["grossG"] for r in rows)
    total_edible = sum(r["edibleG"] for r in rows)
    return {
        "month": month,
        "days": days,
        "dailyG": b["dailyG"],
        "targetEdibleG": target,
        "totalGrossG": total_gross,
        "totalEdibleG": total_edible,
        "jin": round(total_gross / 500, 1),
        "edibleRatio": round(total_edible / total_gross, 3),
        "seasonIndex": season_index(month),
        "costCNY": [
            round(sum(r["costCNY"][0] for r in rows), 1),
            round(sum(r["costCNY"][1] for r in rows), 1),
        ],
        "rows": rows,
    }


def pick(month, d=None):
    """按月给品种排序。三档权重固定，改权重等于改判断，需同步 references/fruit.md。"""
    dd = d or load()
    rows = []
    for v in dd["varieties"]:
        sc = season_score(v, month)
        if sc == 0:
            continue
        keep = min(1.0, v["shelfLife"]["room"] / 30)
        cheap = max(0.0, 1 - price_mid(v) / 40)
        rows.append(
            {
                "id": v["id"],
                "name": v["name"],
                "role": v["role"],
                "season": sc,
                "keep": round(keep, 3),
                "cheap": round(cheap, 3),
                "score": round(0.45 * sc + 0.25 * keep + 0.30 * cheap, 3),
                "pricePer500g": v["pricePer500g"],
                "keepDays": shelf_days(v),
                "note": v.get("note", ""),
            }
        )
    rows.sort(key=lambda r: (-r["score"], r["name"]))
    return {"month": month, "rows": rows}


def check():
    """字段闭合与量级合理性。返回错误列表，空即通过。"""
    d = load()
    errs = []
    b = basis(d)
    ing = query.load("ingredients.json")

    if d["dailyBasisG"] != ing["servingBasis"]["fruit_g"]:
        errs.append(
            f"dailyBasisG {d['dailyBasisG']} 与 ingredients.servingBasis.fruit_g "
            f"{ing['servingBasis']['fruit_g']} 不一致"
        )
    if not isinstance(b["weekDays"], int) or b["weekDays"] < 1:
        errs.append(f"weekDays={b['weekDays']!r} 不是正整数")

    vs = d["varieties"]
    ids = [v["id"] for v in vs]
    if len(set(ids)) != len(ids):
        errs.append("品种 id 重复")
    if not vs:
        errs.append("varieties 为空")
        return errs

    for v in vs:
        i = v["id"]
        if v["role"] not in d["roles"]:
            errs.append(f"{i}: role 非法 {v['role']!r}")
        if v["supply"] not in d["supply"]:
            errs.append(f"{i}: supply 非法 {v['supply']!r}")
        months = v["months"]
        if any(m not in range(1, 13) for m in months):
            errs.append(f"{i}: months 越界 {months}")
        elif len(set(months)) != len(months):
            errs.append(f"{i}: months 有重复")
        elif not months and v["supply"] != "yearRound":
            errs.append(f"{i}: 只有 yearRound 品种可以没有正季月份")
        shelf = v["shelfLife"]
        if set(shelf) != {"room", "fridge", "freezer"}:
            errs.append(f"{i}: shelfLife 应恰好含 room/fridge/freezer")
            continue
        if shelf["room"] is None:
            errs.append(f"{i}: room 为 null，买回来先放在室温")
        elif not isinstance(shelf["room"], int) or shelf["room"] < 1:
            errs.append(f"{i}: room={shelf['room']!r} 必须是正整数")
        elif not isinstance(shelf["fridge"], int) or shelf["fridge"] < shelf["room"]:
            errs.append(f"{i}: 冷藏 {shelf['fridge']} 短于室温 {shelf['room']}")
        if v.get("pieceUnit") not in d["pieceUnits"]:
            errs.append(f"{i}: pieceUnit {v.get('pieceUnit')!r} 不在 {d['pieceUnits']}")
        if not 0.3 <= v["edibleRatio"] <= 1.0:
            errs.append(f"{i}: 可食率 {v['edibleRatio']} 越界")
        if v["pieceG"][0] > v["pieceG"][1]:
            errs.append(f"{i}: pieceG 区间倒置")
        if v["pricePer500g"][0] > v["pricePer500g"][1]:
            errs.append(f"{i}: pricePer500g 区间倒置")
        if v["kcalPer100g"] <= 0:
            errs.append(f"{i}: 热量必须为正")

    for m in range(1, 13):
        pool = [v for v in vs if obtainable(v, m) and v["role"] == "backbone"]
        if not pool:
            errs.append(f"{m} 月没有可得的骨架品种，组合无解")
    if errs:
        return errs

    ratios = []
    for m in range(1, 13):
        w = compose(m, d=d)
        ratios.append(w["edibleRatio"])
        if not 1000 <= w["totalGrossG"] <= 3000:
            errs.append(f"{m} 月周毛重 {w['totalGrossG']} g 超出 1–3 kg 的合理区间")
        if w["targetEdibleG"] != b["weekG"]:
            errs.append(
                f"{m} 月可食部合计 {w['targetEdibleG']} 与周需求 {b['weekG']} 不符"
            )

    ratios.sort()
    median = ratios[len(ratios) // 2]
    if abs(median - PLAN_EDIBLE) > PLAN_EDIBLE_TOL:
        errs.append(
            f"12 个月加权可食率中位数 {median} 偏离 build_plan.FRUIT_EDIBLE "
            f"{PLAN_EDIBLE} 超过 {PLAN_EDIBLE_TOL}"
        )
    return errs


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


def _yuan(pair):
    return f"{pair[0]:g}–{pair[1]:g} 元"


def _factor(pair):
    return f"×{pair[0]:g}–×{pair[1]:g}"


def render_week(w):
    si = w["seasonIndex"]
    out = [
        (
            f"{w['month']} 月 · 一周水果：每日 {w['dailyG']} g 可食部 × {w['days']} 天 "
            f"= {w['targetEdibleG']} g"
        ),
        (
            f"按可食率折算毛重 {w['totalGrossG']} g ≈ {w['jin']} 斤；"
            f"品种斤价合计 {_yuan(w['costCNY'])}（只用于品种间比较，账单按 price.py 计）"
        ),
        (
            f"本月品类价格系数 {_factor(si['range'])}，"
            f"12 个月里第 {si['cheapRank']} 低（market.json 的 seasons.fruit）"
        ),
        "",
    ]
    cells = [
        (
            r["name"],
            f"{r['grossG']} g",
            r["pieces"],
            f"{r['keepDays']} 天",
            f"第 {r['window'][0]}–{r['window'][1]} 天",
            "正季" if r["season"] else "非正季",
        )
        for r in w["rows"]
    ]
    out += _table(
        ("品种", "毛重", "个数", "能撑", "食用窗口", "季节"),
        cells,
        right=(1, 2, 3, 4),
    )
    out += [""]
    for r in w["rows"]:
        tip = r["note"] or f"室温 {r['roomDays']} 天、冷藏 {r['fridgeDays']} 天"
        if r["afterOpenDays"]:
            tip += f"；切开后冷藏只有 {r['afterOpenDays']} 天"
        out.append(f"- {r['name']}：{tip}")
    stale = [r for r in w["rows"] if r["keepDays"] <= 7]
    if stale:
        out += [
            "",
            "最不经放的："
            + "、".join(r["name"] for r in stale)
            + "——从第 1 天开始吃，别留到最后两天。",
        ]
    return "\n".join(out)


def render_pick(p):
    out = [
        f"{p['month']} 月 · 品种排序（应季 45% / 耐放 25% / 价格 30%）",
        "",
    ]
    cells = [
        (
            r["name"],
            f"{r['score']:.2f}",
            f"{r['season']:.2f}",
            f"{r['keep']:.2f}",
            f"{r['cheap']:.2f}",
            _yuan(r["pricePer500g"]),
            r["note"],
        )
        for r in p["rows"]
    ]
    out += _table(
        ("品种", "得分", "应季", "耐放", "价格", "斤价", "备注"),
        cells,
        right=(1, 2, 3, 4, 5),
    )
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description="按月份给一周水果的买法与吃法")
    p.add_argument("--month", type=int, help="月份 1–12，缺省按当前月份")
    p.add_argument("--check", action="store_true", help="校验 fruit.json 是否闭合")
    p.add_argument("--json", action="store_true", help="打印 JSON")
    sub = p.add_subparsers(dest="cmd")

    w = sub.add_parser("week", help="本周买什么、各买多少、先吃哪个")
    w.add_argument("--month", type=int, help="月份 1–12")
    w.add_argument("--days", type=int, default=None, help="覆盖天数，默认 7")
    w.add_argument("--json", action="store_true", help="打印 JSON")

    k = sub.add_parser("pick", help="按月给品种排序")
    k.add_argument("--month", type=int, help="月份 1–12")
    k.add_argument("--json", action="store_true", help="打印 JSON")

    a = p.parse_args(argv)

    if a.check or not a.cmd:
        errs = check()
        if errs:
            print("fruit.json 未闭合：")
            for e in errs:
                print(f"  ✗ {e}")
            return 1
        d = load()
        b = basis(d)
        vs = d["varieties"]
        backbone = sum(1 for v in vs if v["role"] == "backbone")
        year_round = sum(1 for v in vs if v["supply"] == "yearRound")
        print(f"✓ {len(vs)} 个品种，骨架 {backbone} 项、常年可得 {year_round} 项")
        print(
            f"✓ 每日 {b['dailyG']} g × {b['weekDays']} 天 = {b['weekG']} g 可食部，"
            f"与 ingredients.servingBasis.fruit_g 一致"
        )
        print("✓ 12 个月都有可行组合，周毛重与加权可食率在合理区间")
        return 0

    try:
        month = a.month or now_month()
        if not 1 <= month <= 12:
            print(f"月份 {month} 不在 1–12")
            return 1
        if a.cmd == "week":
            res = compose(month, a.days)
            print(
                json.dumps(res, ensure_ascii=False, indent=1)
                if a.json
                else render_week(res)
            )
        else:
            res = pick(month)
            print(
                json.dumps(res, ensure_ascii=False, indent=1)
                if a.json
                else render_pick(res)
            )
    except ValueError as e:
        print(f"参数不对：{e}")
        return 2
    except KeyError as e:
        print(f"参数不对：{e.args[0]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
