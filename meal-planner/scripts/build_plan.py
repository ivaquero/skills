"""按 references/ 里的量化标准，从 data/ 的 JSON 生成训练计划。

    python scripts/build_plan.py
    python scripts/build_plan.py --check    # 只比对，不写盘

输入：ingredients.json（包装、餐数、每 100 g 营养）、recipes.json（每份营养与角色）
输出：plan.json

计划不手写周表：周数、每周菜谱、采购量、营养合计全部由规则 + 数据算出来。
规则常量都标了来源；改规则改这里，改菜改 gen.py。
"""

import argparse
import json
import math
import pathlib
import sys
from typing import Any, TypedDict

import rules

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE.parent / "data"

ing = json.loads((DATA / "ingredients.json").read_text(encoding="utf-8"))
rec = json.loads((DATA / "recipes.json").read_text(encoding="utf-8"))

# ---------------------------------------------------------------- 规则常量
# 来源：references/constraints.md 餐盘模型与热量锚点、references/seasoning.md 盐预算、
# references/semi.md 半成品时点
KCAL_PER_MEAL = ing["servingBasis"]["kcalPerMealExample"]  # 565
PROTEIN_PER_MEAL_G = ing["servingBasis"]["protein_g"]  # [100, 150] 生重
SALT_PER_DAY_G = ing["servingBasis"]["salt_g_perDay"]  # 5
SODIUM_PER_DAY_MG = rules.salt_to_sodium(SALT_PER_DAY_G)  # 2000
# 一餐两到三道菜分摊全天钠预算 → 单菜上限 800 mg（≈ 2 g 盐）
SODIUM_MAX_PER_DISH_MG = 800
# 100 g 生蛋白 ≈ 20 g 蛋白，故 20 g 是一道菜算「主菜」的下限
PROTEIN_MIN_PER_DISH_G = 20
# 单人一周能反复练的菜数上限：再多就变成赶进度，练不出手感
MAX_RECIPES_PER_WEEK = 7
# 主菜蛋白不足（每份 < 20 g）的条目上限。这是棘轮，只许降不许升：
# 现阶段 12 道，集中在鸡蛋与半成品主题——这两类本来就难到 20 g。
# 新加这类菜时要么把它补到 20 g 以上，要么改大这个数并写明为什么，
# 否则「已知」会慢慢变成「默认」，阈值就白设了。
WEAK_MAIN_MAX = 12
# 半成品第 7 周起引入（references/semi.md）
SEMI_FROM_WEEK = 7

GROUP_LABEL = {
    "egg": "鸡蛋",
    "poultry": "禽肉",
    "red-meat": "红肉",
    "fish": "鱼与水产",
    "vegetable": "蔬菜",
    "staple": "主食",
    "semi-B": "装配类",
    "semi-C": "拆包类",
    "semi-A": "即热类",
}


# ---------------------------------------------------------------- 训练块
class Block(TypedDict):
    """一个训练块：同组菜谱集中练，一组技能、一条验收、若干故障诊断。"""

    theme: str
    groups: list[str]
    skills: list[str]
    acceptance: str
    diagnostics: list[tuple[str, str, str]]


BLOCKS: list[Block] = [
    {
        "theme": "鸡蛋",
        "groups": ["egg"],
        "skills": ["熟度控制"],
        "acceptance": "连续 3 天做出流动蛋黄，且剥壳完整不破",
        "diagnostics": [
            ("蛋粘锅", "锅不够热 / 涂层已损", "冷锅冷油下蛋，或换锅"),
            ("溏心变全熟", "蛋从冰箱直接下锅", "先回温 10 分钟，或减 30 秒"),
            ("蛋黄发绿边", "煮过头，铁硫反应", "缩短 1 分钟，冰水必须够冷"),
            ("番茄炒蛋出水多", "番茄没炒透就下蛋", "番茄单独炒 5 分钟到出沙"),
        ],
    },
    {
        "theme": "禽肉",
        "groups": ["poultry"],
        "skills": ["干表面下锅", "静置回汁", "中心温度"],
        "acceptance": "鸡胸切开无粉色、断面有汁水、能整块拿起不散",
        "diagnostics": [
            ("鸡胸又干又柴", "煎过头 / 没静置就切", "中心 74 ℃ 立刻出锅，静置 5 分钟"),
            ("表面不金黄", "表面有水 / 锅不够热", "厨房纸按压擦干，锅预热到滴水成珠"),
            ("粘锅撕皮", "下锅后翻动太早", "等边缘变白、能自然滑动再翻"),
            ("中间发粉", "太厚没拍平", "拍平到 1.5 cm，或用温度计"),
        ],
    },
    {
        "theme": "红肉与鱼",
        "groups": ["red-meat", "fish"],
        "skills": ["干式盐渍", "肉末炒散", "皮朝下煎"],
        "acceptance": "三文鱼皮完整、酥脆、能整片掀起；猪排切开略带粉色但不渗血水",
        "diagnostics": [
            (
                "猪排发硬",
                "火太大外表焦内部生，或没静置",
                "中火慢煎，静置时间为煎的一半",
            ),
            ("肉末结块", "下锅就翻", "摊平不动 1 分钟再划散"),
            (
                "鱼皮粘锅破皮",
                "皮有水 / 锅温不够 / 翻太早",
                "擦干 + 充分预热 + 等 4 分钟",
            ),
            ("番茄酱发酸", "番茄没炒透", "番茄膏与油同炒 30 秒再加番茄"),
        ],
    },
    {
        "theme": "蔬菜四法",
        "groups": ["vegetable"],
        "skills": ["焯", "烤", "蒸", "生拌"],
        "acceptance": "西兰花断面翠绿、有脆感、不渗水",
        "diagnostics": [
            ("西兰花发黄发软", "焯过头 / 没过冰水", "90 秒上限，冰水提前备好"),
            ("烤蔬菜出水变蒸", "堆叠 / 温度不够", "单层铺开，200 ℃ 起步，不用深盘"),
            ("烤焦边缘", "切太小", "统一 2 cm，小块先焦"),
            ("凉拌菜出水", "没杀水", "盐腌 5 分钟后挤干"),
        ],
    },
    {
        "theme": "主食",
        "groups": ["staple"],
        "skills": ["水米比", "al dente", "烤土豆"],
        "acceptance": "米饭粒粒分明不粘牙；意面咬开有极细白芯",
        "diagnostics": [
            ("米饭夹生", "水少 / 没浸泡", "加 10% 水，浸泡 20 分钟"),
            ("米饭烂", "水多 / 反复开盖", "煮的过程不开盖，跳闸后焖 10 分钟"),
            ("意面坨", "水少 / 没搅动", "水要宽，下锅后前 2 分钟搅两次"),
            ("土豆不脆", "没煮过 / 表面没油", "煮 8 分钟 + 摇锅造粗面 + 油 10 ml"),
        ],
    },
    {
        "theme": "半成品",
        "groups": ["semi-B", "semi-C", "semi-A"],
        "skills": ["装配", "拆包分装", "脱离菜谱"],
        "acceptance": "半份冷冻、半份上桌成为默认动作；一周至少 3 餐由半成品 + 一份生蔬菜组成",
        "diagnostics": [
            ("饼底泡软", "蔬菜出水 / 酱抹太多", "蔬菜先干锅煸水，底酱只抹 15 g"),
            ("整份一次吃完", "拆包后原样上桌", "先分装，半份冷冻再上桌"),
            ("复热后干硬", "直接微波", "盖盖 + 一汤匙水，或回炉 3 分钟"),
        ],
    },
]

SAUCES = [
    {
        "name": "油醋汁",
        "ratio": "橄榄油 10 ml + 醋 5 ml + 芥末 2 g + 盐 0.5 g",
        "pair": "所有生菜、焯蔬菜",
    },
    {
        "name": "柠檬胡椒",
        "ratio": "柠檬汁 10 ml + 橄榄油 10 ml + 黑胡椒",
        "pair": "鱼、鸡胸",
    },
    {
        "name": "蒜香酸奶",
        "ratio": "无糖酸奶 50 g + 蒜泥 + 柠檬 + 盐 0.3 g",
        "pair": "烤肉、烤蔬菜",
    },
    {
        "name": "番茄底",
        "ratio": "番茄膏 5 g + 橄榄油 + 蒜 + 煮面水",
        "pair": "意面、炖菜",
    },
]

# 第 0 周还没有菜可做，采购是为后面两周铺料；这项无法从菜谱推导，故固定
INFRA_PURCHASE = ["eggs", "chicken-breast", "leafy-greens"]

ITEM = {i["id"]: i for i in ing["items"]}
RECIPE = {r["id"]: r for r in rec["items"]}


# ---------------------------------------------------------------- 排版（与 gen.py 同一套紧凑风格）
def _flat(v):
    if isinstance(v, dict):
        return False
    if isinstance(v, list):
        return all(not isinstance(x, (dict, list)) for x in v) and len(v) <= 4
    return True


def fmt(o, ind=0):
    sp = "  " * ind
    if isinstance(o, dict):
        if not o:
            return "{}"
        if len(o) <= 3 and all(_flat(v) for v in o.values()):
            return json.dumps(o, ensure_ascii=False)
        parts = [
            f"{sp}  {json.dumps(k, ensure_ascii=False)}: {fmt(v, ind + 1).lstrip()}"
            for k, v in o.items()
        ]
        return "{\n" + ",\n".join(parts) + f"\n{sp}}}"
    if isinstance(o, list):
        if not o:
            return "[]"
        if all(not isinstance(x, (dict, list)) for x in o) and len(o) <= 8:
            return "[" + ", ".join(json.dumps(x, ensure_ascii=False) for x in o) + "]"
        parts = [f"{sp}  {fmt(x, ind + 1).lstrip()}" for x in o]
        return "[\n" + ",\n".join(parts) + f"\n{sp}]"
    return json.dumps(o, ensure_ascii=False)


# ---------------------------------------------------------------- 排周
class Week(TypedDict, total=False):
    """一周的结构。键全部可选：第 0 周只有采购与器具，其余周的 purchase / checks 后填。"""

    week: int
    theme: str
    skills: list[str]
    recipes: list[str]
    purchase: list[dict[str, Any]] | None
    equipmentBatches: list[str]
    acceptance: str
    diagnostics: list[dict[str, str]]
    stats: dict[str, Any] | None
    checks: dict[str, bool | int]


def sorter(block):
    """块内排序：先按块里声明的组顺序，再按做法时长，最后按 id。"""

    def key(rid):
        r = RECIPE[rid]
        g = r["group"]
        rank = block["groups"].index(g) if g in block["groups"] else 99
        return (rank, r["minutes"], r["id"])

    return key


def chunk(seq, n):
    """均分成 n 段，前段多一个。"""
    size, extra = divmod(len(seq), n)
    out, i = [], 0
    for k in range(n):
        step = size + (1 if k < extra else 0)
        out.append(seq[i : i + step])
        i += step
    return out


weeks: list[Week] = [
    {
        "week": 0,
        "theme": "基础设施",
        "skills": ["分装冷冻", "定量取盐", "冰箱分区"],
        "recipes": [],
        "purchase": [{"item": i, "units": 1, "note": "铺料"} for i in INFRA_PURCHASE],
        "equipmentBatches": ["batch-1"],
        "acceptance": "冷冻室有 ≥ 6 袋标注日期的分装，且能不看标签说出每袋是什么",
        "diagnostics": [],
        "stats": None,
    }
]

week_no = 0
for b in BLOCKS:
    ids = [r["id"] for r in rec["items"] if r["group"] in b["groups"]]
    ids.sort(key=sorter(b))
    if not ids:
        continue
    n_weeks = max(1, math.ceil(len(ids) / MAX_RECIPES_PER_WEEK))
    for part in chunk(ids, n_weeks):
        week_no += 1
        groups = [RECIPE[x]["group"] for x in part]
        dominant = max(set(groups), key=groups.count)
        theme = (
            b["theme"]
            if len(set(b["groups"])) == 1
            else f"{b['theme']}（{GROUP_LABEL[dominant]}）"
        )
        weeks.append(
            {
                "week": week_no,
                "theme": theme,
                "skills": b["skills"],
                "recipes": part,
                "equipmentBatches": [],
                "acceptance": b["acceptance"],
                "diagnostics": [
                    {"symptom": s, "cause": c, "fix": f}
                    for (s, c, f) in b["diagnostics"]
                ],
            }
        )

# 半成品不得早于规则周次。用 SystemExit 而不是 assert：`python -O` 会把 assert 整条删掉，
# 这条守卫就变成一句注释。
first_semi = min(
    (
        w["week"]
        for w in weeks
        if any(RECIPE[r]["line"] == "semi" for r in w["recipes"])
    ),
    default=None,
)
if first_semi is not None and first_semi < SEMI_FROM_WEEK:
    raise SystemExit(
        f"半成品最早出现在第 {first_semi} 周，早于规则的第 {SEMI_FROM_WEEK} 周"
    )


# ---------------------------------------------------------------- 采购与统计
FRUIT_DAILY_G = 200  # 与 ingredients.servingBasis.fruit_g 一致
KCAL_SPREAD = sorted(RECIPE[r]["nutrition"]["kcal"] for r in RECIPE)

FRUIT_WEEK_DAYS = 7
FRUIT_EDIBLE = 0.78  # 12 个月组合的中位加权可食率，见 references/fruit.md


def with_fruit(rows):
    """每日水果不属于任何一道菜，purchase_of 推不出来，所以单独补一行。

    毛重按中位可食率折算，units 与 purchase_of 同一套取整规则，needG 同为毛重口径。
    """
    need = FRUIT_DAILY_G * FRUIT_WEEK_DAYS / FRUIT_EDIBLE
    pack = ITEM["fruit"]["pack"]
    mid = sum(pack["netG"]) / 2
    return [
        *rows,
        {
            "item": "fruit",
            "needG": round(need),
            "units": max(1, math.ceil(need / mid)),
            "packUnit": pack["unit"],
            "packNetG": pack["netG"],
            "note": "每日水果，按可食率折成毛重，不进菜谱用量",
        },
    ]


def stats_of(ids):
    if not ids:
        return None
    nuts = [RECIPE[x]["nutrition"] for x in ids]
    weak = [
        x
        for x in ids
        if RECIPE[x]["role"] == "main" and not RECIPE[x]["proteinAdequate"]
    ]
    return {
        "dishes": len(ids),
        "main": sum(1 for x in ids if RECIPE[x]["role"] == "main"),
        "side": sum(1 for x in ids if RECIPE[x]["role"] == "side"),
        "staple": sum(1 for x in ids if RECIPE[x]["role"] == "staple"),
        "servings": sum(n["servings"] for n in nuts),
        "kcalAvg": round(sum(n["kcal"] for n in nuts) / len(nuts)),
        "proteinAvg": round(sum(n["proteinG"] for n in nuts) / len(nuts), 1),
        "weakMains": len(weak),
        "sodiumAvg": round(sum(n["sodiumMg"] for n in nuts) / len(nuts)),
        "kcalTotal": sum(n["kcal"] * n["servings"] for n in nuts),
    }


for w in weeks:
    w.setdefault("purchase", None)
    if w["purchase"] is None:
        # 基线层独立于当周菜谱：日常菜单当天随机生成，练习集只是「这周练这几道」，
        # 不是菜单，所以采购不能只由它推出来。
        w["purchase"] = rules.purchase_of(
            w["recipes"], rec, ing, ing["weeklyBaseline"]["items"]
        )
    w["purchase"] = with_fruit(w["purchase"])
    w["stats"] = stats_of(w["recipes"])
    w["checks"] = {
        "sodiumWithinBudget": (w["stats"] or {}).get("sodiumAvg", 0)
        <= SODIUM_MAX_PER_DISH_MG,
        "weakMains": (w["stats"] or {}).get("weakMains", 0),
        "semiAllowed": w["week"] >= SEMI_FROM_WEEK
        or not any(RECIPE[x]["line"] == "semi" for x in w["recipes"]),
    }

plan = {
    "schemaVersion": 2,
    "generatedFrom": [
        "references/constraints.md",
        "references/menu.md",
        "ingredients.json",
        "recipes.json",
    ],
    "standards": {
        "kcalPerMeal": KCAL_PER_MEAL,
        "proteinPerMealG": PROTEIN_PER_MEAL_G,
        "saltGPerDay": SALT_PER_DAY_G,
        "sodiumMgPerDay": SODIUM_PER_DAY_MG,
        "sodiumMaxPerDishMg": SODIUM_MAX_PER_DISH_MG,
        "proteinMinPerDishG": PROTEIN_MIN_PER_DISH_G,
        "weakMainsMax": WEAK_MAIN_MAX,
        "maxRecipesPerWeek": MAX_RECIPES_PER_WEEK,
        "semiFromWeek": SEMI_FROM_WEEK,
        "plate": {
            "vegetable": "半盘，生重 150–250 g",
            "protein": "四分之一，生重 100–150 g",
            "staple": "四分之一，生米 60–75 g 或干意面 70–80 g 或土豆 200 g",
        },
    },
    "weeks": weeks,
    "sauces": SAUCES,
    "_notes": [
        f"周数不写死：每周最多 {MAX_RECIPES_PER_WEEK} 道，块内按组顺序与时长排序后均分，当前共 {len(weeks)} 周",
        (
            "stats 为本周菜谱的每份均值（非全餐），判据看 standards："
            f"主菜蛋白 ≥ {PROTEIN_MIN_PER_DISH_G:g} g、加盐 ≤ {SODIUM_MAX_PER_DISH_MG} mg、"
            "主菜蛋白不足的条目总数 ≤ weakMainsMax（棘轮，只许降）。"
            f"单道菜不设热量区间——库里每份从 {KCAL_SPREAD[0]} kcal 到 "
            f"{KCAL_SPREAD[-1]} kcal 都有，热量该按一餐的四道菜核，不按单道核"
        ),
        "purchase.units 按 ingredients.pack.netG 中值向上取整，needG 为本",
        (
            "purchase 分两层：baselineUnits 来自 ingredients.weeklyBaseline.items"
            "（每周固定周转，与当周菜谱无关，取较大值合并）；"
            "只在基线里的项 needG 为 null，不是 0"
        ),
        "周表是练习集，不是菜单：日常吃什么由 compose.py 当天现组，采购以基线为准",
        "水果行另算：每日 200 g 可食部 × 7 天 ÷ 中位可食率，与菜谱需求无关，见 references/fruit.md",
        "week 0 无菜谱，采购是为后续铺料，人工指定",
        "checks 是规则自检结果，false 表示该周数据不满足判据，需改菜谱而不是改规则",
    ],
}


def main(argv=None):
    p = argparse.ArgumentParser(description="从 data/ 的 JSON 重建 plan.json")
    p.add_argument(
        "--check", action="store_true", help="不写盘，只比对现有 plan.json 与生成结果"
    )
    p.add_argument("--out", help="写到别的目录，默认包内 data/")
    a = p.parse_args(argv)

    out = pathlib.Path(a.out).resolve() if a.out else DATA
    text = fmt(plan) + "\n"
    target = out / "plan.json"
    if a.check:
        # 逐字节比：行尾或版式不同也算不一致，重建一次即可
        if not target.is_file() or target.read_bytes() != text.encode("utf-8"):
            print("✗ plan.json 与生成结果不一致：跑 python scripts/build_plan.py 重建")
            return 1
        print(f"✓ plan.json 与生成结果逐字节一致（{len(weeks)} 周）")
        return 0

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote plan.json: {target.stat().st_size} bytes, {len(weeks)} weeks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
