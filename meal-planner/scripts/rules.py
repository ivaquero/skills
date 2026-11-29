"""量化方法与换算的唯一实现。

references/ 只留判断；凡是要算出数字的东西都在这里——换算常数、餐盘模型、盐钠预算、
半成品的钠账、单位与温度。`gen.py` 与 `build_plan.py` 共用这一套公式，
避免同一个 565 或 8.84 在三个地方各写一遍。

    python scripts/rules.py

直接运行会打印全部派生数值，相当于一份「原来的表」。纯函数不读文件；
只有需要原始数据的（`sodium_rank`、`asian_dependency`）在调用时才加载 JSON。
"""

import json
import math
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
# 本文件在 scripts/ 里，JSON 在包内的 data/ 里，脚本与数据分开放
DATA = HERE.parent / "data"

# ---------------------------------------------------------------- 换算常数
# 1 g 盐 = 400 mg 钠。NaCl 中钠质量分数 39.3%，取整到 400 便于心算
SALT_TO_SODIUM = 400
# 食用油 9 kcal/ml 的常用近似值，用于按体积估算用油
OIL_KCAL_PER_ML = 8.84
OIL_FAT_PER_ML = 0.92
# 包装背面的「能量」单位是 kJ
KJ_PER_KCAL = 4.184
# 风扇烤箱靠强制对流，同设定温度下热流更高，需降 20 ℃
CONVECTION_DELTA_C = 20

# ---------------------------------------------------------------- 盐的预算
DAILY_SALT_G = 5  # WHO 上限，克/天
DISH_SALT_G = 1.0  # 常规每道菜的额度
DISH_SALT_G_HEAVY = 1.2  # 全天唯一一次「重味」可以用到这个数
SALT_SPOON_G = 2.0  # 2 g 平勺，一平勺 = 2 g 盐

# ---------------------------------------------------------------- 餐盘模型
# 一餐的标准配置：蛋白 125 g、蔬菜 200 g、生米 70 g、油 10 ml
PLATE = (
    ("chicken-breast", 125, "蛋白"),
    ("broccoli", 200, "蔬菜"),
    ("rice", 70, "主食（生米）"),
)
PLATE_OIL_ML = 10

# 一道菜算「主菜」的蛋白下限：100 g 生蛋白约含 20 g 蛋白
MAIN_DISH_PROTEIN_G = 20.0


def _r(x):
    """四舍五入到整数。Python 的 round() 是银行家舍入，66.5 会变成 66。"""
    return math.floor(abs(x) + 0.5) * (1 if x >= 0 else -1)


def salt_to_sodium(salt_g):
    """食盐克数 → 钠毫克数。"""
    return salt_g * SALT_TO_SODIUM


def sodium_to_salt(mg):
    """钠毫克数 → 食盐克数。"""
    return mg / SALT_TO_SODIUM


def kj_to_kcal(kj):
    """包装标示的 kJ → kcal。"""
    return kj / KJ_PER_KCAL


def kcal_of(grams, per_100g):
    """按克重与每 100 g 热量算单份热量。"""
    return grams * per_100g / 100


def oil_kcal(ml):
    """用油体积 → 热量。5 ml 约 44 kcal，这是最容易估漏的一项。"""
    return ml * OIL_KCAL_PER_ML


def estimate(items, kcal_by_id, oil_ml=0):
    """把若干样东西加成一餐。items 是 [(食材 id, 克数), ...]，油另计。

    rules.meal_anchor() 用它算总量，逐项拆分只是为了说明「热量从哪来」。
    """
    total = sum(kcal_of(g, kcal_by_id[i]) for i, g in items)
    return round(total + oil_kcal(oil_ml))


def meal_anchor(kcal_by_id):
    """餐盘模型配出的一餐热量。

    kcal_by_id: {食材 id: 每 100 g 热量}，由调用方提供——gen.py 用内存里的表，
    build_plan.py 用 ingredients.json，两边算的是同一个数。
    """
    parts = []
    total = 0.0
    for iid, grams, role in PLATE:
        k = kcal_of(grams, kcal_by_id[iid])
        total += k
        parts.append({"id": iid, "role": role, "grams": grams, "kcal": round(k)})
    oil = oil_kcal(PLATE_OIL_ML)
    total += oil
    return {
        "kcal": round(total),
        "parts": parts,
        "oilMl": PLATE_OIL_ML,
        "oilKcal": round(oil),
    }


def knobs(kcal_by_id):
    """三个调量旋钮：改什么、动多少 kcal。

    结论是「优先减油、加主食」——油的能量密度是米饭的 2.5 倍，
    同样砍 100 kcal，减油对饱腹感的影响远小于减饭。
    """
    rice_10g = kcal_of(10, kcal_by_id["rice"])
    chicken_50g = kcal_of(50, kcal_by_id["chicken-breast"])
    return [
        {"action": "主食 +10 g 生米", "deltaKcal": _r(rice_10g)},
        {"action": "油 −10 ml", "deltaKcal": -_r(oil_kcal(10))},
        {"action": "蛋白 150 g → 100 g（鸡胸）", "deltaKcal": -_r(chicken_50g)},
    ]


def purchase_of(recipe_ids, recipes, ingredients, baseline=None):
    """把几道菜的配料聚合成采购行：需求克数 → 包装单元数。

    采购按「盒 / 把 / 颗」计数，不按克；克只用于下锅对量。份数取每道菜的
    `nutrition.servings`——一道做三份的菜就按三份买料。调料算常备，不进采购。

    同一味料先求和再取整，不逐菜取整：两份菜各要 120 g 鸡胸、各按 250 g 一盒算，
    逐菜取整会买成两盒，合起来其实一盒够。这是「先算总需求，再算几包」的理由。

    `baseline` 是每周固定周转（`ingredients.weeklyBaseline.items`）。日常菜单当天
    随机生成，逐周菜谱只是练习集，撑不起一周的采购——所以采购分两层，基线不随
    抽到哪些菜变动。合并规则是**取较大值而非相加**：基线说叶菜 2 把、本周菜谱要
    4 把，买 4 把就够，4 + 2 = 6 把只会烂在冰箱里。只在基线里的项 `needG` 记
    `null` 而不是 0——0 会被读成「这周不需要」。

    `recipe_ids` 里有不存在的菜就抛 KeyError，不静默跳过——静默跳过会让采购单
    少一行，而少一行在成品里看不出来。
    """
    rec = {r["id"]: r for r in recipes["items"]}
    item = {i["id"]: i for i in ingredients["items"]}
    pantry = {p["id"] for p in ingredients["pantry"]}

    missing = [rid for rid in recipe_ids if rid not in rec]
    if missing:
        raise KeyError(f"菜谱库里没有 {'、'.join(missing)}")

    base = {}
    for b in baseline or []:
        iid = b["item"]
        if iid not in item:
            raise KeyError(f"每周基线里的 {iid} 不在 ingredients.items 里")
        if not isinstance(b["units"], int) or b["units"] < 1:
            raise KeyError(
                f"每周基线 {iid} 的 units 必须是正整数，现在是 {b['units']!r}"
            )
        base[iid] = b

    need: dict[str, float] = {}
    for rid in recipe_ids:
        r = rec[rid]
        servings = r["nutrition"]["servings"]
        for it in r["ingredients"]:
            if it["id"] in pantry or it["id"] not in item:
                continue
            need[it["id"]] = need.get(it["id"], 0) + it["g"] * servings

    rows = []
    for iid, grams in sorted(need.items(), key=lambda kv: (-kv[1], kv[0])):
        pack = item[iid]["pack"]
        mid = sum(pack["netG"]) / 2
        row = {
            "item": iid,
            "needG": _r(grams),
            "units": max(1, math.ceil(grams / mid)),
            "packUnit": pack["unit"],
            "packNetG": pack["netG"],
        }
        if iid in base:
            row["units"] = max(row["units"], base[iid]["units"])
            row["baselineUnits"] = base[iid]["units"]
        rows.append(row)

    for iid, b in base.items():
        if iid in need:
            continue
        pack = item[iid]["pack"]
        rows.append(
            {
                "item": iid,
                "needG": None,
                "units": b["units"],
                "packUnit": pack["unit"],
                "packNetG": pack["netG"],
                "baselineUnits": b["units"],
                "note": b.get("note") or "每周固定周转",
            }
        )
    return rows


def salt_budget():
    """一天的盐预算如何分摊到餐与菜。"""
    day_mg = salt_to_sodium(DAILY_SALT_G)
    return {
        "dailyG": DAILY_SALT_G,
        "dailyMg": round(day_mg),
        "dishG": DISH_SALT_G,
        "dishMg": round(salt_to_sodium(DISH_SALT_G)),
        "heavyDishG": DISH_SALT_G_HEAVY,
        "heavyDishMg": round(salt_to_sodium(DISH_SALT_G_HEAVY)),
        "spoonG": SALT_SPOON_G,
        "spoonNote": f"2 g 平勺，每道菜半勺（{DISH_SALT_G} g）",
    }


def pizza_account(grams=300, na_per_100g=(500, 700)):
    """一张冷冻披萨的钠账，以及切半之后落在哪。

    8 寸整张约 300 g，钠 500–700 mg/100 g —— 整张就是一天的全部额度。
    """
    lo, hi = na_per_100g
    total = (grams * lo / 100, grams * hi / 100)
    return {
        "grams": grams,
        "sodiumMg": [round(total[0]), round(total[1])],
        "saltG": [
            round(sodium_to_salt(total[0]), 1),
            round(sodium_to_salt(total[1]), 1),
        ],
        "halfSodiumMg": [round(total[0] / 2), round(total[1] / 2)],
        "shareOfDailyLimit": [
            round(total[0] / salt_to_sodium(DAILY_SALT_G) * 100),
            round(total[1] / salt_to_sodium(DAILY_SALT_G) * 100),
        ],
    }


def oven_setting(celsius, fan=True):
    """风扇烤箱的设定温度。英国与欧洲大陆的租房烤箱默认 fan，北美多为上下火。"""
    return celsius - CONVECTION_DELTA_C if fan else celsius


def oven_table():
    """上下火 / 风扇 / 华氏刻度盘三者对照，直接读 overseas.json。

    华氏取刻度盘整数档（325 / 375 / 400 / 425），与 ℃ 的精确换算差 ±4 ℉，按档位设即可。
    """
    return _load("overseas.json")["oven"]["temperatures"]


# ---------------------------------------------------------------- 需要原始数据的统计
def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def sodium_rank():
    """按钠密度（mg/100 g）排序。与「单次用量」口径的结论不同：
    鸡精是生抽的三倍多，因为鸡精一次只用 3 g。
    """
    items = _load("sodium.json")["items"]
    return sorted(items, key=lambda x: -x["sodiumMgPer100g"][1])


def asian_dependency():
    """三类对照里各自有多少项必须去亚超、有多少项要弃用。"""
    ov = _load("overseas.json")
    out = []
    for key, label, drop in (
        ("ingredients", "食材", 0),
        ("seasonings", "调料", sum(1 for s in ov["seasonings"] if s["role"] == "drop")),
        ("semiProducts", "半成品", 0),
    ):
        rows = ov[key]
        out.append(
            {
                "layer": label,
                "total": len(rows),
                "asianStore": sum(1 for r in rows if r["asianStore"]),
                "dropped": drop,
            }
        )
    return out


# ---------------------------------------------------------------- 报告
def report():
    ing = _load("ingredients.json")
    kcal = {i["id"]: i["nutrition"]["kcalPer100g"] for i in ing["items"]}
    kcal |= {
        p["id"]: p["nutrition"]["kcalPer100g"] for p in ing["pantry"] if p["edible"]
    }

    a = meal_anchor(kcal)
    print(
        f"一餐基准 {a['kcal']} kcal —— "
        + " + ".join(f"{p['role']} {p['grams']} g（{p['kcal']}）" for p in a["parts"])
        + f" + 油 {a['oilMl']} ml（{a['oilKcal']}）"
    )
    print(
        "三个旋钮："
        + "，".join(f"{k['action']} {k['deltaKcal']:+d}" for k in knobs(kcal))
    )

    b = salt_budget()
    print(
        f"盐预算：每天 {b['dailyG']} g（{b['dailyMg']} mg），"
        f"常规每道菜 {b['dishG']} g，重味 {b['heavyDishG']} g（{b['heavyDishMg']} mg）"
    )

    p = pizza_account()
    print(
        f"披萨钠账：{p['grams']} g 整张 {p['sodiumMg'][0]}–{p['sodiumMg'][1]} mg 钠"
        f"（{p['saltG'][0]}–{p['saltG'][1]} g 盐，日上限的 {p['shareOfDailyLimit'][0]}–{p['shareOfDailyLimit'][1]}%），"
        f"切半后 {p['halfSodiumMg'][0]}–{p['halfSodiumMg'][1]} mg"
    )

    for row in asian_dependency():
        print(
            f"亚超依赖 · {row['layer']}：{row['asianStore']}/{row['total']}"
            + (f"，弃用 {row['dropped']} 项" if row["dropped"] else "，不弃用任何一项")
        )

    top = sodium_rank()
    print(
        "钠密度（mg/100 g）："
        + " > ".join(f"{x['name']} {x['sodiumMgPer100g'][1]}" for x in top[:4])
    )

    print(
        f"温度：200 ℃ 上下火在风扇烤箱上设 {oven_setting(200)} ℃；对照 "
        + "；".join(
            f"{r['use']} {r['conventionalC']}/{r['fanC']} ℃（{r['fahrenheit']} ℉）"
            for r in oven_table()
        )
    )


if __name__ == "__main__":
    report()
