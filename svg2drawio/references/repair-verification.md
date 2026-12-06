# 验收清单

修复类任务的验收只有一条主线：**改的地方对、没改的地方一个字节都没动、再跑一遍没有新改动**。
下面四组检查按顺序做，每组的判据都可机检。

## 1 结构与改动范围

脚本的写回是字节级的（只替换命中 cell 的 `style`，或该 cell 内的 `<Array>` 内容），
理论上不可能改到别处。但「理论上」不算验收，跑一次比对：

```python
import xml.etree.ElementTree as ET

a = {c.get("id"): c for c in ET.parse("before.drawio").iter("mxCell")}
b = {c.get("id"): c for c in ET.parse("after.drawio").iter("mxCell")}

assert set(a) == set(b), "cell 集合变了"
diff = [i for i in a if ET.tostring(a[i]) != ET.tostring(b[i])]
print("changed", len(diff), diff)

keys = ("style", "value", "source", "target", "edge", "vertex")
assert not [i for i in diff if any(a[i].get(k) != b[i].get(k) for k in keys)], "动了不该动的属性"
```

报告里要能对上数：`git diff --stat` 的增删行数应当与改动 cell 数同量级。差太多说明格式被重排了
（常见于 `ElementTree.write` 的回写、或 CRLF 被归一化成 LF）。

再确认一次文件本身：

```bash
python -c "b=open('after.drawio','rb').read(); print(b.count(b'\r\n'), b.count(b'\n'))"
```

行尾应与原文件一致。`fix_*.py` 全部读 `"rb"`、写 `"wb"`，不做换行转换。

## 2 每个脚本的自证指标

每次运行都会打印自己的计数，验收就是逐个解释这些数：

| 脚本                | 需要解释的输出                                   | 合格线                                                                     |
| :------------------ | :----------------------------------------------- | :------------------------------------------------------------------------- |
| `diag.py`           | 各组指标                                         | 修完后再跑，对应项归零或降到可解释的残余                                   |
| `fix_bare_edges.py` | `端点归属`、`端点漂移上界`                       | `free` 为 0（或确属装饰线）；漂移 0.000                                    |
| `fix_anchors.py`    | `styles rewritten`、`clipped`、`largest snap`    | 再跑 `styles rewritten 0`；最大裁剪要能对上是哪个框                        |
| `fix_ortho.py`      | `to rewrite`、`residual slanted`                 | `to rewrite 0`；残余只剩 ≤6px 的无折点边                                   |
| `fix_zorder.py`     | `moved`、`skipped`                               | 再跑 `moved 0`；`skipped` 每条都要说得出原因（重叠框超过 `--max-boxes`）   |
| `fix_width.py`      | `candidates`、`skipped as too narrow`、`Δ width` | `candidates 0`；Δ 中位数与实际不符就是度量挂了                             |
| `fix_height.py`     | `growable`、`blocked`、`wrap cells`              | 再跑 `growable 0`；`blocked` 每条都要说得出被什么卡住（框的间隙 / 过路线） |
| `fix_labels.py`     | `centred`、`genuinely-left`、`paragraph`         | 留下的 `genuinely-left` 要能在 SVG 里核对                                  |

幂等是最省事的一条：**同一脚本对输出再跑一次，必须是 0 改动**。做不到就说明判据里有状态依赖。

## 3 几何：守恒与穿框

改动前记下每条边的路径（端点 + 折点），改动后重算，检查三件事：

- **端点不动**：只做正交化时，首尾点的坐标差应为 0；
- **总长不缩水**：把每段长度加起来，改动前后差应 <1%，暴降说明路径被截断；
- **不穿框**：每段按 2px 步长采样，落进其它框（收缩 1px 边界）内部就算穿框。

穿框检测的写法（改前改后各跑一次，比较集合）：

```python
def crossings(boxes, path, src, tgt):
    hit = set()
    for a, b in zip(path, path[1:]):
        n = max(2, int(math.dist(a, b) // 2))
        for k in range(n + 1):
            x = a[0] + (b[0] - a[0]) * k / n
            y = a[1] + (b[1] - a[1]) * k / n
            for cid, (bx, by, bw, bh) in boxes.items():
                if cid in (src, tgt):
                    continue
                if bx + 1 < x < bx + bw - 1 and by + 1 < y < by + bh - 1:
                    hit.add(cid)
    return hit
```

它的价值在于「不新增」：有些图本来就有 1~2 条线穿过框（`Occident` 改前改后都是 2 条），
只要不增加即可，原有的是上一轮遗留，另案处理。

`fix_zorder.py` 反过来要求**几何完全不动**：改前改后同一 id 的 `mxCell` 序列化结果必须逐字节相同，
变的只有它在 `<root>` 里的位置。核对方式：

```python
a = {c.get("id"): ET.tostring(c) for c in ET.parse("before.drawio").iter("mxCell")}
b = {c.get("id"): ET.tostring(c) for c in ET.parse("after.drawio").iter("mxCell")}
assert a == b, "z 序修复不该改任何 cell 的内容"
```

再比一遍 id 序列：`moved` 条目应当恰好是那些对不上的位置，其余顺序不变。

## 4 目视

```bash
python <skill>/scripts/render.py --src before.drawio --compare after.drawio \
    --region x0,y0,x1,y1 --scale 1.5 --out cmp.png
```

- 灰色虚线小框 = 文字实际占的宽度。框和它之间的留白，就是「框是不是过宽」。
  收窄后留白应均匀分布在左右两侧（各 5px 上下），不是单边贴死。
- 斜段在 1.5 倍图上直接可见；直角化的结果应是「竖下—横走—竖下」，折角处没有小台阶。
- 至少两处局部 + 一张整图缩略。**用户点名抱怨的位置必须包含在内**，否则等于没验。

## 交付说明的模板

四句话，缺一句就会被追问：

1. 改了什么：几条边 / 几个框，依据的判据；
2. 怎么验的：结构比对、幂等、穿框、目视，各给了什么数；
3. 没改什么：剩下的残余项，以及为什么动不了（例如「偏差 5px 且无折点可调，强改会偏离锚点中心」）；
4. 风险：这批改动最可能在哪类图上失效（例如「框窄到接近文字宽时不再收」）。
