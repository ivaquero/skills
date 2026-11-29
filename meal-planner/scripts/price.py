"""把基准价乘成「这一包今天多少钱」，并说明钱花在哪。

    python scripts/price.py quote --item leafy-greens --month 12 --weather coldwave
    python scripts/price.py basket --week 3 --month 7 --location tier2
    python scripts/price.py basket --dishes 煎鸡胸,焯西兰花,拍黄瓜,米饭 --month 7
    python scripts/price.py rank --month 7 --weather heat
    python scripts/price.py --check

地点、季节、天气三个系数全从 `data/market.json` 读，本文件不写任何价格或比例常数——
与 `rules.py` 的分工一致：换算式在脚本，数字在 JSON。价格只用于排序与预算区间，
不是报价：同一把叶菜上下界能差三倍，回答「多少钱」没有意义，回答「这周该换什么」才有。

`basket` 有两条入口：`--week` 读 `plan.json` 的周采购表，`--dishes` 现算。
两条都走 `rules.purchase_of()`，所以「刚组出来的这一餐要买几盒」与「这周买几盒」
是同一套取整规则，不会各算一套。
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from typing import Any

import query
import rules


def load():
    """读 market.json。导入本模块不产生副作用，只在调用时读盘。"""
    return query.load("market.json")


def current_month():
    """当月（本地时区）。先取带时区的 now 再转本地——裸 today() 过不了 lint。"""
    return datetime.datetime.now(tz=datetime.UTC).astimezone().month


def indexes(market=None, ingredients=None):
    """三张索引：系数表、价格表、采购表。后两张按 id 对齐，check() 负责验证对齐。"""
    m = market or load()
    priced = {r["id"]: r for r in m["items"]}
    ing = ingredients or query.load("ingredients.json")
    return m, priced, {i["id"]: i for i in ing["items"]}


def mid(pair):
    """区间中点。用于排序与「大概多少钱」，给用户仍要带区间。"""
    return (pair[0] + pair[1]) / 2


def scaled(base, factors):
    """区间连乘：下界乘下界、上界乘上界。

    得到的是「各项都对你不利」与「各项都对你有利」两个角，不是统计置信区间。
    系数之间不独立（暴雨常伴高温），按置信区间解释会低估真实波动。
    """
    lo, hi = base
    for f in factors:
        lo *= f[0]
        hi *= f[1]
    return [lo, hi]


def weather_factor(m, kind, cls):
    """天气事件对某一品类的系数。不报天气就是 1.0——不猜。"""
    if not kind:
        return [1.0, 1.0]
    for w in m["weather"]:
        if w["id"] == kind:
            return w["factor"][cls]
    raise KeyError(
        f"没有这种天气：{kind}（可选 {' / '.join(w['id'] for w in m['weather'])}）"
    )


def weather_name(m, kind):
    """天气事件的中文名，用来打表；未报天气返回 None。"""
    return next((w["name"] for w in m["weather"] if w["id"] == kind), None)


def quote(item_id, month=None, channel=None, location="tier1", weather=None):
    """单品的折算价：基准 × 渠道 × 地区 × 季节 × 天气，再摊损耗。

    `channel` 缺省取该品项在采购表里的 `source`——那是「按分工该去哪家买」，
    不是「哪家最便宜」。要横向比渠道才显式传。
    """
    m, priced, ing = indexes()
    if item_id not in priced:
        raise KeyError(f"价格表里没有 {item_id}（可用 id 见 data/ingredients.json）")
    row = priced[item_id]
    item = ing[item_id]
    cls = row["class"]
    month = month or current_month()
    channel = channel or item["source"]
    net = item["pack"]["netG"]

    factors = {
        "channel": m["channels"][channel]["factor"],
        "location": m["locations"][location]["factor"],
        "season": m["seasons"][cls][month - 1],
        "weather": weather_factor(m, weather, cls),
    }
    waste = m["waste"][cls]
    price = scaled(row["price"], list(factors.values()))
    # 损耗与价格同乘：买回来烂掉的那部分也要摊到吃到的每 100 g 上
    eff = [price[0] / (1 - waste[0]), price[1] / (1 - waste[1])]
    m_price = (
        mid(row["price"])
        * mid(factors["channel"])
        * mid(factors["location"])
        * mid(factors["season"])
        * mid(factors["weather"])
    )
    return {
        "id": item_id,
        "name": item["name"],
        "class": cls,
        "classLabel": m["classes"][cls],
        "month": month,
        "pack": f"{item['pack']['unit']} {net[0]}–{net[1]} g",
        "channel": channel,
        "channelName": m["channels"][channel]["name"],
        "location": location,
        "locationName": m["locations"][location]["name"],
        "weather": weather,
        "weatherName": weather_name(m, weather),
        "base": row["price"],
        "factor": factors,
        "price": [round(x, 1) for x in price],
        "waste": waste,
        "effective": [round(x, 1) for x in eff],
        "midPrice": round(m_price, 1),
        "midEffective": round(m_price / (1 - mid(waste)), 1),
        "per100g": round(eff[0] / mid(net) * 100, 1),
        "exposure": round(mid(factors["season"]) * mid(factors["weather"]), 2),
    }


def basket(
    week=1, month=None, channel=None, location="tier1", weather=None, dishes=None
):
    """一份采购表的总额：`--week` 读周表，`--dishes` 从菜谱现算。

    units 是包装单元数，而单价本身就是单包价，所以小计就是单价 × 包数。
    「现算」那条不含每日水果——水果不属于任何一道菜，另由 `fruit.py` 给。
    """
    if dishes:
        crops = rules.purchase_of(
            dishes, query.load("recipes.json"), query.load("ingredients.json")
        )
        label = f"自选 {len(dishes)} 道菜"
    else:
        weeks = query.load("plan.json")["weeks"]
        w = next((x for x in weeks if x["week"] == week), None)
        if w is None:
            raise SystemExit(f"plan.json 里没有第 {week} 周（共 {len(weeks)} 周）")
        crops = w["purchase"] or []
        label = f"第 {week} 周"
    rows: list[dict[str, Any]] = []
    for p in crops:
        q = quote(
            p["item"], month=month, channel=channel, location=location, weather=weather
        )
        units = p["units"]
        rows.append(
            {
                **q,
                "units": units,
                "baselineUnits": p.get("baselineUnits"),
                "fromRecipes": p.get("needG") is not None,
                "note": p.get("note", ""),
                "subtotal": [
                    round(q["price"][0] * units, 1),
                    round(q["price"][1] * units, 1),
                ],
                "subtotalEffective": [
                    round(q["effective"][0] * units, 1),
                    round(q["effective"][1] * units, 1),
                ],
                "subtotalMid": round(q["midPrice"] * units, 1),
            }
        )
    by_channel = {}
    for r in rows:
        c = by_channel.setdefault(
            r["channel"], {"name": r["channelName"], "units": 0, "subtotal": [0.0, 0.0]}
        )
        c["units"] += r["units"]
        c["subtotal"][0] += r["subtotal"][0]
        c["subtotal"][1] += r["subtotal"][1]
    fixed = [r for r in rows if r.get("baselineUnits")]
    return {
        "week": None if dishes else week,
        "label": label,
        "dishes": dishes or [],
        "month": month or current_month(),
        "location": location,
        "locationName": rows[0]["locationName"] if rows else location,
        "weather": weather,
        "weatherName": weather_name(indexes()[0], weather),
        "rows": rows,
        "total": [
            round(sum(r["subtotal"][0] for r in rows), 1),
            round(sum(r["subtotal"][1] for r in rows), 1),
        ],
        "effective": [
            round(sum(r["subtotalEffective"][0] for r in rows), 1),
            round(sum(r["subtotalEffective"][1] for r in rows), 1),
        ],
        "mid": round(sum(r["subtotalMid"] for r in rows), 1),
        "byChannel": by_channel,
        "baseline": {
            "items": len(fixed),
            "units": sum(min(r["units"], r["baselineUnits"]) for r in fixed),
            "mid": round(
                sum(r["midPrice"] * min(r["units"], r["baselineUnits"]) for r in fixed),
                1,
            ),
        },
        "items": len(rows),
        "units": sum(r["units"] for r in rows),
    }


def advice(factor_mid):
    """一个品类该换、该囤还是照常。

    分界取 1.25 与 0.95：涨幅超过四分之一才值得动菜单结构，
    跌幅不到 5% 不值得为它多买一份占冰箱。
    """
    if factor_mid >= 1.25:
        return "换"
    if factor_mid <= 0.95:
        return "囤"
    return "照常"


def rank(month=None, location="tier1", weather=None):
    """按「季节 × 天气」的涨幅排品类：谁该换、谁该囤。

    地区不进排序——它对所有品类是同一个乘数，改不了相对次序。
    """
    m, _, _ = indexes()
    month = month or current_month()
    rows: list[dict[str, Any]] = []
    for cls, label in m["classes"].items():
        season = m["seasons"][cls][month - 1]
        wx = weather_factor(m, weather, cls)
        f = [season[0] * wx[0], season[1] * wx[1]]
        rows.append(
            {
                "class": cls,
                "label": label,
                "factor": [round(f[0], 2), round(f[1], 2)],
                "mid": round(mid(f), 2),
                "waste": m["waste"][cls],
                "representatives": [r["id"] for r in m["items"] if r["class"] == cls][
                    :3
                ],
                "advice": advice(mid(f)),
            }
        )
    rows.sort(key=lambda r: r["mid"], reverse=True)
    return {
        "month": month,
        "weather": weather,
        "weatherName": weather_name(m, weather),
        "rows": rows,
    }


# ---------------------------------------------------------------- 输出
def _money(pair):
    return f"¥{pair[0]:.1f} – {pair[1]:.1f}"


def _factor(pair):
    return f"×{pair[0]:.2f} – {pair[1]:.2f}"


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


def render_quote(q):
    rows = [
        ("基准（一线 · 渠道中立）", _money(q["base"])),
        (f"渠道 {q['channelName']}", _factor(q["factor"]["channel"])),
        (f"地区 {q['locationName']}", _factor(q["factor"]["location"])),
        (f"季节 {q['month']} 月 · {q['classLabel']}", _factor(q["factor"]["season"])),
        (f"天气 {q['weatherName'] or '未报'}", _factor(q["factor"]["weather"])),
        ("折后单包价", _money(q["price"])),
        (f"摊掉 {q['waste'][0]:.0%}–{q['waste'][1]:.0%} 损耗", _money(q["effective"])),
        ("中位（各项取中点）", f"¥{q['midPrice']:.1f}，到口 ¥{q['midEffective']:.1f}"),
        ("折每 100 g（下限）", f"¥{q['per100g']:.1f}"),
    ]
    w = max(query.width(k) for k, _ in rows)
    out = [f"{q['name']} · {q['pack']}"]
    out += [f"  {query.pad(k, w)}  {v}" for k, v in rows]
    out.append(
        f"  季节 + 天气合计 {(q['exposure'] - 1) * 100:+.0f}%（正数是贵了，跟「常年平价」比）"
    )
    return "\n".join(out)


def render_basket(b):
    head = ["品名", "件", "单包价", "小计", "到口小计"]
    cells = [
        [
            r["name"]
            + ("（固定）" if r.get("baselineUnits") and not r["fromRecipes"] else ""),
            str(r["units"]),
            _money(r["price"]),
            _money(r["subtotal"]),
            _money(r["subtotalEffective"]),
        ]
        for r in b["rows"]
    ]
    out = [
        f"{b['label']}采购 · {b['month']} 月 · {b['locationName']} · 天气 {b['weatherName'] or '未报'}",
        "",
    ]
    out += _table(head, cells, right=(1, 2, 3, 4))
    out.append("")
    out.append(
        f"合计 {b['units']} 件 / {b['items']} 个品项：{_money(b['total'])}，中位 ¥{b['mid']:.1f}"
    )
    out.append(
        f"摊掉损耗后的到口成本：{_money(b['effective'])}（差额就是买多烂掉的那部分）"
    )
    if b["baseline"]["units"]:
        out.append(
            f"其中固定周转 {b['baseline']['units']} 件 / {b['baseline']['items']} 个品项"
            f"（每周都买，与当天菜单无关）：中位 ¥{b['baseline']['mid']:.1f}"
        )
    out += [
        f"  {v['name']}：{v['units']} 件，{_money(v['subtotal'])}"
        for v in b["byChannel"].values()
    ]
    if b["dishes"]:
        out += [
            "",
            "不含每日水果：它不属于任何一道菜，另跑 python scripts/fruit.py week 看买哪几种。",
        ]
    return "\n".join(out)


def render_rank(r):
    head = ["品类", "季节×天气", "损耗", "判断", "代表品项"]
    cells = [
        [
            row["label"],
            _factor(row["factor"]),
            f"{row['waste'][0]:.0%}–{row['waste'][1]:.0%}",
            row["advice"],
            "、".join(row["representatives"]),
        ]
        for row in r["rows"]
    ]
    out = [f"{r['month']} 月 · 天气 {r['weatherName'] or '未报'}：按涨幅排品类", ""]
    out += _table(head, cells, right=(1, 2, 3))
    out.append("")
    out.append(
        "换 = 涨幅超过 1.25，改用同类耐储品；囤 = 跌价，多买一份分装；照常 = 不动菜单。"
    )
    return "\n".join(out)


# ---------------------------------------------------------------- 自检
def check():
    """校验 market.json 与采购表闭合。返回错误列表，空列表即通过。

    JSON 是 gen.py 的产物，这里防的是两种情况：手改了 JSON 没同步 gen.py，
    以及 gen.py 改了但没重跑。两条都会让 quote 静默算错而不是报错。
    """
    m, priced, ing = indexes()
    classes = set(m["classes"])
    used = {r["class"] for r in m["items"]}
    sources = set(query.load("ingredients.json")["sources"])

    errs = []
    if set(ing) - set(priced):
        errs.append(f"价格表缺少：{sorted(set(ing) - set(priced))}")
    if set(priced) - set(ing):
        errs.append(f"价格表多出：{sorted(set(priced) - set(ing))}")
    if used - classes:
        errs.append(f"items 用了未定义的品类：{sorted(used - classes)}")
    if classes - used:
        errs.append(f"品类 {sorted(classes - used)} 没有任何品项")
    if set(m["channels"]) != sources:
        errs.append(
            f"channels 与三家渠道不一致：{sorted(set(m['channels']) ^ sources)}"
        )

    errs += [
        f"{n} 的品类与 classes 不一致"
        for n in ("seasons", "waste")
        if set(m[n]) != classes
    ]
    errs += [
        f"seasons.{cls} 需要 12 个月，实际 {len(ms)}"
        for cls, ms in m["seasons"].items()
        if len(ms) != 12
    ]
    errs += [
        f"seasons.{cls} {k} 月区间不合法：{p}"
        for cls, ms in m["seasons"].items()
        for k, p in enumerate(ms, 1)
        if not 0 < p[0] <= p[1]
    ]
    errs += [
        f"{n}.{key} 系数区间不合法：{v['factor']}"
        for n in ("channels", "locations")
        for key, v in m[n].items()
        if not 0 < v["factor"][0] <= v["factor"][1]
    ]
    errs += [
        f"weather.{w['id']} 的品类不全"
        for w in m["weather"]
        if set(w["factor"]) != classes
    ]
    errs += [
        f"weather.{w['id']} 的半衰期必须为正"
        for w in m["weather"]
        if w["halfLifeDays"] <= 0
    ]
    errs += [
        f"waste.{cls} 不合法：{p}"
        for cls, p in m["waste"].items()
        if not 0 <= p[0] <= p[1] < 1
    ]
    errs += [
        f"items.{r['id']} 价格区间不合法：{r['price']}"
        for r in m["items"]
        if not 0 < r["price"][0] <= r["price"][1]
    ]
    return errs


def main(argv=None):
    p = argparse.ArgumentParser(description="按地点、季节与天气折算鲜食价格")
    p.add_argument(
        "--check", action="store_true", help="校验 market.json 与采购表是否闭合"
    )
    sub = p.add_subparsers(dest="cmd")

    def common(sp):
        sp.add_argument(
            "--month",
            type=int,
            default=0,
            choices=range(13),
            help="自然月 1–12，默认当月",
        )
        sp.add_argument(
            "--location",
            default="tier1",
            choices=("tier1", "tier2", "origin"),
            help="地区档，默认 tier1",
        )
        sp.add_argument("--weather", help="天气事件：heat / rainstorm / coldwave")
        sp.add_argument("--json", action="store_true", help="打印 JSON")

    q = sub.add_parser("quote", help="单品的折算价")
    q.add_argument("--item", required=True, help="食材 id，见 data/ingredients.json")
    q.add_argument("--channel", help="渠道，默认取该品项的 source")
    common(q)

    b = sub.add_parser("basket", help="某一周或某几道菜的采购总额")
    b.add_argument("--week", type=int, default=1, help="第几周，默认 1")
    b.add_argument(
        "--dishes", help="按菜谱现算：菜名或 id，逗号分隔（与 --week 二选一）"
    )
    b.add_argument("--channel", help="强制渠道")
    common(b)

    r = sub.add_parser("rank", help="按季节与天气排品类，给换 / 囤的判断")
    common(r)

    a = p.parse_args(argv)

    if a.check or not a.cmd:
        errs = check()
        if errs:
            print("价格表未闭合：")
            for e in errs:
                print(f"  ✗ {e}")
            return 1
        m, priced, _ = indexes()
        lo = min(r["price"][0] for r in priced.values())
        hi = max(r["price"][1] for r in priced.values())
        print(
            f"✓ {len(priced)} 项价格齐全，{len(m['classes'])} 个品类的季节 / 天气 / 损耗系数闭合"
        )
        print(f"✓ 单包价区间 {_money([lo, hi])}（一线、渠道中立）")
        return 0

    try:
        if a.cmd == "quote":
            res = quote(
                a.item,
                month=a.month or None,
                channel=a.channel,
                location=a.location,
                weather=a.weather,
            )
            print(
                json.dumps(res, ensure_ascii=False, indent=1)
                if a.json
                else render_quote(res)
            )
        elif a.cmd == "basket":
            res = basket(
                a.week,
                month=a.month or None,
                channel=a.channel,
                location=a.location,
                weather=a.weather,
                dishes=query.resolve(a.dishes.split(","), "recipe")
                if a.dishes
                else None,
            )
            print(
                json.dumps(res, ensure_ascii=False, indent=1)
                if a.json
                else render_basket(res)
            )
        else:
            res = rank(month=a.month or None, location=a.location, weather=a.weather)
            print(
                json.dumps(res, ensure_ascii=False, indent=1)
                if a.json
                else render_rank(res)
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
