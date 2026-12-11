---
name: png2julia
description: 把磁盘上已有的 PNG 学术/教科书插图复刻为可复现的 Julia(Makie) 脚本并产出 SVG 矢量图与正文接线。适用：对照原图复现 images/*.png、重绘无脚本源文件的遗留图、判定原图画法（线稿/散点/风格复刻/相平面）、反推原图数值参数、复刻 Plots.jl GR 与 matplotlib 版式、提取原图精确色值、给场图/轨线加可读箭头、改进已有 Julia 图的密度与可见性。触发词：复现图片、对照原图、遗留图、无源图、png 重绘、原图风格、取色、Makie 复刻、GR 风格、图不带箭头、场线太密、按原图重画、images 里的 png。不适用：从零文生图、非 Julia 技术栈、只需抠图/裁剪等对图本身的像素操作。
agent_created: true
---

# PNG → Julia 可复现图：对照原图的复刻流程

**技能类型**：流程型 —— 六步走完一幅图，每步有明确产物与验收判据。

## 先立一条口径

"复现原图"= 以盘上老 PNG 为唯一基准，忠实复刻其**版式、刻度、配色、数值参数**，不接受自创风格。交付前按**正文实际显示宽度**（而非原尺寸）目检验收——图在书里长什么样才算数。

两条常见误判，动手前先排除：

1. **同名旧 svg 与原 png 可能不同源**（真实案例：旧版画的是 3D 时序，原图其实是 2D 相平面）。复现前先 Read 原图判型，别信旧脚本。
2. **原图未必是"算出来的"**：可能纯解析线稿（心形+圆盘+参考线）、可能示意参数、可能某章节正文系统的相图。判型决定要不要数值反推。

## 六步流程

### 1 判型

用 Read 直接看原 PNG，回答四件事：画的是什么对象（曲线/散点/场/几何线稿）；版式（边框形态、刻度字号、图内文字）；风格栈（matplotlib / GR / 手绘示意）；能否从正文数学定位来源系统。看不清的细节（箭头指向、交叉点、标注字形）用 `scripts/extract_colors.ps1` 的 `-Zoom 3` 裁剪放大。

### 2 定参

图的数值参数必须与画面逐项吻合才落笔：

- 原图特征可解析表达的直接用解析式（如 Mandelbrot 主心形 `c(θ) = e^{iθ}/2 − e^{2iθ}/4`）。
- 含可调参数的（映射族、振子）写小扫参脚本，把渲染结果与原图逐项比形状/范围/分位，锁定参数（案例：gaussian 扫 α 定 4；Oregonator 校验闭轨区间与原图边界逐项吻合）。
- 原图与某正文例系统对应时，直接积分该系统（手写 RK4 固定步长最可控，瞬态丢弃后再记录）。

### 3 取色与版式测量

主色一律用 `scripts/extract_colors.ps1` 直方图取（量化到 8 网格自动并掉抗锯齿噪声），不目测。已存风格配方（GR `#EAEAF2` 底 / `#4C72B0` 线等）见 `references/makie-pitfalls.md` 第 6 节。

### 4 复刻脚本

- 骨架：脚本头注释 `# 输出：images/NAME.svg`（与溯源预检对账）；仓库有共享绘图包（如 Dynamics.jl）时优先复用其底板函数，没有就直接用 Makie。
- Makie 0.15 的坑很多且报错信息不指引正解（tickdir/bgcolor/gridcolor 都不存在、arrows2d 无归一化参数……），**写之前先读 `references/makie-pitfalls.md` 全文**。
- 运行：`julia --project julia/XXX.jl`（cwd=仓库根）。

### 5 迭代目检

`rsvg-convert -w 470` 出正文尺寸预览 → Read 看 → 与判型清单逐项核对（轴框形态、刻度、线宽、标注、密度）→ 改参重跑，通常 2–3 轮收敛。箭头/密度类改进同样以 470px 观感为准（校准参数见 pitfalls 第 5 节）。

### 6 接线与收尾

正文 `png→svg` 切换 + 图题按新图重写（typst 两条铁律见 `references/verify-loop.md` 第 2 节）+ README 计数同步 + 验证三件套（0 error / 页数基线 / 包测试）+ 图页 `pdftoppm` 目检。收尾按 `references/verify-loop.md` 第 7 节惯例执行：不代 commit，临时产物即删。

## 资源索引

- `scripts/extract_colors.ps1` — 像素主色直方图 + 局部 3× 放大（两模式均实测；PowerShell 5.1 兼容）
- `scripts/selfcheck.py` — 本包自检（见「自检」），只用标准库，离线一键跑通
- `references/makie-pitfalls.md` — Makie 0.15 API 坑全清单、手写轴/竖排/箭头模式、正文可见性校准参数、风格配方（第 4、5 步前读）
- `references/verify-loop.md` — 预览判收、typst caption 铁律、三件套、PDF 中文定位、批量替换安全线（第 6 步前读）

## 自检

```bash
python <this skill dir>/scripts/selfcheck.py
```

检查族（全程离线、只在临时目录造反例）：包内一致性（`name` 与目录名相同、`description` 带触发分支、正文开头声明了技能类型）、
指针与索引（正文提到的 `references/` 与 `scripts/` 路径都在盘上，盘上每个文件也都被正文指向）、
分节引用（指向参考文件写「第 N 节」时，那一节必须真存在）、围栏块（每个开栏都带语言标注，否则 `rumdl` 报 `MD040`）、
PowerShell 契约（`extract_colors.ps1` 的 `param()` 必须覆盖正文写到的每个开关，且设了 `$ErrorActionPreference`）、
路径卫生（无机器本地绝对路径、无空目录）。
最后一条是本包自有价值：`skill-inspect` 的规则表里没有 `.ps1` 块，那个文件门禁从不看，只有这里会查。
退出码 0 为通过；自检自带写坏的临时副本，用来证明它真的会红。

## 红线

批量文本替换（如全书 caption 修正）曾一次性毁掉 28 行图题：替换串含 `$` 必须用单引号原义串、先干运行、写回后核对 diff 文件集。**先读 `references/verify-loop.md` 第 5 节再动手。**
