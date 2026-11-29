# 数据与脚本

判断在 `references/`，数字在 `data/`，公式在 `scripts/rules.py`。三处各存一份，不复述。

| 想知道                                                 | 查                                                  |
| :----------------------------------------------------- | :-------------------------------------------------- |
| 某个食材的包装、餐数、热量、储存                       | `data/ingredients.json` 的 `items[]`                |
| 常备库存清单                                           | `data/ingredients.json` 的 `pantry[]`               |
| 每周固定买什么（与当天菜单无关）                       | `data/ingredients.json` 的 `weeklyBaseline.items[]` |
| 买什么厨具、多少钱、为什么不要某件                     | `data/equipment.json`                               |
| 某道菜的主料、时间、可移植度、火候参数、每份营养       | `data/recipes.json`                                 |
| 每周练什么、买什么、验收标准、失败诊断                 | `data/plan.json` 的 `weeks[]`                       |
| 排周规则、达标检查的判定值                             | `data/plan.json` 的 `standards`                     |
| 中外食材 / 调料 / 半成品对照、单位与烤箱温度、灶具约束 | `data/overseas.json`                                |
| 调味料的钠含量、占每日上限多少                         | `data/sodium.json` 的 `items[]`                     |
| 单包基准价、渠道 / 地区 / 季节 / 天气系数、损耗率      | `data/market.json`                                  |
| 水果买哪几种、各买多少、先吃哪个                       | `data/fruit.json`                                   |
| 热量怎么算、盐钠怎么换、一餐基准是多少                 | `scripts/rules.py`，运行即打印全部数值              |
| 保鲜期怎么折成处理时限、哪些项必须分装                 | `scripts/shelf.py`，运行即自检                      |
| 一周水果怎么配、应季与耐放怎么权衡                     | `scripts/fruit.py`，运行即自检                      |

## 关联关系

```text
equipment.batches[].items[].id   ←  plan.weeks[].equipmentBatches[]
ingredients.items[].id           ←  recipes.items[].ingredients[].id
ingredients.items[] ∪ pantry[]   ←  recipes.items[].seasoning[]
                                 ←  plan.weeks[].purchase[].item
                                 ←  overseas.ingredients[].refId
                                 ←  overseas.seasonings[].refId / replacedBy[]
                                 ←  sodium.items[].pantryId
ingredients.weeklyBaseline.items[].item
                                 ←  plan.weeks[].purchase[].item（每周都在的那几行）
recipes.items[].id               ←  plan.weeks[].recipes[]
                                 ←  overseas.semiProducts[].recipeIds[]
overseas.seasonings[].id         ←  sodium.items[].overseasId
```

`ingredients.items` 与 `pantry` 合并成一个命名空间。蒜、姜归 pantry（散装常备），
柠檬归 items（有包装与餐数），两者都能被菜谱引用。

## 字段约定

- **区间一律写成 `[min, max]`**，等值也写 `[2, 2]`，便于脚本统一解析。
- `schemaVersion` 为单调整数，结构有破坏性改动时 +1。
- `_notes` 字段自描述枚举含义（`storage.method`、`line`、`portability`、`role`）。
- `storage` 是嵌套对象：`method` 为买回后的第一处置，`shelfLife` 给 `room` / `fridge` /
  `freezer` 三个温区的天数（`null` 表示该温区不适用或不推荐），`afterOpen` 给开封后的
  同温区天数（可省），`risk` 取 `high` / `medium` / `low`。折价系数在 `storageBasis`。
  **`shelfLife` 里主温区那一档与原 `maxDays` 由 `gen.py` 强制一致**，改一处不改另一处会直接报错。
- `fruit.json` 的 `varieties[]` 有自己的一套字段：`supply` 取 `yearRound` / `seasonal`，
  `months` 是正季月份（空数组表示没有正季，只有 `yearRound` 可以），`role` 取 `backbone` / `short`，
  `edibleRatio` 是可食部占毛重的比例，`pieceG` 配 `pieceUnit` 表示最小购买单位，
  `pricePer500g` 只用于品种间比较、不进账单。`afterOpen` 目前只有西瓜与柚子有。
  **`dailyBasisG` 与 `servingBasis.fruit_g` 由 `gen.py` 与 `fruit.py` 双向核对**。
- `generatedFrom` 指回 `references/` 里的文件，说明数据从哪来。
- **派生值不手写**：`nutrition.kcalPerMeal`、`sodiumMg`、`percentOfDailyLimit`、菜谱的 `role`
  与 `proteinAdequate` 都由脚本从上游字段折算，改上游就自动跟着变。

## 脚本分工

| 脚本                    | 读                                              | 写                                     | 什么时候跑                   |
| :---------------------- | :---------------------------------------------- | :------------------------------------- | :--------------------------- |
| `scripts/rules.py`      | 需要时读 `data/`                                | 不写文件，运行即打印全部数值           | 想知道某个数怎么来的         |
| `scripts/gen.py`        | 脚本内联的原始数据                              | `data/*.json` 七份（不含 `plan.json`） | 改菜、改食材、改厨具、改价格 |
| `scripts/build_plan.py` | `ingredients.json`、`recipes.json`              | `data/plan.json`                       | 改了上面任何一项之后         |
| `scripts/query.py`      | `ingredients` / `recipes` / `plan`              | 不写文件，筛菜                         | 要按约束找菜                 |
| `scripts/compose.py`    | `ingredients` / `recipes` / `plan`              | 不写文件，组一餐                       | 要「今晚吃什么」             |
| `scripts/price.py`      | `market.json`、`ingredients.json`、`plan.json`  | 不写文件，折价与自检                   | 要金额、要判断这周换什么     |
| `scripts/shelf.py`      | `ingredients.json`、`plan.json`                 | 不写文件，时限与分装清单               | 要处理时限、要分装清单       |
| `scripts/fruit.py`      | `fruit.json`、`ingredients.json`、`market.json` | 不写文件，周方案与排序                 | 要「这周水果怎么买」         |
| `scripts/selfcheck.py`  | 全部                                            | 不写文件，七段自检                     | 改完数据或脚本               |

`rules.py` 里还有一个被四处共用的函数：`purchase_of(菜, 菜谱, 食材, 基线)` 把配料克数聚成
包装单元。`build_plan` 排周采购、`price.py basket --dishes`、`shelf.py --dishes` 都调它——
「这一餐买几盒」只在一个地方算，三条入口不会各算一套。

**采购是两层，不是一层。** 日常吃什么由 `compose.py` 当天现组，周表里的菜谱是「这周练这几道」，
不是菜单；拿它当唯一采购依据，抽到哪几天没叶菜，那周就没叶菜买。所以每周采购 =
`weeklyBaseline.items`（固定周转，每周都买）+ 当周练习集的增量，同一项取两者较大值。
只在基线里的项 `purchase[].needG` 为 `null`，`baselineUnits` 记基线件数；
`--dishes` 现算的那份不带基线——它问的是「这一餐买几盒」，不是一周的补货。

全部只用标准库，路径都从 `Path(__file__)` 推出来，换机器不用改。

```bash
python scripts/gen.py
python scripts/build_plan.py
```

`build_plan.py` 是结论部分：它从 `rules.py` 取换算与判据，从菜谱库选菜、排周、算每份营养、
按包装算采购单元，再给每周打自检（单菜钠、主菜蛋白、半成品时点）。
**周数不是写死的**：每周最多 `standards.maxRecipesPerWeek` 道菜，某一类菜变多，周数就跟着变。

计划只以 JSON 存在，不生成 md——渲染出来就是 `plan.json` 的另一种写法，两处必然走样。

## 用法示例

```bash
# 筛出海外完全可复现、20 分钟内做完的菜
python scripts/query.py --portability 3 --minutes 20

# 冰箱里只有鸡蛋、西兰花、洋葱和米，看能做什么（中文名与 id 都认）
python scripts/query.py --have 鸡蛋,西兰花,洋葱,大米 --minutes 25

# 报不出名字时先看清单：食材，或菜谱
python scripts/query.py --list
python scripts/query.py --list recipes

# 组一餐：目标热量按菜库推导、蛋白 ≥ 40 g、单菜钠 ≤ 800 mg、25 分钟内
python scripts/compose.py --protein 40 --sodium-max 800 --minutes 25

# 按餐盘锚点 565 kcal 核，而不是按菜库均值
python scripts/compose.py --kcal 565 --protein 40

# 这一餐要买几盒、多少钱、先吃哪个
python scripts/price.py basket --dishes 煎鸡胸,焯西兰花,拍黄瓜 --month 12
python scripts/shelf.py week --dishes 煎鸡胸,焯西兰花,拍黄瓜
python scripts/shelf.py split --dishes 煎鸡胸,焯西兰花,拍黄瓜

# 12 月的寒潮里，一把叶菜要多少钱（含损耗）
python scripts/price.py quote --item leafy-greens --month 12 --weather coldwave

# 7 月高温，哪个品类该换、哪个该囤
python scripts/price.py rank --month 7 --weather heat

# 第 5 周采购按处理时限排，先吃哪几样
python scripts/shelf.py week --week 5

# 第 5 周哪些必须拆袋冷冻、大致分几袋
python scripts/shelf.py split --week 5

# 12 月这周水果买哪几种、各买多少、先吃哪个
python scripts/fruit.py week --month 12

# 7 月品种排序，看应季、耐放、价格各占多少
python scripts/fruit.py pick --month 7
```

```python
import sys
sys.path.insert(0, "scripts")
import rules

rules.salt_to_sodium(1.2)        # 1.2 g 盐 → 480 mg 钠
rules.sodium_to_salt(600)        # 600 mg 钠 → 1.5 g 盐
rules.salt_budget()              # 一餐与一天各放多少盐
rules.meal_anchor({...})         # 一餐锚点，传每 100 g 热量表
```

## 改数据的顺序

1. 改 `scripts/gen.py` 里对应的内联表（品类、包装、营养、火候），不要直接改 JSON。
2. 跑 `gen.py`，再跑 `build_plan.py`。
3. 跑 `python scripts/selfcheck.py`。七段：id 闭合、计划不变式、钠折算、价格表、保鲜期、
   水果表、重建一致。价格与保鲜期的判据就在 `price.py` 与 `shelf.py` 里，这里只调用，
   不用单独再跑；最后一段起两个子进程跑 `gen.py --check` 与 `build_plan.py --check`，
   逐字节比，防止「JSON 是手工改的」或「改了 gen.py 忘了重跑」。

反过来（先改 JSON 再补 gen.py）下次重跑就被覆盖了——JSON 是产物，不是源。
想只确认「现在这份 JSON 是不是生成的」，跑 `--check` 就够了，它不写盘：

```bash
python scripts/gen.py --check
python scripts/build_plan.py --check
```
