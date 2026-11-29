"""生成 data/*.json

数据全部内联在下方，数据源为同目录上一层的 md 表格。改数据改这里重跑即可：

    python scripts/gen.py
    python scripts/gen.py --check    # 只比对，不写盘

放在 data/ 内而非 .workbuddy/tmp/，因为 .workbuddy 被 gitignore，
脚本进不了仓库，JSON 就会变成无法重建的孤儿。
"""

import argparse
import json
import pathlib
import sys
from typing import Any

import rules


def _args(argv=None):
    p = argparse.ArgumentParser(description="生成 data/*.json")
    p.add_argument("--out", help="写到别的目录，默认包内 data/")
    p.add_argument(
        "--check", action="store_true", help="不写盘，只比对现有 JSON 与生成结果"
    )
    return p.parse_args(argv)


ARGS = _args()
# 被 import 时只算不写：selfcheck 起子进程跑 --check，不靠 import 复用这些表
SCRIPT = __name__ == "__main__"
OUT = (
    pathlib.Path(ARGS.out).resolve()
    if ARGS.out
    else pathlib.Path(__file__).resolve().parent.parent / "data"
)
OUT.mkdir(parents=True, exist_ok=True)


def fmt(o):
    """统一展开版式：两空格缩进，数组逐项换行。

    紧凑压行会让一处改动与相邻数据挤在同一行，diff 读不出改了什么；
    展开后每次改动都是独立行，代价是文件行数翻倍。
    """
    return json.dumps(o, ensure_ascii=False, indent=2)


DONE: list[str] = []
MISMATCH: list[str] = []


def dump(name, obj):
    """写一份 JSON。`--check` 只比对字节；被 import 时静默跳过。

    比对用字节而不是文本：行尾或缩进不同也算不一致，`read_text` 会把 CRLF
    折成 LF，坏文件反而看着一样。
    """
    text = fmt(obj) + "\n"
    p = OUT / name
    DONE.append(name)
    if ARGS.check:
        if not p.is_file() or p.read_bytes() != text.encode("utf-8"):
            MISMATCH.append(name)
        return
    if not SCRIPT:
        return
    p.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {p.name}: {p.stat().st_size} bytes")


SOURCES = {
    "hemaxian": {
        "name": "盒马鲜生",
        "role": "小份精确，品质稳定",
        "buy": ["日日鲜小包装蛋白", "净菜", "单份主食", "三文鱼"],
        "avoid": ["大包装蔬果"],
    },
    "taoxiaopang": {
        "name": "淘小胖",
        "role": "量大价低，社区日清",
        "buy": ["叶菜", "鸡蛋", "根茎类", "猪肉", "番茄"],
        "avoid": ["高价水产", "单人份精肉"],
    },
    "xianfeng": {
        "name": "鲜丰",
        "role": "水果与果切",
        "buy": ["每日水果", "果切", "柠檬"],
        "avoid": ["肉类", "蔬菜"],
    },
}

# (id, name, category, source, unit, netG[min,max], meals[min,max], perMealG|null,
#  storage_method, maxDays, prep)
ITEMS = [
    # ---- 蛋白 ----
    (
        "chicken-breast",
        "鸡胸肉",
        "protein",
        "hemaxian",
        "盒",
        [250, 300],
        [2, 2],
        [125, 150],
        "freeze",
        270,
        "分 2 袋，压平至 1.5 cm 冷冻",
    ),
    (
        "pork-tenderloin",
        "猪里脊 / 梅花肉",
        "protein",
        "hemaxian",
        "盒",
        [200, 250],
        [1.5, 2],
        [100, 125],
        "freeze",
        270,
        "切片分 2 份",
    ),
    (
        "ground-beef",
        "牛肉末",
        "protein",
        "hemaxian",
        "盒",
        [200, 200],
        [2, 2],
        [100, 100],
        "freeze",
        120,
        "分 2 份，一份当餐用",
    ),
    (
        "salmon",
        "三文鱼排",
        "protein",
        "hemaxian",
        "盒",
        [150, 200],
        [1, 1],
        [150, 200],
        "fridge",
        1,
        "不拆，冷藏 1 天内用",
    ),
    (
        "chicken-thigh",
        "鸡腿（带骨）",
        "protein",
        "taoxiaopang",
        "盒",
        [400, 500],
        [3, 4],
        [100, 150],
        "freeze",
        180,
        "整盒腌后冷冻，不拆",
    ),
    (
        "pork-shoulder",
        "猪前腿 / 五花",
        "protein",
        "taoxiaopang",
        "盒",
        [300, 400],
        [3, 3],
        [100, 133],
        "freeze",
        270,
        "切块分 3 袋",
    ),
    (
        "eggs",
        "鸡蛋",
        "protein",
        "taoxiaopang",
        "盘",
        [500, 600],
        [4, 5],
        [100, 120],
        "fridge",
        30,
        "冷藏，不洗；10 枚约 550 g",
    ),
    (
        "tofu",
        "北豆腐",
        "protein",
        "taoxiaopang",
        "块",
        [250, 300],
        [2, 2],
        [125, 150],
        "fridge",
        3,
        "切半，一半泡水冷藏",
    ),
    # ---- 蔬菜 ----
    (
        "leafy-greens",
        "叶菜（青菜 / 菠菜 / 娃娃菜）",
        "vegetable",
        "taoxiaopang",
        "把",
        [350, 500],
        [2, 3],
        [150, 200],
        "fridge",
        3,
        "洗好沥干，厨房纸包",
    ),
    (
        "broccoli",
        "西兰花",
        "vegetable",
        "hemaxian",
        "颗",
        [300, 350],
        [2, 2],
        [150, 175],
        "fridge",
        5,
        "掰小朵，一半冷藏一半冷冻",
    ),
    (
        "tomato",
        "番茄",
        "vegetable",
        "taoxiaopang",
        "斤",
        [400, 500],
        [3, 3],
        [130, 170],
        "room",
        7,
        "室温，不冷藏",
    ),
    (
        "potato",
        "土豆",
        "vegetable",
        "taoxiaopang",
        "袋",
        [500, 1000],
        [4, 6],
        [150, 200],
        "cool-dry",
        30,
        "阴凉避光",
    ),
    (
        "onion",
        "洋葱",
        "vegetable",
        "taoxiaopang",
        "袋",
        [500, 1000],
        [4, 6],
        [100, 150],
        "cool-dry",
        30,
        "不与土豆同放",
    ),
    (
        "carrot",
        "胡萝卜",
        "vegetable",
        "taoxiaopang",
        "袋",
        [500, 1000],
        [4, 6],
        [100, 150],
        "cool-dry",
        30,
        "阴凉避光",
    ),
    (
        "cucumber",
        "黄瓜",
        "vegetable",
        "taoxiaopang",
        "份",
        [300, 500],
        [2, 3],
        [150, 200],
        "fridge",
        5,
        "冷藏",
    ),
    (
        "bell-pepper",
        "彩椒",
        "vegetable",
        "taoxiaopang",
        "份",
        [300, 500],
        [2, 3],
        [100, 150],
        "fridge",
        7,
        "冷藏",
    ),
    (
        "salad-kit",
        "净菜沙拉",
        "vegetable",
        "hemaxian",
        "袋",
        [150, 200],
        [1, 1],
        [150, 200],
        "fridge",
        2,
        "当天用完",
    ),
    (
        "mushroom",
        "菌菇（口蘑 / 香菇）",
        "vegetable",
        "hemaxian",
        "盒",
        [150, 200],
        [1, 2],
        [100, 150],
        "fridge",
        5,
        "纸袋冷藏，不密封",
    ),
    # ---- 主食 ----
    (
        "rice",
        "大米",
        "staple",
        "taoxiaopang",
        "袋",
        [2500, 5000],
        [30, 60],
        [60, 75],
        "room",
        365,
        "2.5 kg 约 30 餐",
    ),
    (
        "pasta",
        "意面",
        "staple",
        "hemaxian",
        "袋",
        [500, 500],
        [6, 6],
        [70, 80],
        "room",
        365,
        "干重 70–80 g / 餐",
    ),
    (
        "oats",
        "燕麦片",
        "staple",
        "hemaxian",
        "袋",
        [500, 500],
        [12, 12],
        [40, 40],
        "room",
        365,
        "早餐",
    ),
    (
        "quinoa",
        "藜麦",
        "staple",
        "hemaxian",
        "袋",
        [500, 500],
        [12, 12],
        [40, 40],
        "room",
        365,
        "煮前冲洗去皂苷",
    ),
    # ---- 水果 ----
    (
        "fruit",
        "水果（苹果 / 橙 / 香蕉）",
        "fruit",
        "xianfeng",
        "斤",
        [400, 500],
        [2, 3],
        [200, 200],
        "room",
        7,
        "每日 200 g",
    ),
    (
        "cut-fruit",
        "果切",
        "fruit",
        "xianfeng",
        "盒",
        [200, 200],
        [1, 1],
        [200, 200],
        "fridge",
        1,
        "当天用完",
    ),
    (
        "lemon",
        "柠檬",
        "fruit",
        "xianfeng",
        "个",
        [100, 100],
        [6, 6],
        [17, 17],
        "room",
        14,
        "每次半个",
    ),
    # ---- 半成品 ----
    (
        "frozen-pizza",
        "冷冻披萨（8 寸）",
        "semi",
        "hemaxian",
        "张",
        [280, 320],
        [2, 2],
        [140, 160],
        "freeze",
        180,
        "烤前切半，另一半冷冻",
    ),
    (
        "pizza-dough",
        "现成饼底 / 面团",
        "semi",
        "hemaxian",
        "张",
        [250, 250],
        [2, 2],
        [125, 125],
        "freeze",
        90,
        "分两团，一团冷冻",
    ),
    (
        "tortilla",
        "墨西哥饼皮",
        "semi",
        "hemaxian",
        "袋",
        [300, 500],
        [4, 6],
        [80, 80],
        "room",
        30,
        "每餐 2 张",
    ),
    (
        "frozen-dumpling",
        "速冻饺子",
        "semi",
        "taoxiaopang",
        "袋",
        [400, 500],
        [2, 3],
        [160, 170],
        "freeze",
        180,
        "按 8 只分袋，不整袋下锅",
    ),
    (
        "rotisserie-chicken",
        "熟食烤鸡",
        "semi",
        "hemaxian",
        "只",
        [700, 900],
        [3, 3],
        [230, 300],
        "fridge",
        2,
        "拆骨分三盒：胸、腿、骨架",
    ),
    (
        "shaomai",
        "冷冻烧麦",
        "semi",
        "taoxiaopang",
        "袋",
        [300, 400],
        [2, 2],
        [150, 200],
        "freeze",
        180,
        "每餐 6 只",
    ),
    (
        "frozen-pasta-meal",
        "速冻意面 / 千层面",
        "semi",
        "hemaxian",
        "盒",
        [300, 350],
        [1, 1],
        [300, 350],
        "freeze",
        180,
        "整盒 1 餐",
    ),
    (
        "marinated-chicken",
        "腌制鸡胸",
        "semi",
        "hemaxian",
        "盒",
        [200, 250],
        [2, 2],
        [100, 125],
        "fridge",
        2,
        "厨房纸擦掉表面酱料，不冲洗",
    ),
    (
        "seasoned-fish",
        "调味鱼排",
        "semi",
        "hemaxian",
        "盒",
        [150, 200],
        [1, 1],
        [150, 200],
        "freeze",
        90,
        "擦干表面直接煎",
    ),
    (
        "stirfry-kit",
        "半成品小炒包",
        "semi",
        "taoxiaopang",
        "袋",
        [300, 400],
        [1, 2],
        [200, 300],
        "fridge",
        3,
        "只用肉与配菜，酱包丢弃",
    ),
    # ---- 补充项（菜单库用到但 02 未单列） ----
    (
        "butter",
        "黄油",
        "protein",
        "hemaxian",
        "块",
        [200, 200],
        [20, 20],
        [10, 10],
        "fridge",
        60,
        "切小块分装，避免反复取用",
    ),
    (
        "frozen-shrimp",
        "冷冻虾仁",
        "protein",
        "hemaxian",
        "袋",
        [200, 250],
        [2, 2],
        [100, 125],
        "freeze",
        180,
        "冷水解冻后彻底擦干",
    ),
    (
        "brussels-sprouts",
        "抱子甘蓝",
        "vegetable",
        "hemaxian",
        "份",
        [250, 300],
        [2, 2],
        [125, 150],
        "fridge",
        7,
        "对半切，切面朝下烤",
    ),
    (
        "pita",
        "皮塔饼",
        "semi",
        "hemaxian",
        "袋",
        [200, 240],
        [2, 2],
        [100, 120],
        "room",
        5,
        "每餐 2 个，对半切开；每袋 4 个",
    ),
]

# 保鲜期按温区存，(room, fridge, freezer, afterOpen, risk)。
# room 为 None 不是"没测"，是"不许常温放"——生鲜肉、冷冻品、豆腐都属此列。
# 主温区（ITEMS 里的 storage_method）那一档必须与 maxDays 相等，build_storage 会核。
# afterOpen 只在开封后与未开封明显不同时给，缺省表示一致。
STORAGE = {
    # ---- 蛋白 ----
    "chicken-breast": (None, 2, 270, None, "high"),
    "pork-tenderloin": (None, 3, 270, None, "high"),
    "ground-beef": (None, 1, 120, None, "high"),
    "salmon": (None, 1, 60, None, "high"),
    "chicken-thigh": (None, 2, 180, None, "high"),
    "pork-shoulder": (None, 3, 270, None, "high"),
    "eggs": (7, 30, None, None, "medium"),
    "tofu": (None, 3, None, {"fridge": 2}, "high"),
    # ---- 蔬菜 ----
    "leafy-greens": (None, 3, None, {"fridge": 1}, "high"),
    "broccoli": (None, 5, 60, None, "medium"),
    "tomato": (7, 10, None, None, "medium"),
    "potato": (30, None, None, None, "low"),
    "onion": (30, None, None, None, "low"),
    "carrot": (30, 60, None, None, "low"),
    "cucumber": (2, 5, None, None, "medium"),
    "bell-pepper": (3, 7, None, None, "medium"),
    "salad-kit": (None, 2, None, {"fridge": 1}, "high"),
    "mushroom": (None, 5, None, None, "high"),
    # ---- 主食 ----
    "rice": (365, None, None, {"room": 180}, "low"),
    "pasta": (365, None, None, None, "low"),
    "oats": (365, None, None, {"room": 60}, "low"),
    "quinoa": (365, None, None, {"room": 180}, "low"),
    # ---- 水果 ----
    "fruit": (7, 14, None, None, "medium"),
    "cut-fruit": (None, 1, None, None, "high"),
    "lemon": (14, 30, None, None, "low"),
    # ---- 半成品 ----
    "frozen-pizza": (None, None, 180, None, "low"),
    "pizza-dough": (None, 3, 90, None, "medium"),
    "tortilla": (30, 60, 180, None, "low"),
    "frozen-dumpling": (None, None, 180, None, "low"),
    "rotisserie-chicken": (None, 2, None, {"fridge": 1}, "high"),
    "shaomai": (None, None, 180, None, "low"),
    "frozen-pasta-meal": (None, None, 180, None, "low"),
    "marinated-chicken": (None, 2, 90, None, "high"),
    "seasoned-fish": (None, 1, 90, None, "high"),
    "stirfry-kit": (None, 3, None, {"fridge": 2}, "high"),
    # ---- 补充项 ----
    "butter": (None, 60, 270, {"fridge": 30}, "medium"),
    "frozen-shrimp": (None, 1, 180, None, "high"),
    "brussels-sprouts": (None, 7, 180, None, "medium"),
    "pita": (5, 14, 180, None, "low"),
}

TEMPERATURES = ("room", "fridge", "freezer")
TEMP_OF_METHOD = {
    "room": "room",
    "cool-dry": "room",
    "fridge": "fridge",
    "freeze": "freezer",
}
RISKS = {"high", "medium", "low"}

# 风险折价：预估保鲜期不能当承诺用。高风险项的标称天数按 0.7 排程，
# 给"最后一天还能吃"留出余量；低风险项（干货、冷冻半成品）不打折。
STORAGE_BASIS = {
    "riskFactor": {"high": 0.7, "medium": 0.85, "low": 1.0},
    "weeklyWindowDays": 7,
    "note": "有效天数 = shelfLife × riskFactor；7 天是本计划的采购周期，也是分装义务的判定线",
}


def build_storage(item_id, method, max_days):
    """把 ITEMS 的主温区天数与 STORAGE 的温区表合并成一个 storage 对象。"""
    if item_id not in STORAGE:
        raise SystemExit(f"STORAGE 缺项：{item_id}")
    room, fridge, freezer, after_open, risk = STORAGE[item_id]
    shelf = {"room": room, "fridge": fridge, "freezer": freezer}

    if risk not in RISKS:
        raise SystemExit(f"{item_id}: risk 非法 {risk!r}")
    if method not in TEMP_OF_METHOD:
        raise SystemExit(f"{item_id}: method 非法 {method!r}")

    main = TEMP_OF_METHOD[method]
    if shelf[main] != max_days:
        raise SystemExit(
            f"{item_id}: shelfLife.{main}={shelf[main]} 与 maxDays={max_days} 不一致"
        )

    known = [v for v in (room, fridge, freezer) if v is not None]
    if known != sorted(known):
        raise SystemExit(f"{item_id}: 温区天数未随温度单调递增 {shelf}")

    out = {"method": method, "shelfLife": shelf}
    if after_open:
        for temp, days in after_open.items():
            if temp not in TEMPERATURES:
                raise SystemExit(f"{item_id}: afterOpen 温区非法 {temp!r}")
            limit = shelf[temp]
            if limit is not None and days > limit:
                raise SystemExit(
                    f"{item_id}: afterOpen.{temp}={days} 超过 shelfLife.{temp}={limit}"
                )
        out["afterOpen"] = after_open
    out["risk"] = risk
    return out


# 包装内个数（当 unit 不是重量单位时需要）
COUNT = {"eggs": [10, 10], "pita": [4, 4], "lemon": [1, 1]}

# 每 100 g 热量（kcal）；basis: table = 食物成分表标准值，label = 包装标示量级估计
KCAL = {
    # 蛋白
    "chicken-breast": (133, "table"),
    "pork-tenderloin": (155, "table"),
    "ground-beef": (250, "table"),
    "salmon": (208, "table"),
    "chicken-thigh": (181, "table"),
    "pork-shoulder": (330, "table"),
    "eggs": (144, "table"),
    "tofu": (98, "table"),
    "butter": (717, "table"),
    "frozen-shrimp": (85, "table"),
    # 蔬菜
    "leafy-greens": (20, "table"),
    "broccoli": (34, "table"),
    "tomato": (20, "table"),
    "potato": (77, "table"),
    "onion": (40, "table"),
    "carrot": (39, "table"),
    "cucumber": (16, "table"),
    "bell-pepper": (25, "table"),
    "salad-kit": (20, "table"),
    "mushroom": (22, "table"),
    "brussels-sprouts": (43, "table"),
    # 主食
    "rice": (346, "table"),
    "pasta": (371, "table"),
    "oats": (377, "table"),
    "quinoa": (368, "table"),
    # 水果
    "fruit": (65, "table"),
    "cut-fruit": (60, "table"),
    "lemon": (37, "table"),
    # 半成品：包装食品，值为量级估计，以实物标签为准
    "frozen-pizza": (250, "label"),
    "pizza-dough": (250, "label"),
    "tortilla": (310, "label"),
    "frozen-dumpling": (220, "label"),
    "rotisserie-chicken": (190, "label"),
    "shaomai": (230, "label"),
    "frozen-pasta-meal": (160, "label"),
    "marinated-chicken": (140, "label"),
    "seasoned-fish": (130, "label"),
    "stirfry-kit": (150, "label"),
    "pita": (275, "label"),
}

# (蛋白 g, 脂肪 g, 碳水 g) / 100 g 可食部。与 KCAL 同源于成分表，四舍五入到 0.1 g。
# 与 kcal 不完全加和是正常的：碳水含膳食纤维（按 2 kcal/g 计），成分表口径也不统一。
MACRO = {
    # 蛋白
    "chicken-breast": (23.0, 2.5, 0.0),
    "pork-tenderloin": (20.5, 7.0, 0.0),
    "ground-beef": (18.5, 19.0, 0.0),
    "salmon": (20.0, 13.5, 0.0),
    "chicken-thigh": (18.5, 12.0, 0.0),
    "pork-shoulder": (14.0, 30.5, 0.0),
    "eggs": (13.0, 9.5, 1.5),
    "tofu": (8.5, 6.0, 2.0),
    "butter": (0.9, 81.0, 0.6),
    "frozen-shrimp": (18.0, 1.0, 1.0),
    # 蔬菜
    "leafy-greens": (2.0, 0.3, 2.5),
    "broccoli": (2.8, 0.4, 4.5),
    "tomato": (0.9, 0.2, 4.0),
    "potato": (2.0, 0.1, 17.5),
    "onion": (1.1, 0.1, 9.0),
    "carrot": (0.9, 0.2, 8.8),
    "cucumber": (0.7, 0.1, 3.0),
    "bell-pepper": (1.0, 0.2, 5.5),
    "salad-kit": (1.8, 0.2, 3.0),
    "mushroom": (2.7, 0.1, 3.3),
    "brussels-sprouts": (3.4, 0.3, 6.0),
    # 主食
    "rice": (7.4, 0.8, 77.6),
    "pasta": (12.0, 1.5, 75.0),
    "oats": (13.0, 6.7, 66.0),
    "quinoa": (14.0, 6.0, 64.0),
    # 水果
    "fruit": (0.5, 0.2, 16.0),
    "cut-fruit": (0.5, 0.2, 14.5),
    "lemon": (1.1, 0.3, 7.5),
    # 半成品：按包装标示估算，品牌间差异大
    "frozen-pizza": (10.0, 10.0, 29.0),
    "pizza-dough": (8.0, 4.0, 45.0),
    "tortilla": (8.5, 7.5, 50.0),
    "frozen-dumpling": (8.0, 8.0, 28.0),
    "rotisserie-chicken": (22.0, 11.0, 0.5),
    "shaomai": (8.0, 8.5, 30.0),
    "frozen-pasta-meal": (6.0, 6.0, 20.0),
    "marinated-chicken": (20.0, 4.5, 4.0),
    "seasoned-fish": (18.0, 4.5, 3.0),
    "stirfry-kit": (8.0, 7.0, 13.0),
    "pita": (9.0, 3.0, 53.0),
}

# 常备调料的宏量营养素，只有可食用项有值
PANTRY_MACRO = {
    "salt": (0.0, 0.0, 0.0),
    "black-pepper": (10.4, 3.3, 64.0),
    "olive-oil": (0.0, 100.0, 0.0),
    "vinegar": (0.0, 0.0, 4.0),
    "dried-oregano": (9.0, 4.3, 26.0),
    "dried-thyme": (9.1, 7.4, 24.0),
    "dried-basil": (9.0, 4.0, 24.0),
    "bay-leaf": (7.6, 8.4, 48.0),
    "paprika": (14.1, 12.9, 54.0),
    "cumin": (17.8, 22.3, 44.0),
    "chili-flakes": (12.0, 17.3, 57.0),
    "dried-mushroom": (20.0, 3.0, 60.0),
    "garlic": (6.4, 0.5, 33.0),
    "ginger": (1.8, 0.8, 18.0),
    "tomato-paste": (4.0, 0.5, 19.0),
    "dijon": (4.0, 3.5, 5.0),
    "cornstarch": (0.3, 0.1, 95.0),
    "baking-soda": (0.0, 0.0, 0.0),
    "frozen-peas": (5.4, 0.4, 14.0),
    "parchment": (0.0, 0.0, 0.0),
    "freezer-bag": (0.0, 0.0, 0.0),
}

assert set(MACRO) == set(KCAL), {i for i in set(MACRO) ^ set(KCAL) if i}

PANTRY_KCAL = {
    "salt": 0,
    "black-pepper": 251,
    "olive-oil": 884,
    "vinegar": 20,
    "dried-oregano": 265,
    "dried-thyme": 276,
    "dried-basil": 233,
    "bay-leaf": 313,
    "paprika": 282,
    "cumin": 375,
    "chili-flakes": 318,
    "dried-mushroom": 296,
    "garlic": 149,
    "ginger": 80,
    "tomato-paste": 82,
    "dijon": 66,
    "cornstarch": 381,
    "baking-soda": 0,
    "frozen-peas": 81,
    "parchment": None,
    "freezer-bag": None,
}

assert set(PANTRY_MACRO) == set(PANTRY_KCAL), set(PANTRY_MACRO) ^ set(PANTRY_KCAL)

items = []
for i, name, cat, src, unit, net, meals, permeal, smethod, sdays, prep in ITEMS:
    k, basis = KCAL[i]
    assert k is not None, f"{i} 缺热量"
    pack = {"unit": unit, "netG": net}
    if i in COUNT:
        pack["count"] = COUNT[i]
    items.append(
        {
            "id": i,
            "name": name,
            "category": cat,
            "source": src,
            "pack": pack,
            "mealsPerPack": meals,
            "perMealG": permeal,
            "nutrition": {
                "kcalPer100g": k,
                "proteinG": MACRO[i][0],
                "fatG": MACRO[i][1],
                "carbG": MACRO[i][2],
                "kcalPerPack": [round(net[0] * k / 100), round(net[1] * k / 100)],
                "kcalPerMeal": [
                    round(permeal[0] * k / 100),
                    round(permeal[1] * k / 100),
                ],
                "basis": basis,
            },
            "storage": build_storage(i, smethod, sdays),
            "prep": prep,
        }
    )

missing = {i["id"] for i in items} ^ set(KCAL)
assert not missing, f"KCAL 与 items 不一致: {missing}"

orphan = set(STORAGE) ^ {it[0] for it in ITEMS}
assert not orphan, f"STORAGE 与 ITEMS 不一致: {sorted(orphan)}"

PANTRY = [
    ("salt", "盐（海盐 / 岩盐）", "base", "唯一不可替代的底味，出锅前放"),
    ("black-pepper", "黑胡椒（整粒 + 磨瓶）", "base", "现磨，磨好 5 分钟后香气衰减"),
    ("olive-oil", "橄榄油", "base", "日常用普通款，出锅淋用 extra virgin"),
    ("vinegar", "米醋或苹果醋", "acid", "出锅前提味"),
    ("dried-oregano", "干牛至", "herb", "烤、番茄类、披萨底"),
    ("dried-thyme", "干百里香", "herb", "烤肉、炖菜"),
    ("dried-basil", "干罗勒", "herb", "番茄类"),
    ("bay-leaf", "月桂叶", "herb", "炖菜"),
    ("paprika", "红椒粉（paprika）", "spice", "替代豆瓣酱的上色与香气"),
    ("cumin", "孜然", "spice", "红肉、烤蔬菜"),
    ("chili-flakes", "干辣椒碎", "spice", "辣度来源"),
    ("dried-mushroom", "干香菇", "dry", "泡水做鲜味基底，替代生抽"),
    ("garlic", "蒜", "dry", "香气基础，常备"),
    ("ginger", "姜", "dry", "腥味处理"),
    ("tomato-paste", "番茄膏（小罐）", "concentrate", "上色与浓度，用量极小"),
    ("dijon", "第戎芥末（小罐）", "concentrate", "油醋汁的乳化剂"),
    ("cornstarch", "玉米淀粉", "misc", "勾芡、嫩肉"),
    ("baking-soda", "小苏打", "misc", "嫩肉、清洁"),
    ("frozen-peas", "冷冻豌豆", "misc", "应急蔬菜"),
    ("parchment", "烘焙纸 / 锡纸", "misc", "防粘、包烤"),
    ("freezer-bag", "冷冻保鲜袋", "misc", "分装核心耗材"),
]

pantry = [
    {
        "id": i,
        "name": n,
        "category": c,
        "use": u,
        "nutrition": {
            "kcalPer100g": PANTRY_KCAL[i],
            "proteinG": PANTRY_MACRO[i][0],
            "fatG": PANTRY_MACRO[i][1],
            "carbG": PANTRY_MACRO[i][2],
        },
        "edible": PANTRY_KCAL[i] is not None,
    }
    for (i, n, c, u) in PANTRY
]

# 一餐热量示例：公式在 rules.meal_anchor()，这里只提供每 100 g 热量表
_KCAL_BY_ID = {i: v[0] for i, v in KCAL.items()}
_KCAL_BY_ID |= {i: v for i, v in PANTRY_KCAL.items() if v}
meal_kcal = rules.meal_anchor(_KCAL_BY_ID)["kcal"]

# 每周固定周转：日常吃什么由当天现组（compose.py），所以这一层必须与任何一周的
# 具体菜谱无关——拿逐周菜谱当采购依据，抽到哪几天没叶菜，那周就没叶菜买。
# 只收整件项；意面（两周一次）与水果（按品种表定）放 weeklyBaseline.rotation。
WEEKLY = [
    ("leafy-greens", 2, "叶菜 2 把，一周蔬菜打底"),
    ("tomato", 1, "番茄 1 斤"),
    ("potato", 1, "土豆 1 袋"),
    ("onion", 1, "洋葱 1 袋"),
    ("carrot", 1, "胡萝卜 1 袋"),
    ("eggs", 1, "鸡蛋 1 盘：早餐与补蛋白"),
    ("pork-shoulder", 1, "猪前腿 1 盒，约 3 餐红肉"),
    ("chicken-breast", 2, "鸡胸 2 盒"),
    ("ground-beef", 1, "牛肉末 1 盒"),
    ("salmon", 1, "三文鱼 1 盒"),
    ("broccoli", 1, "西兰花 1 颗"),
    ("mushroom", 1, "菌菇 1 盒"),
    ("salad-kit", 2, "净菜 2 袋"),
]

ingredients = {
    "schemaVersion": 1,
    "generatedFrom": ["references/constraints.md"],
    "servingBasis": {
        "protein_g": [100, 150],
        "vegetable_g": [150, 250],
        "stapleDry_g": [60, 80],
        "fruit_g": [200, 200],
        "salt_g_perDay": 5,
        "addedSugar_g_perDay": 0,
        "kcalPerMealExample": meal_kcal,
    },
    "nutritionBasis": {
        "table": "食物成分表标准值（生重），用于鸡胸、蔬菜、米面、蛋等基础食材",
        "label": "包装食品标示的量级估计，实际以实物营养成分表为准",
        "scope": "每 100 g 可食部；kcalPerPack / kcalPerMeal 由 netG、perMealG 折算",
    },
    "sources": SOURCES,
    "items": items,
    "pantry": pantry,
    "storageBasis": STORAGE_BASIS,
    "weeklyBaseline": {
        "note": ("每周固定周转，与这周抽到哪些菜无关；与菜谱用量取较大值合并，不相加"),
        "rotation": [
            "意面 1 袋 / 两周：按橱柜库存轮换，不占每周基线",
            "水果与柠檬按品种表买：scripts/fruit.py week，purchase 里已另补一行",
        ],
        "items": [{"item": i, "units": u, "note": n} for (i, u, n) in WEEKLY],
    },
    "_notes": [
        "pack.netG 与 mealsPerPack 均为 [min, max] 二元组",
        "净含量为量级估计，首次采购用厨房秤复核后回填",
        "storage.method 枚举：room / cool-dry / fridge / freeze，表示买回后的第一处置",
        "storage.shelfLife 按温区给天数：room / fridge / freezer；null 表示该温区不适用或不推荐",
        "storage.shelfLife 中主温区那一档等于同项的历史 maxDays，由 gen.py 的守卫强制一致",
        "storage.afterOpen 为开封后的同温区天数，缺省表示与未开封一致",
        "storage.risk 枚举：high / medium / low，折价系数见 storageBasis.riskFactor",
        "nutrition.basis 枚举：table（成分表标准值）/ label（包装标示估计）",
        "热量为每 100 g 可食部；半成品一律按 label 处理，实际以实物标签为准",
    ],
}

dump("ingredients.json", ingredients)


# ---------------------------------------------------------------- equipment
EQUIP = {
    "schemaVersion": 1,
    "currency": "CNY",
    "batches": [
        {
            "id": "batch-1",
            "name": "第一批",
            "when": "第 0 周",
            "budgetCNY": [500, 1090],
            "items": [
                (
                    "pan-nonstick",
                    "不粘平底锅",
                    "26 cm 厚底",
                    [100, 250],
                    "煎蛋、煎肉、煎鱼、炒散、做酱汁，全计划 70% 的菜靠它",
                    True,
                ),
                (
                    "pot-saucepan",
                    "汤锅",
                    "18 cm 带盖，不锈钢或搪瓷",
                    [100, 200],
                    "煮面、煮蛋、焯菜、炖、当蒸锅底座",
                    True,
                ),
                (
                    "knife-chef",
                    "主厨刀",
                    "20 cm，一把",
                    [80, 200],
                    "切片、切丝、拍蒜；不需要第二把刀",
                    True,
                ),
                (
                    "cutting-board",
                    "砧板",
                    "2 块，生熟分色",
                    [40, 80],
                    "生肉与熟食/蔬果分开",
                    True,
                ),
                (
                    "scale",
                    "厨房秤",
                    "0.1 g 精度，量程 ≥ 3 kg",
                    [40, 80],
                    "控盐、分装、验证水米比",
                    True,
                ),
                (
                    "measuring-spoons",
                    "量勺组",
                    "1/4 tsp、1/2 tsp、1 tbsp",
                    [20, 40],
                    "与秤互为校验，1 tsp 盐约 6 g",
                    True,
                ),
                ("spatula", "硅胶铲", "1 把", [20, 40], "翻动不刮锅", True),
                (
                    "tongs",
                    "厨房夹",
                    "1 把",
                    [20, 40],
                    "翻肉、取面、拌菜，比铲子更常用",
                    True,
                ),
                (
                    "strainer",
                    "滤网 / 沥水篮",
                    "20 cm",
                    [20, 40],
                    "焯菜、过面水、洗菜",
                    True,
                ),
                (
                    "containers",
                    "保鲜盒",
                    "500 ml × 4，可冷冻",
                    [60, 120],
                    "分装单元 = 一餐份，整套计划的物理基础",
                    True,
                ),
            ],
        },
        {
            "id": "batch-2",
            "name": "第二批",
            "when": "第 4 周前",
            "budgetCNY": [410, 810],
            "items": [
                (
                    "air-fryer",
                    "空气炸锅或小烤箱",
                    "4–5 L 炸锅 / 20–30 L 烤箱，二者取一",
                    [300, 600],
                    "烤蔬菜、烤鸡腿、复热；承担一锅出的全部烤制",
                    True,
                ),
                (
                    "kettle",
                    "电热水壶",
                    "1.5 L",
                    [80, 150],
                    "烧水、焯菜、泡干货，每天用",
                    True,
                ),
                (
                    "steamer",
                    "蒸屉 / 蒸架",
                    "可放入 18 cm 汤锅",
                    [30, 60],
                    "蒸鱼、蒸蛋、蒸蔬菜、复热主食",
                    True,
                ),
            ],
        },
        {
            "id": "batch-3",
            "name": "第三批",
            "when": "用满一个月后按需",
            "budgetCNY": [490, 1050],
            "items": [
                (
                    "rice-cooker",
                    "电饭煲",
                    "1.2–1.6 L（1–2 人份，不要 4 L）",
                    [150, 300],
                    "煮饭、蒸、煮粥",
                    False,
                ),
                (
                    "immersion-blender",
                    "料理棒",
                    "手持式，带切碎杯",
                    [100, 250],
                    "打汤、蒜泥、酱汁、洋葱泥；比破壁机省地方",
                    False,
                ),
                (
                    "dutch-oven",
                    "厚底炖锅",
                    "20 cm 带盖",
                    [150, 300],
                    "一次吃三天的炖菜、煮豆子",
                    False,
                ),
                (
                    "thermometer",
                    "针式温度计",
                    "—",
                    [40, 80],
                    "判断肉类中心温度，新手缩短学习曲线",
                    False,
                ),
                (
                    "grater",
                    "刨丝器 / 曼陀林",
                    "—",
                    [30, 80],
                    "切丝、刨芝士、刨柠檬皮",
                    False,
                ),
                (
                    "timer",
                    "电子定时器",
                    "—",
                    [20, 40],
                    "减少「忘了锅里还有东西」",
                    False,
                ),
            ],
        },
    ],
    "alreadyOwned": [
        (
            "fridge",
            "冰箱",
            "独立冷冻室 ≥ 40 L",
            [0, 0],
            "单人做饭的基础设施，没有它本计划不成立",
            True,
        ),
    ],
    "consumables": [
        ("kitchen-paper", "厨房纸", "擦干肉表面是煎出焦壳的前提"),
        ("freezer-bags", "冷冻保鲜袋", "分装用，比保鲜盒省空间"),
        ("foil-parchment", "锡纸 / 烘焙纸", "烤鱼、烤盘防粘"),
        ("bowls", "大碗或洗菜盆 2 个", "洗菜、拌菜、接面水"),
        ("soap-sponge", "洗洁精与海绵", "—"),
    ],
    "excluded": [
        (
            "wok-chinese",
            "中式炒锅（圆底）",
            "依赖猛火与颠锅；海外电陶炉/电磁炉火力不足，出了国就是废铁",
        ),
        (
            "pressure-cooker",
            "高压锅",
            "单人份量炖不出效果，省下的时间不值得多占一个柜子",
        ),
        ("slow-cooker", "慢炖锅", "一次至少做 4 人份，违反食量约束"),
        ("big-blender", "大破壁机", "占地方、难洗、一次打一杯；料理棒覆盖同样功能"),
        ("single-purpose", "面包机 / 酸奶机 / 豆芽机", "单一功能，一年用不到十次"),
    ],
    "summary": [
        {"scope": "起步", "includes": "第一批", "budgetCNY": [500, 1090]},
        {
            "scope": "最小可用",
            "includes": "第一批 + 空气炸锅 + 水壶",
            "budgetCNY": [880, 1840],
        },
        {"scope": "必需全套", "includes": "第一批 + 第二批", "budgetCNY": [910, 1900]},
        {"scope": "含全部可选", "includes": "三批全买", "budgetCNY": [1400, 2950]},
    ],
    "_notes": [
        "价格区间按国内电商与宜家常见档位估算，同件价差可达 3 倍",
        "差价主要落在刀和锅上：这两件取区间上限，其余取中位",
        "budgetCNY 为 [min, max]；alreadyOwned 的价格为 0",
    ],
}


def pack_equip(items):
    return [
        {"id": i, "name": n, "spec": s, "priceCNY": p, "role": r, "required": req}
        for (i, n, s, p, r, req) in items
    ]


equipment = {
    "schemaVersion": 1,
    "currency": "CNY",
    "batches": [{**b, "items": pack_equip(b["items"])} for b in EQUIP["batches"]],
    "alreadyOwned": pack_equip(EQUIP["alreadyOwned"]),
    "consumables": [
        {"id": i, "name": n, "role": r} for (i, n, r) in EQUIP["consumables"]
    ],
    "excluded": [
        {"name": n, "reason": reason} for (_id, n, reason) in EQUIP["excluded"]
    ],
    "summary": EQUIP["summary"],
    "_notes": EQUIP["_notes"],
}

dump("equipment.json", equipment)

# ---------------------------------------------------------------- recipes
# (id, name, line, group, ingredients[(id, qty)], method, minutes, portability, seasoning, key, params)
R = [
    # 蛋类
    (
        "water-fried-egg",
        "水煎蛋",
        "raw",
        "egg",
        [("eggs", "2 枚")],
        "蒸煎",
        5,
        3,
        ["salt", "black-pepper"],
        "冷锅 + 15 ml 水 + 盖盖",
        "中小火 4 分钟",
    ),
    (
        "soft-boiled-egg",
        "溏心蛋",
        "raw",
        "egg",
        [("eggs", "2 枚")],
        "煮",
        8,
        3,
        ["salt"],
        "沸水 6 分 30 秒 + 冰水 2 分钟",
        "计时从重新沸腾算",
    ),
    (
        "hard-boiled-egg",
        "全熟水煮蛋",
        "raw",
        "egg",
        [("eggs", "2 枚")],
        "煮",
        11,
        3,
        ["salt"],
        "蛋黄边缘不发绿即为合格",
        "9 分钟 + 冰水 2 分钟",
    ),
    (
        "tomato-egg",
        "番茄炒蛋",
        "raw",
        "egg",
        [("eggs", "2 枚"), ("tomato", "2 个")],
        "炒",
        12,
        3,
        ["salt"],
        "番茄先炒出沙，不加糖不加酱油",
        "盐 1 g",
    ),
    (
        "scrambled-egg",
        "西式炒蛋",
        "raw",
        "egg",
        [("eggs", "3 枚"), ("butter", "5 g")],
        "低温炒",
        6,
        3,
        ["salt", "black-pepper"],
        "全程小火，离火收尾",
        "—",
    ),
    # 禽类
    (
        "pan-chicken-breast",
        "煎鸡胸",
        "raw",
        "poultry",
        [("chicken-breast", "1 餐份")],
        "煎",
        15,
        3,
        ["salt", "black-pepper", "olive-oil"],
        "拍至 1.5 cm，静置 5 分钟",
        "中火 4 分钟 + 翻面 3 分钟",
    ),
    (
        "lemon-herb-thigh",
        "柠檬香草鸡腿",
        "raw",
        "poultry",
        [("chicken-thigh", "1–2 只"), ("lemon", "半个")],
        "烤",
        30,
        3,
        ["salt", "dried-thyme", "black-pepper"],
        "200 ℃，皮朝上不翻面",
        "带骨 25 分钟",
    ),
    (
        "shredded-chicken-salad",
        "手撕鸡沙拉",
        "raw",
        "poultry",
        [("chicken-breast", "1 餐份"), ("salad-kit", "1 袋")],
        "煮 + 拌",
        20,
        3,
        ["salt", "lemon", "olive-oil", "black-pepper"],
        "关火焖 12 分钟更嫩",
        "—",
    ),
    (
        "black-pepper-thigh",
        "黑椒鸡腿排",
        "raw",
        "poultry",
        [("chicken-thigh", "1 块去骨")],
        "煎",
        15,
        3,
        ["salt", "black-pepper"],
        "皮朝下先煎，压平",
        "中火 5 + 4 分钟",
    ),
    (
        "curry-chicken",
        "咖喱鸡（低盐）",
        "raw",
        "poultry",
        [("chicken-thigh", "2 只"), ("onion", "1 个"), ("carrot", "1 根")],
        "炖",
        30,
        3,
        ["paprika", "cumin", "salt"],
        "咖喱粉代替咖喱块（块含钠糖）",
        "—",
    ),
    (
        "poached-chicken",
        "白切鸡（简化）",
        "raw",
        "poultry",
        [("chicken-thigh", "2 只"), ("ginger", "1 块")],
        "浸煮",
        25,
        2,
        ["salt", "olive-oil"],
        "需姜葱，蘸料用盐 + 油",
        "水微沸 20 分钟",
    ),
    # 红肉
    (
        "pan-pork-chop",
        "煎猪排",
        "raw",
        "red-meat",
        [("pork-tenderloin", "1 餐份")],
        "煎",
        15,
        3,
        ["salt", "black-pepper", "olive-oil"],
        "干式盐渍 30 分钟",
        "中火 3 + 2 分钟，静置 3 分钟",
    ),
    (
        "beef-tomato-sauce",
        "牛肉末番茄酱",
        "raw",
        "red-meat",
        [("ground-beef", "1 餐份"), ("tomato", "2 个"), ("onion", "半个")],
        "炖",
        25,
        3,
        ["salt", "dried-oregano", "olive-oil"],
        "肉末炒到出油再下番茄",
        "煮 10 分钟",
    ),
    (
        "rosemary-pork",
        "迷迭香烤猪排",
        "raw",
        "red-meat",
        [("pork-tenderloin", "1 块")],
        "烤",
        25,
        3,
        ["salt", "dried-thyme", "black-pepper"],
        "200 ℃，中心 63 ℃",
        "20–25 分钟",
    ),
    (
        "onion-beef",
        "洋葱炒牛肉",
        "raw",
        "red-meat",
        [("ground-beef", "1 餐份"), ("onion", "1 个")],
        "快炒",
        12,
        3,
        ["salt", "black-pepper", "olive-oil"],
        "牛肉先滑油再回锅",
        "—",
    ),
    (
        "steamed-egg-pork",
        "肉末蒸蛋",
        "raw",
        "red-meat",
        [("ground-beef", "50 g"), ("eggs", "2 枚")],
        "蒸",
        18,
        3,
        ["salt"],
        "水蛋比 2:1，过筛去泡",
        "水开 12 分钟",
    ),
    # 鱼与水产
    (
        "pan-salmon",
        "香煎三文鱼",
        "raw",
        "fish",
        [("salmon", "1 块")],
        "煎",
        10,
        3,
        ["salt", "black-pepper", "lemon"],
        "皮朝下 4 分钟不动",
        "翻面 1 分钟",
    ),
    (
        "foil-fish",
        "锡纸烤鱼",
        "raw",
        "fish",
        [("seasoned-fish", "1 块"), ("lemon", "半个")],
        "烤",
        20,
        3,
        ["salt", "dried-thyme", "olive-oil"],
        "包锡纸 + 柠檬 + 香草",
        "200 ℃ 15 分钟",
    ),
    (
        "steamed-fish",
        "清蒸鱼排",
        "raw",
        "fish",
        [("seasoned-fish", "1 块")],
        "蒸",
        12,
        3,
        ["salt", "ginger", "olive-oil"],
        "水开上锅",
        "8 分钟",
    ),
    (
        "garlic-shrimp",
        "蒜香虾",
        "raw",
        "fish",
        [("frozen-shrimp", "1 份")],
        "煎",
        8,
        3,
        ["salt", "garlic", "olive-oil"],
        "解冻后彻底擦干",
        "中火 2 分钟/面",
    ),
    # 蔬菜
    (
        "blanched-broccoli",
        "焯西兰花",
        "raw",
        "vegetable",
        [("broccoli", "半颗")],
        "焯",
        6,
        3,
        ["salt", "olive-oil"],
        "90 秒 + 冰水",
        "水里少量盐，不影响钠摄入",
    ),
    (
        "roast-veg-tray",
        "烤蔬菜盘",
        "raw",
        "vegetable",
        [("potato", "1 个"), ("carrot", "1 根"), ("onion", "半个")],
        "烤",
        35,
        3,
        ["salt", "olive-oil", "dried-thyme"],
        "单层铺开，2 cm 块",
        "200 ℃ 25 分钟",
    ),
    (
        "garlic-bok-choy",
        "蒜蓉蒸娃娃菜",
        "raw",
        "vegetable",
        [("leafy-greens", "半把"), ("garlic", "2 瓣")],
        "蒸",
        12,
        2,
        ["salt", "olive-oil"],
        "出锅淋热油 5 ml",
        "8 分钟",
    ),
    (
        "smashed-cucumber",
        "拍黄瓜",
        "raw",
        "vegetable",
        [("cucumber", "1 根")],
        "生拌",
        8,
        3,
        ["salt", "vinegar", "garlic"],
        "盐杀水 5 分钟后挤干",
        "—",
    ),
    (
        "dry-fried-mushroom",
        "干煸菌菇",
        "raw",
        "vegetable",
        [("mushroom", "1 盒")],
        "干煸",
        12,
        3,
        ["salt", "black-pepper", "olive-oil"],
        "不加油先煸出水，再补油",
        "—",
    ),
    (
        "garlic-spinach",
        "蒜香菠菜",
        "raw",
        "vegetable",
        [("leafy-greens", "半把"), ("garlic", "2 瓣")],
        "焯 + 拌",
        8,
        3,
        ["salt", "olive-oil", "vinegar"],
        "焯后挤干水再拌",
        "—",
    ),
    (
        "roast-brussels",
        "烤抱子甘蓝",
        "raw",
        "vegetable",
        [("brussels-sprouts", "1 份")],
        "烤",
        25,
        3,
        ["salt", "olive-oil", "black-pepper"],
        "对半切，切面朝下",
        "200 ℃ 20 分钟",
    ),
    # 主食与一锅出
    (
        "one-pot-pasta",
        "一锅番茄意面",
        "raw",
        "staple",
        [("pasta", "80 g"), ("tomato", "2 个")],
        "一锅煮",
        15,
        3,
        ["salt", "olive-oil", "garlic", "dried-basil"],
        "水刚没过面",
        "前 5 分钟每 2 分钟搅一次",
    ),
    (
        "sheet-pan-chicken",
        "烤盘鸡腿蔬菜",
        "raw",
        "staple",
        [("chicken-thigh", "2 只"), ("potato", "1 个"), ("broccoli", "半颗")],
        "烤",
        45,
        3,
        ["salt", "dried-thyme", "olive-oil"],
        "分三批下",
        "200 ℃ 共 40 分钟",
    ),
    (
        "mushroom-risotto",
        "简化菌菇烩饭",
        "raw",
        "staple",
        [("rice", "70 g"), ("mushroom", "1 盒")],
        "烩",
        25,
        3,
        ["salt", "black-pepper", "olive-oil"],
        "汤分次加，持续搅拌",
        "18 分钟",
    ),
    (
        "multigrain-rice",
        "杂粮饭",
        "raw",
        "staple",
        [("rice", "75 g"), ("quinoa", "25 g")],
        "煮",
        30,
        3,
        ["salt"],
        "藜麦先冲洗去皂苷",
        "水米 1:1.2",
    ),
    # 半成品 A 即热
    (
        "semi-pizza-salad",
        "披萨 + 沙拉",
        "semi",
        "semi-A",
        [("frozen-pizza", "半张"), ("salad-kit", "1 袋")],
        "烤",
        15,
        3,
        ["salt", "olive-oil", "vinegar"],
        "烤前切半，另一半冷冻",
        "220–230 ℃ 不解冻 8–10 分钟",
    ),
    (
        "semi-dumpling-greens",
        "饺子 + 焯青菜",
        "semi",
        "semi-A",
        [("frozen-dumpling", "8 只"), ("leafy-greens", "半把")],
        "煮 + 焯",
        15,
        2,
        ["vinegar", "garlic"],
        "青菜焯水不加盐",
        "饺子浮起后再 1 分钟",
    ),
    (
        "semi-rotisserie",
        "烤鸡拆三吃",
        "semi",
        "semi-A",
        [("rotisserie-chicken", "1 只"), ("rice", "75 g")],
        "拆 + 配",
        20,
        3,
        ["salt", "black-pepper", "lemon"],
        "第 1 餐配饭+黄瓜；第 2 餐撕丝拌沙拉；第 3 餐骨架煮汤",
        "—",
    ),
    (
        "semi-shaomai-veg",
        "烧麦 + 蒸蔬菜",
        "semi",
        "semi-A",
        [("shaomai", "6 只"), ("broccoli", "半颗")],
        "蒸",
        15,
        2,
        ["salt"],
        "西兰花同锅蒸",
        "10 分钟",
    ),
    (
        "semi-frozen-pasta",
        "速冻意面 / 千层面",
        "semi",
        "semi-A",
        [("frozen-pasta-meal", "1 盒")],
        "微波或烤",
        12,
        3,
        ["black-pepper"],
        "自拌沙拉 + 柠檬水平衡",
        "按包装指示",
    ),
    # 半成品 B 装配
    (
        "semi-pizza-diy",
        "现成饼底披萨",
        "semi",
        "semi-B",
        [("pizza-dough", "半张"), ("mushroom", "半盒"), ("bell-pepper", "半个")],
        "烤",
        25,
        3,
        ["salt", "olive-oil", "dried-oregano"],
        "底酱：番茄膏 15 g + 油 5 ml + 干牛至；芝士 60–80 g（常规 150 g，减半仍拉丝）；蔬菜先干锅煸水",
        "面团回温 60 分钟；薄底 200–220 ℃ 8–12 分钟，厚底 190 ℃ 15 分钟；边缘金黄、底部有焦痕即熟",
    ),
    (
        "semi-taco",
        "墨西哥卷",
        "semi",
        "semi-B",
        [("tortilla", "2 张"), ("chicken-breast", "1 餐份"), ("salad-kit", "1 袋")],
        "煎 + 装配",
        20,
        3,
        ["salt", "lemon", "black-pepper"],
        "酸奶酱代替酸奶油",
        "—",
    ),
    (
        "semi-pita",
        "皮塔饼夹烤肉",
        "semi",
        "semi-B",
        [("pita", "2 个"), ("chicken-thigh", "1 只"), ("tomato", "1 个")],
        "煎 + 装配",
        20,
        3,
        ["salt", "black-pepper", "olive-oil"],
        "洋葱番茄切丝生拌",
        "—",
    ),
    (
        "semi-pasta-tomato",
        "意面 + 自炒番茄底",
        "semi",
        "semi-B",
        [("pasta", "80 g"), ("tomato", "2 个"), ("garlic", "2 瓣")],
        "煮 + 炒",
        20,
        3,
        ["salt", "olive-oil", "dried-basil"],
        "留一杯面水做乳化",
        "al dente",
    ),
    (
        "semi-salad-protein",
        "净菜沙拉 + 自加蛋白",
        "semi",
        "semi-B",
        [("salad-kit", "1 袋"), ("eggs", "2 枚")],
        "装配",
        12,
        3,
        ["salt", "olive-oil", "vinegar"],
        "自带酱包只用 1/3",
        "—",
    ),
    (
        "semi-focaccia",
        "佛卡夏",
        "semi",
        "semi-B",
        [("pizza-dough", "半张")],
        "烤",
        30,
        2,
        ["salt", "olive-oil", "dried-thyme"],
        "粗盐 0.5 g，手指压坑",
        "220 ℃ 15 分钟",
    ),
    # 半成品 C 拆包
    (
        "semi-stirfry",
        "小炒肉（拆包）",
        "semi",
        "semi-C",
        [("stirfry-kit", "1 袋")],
        "炒",
        12,
        2,
        ["salt", "garlic", "chili-flakes"],
        "只用肉和配菜，酱包丢弃",
        "盐 0.8 g 重调",
    ),
    (
        "semi-marinated-chicken",
        "煎调味鸡胸",
        "semi",
        "semi-C",
        [("marinated-chicken", "1 餐份")],
        "煎",
        15,
        3,
        ["black-pepper", "lemon"],
        "厨房纸擦掉表面酱料，不冲洗",
        "中火 4 + 3 分钟",
    ),
    (
        "semi-seasoned-fish",
        "调味鱼排",
        "semi",
        "semi-C",
        [("seasoned-fish", "1 块")],
        "煎",
        12,
        3,
        ["lemon", "black-pepper"],
        "擦干表面直接煎",
        "皮朝下 4 分钟",
    ),
]

# 每份用量 → 生重克数。键与 R 里的用量写法逐字对应，漏一项下面就会报错。
# 「1 餐份」取 ingredients.json 的 perMealG 中值；带骨鸡腿按可食部计（1 只去骨约 75 g）。
GRAMS = {
    ("eggs", "2 枚"): 100,
    ("eggs", "3 枚"): 150,
    ("chicken-breast", "1 餐份"): 137,
    ("chicken-thigh", "1 只"): 75,
    ("chicken-thigh", "1–2 只"): 112,
    ("chicken-thigh", "2 只"): 150,
    ("chicken-thigh", "1 块去骨"): 130,
    ("pork-tenderloin", "1 块"): 200,
    ("pork-tenderloin", "1 餐份"): 112,
    ("ground-beef", "1 餐份"): 100,
    ("ground-beef", "50 g"): 50,
    ("salmon", "1 块"): 175,
    ("seasoned-fish", "1 块"): 150,
    ("frozen-shrimp", "1 份"): 100,
    ("marinated-chicken", "1 餐份"): 130,
    ("rotisserie-chicken", "1 只"): 450,
    ("butter", "5 g"): 5,
    ("leafy-greens", "半把"): 210,
    ("broccoli", "半颗"): 160,
    ("tomato", "1 个"): 110,
    ("tomato", "2 个"): 220,
    ("potato", "1 个"): 200,
    ("onion", "1 个"): 150,
    ("onion", "半个"): 75,
    ("carrot", "1 根"): 80,
    ("cucumber", "1 根"): 200,
    ("bell-pepper", "半个"): 75,
    ("brussels-sprouts", "1 份"): 100,
    ("salad-kit", "1 袋"): 175,
    ("mushroom", "1 盒"): 175,
    ("mushroom", "半盒"): 90,
    ("garlic", "2 瓣"): 10,
    ("ginger", "1 块"): 15,
    ("lemon", "半个"): 50,
    ("rice", "70 g"): 70,
    ("rice", "75 g"): 75,
    ("pasta", "80 g"): 80,
    ("quinoa", "25 g"): 25,
    ("frozen-pizza", "半张"): 150,
    ("pizza-dough", "半张"): 125,
    ("tortilla", "2 张"): 120,
    ("pita", "2 个"): 110,
    ("frozen-dumpling", "8 只"): 200,
    ("shaomai", "6 只"): 150,
    ("frozen-pasta-meal", "1 盒"): 300,
    ("stirfry-kit", "1 袋"): 350,
}

# 每种做法默认用油（ml），按做法给，不按调味表给——油不一定列在 seasoning 里
OIL_ML = {
    "烤": 5,
    "煎": 10,
    "煎 + 装配": 10,
    "蒸": 0,
    "蒸煎": 5,
    "煮": 0,
    "一锅煮": 0,
    "煮 + 拌": 8,
    "煮 + 焯": 0,
    "煮 + 炒": 10,
    "浸煮": 0,
    "炒": 10,
    "快炒": 10,
    "低温炒": 10,
    "干煸": 8,
    "炖": 8,
    "烩": 8,
    "焯": 3,
    "焯 + 拌": 8,
    "生拌": 10,
    "装配": 0,
    "拆 + 配": 0,
    "微波或烤": 3,
}
OIL_KCAL_PER_ML = rules.OIL_KCAL_PER_ML
OIL_FAT_PER_ML = rules.OIL_FAT_PER_ML
SALT_G_PER_DISH = rules.DISH_SALT_G

# 一份菜谱实际出几餐。大多数是 1，整只烤鸡拆三吃、整张披萨分两餐这类要说明。
SERVINGS = {"semi-rotisserie": 3}

NUTRI_ALL = {i: (KCAL[i][0], *MACRO[i]) for i in KCAL}
NUTRI_ALL |= {i: ((PANTRY_KCAL[i] or 0), *PANTRY_MACRO[i]) for i in PANTRY_KCAL}


def recipe_nutrition(rid, ings, method, seasoning):
    """按用量克数 × 每 100 g 宏量值折算；油与盐按统一规则估算，不逐菜手写。"""
    grams = kcal = p = f = c = 0.0
    for iid, qty in ings:
        g = GRAMS.get((iid, qty))
        if g is None:
            raise SystemExit(f"{rid}: 缺用量克数：{iid} / {qty}")
        k100, p100, f100, c100 = NUTRI_ALL[iid]
        grams += g
        kcal += k100 * g / 100
        p += p100 * g / 100
        f += f100 * g / 100
        c += c100 * g / 100
    if method not in OIL_ML:
        raise SystemExit(f"{rid}: 缺做法油脂默认量：{method}")
    oil = OIL_ML[method]
    kcal += oil * OIL_KCAL_PER_ML
    f += oil * OIL_FAT_PER_ML
    salt = SALT_G_PER_DISH if "salt" in seasoning else 0.0
    n = SERVINGS.get(rid, 1)
    return {
        "servings": n,
        "servingG": round(grams / n),
        "kcal": round(kcal / n),
        "proteinG": round(p / n, 1),
        "fatG": round(f / n, 1),
        "carbG": round(c / n, 1),
        "sodiumMg": round(salt * 400 / n),
        "oilMl": round(oil / n, 1),
    }


# 每道菜的字段类型不一（id 是字符串、minutes 是整数、nutrition 是嵌套对象），
# 下面还要就地追加 role / proteinAdequate，故按异构字典声明，不做 TypedDict。
recipe_items: list[dict[str, Any]] = [
    {
        "id": i,
        "name": n,
        "line": line,
        "group": g,
        "ingredients": [
            {"id": iid, "qty": q, "g": GRAMS[(iid, q)]} for (iid, q) in ings
        ],
        "method": m,
        "minutes": mins,
        "portability": p,
        "seasoning": sea,
        "key": k,
        "params": params,
        "nutrition": recipe_nutrition(i, ings, m, sea),
    }
    for (i, n, line, g, ings, m, mins, p, sea, k, params) in R
]

# 主菜 / 配菜按「在餐盘里占哪一格」分，不按蛋白克数分：
# 蛋白组（蛋、禽、红肉、鱼）填蛋白那一格，蔬菜填半盘那一格；半成品按蛋白量判，
# 因为即热类里既有当饭吃的披萨也有只算菜的沙拉。
PROTEIN_GROUPS = {"egg", "poultry", "red-meat", "fish"}
for _it in recipe_items:
    g = _it["group"]
    if g == "staple":
        _it["role"] = "staple"
    elif g.startswith("semi"):
        _it["role"] = (
            "main"
            if _it["nutrition"]["kcal"] >= 350 or _it["nutrition"]["proteinG"] >= 20
            else "side"
        )
    else:
        _it["role"] = "main" if g in PROTEIN_GROUPS else "side"
    _it["proteinAdequate"] = _it["nutrition"]["proteinG"] >= 20

recipes = {
    "schemaVersion": 2,
    "generatedFrom": ["references/menu.md", "references/seasoning.md"],
    "portabilityScale": {
        "3": "海外超市可直接买到全部原料，做法不受火力限制",
        "2": "需要亚超补充 1 项",
        "1": "依赖中式食材或猛火，仅作过渡",
    },
    "roleRule": "group=staple 记 staple；蛋白组（蛋/禽/红肉/鱼）记 main，蔬菜记 side；"
    "半成品按「每份 ≥ 350 kcal 或蛋白 ≥ 20 g」记 main，其余 side——一份披萨能当一餐，"
    "一份沙拉不能。proteinAdequate 另标每份蛋白是否达 20 g",
    "items": recipe_items,
    "_notes": [
        "line 枚举：raw（从原料做起）/ semi（半成品）",
        "seasoning 与 ingredients 均可引用 ingredients.items 或 ingredients.pantry，两者合并为一个命名空间",
        "portability 见 portabilityScale",
        "nutrition 由脚本折算：用量克数 × ingredients/pantry 的每 100 g 宏量值，油按做法默认 ml、盐按每道菜 1 g 计",
        "servingG 为每份生重；含骨、含壳的食材按可食部计，整只烤鸡这类多餐菜用 servings 记份数",
        "ingredients[].g 是该行用量的生重克数，与 nutrition 同源，可直接用于算采购量",
        "半成品自带的钠未计入 sodiumMg，只计自己加的那 1 g 盐",
    ],
}

dump("recipes.json", recipes)

# ---------------------------------------------------------------- plan

# ---------- overseas.json：references/overseas.md 的对照表 ----------

HABITS = [
    (
        "no-wok-hei",
        "依赖爆炒",
        "海外租房多为电陶炉 / 电磁炉，火力约为家用燃气的一半；开放式厨房油烟机吸力弱，爆炒会触发烟感",
        "平底锅煎、烤箱烤、蒸。三种都不依赖瞬间高温",
    ),
    (
        "soy-for-umami",
        "用酱油找咸鲜",
        "亚超有货但贵，且是钠的主要来源",
        "盐 + 煎褐变 + 香菇水，见 references/seasoning.md 的四件套",
    ),
    (
        "whole-fish-bones",
        "买整鱼、砍骨头",
        "海外超市几乎只卖 fillet / chop / 已分切，肉铺另收费",
        "从现在起只买分切好的排和块",
    ),
    (
        "jin-estimate",
        "按「斤」估量",
        "海外按 g / lb / oz，超市标价签是每磅单价",
        "建立克数直觉：1 斤 = 500 g ≈ 1.1 lb，一人一餐肉 ≈ 1/4 lb",
    ),
    (
        "salt-by-feel",
        "「适量」放盐",
        "手感依赖固定品牌的咸度，换国家就失准",
        "用 2 g 勺定量，建立绝对量感",
    ),
    (
        "leftovers-out",
        "剩菜放到睡前才收",
        "多数国家对食品安全的公众教育是「2 小时法则」",
        "吃完 2 小时内入冷藏",
    ),
    (
        "one-board",
        "一块砧板切到底",
        "生熟交叉污染是租房合住场景的常见冲突点",
        "生熟分色，从这个月开始",
    ),
    (
        "blazing-oil",
        "大火热油滑锅",
        "不粘锅 + 高温 = 涂层分解；海外锅具多为不粘",
        "中火，油温控制在微微起纹",
    ),
]

# (id, 中式, 海外对应, 备注, 需亚超, refId)
OVERSEAS_ITEMS = [
    (
        "chicken-breast",
        "鸡胸肉",
        "chicken breast fillet",
        "更厚，需要拍平",
        False,
        "chicken-breast",
    ),
    (
        "chicken-thigh",
        "鸡腿",
        "chicken thigh（bone-in / boneless）",
        "带骨更便宜，风味更好",
        False,
        "chicken-thigh",
    ),
    (
        "pork-loin",
        "猪里脊",
        "pork loin / pork tenderloin",
        "后者更嫩更细",
        False,
        "pork-tenderloin",
    ),
    ("pork-chop", "猪排", "pork chop", "直接对应第 3 周的训练", False, None),
    (
        "ground-beef",
        "牛肉末",
        "ground beef（5% / 15% fat）",
        "低脂款适合番茄酱",
        False,
        "ground-beef",
    ),
    ("salmon", "三文鱼", "salmon fillet", "常见带皮，正好练皮朝下", False, "salmon"),
    (
        "white-fish",
        "鳕鱼 / 鲈鱼",
        "cod / sea bass fillet",
        "无刺，适合锡纸烤",
        False,
        None,
    ),
    (
        "leafy-greens",
        "叶菜（青菜、菠菜）",
        "spinach、kale、Swiss chard",
        "口感不同但处理法通用",
        False,
        "leafy-greens",
    ),
    ("broccoli", "西兰花", "broccoli", "完全对应", False, "broccoli"),
    (
        "baby-bok-choy",
        "娃娃菜",
        "baby bok choy（亚超）或 romaine 心",
        "蒸的替代品很多",
        True,
        "leafy-greens",
    ),
    ("cucumber", "黄瓜", "cucumber", "注意欧洲多为短黄瓜，水分更高", False, "cucumber"),
    (
        "mushroom",
        "菌菇",
        "cremini / button mushroom",
        "干煸效果更好",
        False,
        "mushroom",
    ),
    (
        "potato",
        "土豆",
        "potato（floury / waxy 两类）",
        "烤用 floury，煮用 waxy",
        False,
        "potato",
    ),
    (
        "tomato",
        "番茄",
        "tomato + canned diced tomatoes",
        "淡季用罐头，选无盐款",
        False,
        "tomato",
    ),
    ("tofu", "豆腐", "firm / extra-firm tofu（亚超）", "需压水", True, "tofu"),
    (
        "rice",
        "大米",
        "jasmine / basmati",
        "水米比略有差异，jasmine 更接近国内口感",
        False,
        "rice",
    ),
    ("flour", "面粉", "plain flour / all-purpose flour", "", False, None),
    ("cornstarch", "淀粉", "cornstarch", "勾芡、嫩肉通用", False, "cornstarch"),
]

# (id, 中式, 海外对应, 转换关系, role, 需亚超, refId, 替代品, 备注)
OVERSEAS_SEASONINGS = [
    (
        "light-soy",
        "生抽",
        "light soy sauce（亚超）或直接弃用",
        "10 ml ≈ 1.5–1.8 g 盐",
        "drop",
        True,
        None,
        [],
        "钠的主要来源，本计划不备",
    ),
    (
        "dark-soy",
        "老抽",
        "dark soy sauce",
        "只上色，不必备",
        "drop",
        False,
        None,
        [],
        "颜色改由高温煎褐变提供",
    ),
    (
        "oyster-sauce",
        "蚝油",
        "oyster sauce",
        "钠高，建议不用",
        "drop",
        False,
        None,
        [],
        "鲜味改由洋葱泥 + 帕玛森提供",
    ),
    (
        "doubanjiang",
        "豆瓣酱",
        "红椒粉 + 蒜 + chili flakes",
        "风味不同，但辣度与香气可替代",
        "substitute",
        False,
        None,
        ["paprika", "garlic", "chili-flakes"],
        "",
    ),
    (
        "rice-vinegar",
        "米醋",
        "rice vinegar / apple cider vinegar",
        "1:1",
        "keep",
        False,
        "vinegar",
        [],
        "",
    ),
    (
        "aged-vinegar",
        "陈醋",
        "balsamic（风味差异大，慎用）",
        "",
        "substitute",
        False,
        None,
        [],
        "甜度更高，用量减半",
    ),
    (
        "sichuan-pepper",
        "花椒",
        "Sichuan peppercorn（亚超）",
        "非必需",
        "keep",
        True,
        None,
        [],
        "optional",
    ),
    (
        "chicken-bouillon",
        "鸡精",
        "干香菇 + 番茄 + 帕玛森",
        "",
        "substitute",
        False,
        None,
        ["dried-mushroom", "tomato"],
        "见 01 的鲜味阶梯",
    ),
    (
        "white-sugar",
        "白糖",
        "不替代，直接去掉",
        "",
        "drop",
        False,
        None,
        [],
        "甜味只从洋葱、胡萝卜、南瓜、番茄、玉米里取",
    ),
    ("cornstarch", "淀粉", "cornstarch", "1:1", "keep", False, "cornstarch", [], ""),
    (
        "cooking-wine",
        "料酒",
        "dry white wine / 米酒",
        "1:1，或直接省略",
        "keep",
        False,
        None,
        [],
        "optional",
    ),
    (
        "olive-oil",
        "橄榄油",
        "olive oil（欧洲极便宜）",
        "",
        "keep",
        False,
        "olive-oil",
        [],
        "日常用普通款，出锅淋用 extra virgin",
    ),
]

# (中式, 公制值, 公制单位, 英制值, 英制单位)
UNITS = [
    ("1 斤", 500, "g", 1.1, "lb"),
    ("1 两", 50, "g", 1.76, "oz"),
    ("1 汤匙", 15, "ml", 1, "tbsp"),
    ("1 茶匙", 5, "ml", 1, "tsp"),
    ("1 杯（米）", 180, "g", None, None),
]

# (用途, 上下火 ℃, 风扇 ℃, 华氏 ℉)
OVEN_TEMPS = [
    ("烤肉、烤根茎", 200, 180, 400),
    ("烤鱼、烤蔬菜", 190, 170, 375),
    ("低温复热", 160, 140, 325),
    ("上色收尾", 220, 200, 425),
]

# (id, 约束, 影响, 应对)
CONSTRAINTS = [
    (
        "ceramic-hob",
        "电陶炉升温慢、降温也慢",
        "无法「锅气」，但蓄热好，适合炖",
        "预热时间给足 3–5 分钟",
    ),
    (
        "induction",
        "电磁炉只认铁磁锅",
        "铝锅、部分不锈钢锅不能用",
        "买锅前确认 induction-ready",
    ),
    ("smoke-alarm", "烟感器敏感", "煎到冒烟会响", "控温在中火，用烤箱替代高温煎"),
    (
        "open-kitchen",
        "开放式厨房",
        "油烟会附着在沙发和衣物上",
        "蒸、煮、烤优先；煎完立刻开窗",
    ),
    (
        "rental-appliances",
        "租房不能改设备",
        "缺烤箱、缺抽油烟机的情况常见",
        "一台空气炸锅可以覆盖 80% 的烤制需求",
    ),
    ("small-sink", "水池小、无沥水架", "洗菜效率低", "用滤网 + 大碗替代"),
]

CHECKLIST = [
    ("c1", "不看菜谱能做出一荤两素一主食，且不用酱油"),
    ("c2", "能在没有温度计的情况下判断鸡胸是否熟透（按压弹性 + 断面）"),
    ("c3", "能在只有一口平底锅的情况下完成一餐"),
    ("c4", "拿到任何一种陌生蔬菜，能判断该焯 / 烤 / 蒸 / 生拌"),
    ("c5", "面对一个只有电陶炉和微波炉的厨房，能设计出一周菜单"),
]

# 半成品层面的中外对照（references/semi.md），与原料层的对照分开存放
# (id, 国内, 海外对应, 备注, 每份可拆餐数, 需亚超, 对应菜谱 id)
SEMI_PRODUCTS = [
    (
        "frozen-pizza",
        "冷冻披萨",
        "frozen pizza",
        "更便宜，钠也更高，一律按 2 餐算",
        (2, 2),
        False,
        ["semi-pizza-salad"],
    ),
    (
        "pizza-base",
        "现成饼底",
        "pizza dough（冷藏柜）/ pita / naan",
        "Trader Joe's、Tesco 冷藏柜常备",
        None,
        False,
        ["semi-pizza-diy", "semi-focaccia"],
    ),
    (
        "tortilla",
        "墨西哥饼皮",
        "tortilla（flour / corn）",
        "极便宜，是替代饼底的首选",
        None,
        False,
        ["semi-taco", "semi-pita"],
    ),
    (
        "frozen-dumpling",
        "速冻饺子",
        "frozen dumplings（亚超）",
        "贵，作为偶发而非日常",
        None,
        True,
        ["semi-dumpling-greens"],
    ),
    (
        "rotisserie-chicken",
        "熟食烤鸡",
        "rotisserie chicken",
        "海外半成品之王：一只约 5 美元 / 5 英镑，可拆 3–4 餐",
        (3, 4),
        False,
        ["semi-rotisserie"],
    ),
    (
        "pasta-sauce",
        "意面酱",
        "jarred pasta sauce",
        "必选 no-salt-added / low-sodium 款",
        None,
        False,
        ["semi-pasta-tomato"],
    ),
    (
        "salad-kit",
        "净菜沙拉包",
        "salad kit",
        "酱包只用 1/3",
        (1, 1),
        False,
        ["semi-salad-protein"],
    ),
    (
        "stir-fry-mix",
        "半成品小炒包",
        "frozen stir-fry mix",
        "只有菜，无酱，比国内版本更干净",
        None,
        False,
        ["semi-stirfry"],
    ),
    (
        "frozen-veg",
        "速冻蔬菜",
        "frozen peas / mixed veg",
        "单人的稳定蔬菜来源，不受季节影响",
        None,
        False,
        [],
    ),
    (
        "canned",
        "罐头",
        "canned beans / tuna / tomatoes",
        "选水浸 / 无盐款，pantry 的核心",
        None,
        False,
        [],
    ),
]

overseas = {
    "schemaVersion": 1,
    "generatedFrom": ["references/overseas.md"],
    "sourcingPrinciple": "能在海外主超买到的，就不在亚超买。亚超的东西贵、周转慢、且大部分是钠糖重灾区。",
    "habits": [
        {"id": h, "habit": habit, "why": why, "instead": instead}
        for (h, habit, why, instead) in HABITS
    ],
    "ingredients": [
        {
            "id": i,
            "zh": zh,
            "overseas": en,
            "note": note or None,
            "asianStore": asian,
            "refId": ref,
        }
        for (i, zh, en, note, asian, ref) in OVERSEAS_ITEMS
    ],
    "seasonings": [
        {
            "id": i,
            "zh": zh,
            "overseas": en,
            "conversion": conv or None,
            "role": role,
            "asianStore": asian,
            "refId": ref,
            "replacedBy": repl,
            "note": note or None,
        }
        for (i, zh, en, conv, role, asian, ref, repl, note) in OVERSEAS_SEASONINGS
    ],
    "semiProducts": [
        {
            "id": i,
            "zh": zh,
            "overseas": en,
            "mealsPerPack": ([m[0], m[1]] if m else None),
            "asianStore": asian,
            "recipeIds": recs,
            "note": note,
        }
        for (i, zh, en, note, m, asian, recs) in SEMI_PRODUCTS
    ],
    "units": [
        {
            "zh": zh,
            "metric": {"value": m, "unit": mu},
            "imperial": ({"value": iv, "unit": iu} if iu else None),
        }
        for (zh, m, mu, iv, iu) in UNITS
    ],
    "oven": {
        "convectionDeltaC": 20,
        "note": "英国与欧洲大陆的租房烤箱默认是风扇烤箱（标 fan），按 fanC 设温；北美多为上下火。",
        "temperatures": [
            {"use": use, "conventionalC": conv, "fanC": fan, "fahrenheit": f}
            for (use, conv, fan, f) in OVEN_TEMPS
        ],
    },
    "constraints": [
        {"id": i, "constraint": c, "impact": im, "mitigation": mg}
        for (i, c, im, mg) in CONSTRAINTS
    ],
    "checklist": [{"id": i, "item": it} for (i, it) in CHECKLIST],
    "checklistNote": "第 5 条最难。解法不是多学菜谱，是把处理法而不是菜名记在脑子里"
    "——记「烤 200 ℃ 25 分钟」，而不是记「烤蔬菜盘」。",
    "_notes": [
        "ingredients[].refId 指向 ingredients.json 的 items[] 或 pantry[]，可为 null（不在 39 项采购表内）",
        "refId 不唯一：娃娃菜与叶菜同归 leafy-greens，join 时注意去重",
        "seasonings[].role 枚举：keep（1:1 可直接换）/ substitute（换的是做法不是品牌）/ drop（出国即弃用）",
        "seasonings[].replacedBy 引用 ingredients.json 的命名空间",
        "asianStore 为 true 表示该品类海外主超买不到，需亚超",
        "semiProducts[] 是半成品层面的对照（见 references/semi.md），与 ingredients[]、seasonings[] 的原料层分开存放",
        "semiProducts[].recipeIds 指向 recipes.json 的 items[]，可为空（速冻蔬菜、罐头是原料式半成品，无固定菜谱）",
        "semiProducts[].mealsPerPack 为 null 表示原表未给可拆餐数",
        "units[].imperial 可为 null（杯装米无英制对应）",
        "oven.temperatures[].fahrenheit 取刻度盘整数档，与 ℃ 精确换算有 ±4 ℉ 误差，按档位设即可",
        "conversion / note 为 null 表示原表该格为「—」",
    ],
}

dump("overseas.json", overseas)

# ---------- sodium.json：references/seasoning.md 的钠含量对照 ----------
SALT_TO_SODIUM = rules.SALT_TO_SODIUM
DAILY_SALT_LIMIT_G = rules.DAILY_SALT_G
DAILY_SODIUM_LIMIT_MG = round(rules.salt_to_sodium(DAILY_SALT_LIMIT_G))

# (id, 名称, 用量, 单位, 约量, 质量 g 区间, 折合食盐 g 区间, pantryId, overseasId, 备注)
SODIUM = [
    (
        "light-soy",
        "生抽",
        10,
        "ml",
        "约 1 汤匙",
        (12.0, 12.0),
        (1.5, 1.8),
        None,
        "light-soy",
        "钠的主要来源；本计划不备",
    ),
    (
        "dark-soy",
        "老抽",
        10,
        "ml",
        None,
        (12.5, 12.5),
        (1.4, 1.4),
        None,
        "dark-soy",
        "只提供颜色，改由高温煎褐变",
    ),
    (
        "oyster-sauce",
        "蚝油",
        10,
        "g",
        None,
        (10.0, 10.0),
        (1.1, 1.1),
        None,
        "oyster-sauce",
        "鲜味改由洋葱泥 + 帕玛森",
    ),
    (
        "doubanjiang",
        "豆瓣酱",
        15,
        "g",
        None,
        (15.0, 15.0),
        (1.8, 1.8),
        None,
        "doubanjiang",
        "辣度与香气可用红椒粉 + 蒜替代",
    ),
    (
        "chicken-bouillon",
        "鸡精",
        3,
        "g",
        None,
        (3.0, 3.0),
        (1.5, 1.5),
        None,
        "chicken-bouillon",
        "与 10 ml 生抽同一当量，只要 3 g——钠密度最高的一项",
    ),
    (
        "salt",
        "食盐",
        1,
        "g",
        None,
        (1.0, 1.0),
        (1.0, 1.0),
        "salt",
        None,
        "唯一不可替代的底味，唯一可以精确计量的一项",
    ),
    (
        "miso",
        "味噌",
        10,
        "g",
        None,
        (10.0, 10.0),
        (1.2, 1.2),
        None,
        None,
        "海外易得，但仍是高钠发酵酱，每次限 10 g",
    ),
    (
        "parmesan",
        "帕玛森芝士碎",
        10,
        "g",
        None,
        (10.0, 10.0),
        (0.3, 0.3),
        None,
        None,
        "鲜味密度最高：钠约为生抽的五到六分之一",
    ),
]

# md 表里印的占比，用于反查折算是否自洽
EXPECTED_PCT = {
    "light-soy": (30, 36),
    "dark-soy": (28, 28),
    "oyster-sauce": (22, 22),
    "doubanjiang": (36, 36),
    "chicken-bouillon": (30, 30),
    "salt": (20, 20),
    "miso": (24, 24),
    "parmesan": (6, 6),
}


def _round100(v):
    return round(v / 100.0) * 100


def _num(v):
    """整数值的浮点写成整数，避免 JSON 里出现 12.0 这类噪音。"""
    return int(v) if float(v).is_integer() else v


def _sodium_item(i, zh, amt, unit, approx, mass, salt, pantry_id, overseas_id, note):
    na = [round(s * SALT_TO_SODIUM) for s in salt]
    pct = [round(n / DAILY_SODIUM_LIMIT_MG * 100) for n in na]
    if tuple(pct) != EXPECTED_PCT[i]:
        raise SystemExit(f"{i}: 折算占比 {pct} 与 md 表 {EXPECTED_PCT[i]} 不符")
    return {
        "id": i,
        "name": zh,
        "refAmount": {"value": amt, "unit": unit, "approx": approx},
        "refMassG": [_num(mass[0]), _num(mass[1])],
        "saltEquivalentG": [_num(salt[0]), _num(salt[1])],
        "sodiumMg": na,
        "percentOfDailyLimit": pct,
        "sodiumMgPer100g": [
            _round100(na[0] / mass[0] * 100),
            _round100(na[1] / mass[1] * 100),
        ],
        "pantryId": pantry_id,
        "overseasId": overseas_id,
        "note": note,
    }


sodium = {
    "schemaVersion": 1,
    "generatedFrom": ["references/seasoning.md"],
    "conversion": {
        "saltGToSodiumMg": SALT_TO_SODIUM,
        "dailySaltLimitG": DAILY_SALT_LIMIT_G,
        "dailySodiumLimitMg": DAILY_SODIUM_LIMIT_MG,
        "basis": "1 g 盐 = 400 mg 钠（NaCl 中钠的质量分数 39.3%，取整）；日上限取《中国居民膳食指南》5 g 盐",
    },
    "items": [_sodium_item(*row) for row in SODIUM],
    "_notes": [
        "sodiumMg 与 percentOfDailyLimit 均由 saltEquivalentG 折算，不单独手写",
        "refMassG 为用量换算成质量的估计（生抽密度约 1.2 g/ml，老抽约 1.25），仅用于算 sodiumMgPer100g",
        "sodiumMgPer100g 是横向比较用的钠密度，取整到百位；它才反映「同样重量谁更咸」",
        "pantryId 指向 ingredients.json 的 pantry[]，可为 null（生抽、蚝油等不在常备清单里）",
        "overseasId 指向 overseas.json 的 seasonings[]，可为 null（帕玛森、味噌不在中外对照表）",
        "帕玛森实测产品约 1500–1600 mg 钠/100 g（10 g ≈ 150 mg），表内 0.3 g 盐为保守取整",
    ],
}
dump("sodium.json", sodium)

# ---------------------------------------------------------------- market
# ---------- market.json：references/market.md 的价格系数 ----------
# 价格只用于排序与预算区间，不是报价。系数是量级估计：机制（供给量、储运半径、
# 渠道加价率）方向可靠，具体数值以价签为准，实购后回填 MARKET_BASE。

# 标签要短：它要进终端表格，长名字会把表撑到屏幕外，成员关系写在 references/market.md
CLASSES = {
    "leafy": "叶菜与净菜",
    "fruity-veg": "果菜",
    "root": "根茎",
    "fruit": "水果",
    "protein": "肉蛋奶豆",
    "staple": "主食干货",
    "semi": "半成品",
}

# (id, 品类, [单包价下限, 上限])：单包价按 ingredients.pack 的一个包装单元计，
# 锚定「一线城市、渠道中立」，未含渠道与地区加价——那两项由系数乘上去
MARKET_BASE = [
    # ---- 叶菜与净菜 ----
    ("leafy-greens", "leafy", [3.5, 7]),
    ("salad-kit", "leafy", [8, 13]),
    ("mushroom", "leafy", [5.5, 9.5]),
    ("brussels-sprouts", "leafy", [7.5, 13]),
    # ---- 果菜 ----
    ("broccoli", "fruity-veg", [4.5, 7.5]),
    ("tomato", "fruity-veg", [4, 8]),
    ("cucumber", "fruity-veg", [3.5, 6.5]),
    ("bell-pepper", "fruity-veg", [5.5, 9.5]),
    # ---- 根茎 ----
    ("potato", "root", [3.5, 6.5]),
    ("onion", "root", [3.5, 6.5]),
    ("carrot", "root", [3.5, 6.5]),
    # ---- 水果 ----
    ("fruit", "fruit", [6, 12]),
    ("cut-fruit", "fruit", [8, 15]),
    ("lemon", "fruit", [2.5, 5]),
    # ---- 蛋白 ----
    ("chicken-breast", "protein", [11, 17]),
    ("pork-tenderloin", "protein", [16, 26]),
    ("ground-beef", "protein", [16, 24]),
    ("salmon", "protein", [28, 42]),
    ("chicken-thigh", "protein", [15, 24]),
    ("pork-shoulder", "protein", [18, 28]),
    ("eggs", "protein", [9, 13]),
    ("tofu", "protein", [2.5, 4.5]),
    ("butter", "protein", [15, 25]),
    ("frozen-shrimp", "protein", [24, 38]),
    # ---- 主食 ----
    ("rice", "staple", [20, 45]),
    ("pasta", "staple", [8, 15]),
    ("oats", "staple", [12, 20]),
    ("quinoa", "staple", [18, 32]),
    # ---- 半成品 ----
    ("frozen-pizza", "semi", [15, 28]),
    ("pizza-dough", "semi", [7, 13]),
    ("tortilla", "semi", [12, 20]),
    ("frozen-dumpling", "semi", [12, 22]),
    ("rotisserie-chicken", "semi", [25, 40]),
    ("shaomai", "semi", [11, 19]),
    ("frozen-pasta-meal", "semi", [17, 28]),
    ("marinated-chicken", "semi", [14, 24]),
    ("seasoned-fish", "semi", [19, 32]),
    ("stirfry-kit", "semi", [12, 20]),
    ("pita", "semi", [8, 14]),
]

# 渠道系数：相对「渠道中立」价。盒马贵在包装精度，淘小胖便宜的代价是包装大
CHANNELS = [
    (
        "hemaxian",
        "盒马鲜生",
        [1.15, 1.25],
        "溢价买的是「一盒正好一两餐」，不用自己分装",
    ),
    (
        "taoxiaopang",
        "淘小胖",
        [0.8, 0.95],
        "单价最低，但包装大，损耗要摊进去才是真便宜",
    ),
    ("xianfeng", "鲜丰", [1.0, 1.1], "只对水果有价格优势，别在这里买肉和菜"),
]

# 地区系数：相对一线城市。产地城市的低价值在叶菜与水果上最明显，蛋白几乎不降
LOCATIONS = [
    ("tier1", "一线城市", [1.0, 1.0], "基准"),
    ("tier2", "新一线 / 二线", [0.88, 0.96], "物流半径短一点，叶菜便宜得最明显"),
    ("origin", "产地城市", [0.8, 0.9], "叶菜与水果便宜，蛋白与半成品降幅很小"),
]

# 12 个月，1 月起；区间 [下限, 上限]。应季月份买得便宜，反季贵在设施与长途运输
SEASONS = {
    "leafy": [
        [1.3, 1.65],
        [1.25, 1.55],
        [0.9, 1.05],
        [0.85, 1.0],
        [0.85, 1.0],
        [1.0, 1.2],
        [1.15, 1.4],
        [1.15, 1.4],
        [0.9, 1.05],
        [0.85, 1.0],
        [0.9, 1.1],
        [1.25, 1.55],
    ],
    "fruity-veg": [
        [1.2, 1.45],
        [1.15, 1.4],
        [1.0, 1.15],
        [0.9, 1.05],
        [0.9, 1.05],
        [0.88, 1.02],
        [0.88, 1.02],
        [0.85, 1.0],
        [0.9, 1.05],
        [0.95, 1.1],
        [1.05, 1.25],
        [1.15, 1.4],
    ],
    "root": [
        [1.05, 1.1],
        [1.05, 1.1],
        [0.95, 1.05],
        [0.95, 1.05],
        [0.95, 1.05],
        [0.95, 1.05],
        [0.95, 1.05],
        [0.95, 1.05],
        [0.9, 1.0],
        [0.9, 1.0],
        [0.9, 1.0],
        [1.0, 1.1],
    ],
    "fruit": [
        [1.4, 1.8],
        [1.4, 1.8],
        [1.15, 1.4],
        [1.0, 1.25],
        [0.9, 1.1],
        [0.75, 0.95],
        [0.75, 0.95],
        [0.8, 1.0],
        [0.85, 1.05],
        [1.0, 1.2],
        [1.15, 1.4],
        [1.3, 1.65],
    ],
    "protein": [
        [1.1, 1.2],
        [1.1, 1.2],
        [0.95, 1.05],
        [0.95, 1.05],
        [0.95, 1.05],
        [0.95, 1.05],
        [0.95, 1.05],
        [0.95, 1.05],
        [1.0, 1.1],
        [1.0, 1.1],
        [1.0, 1.1],
        [1.05, 1.15],
    ],
    "staple": [
        [1.0, 1.0],
        [1.0, 1.0],
        [1.0, 1.0],
        [1.0, 1.0],
        [1.0, 1.0],
        [1.0, 1.0],
        [1.0, 1.0],
        [1.0, 1.0],
        [1.0, 1.0],
        [1.0, 1.0],
        [1.0, 1.0],
        [1.0, 1.0],
    ],
    "semi": [
        [0.98, 1.05],
        [0.98, 1.05],
        [0.98, 1.05],
        [0.98, 1.05],
        [0.98, 1.05],
        [0.98, 1.05],
        [0.98, 1.05],
        [0.98, 1.05],
        [0.98, 1.05],
        [0.98, 1.05],
        [0.98, 1.05],
        [0.98, 1.05],
    ],
}

# 天气只对生鲜生效：叶菜是唯一被整类打穿的品类，米面与半成品按 1.0 处理
WEATHER = [
    {
        "id": "heat",
        "name": "高温",
        "trigger": "≥ 35 ℃ 连续 3 天",
        "windowDays": [3, 10],
        "halfLifeDays": 7,
        "factor": {
            "leafy": [1.3, 1.8],
            "fruity-veg": [1.1, 1.3],
            "root": [1.0, 1.05],
            "fruit": [1.05, 1.2],
            "protein": [1.0, 1.03],
            "staple": [1.0, 1.0],
            "semi": [1.0, 1.02],
        },
    },
    {
        "id": "rainstorm",
        "name": "暴雨 / 台风",
        "trigger": "暴雨预警或台风过境",
        "windowDays": [2, 10],
        "halfLifeDays": 5,
        "factor": {
            "leafy": [1.4, 2.0],
            "fruity-veg": [1.15, 1.4],
            "root": [1.0, 1.05],
            "fruit": [1.1, 1.25],
            "protein": [1.0, 1.05],
            "staple": [1.0, 1.0],
            "semi": [1.0, 1.03],
        },
    },
    {
        "id": "coldwave",
        "name": "寒潮",
        "trigger": "≤ 0 ℃ 或降雪",
        "windowDays": [3, 10],
        "halfLifeDays": 7,
        "factor": {
            "leafy": [1.3, 1.6],
            "fruity-veg": [1.1, 1.25],
            "root": [1.02, 1.08],
            "fruit": [1.05, 1.15],
            "protein": [1.0, 1.03],
            "staple": [1.0, 1.0],
            "semi": [1.0, 1.02],
        },
    },
]

# 单人食的一次采购损耗率：与价格同乘才是「到口成本」。叶菜最狠，主食几乎不损耗
WASTE = {
    "leafy": [0.2, 0.3],
    "fruity-veg": [0.08, 0.15],
    "root": [0.05, 0.1],
    "fruit": [0.1, 0.18],
    "protein": [0.03, 0.05],
    "staple": [0.0, 0.02],
    "semi": [0.03, 0.05],
}

# 价格表必须覆盖采购表的每一项，漏一项 quote 就会静默算成 0
_unpriced = {t[0] for t in ITEMS} - {i for (i, _, _) in MARKET_BASE}
if _unpriced:
    raise SystemExit(f"market：价格表缺少 {sorted(_unpriced)}")
_orphan = {i for (i, _, _) in MARKET_BASE} - {t[0] for t in ITEMS}
if _orphan:
    raise SystemExit(f"market：价格表多出 {sorted(_orphan)}")
for _name, _table in (("seasons", SEASONS), ("waste", WASTE)):
    if set(_table) != set(CLASSES):
        raise SystemExit(f"market：{_name} 的品类与 CLASSES 不一致")
for _cls, _months in SEASONS.items():
    if len(_months) != 12:
        raise SystemExit(f"market：seasons.{_cls} 需要 12 个月，实际 {len(_months)}")

market = {
    "schemaVersion": 1,
    "generatedFrom": ["references/market.md"],
    "currency": "CNY",
    "priceBasis": {
        "per": "pack",
        "anchor": "一线城市、渠道中立（未含渠道与地区加价）",
        "formula": "价 = price × 渠道 × 地区 × 季节 × 天气；到口成本 = 价 ÷ (1 − waste)",
    },
    "classes": CLASSES,
    "items": [{"id": i, "class": c, "price": p} for (i, c, p) in MARKET_BASE],
    "channels": {
        k: {"name": n, "factor": f, "note": note} for (k, n, f, note) in CHANNELS
    },
    "locations": {
        k: {"name": n, "factor": f, "note": note} for (k, n, f, note) in LOCATIONS
    },
    "seasons": SEASONS,
    "weather": WEATHER,
    "waste": WASTE,
    "_notes": [
        "price 按 ingredients.pack 的一个包装单元计（盒 / 把 / 颗 / 盘），与采购表 units 对齐，不是每斤价",
        "price 锚定一线城市、渠道中立；实际价 = price × 渠道 × 地区 × 季节 × 天气，再除以 (1 − waste)",
        "seasons 每个品类是 12 项定长数组，按自然月索引，1 月是第 0 项；区间 [下限, 上限]",
        "weather[].factor 只对生鲜有意义，米面与半成品给 1.0——这是「天气不改菜单结构」的数据依据",
        "waste 是单人食的一次采购损耗率，与价格同乘；叶菜 20–30% 就是「买少了不够、买多了烂」的量化",
        "pantry 的调料不建模：单次用量小、单价低，乘进去只增加误差不增加判断",
        "系数为量级估计，用于排序与预算区间；实购后按小票回填 MARKET_BASE 再重跑本脚本",
        "halfLifeDays 是天气冲击的回归半衰期，用来判断「这波涨价还剩几天」",
    ],
}
dump("market.json", market)


# ---------------------------------------------------------------- fruit
# 每日水果不属于任何一道菜，purchase_of 推不出来，所以单独立表。
FRUIT_DAILY_G = [200, 200]
FRUIT_WEEK_DAYS = 7

FRUIT_ROLES = {
    "backbone": "室温耐放 ≥10 天，可以一次买齐一周，越放越接近可食",
    "short": "室温耐放 <7 天，靠冷藏延长，当周必须吃完",
}

FRUIT_UNITS = ("个", "根", "盒", "串", "只")

FRUIT_SUPPLY = {
    "yearRound": "冷库或进口常年可得，正季之外要付溢价",
    "seasonal": "只有正季能买到，过季下架",
}

FRUIT_AFTER_OPEN = {
    # 大件切开就换了一个状态：整只西瓜室温能放 3 天，切开后冷藏只剩 3 天
    "watermelon": {"fridge": 3},
    "pomelo": {"fridge": 3},
}

FRUIT_NOTE = {
    "banana": "室温会自熟，买青一点的能在室温放到第 3 天",
    "pomelo": "皮厚，可食率只有 55%，一只柚子约合两天的量",
    "watermelon": "一只 3–5 kg，一周只需 1/4 只",
    "strawberry": "室温只能过夜，买回当天就得进冷藏",
}

# (id, name, supply, months, room, fridge, edible, pieceG[min,max], pieceUnit,
#  pricePer500g[min,max], kcalPer100g, role)
FRUIT = [
    (
        "apple",
        "苹果",
        "yearRound",
        [9, 10, 11, 12, 1, 2],
        14,
        30,
        0.85,
        [180, 250],
        "个",
        [4.0, 9.0],
        53,
        "backbone",
    ),
    (
        "pear",
        "梨",
        "yearRound",
        [8, 9, 10, 11],
        10,
        25,
        0.82,
        [200, 300],
        "个",
        [4.0, 8.0],
        51,
        "backbone",
    ),
    (
        "orange",
        "橙子",
        "yearRound",
        [11, 12, 1, 2, 3],
        10,
        21,
        0.70,
        [180, 250],
        "个",
        [5.0, 10.0],
        48,
        "backbone",
    ),
    (
        "pomelo",
        "柚子",
        "seasonal",
        [10, 11, 12],
        30,
        45,
        0.55,
        [800, 1500],
        "只",
        [4.0, 8.0],
        42,
        "backbone",
    ),
    (
        "banana",
        "香蕉",
        "yearRound",
        [],
        3,
        5,
        0.65,
        [120, 150],
        "根",
        [3.5, 6.0],
        93,
        "short",
    ),
    (
        "kiwi",
        "猕猴桃",
        "seasonal",
        [9, 10, 11, 12],
        5,
        14,
        0.80,
        [80, 110],
        "个",
        [6.0, 12.0],
        61,
        "short",
    ),
    (
        "grape",
        "葡萄",
        "seasonal",
        [7, 8, 9, 10],
        2,
        5,
        0.95,
        [300, 500],
        "串",
        [8.0, 18.0],
        45,
        "short",
    ),
    (
        "strawberry",
        "草莓",
        "seasonal",
        [12, 1, 2, 3, 4],
        1,
        3,
        0.97,
        [300, 500],
        "盒",
        [12.0, 30.0],
        32,
        "short",
    ),
    (
        "blueberry",
        "蓝莓",
        "seasonal",
        [5, 6, 7, 8],
        2,
        7,
        0.98,
        [125, 250],
        "盒",
        [20.0, 40.0],
        57,
        "short",
    ),
    (
        "watermelon",
        "西瓜",
        "seasonal",
        [6, 7, 8],
        3,
        7,
        0.60,
        [3000, 5000],
        "只",
        [1.5, 3.5],
        31,
        "short",
    ),
    (
        "peach",
        "桃子",
        "seasonal",
        [6, 7, 8, 9],
        2,
        5,
        0.90,
        [150, 250],
        "个",
        [5.0, 12.0],
        42,
        "short",
    ),
    (
        "mango",
        "芒果",
        "seasonal",
        [5, 6, 7, 8],
        3,
        7,
        0.70,
        [250, 400],
        "个",
        [8.0, 16.0],
        60,
        "short",
    ),
]

# ---- 守卫：数据自洽，写错即停 ----
if len({f[0] for f in FRUIT}) != len(FRUIT):
    raise SystemExit("fruit: 品种 id 重复")
for f in FRUIT:
    fid, _name, supply, months, room, fridge, edible, piece, unit, price, kcal, role = f
    if supply not in FRUIT_SUPPLY:
        raise SystemExit(f"fruit[{fid}]: supply 非法 {supply!r}")
    if role not in FRUIT_ROLES:
        raise SystemExit(f"fruit[{fid}]: role 非法 {role!r}")
    if any(m not in range(1, 13) for m in months) or len(set(months)) != len(months):
        raise SystemExit(f"fruit[{fid}]: months 必须是 1–12 的不重复子集")
    if not months and supply != "yearRound":
        raise SystemExit(f"fruit[{fid}]: 只有 yearRound 品种可以没有正季月份")
    if not isinstance(room, int) or room < 1:
        raise SystemExit(f"fruit[{fid}]: 室温天数 {room!r} 必须是正整数")
    if fridge < room:
        raise SystemExit(f"fruit[{fid}]: 冷藏 {fridge} 天短于室温 {room} 天")
    if edible < 0.3 or edible > 1.0:
        raise SystemExit(f"fruit[{fid}]: 可食率 {edible} 越界")
    if piece[0] > piece[1] or price[0] > price[1]:
        raise SystemExit(f"fruit[{fid}]: 区间倒置")
    if unit not in FRUIT_UNITS:
        raise SystemExit(f"fruit[{fid}]: pieceUnit 非法 {unit!r}")
    if kcal <= 0:
        raise SystemExit(f"fruit[{fid}]: 热量必须为正")

if ingredients["servingBasis"]["fruit_g"] != FRUIT_DAILY_G:
    raise SystemExit(
        f"fruit: dailyBasisG {FRUIT_DAILY_G} 与 servingBasis.fruit_g "
        f"{ingredients['servingBasis']['fruit_g']} 不一致"
    )

# 每个月至少要有一个能买的骨架品种，否则 fruit.py 的组合在淡季无解
for m in range(1, 13):
    names = [
        f[0]
        for f in FRUIT
        if f[11] == "backbone" and (f[2] == "yearRound" or m in f[3])
    ]
    if not names:
        raise SystemExit(f"fruit: {m} 月没有可得的骨架品种")

varieties: list[dict[str, Any]] = [
    {
        "id": fid,
        "name": name,
        "supply": supply,
        "months": months,
        "role": role,
        "shelfLife": {"room": room, "fridge": fridge, "freezer": None},
        "edibleRatio": edible,
        "pieceG": piece,
        "pieceUnit": unit,
        "pricePer500g": price,
        "kcalPer100g": kcal,
    }
    for (
        fid,
        name,
        supply,
        months,
        room,
        fridge,
        edible,
        piece,
        unit,
        price,
        kcal,
        role,
    ) in FRUIT
]
for v in varieties:
    if v["id"] in FRUIT_NOTE:
        v["note"] = FRUIT_NOTE[v["id"]]
    if v["id"] in FRUIT_AFTER_OPEN:
        v["afterOpen"] = FRUIT_AFTER_OPEN[v["id"]]

fruit = {
    "schemaVersion": 1,
    "generatedFrom": ["references/fruit.md"],
    "dailyBasisG": FRUIT_DAILY_G,
    "weekDays": FRUIT_WEEK_DAYS,
    "roles": FRUIT_ROLES,
    "supply": FRUIT_SUPPLY,
    "pieceUnits": list(FRUIT_UNITS),
    "varieties": varieties,
    "_notes": [
        "dailyBasisG 与 ingredients.servingBasis.fruit_g 同源，改一处必须改另一处，守卫会拦",
        "shelfLife 三温区与 ingredients.storage 同一套语义；水果一律不冻，freezer 恒为 null",
        "edibleRatio 是可食部占毛重的比例，果核果皮不算；采购毛重 = 可食部需求 ÷ 本值",
        "pieceUnit 是最小购买单位：个 / 根 / 盒 / 串 / 只，决定「买几个」怎么报",
        "afterOpen 是切开或拆封后的同温区天数，目前只有大件（西瓜、柚子）需要",
        "pricePer500g 是正季斤价区间，只用于品种间比较，不参与账单；账单按 market.json 的 fruit 品类计",
        "months 是正季月份；空数组表示没有正季概念（香蕉），排序里恒按「常年可得」档处理",
        "role 决定购买节奏：backbone 周初一次买齐，short 分两次或当周吃完，bulk 半只起买",
        "热量为每 100 g 可食部，仅作参考，不进菜谱营养核算",
    ],
}
dump("fruit.json", fruit)

if ARGS.check:
    if MISMATCH:
        print(f"✗ {len(MISMATCH)} 份与生成结果不一致：{'、'.join(MISMATCH)}")
        print("  跑 python scripts/gen.py 重建，别手改 JSON")
        sys.exit(1)
    print(f"✓ {len(DONE)} 份 JSON 与生成结果逐字节一致")
elif SCRIPT:
    print("done")
