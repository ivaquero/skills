# matplotlib → CairoMakie 移植对照与坑

基于 CairoMakie 0.15 / Makie 0.24 实测。API 变动频繁，遇报错先
`?函数名` 或查当前版本文档，勿凭旧记忆硬写参数名。

## 参数/函数改名速查

| matplotlib / 旧 Makie | CairoMakie 0.15 现行写法                                                                                                                        |
|---|---                                                                                                                                                                  |
| `fig, ax = plt.subplots()` | `fig = Figure(size=(w, h))`；`ax = Axis(fig[...])`（`resolution=` 已弃用 → `size=`）                                                       |
| `ax.quiver(X, Y, U, V)` | `arrows2d!(ax, X, Y, U, V)`（`arrows!` 已弃用；3D 用 `arrows3d!`）                                                                            |
| 箭矢颜色参数 `colors=` | `color=`（单数）                                                                                                                               |
| `ax.set_xlim/ylim` | `xlims!(ax, lo, hi)` / `ylims!(ax, lo, hi)`（无 `lims!`）                                                                                          |
| `ax.plot([x1,x2],[y1,y2])` 画单段 | `lines!(ax, [x1,x2], [y1,y2])`（0.15 无 `segment!`）                                                                                |
| `ax.contourf(colors=[...])` | `contourf!(ax, X, Y, Z; levels=-0.5:1.0:4.5, colormap=band_colors)`——分区填色用**一个** contourf + 阶梯 levels + 颜色向量，不要循环叠多个 |
| `plt.savefig(path, dpi=..)` | `save(path, fig)`；注意 `save` 与用户包同名时不要 export                                                                                  |
| 文本 `ha="center", va="center"` | `align=(:center, :center)`（二元组，标量报错）                                                                                        |
| 线宽/箭头粗细 | `linewidth=`；箭杆 `shaftwidth=`（可用向量做渐变），整体缩放 `lengthscale=`                                                                             |

## 数组/广播坑

- 右端函数要在 meshgrid 上工作：全部点运算 `.^ ./ .-`；标量参数也写成广播形式
  （`p.a .* V`），否则 `p` 换成数组时行为不一致。
- `np.meshgrid(x, y)`（xy indexing）注意行列序：Julia 侧 `Iterators.product(x, y)` 得到
  `length(y) × length(x)` 的矩阵，与 numpy 的 `X, Y` 形状一致即可直接喂给 `arrows2d!`；
  拿不准就先用小数组打印形状核对。
- 掩码赋值 `code[mask] = v` 在 Julia 里是标量索引错误 → 用嵌套 `ifelse.`：
  `code = ifelse.(cond1, 1, ifelse.(cond2, 2, 0))`。

## 线性代数对照

- scipy `linalg.eig` 对 2×2 实矩阵常把 λ=+1 的特征向量放在第 1 列；
  Julia `eigen` 按实部升序。**要与旧图一致就显式排序**：
  `vecs = F.vectors[:, sortperm(F.values; rev=true)]`。
- 只比特征值集合时两侧都 `sort` 后再比，避免顺序假阳性。

## 布局类坑

- 矢量场在窄区间上箭头会糊成一团：调 `lengthscale=0.1~0.25`（或 normalize=true +
  适当 `width`），不要改 U/V 数据。
- 主题统一：`set_theme!` 里设 grid alpha（如 0.3）、关顶部/右侧 spines、坐标轴字号，
  脚本开头调一次 `book_theme!()`。
- 输出格式：书稿用 SVG（矢量、Typst 直接嵌）；QA 快照另存 PNG 便于肉眼对比旧图。
  ⚠️ 已知问题：部分 Typst 版本无法解析含大量内嵌 base64 位图的 CairoMakie SVG
  （如含 heatmap/contourf 的图），表现为编译成功但图缺失/损坏——编译后必须打开 PDF 抽查，
  必要时降位图分辨率或改纯矢量绘制。

## 惯用法

- 脚本结构：常量 → 各 panel 函数 → `main()` 组装并保存 → 文件末尾裸 `main()`，
  同时 `return (fig, path)` 以便被 QA 脚本 `include` 后复用。
- 运行方式统一 `julia --project julia/chNN_x.jl`（仓库根），路径 helper 返回
  `images/` 下的目标文件名。
