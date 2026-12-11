# Makie / Dynamics.jl 实测坑与绘图模式

以下全部是真实踩过并验证过的条目，**禁止再试错**。API 名称以 Makie 为准。

## 目录

1. Axis 构造参数
2. 箭头与向量场
3. 数值积分返回形态
4. 手写轴与特殊标注
5. 已校准的「正文可见」箭头参数
6. 常见原图风格配方

## 1 Axis 构造参数

- **没有 `tickdir`**：刻度朝外用 `xtickalign = -1`，朝内用 `xtickalign = 1`（y 同理）。
- **`xticksize` 是标量**：传 `(7,7)` 元组直接报错。
- **没有 `bgcolor`**：底色用 `backgroundcolor`。
- **没有 `gridcolor` / `gridwidth`**：必须分轴写 `xgridcolor` / `xgridwidth` / `ygridcolor` / `ygridwidth`。
- 次要刻度：`xminorticks = 5`。参数名一律用全称，缩写基本都不存在。

## 2 箭头与向量场

- `arrows2d!` / `quiver!` **没有 `normalization` / `scale` 参数**：想画归一化方向场，先把 (u,v) 逐点手工除模长，再传 `normalize = false`。
- 每支箭头的形参是 `shaftwidth` / `tipwidth` / `tiplength`（单位是 pt 级，不是数据坐标）。太小（tipwidth 1.6 / tiplength 3.2 一档）在正文显示宽度下箭头尖会糊没——见第 5 节校准值。

## 3 数值积分返回形态

- 右端函数**别用 tuple 返回**：`f(u) = (du1, du2)` 与 `u .+ DT*k` 广播相乘会 `MethodError`，改成返回数组（必要时 `collect`）。
- `ODESolution` **没有 `.X` 快捷属性**：取轨迹矩阵用 `reduce(hcat, sol.u)`。
- 复现精度敏感的图（闭轨、分岔）直接手写 RK4 固定步长，比调 ODE 求解器容差更可控。

## 4 手写轴与特殊标注

复刻「无完整边框、只有左轴+底轴的 L 形轴」时，Makie 内置 spine 控制不够用，直接手写：

```julia
lines!(ax, [xlo, xlo], [ylo, yhi]; linewidth=1.4)   # 左轴
lines!(ax, [xlo, xhi], [ylo, ylo]; linewidth=1.4)   # 底轴
```

- 竖排文字：`text!(ax, x, y, "T"; rotation = pi / 2)`。
- 轴上方数学标注（如 "μ/2"）用 strings-as-API：`text!(ax, x, y, L"\mu/2"; ...)`。
- 刻度标签加粗：`text!` 手动铺一遍，不要用 axis 自带刻度（样式不可控）。

## 5 已校准的「正文可见」箭头参数

判据是**按正文实际显示宽度预览**（典型 `rsvg-convert -w 470`），不是原尺寸。book-dynamics 实测达标参数：

| 元素                                  | 参数                                                           |
| :------------------------------------ | :------------------------------------------------------------- |
| 背景归一化方向场（9×9 mesh）          | `shaftwidth=0.9, tipwidth=2.8, tiplength=5.2`                  |
| 轨线上的切向箭头（每条 3–4 个分位点） | 杆长 `len=0.85`, `shaftwidth=1.2, tipwidth=3.2, tiplength=5.0` |
| 特征方向线端头指向箭头                | 同上                                                           |
| 轨线本体线宽                          | `linewidth=1.05`（低于背景场箭头存在感会被淹没）               |

网格加密（10×10 以上）+ 小箭头 = 「密而不读」；降密度到 9×9 反而每支都读得出。

## 6 常见原图风格配方

- **Plots.jl GR 默认风**：底 `#EAEAF2`（`RGBf(0.918,0.918,0.949)`），白色网格 `gridwidth=2`，主曲线 `#4C72B0`，刻度朝内（`xtickalign=1`）。
- **matplotlib 线稿风**：白底、全框或 L 形轴、大字号刻度（如 0.6/0.4 间隔的粗刻度）、黑线 1.2–1.5。
- **黑白示意/手绘风**（分岔三图等）：细黑线稿、无网格、示意参数直接印在图内。
- 色值不要目测，一律用 `scripts/extract_colors.ps1` 直方图取主色；分不清线条交叉/箭头指向时用它的 `-Zoom 3` 裁剪放大。
