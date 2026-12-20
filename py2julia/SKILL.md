---
name: py2julia
description: 将 Python 科学计算/绘图脚本逐章（或逐模块）复现/迁移到 Julia + CairoMakie 的双轨工作流：搭建共享包、移植脚本、用数值基线契约测试对齐两侧结果、视觉 QA、更新文档引用、删除旧实现。当用户要求"迁移到 Julia""复现到 Julia""python 转 julia""逐章移植""跨仓库复现""给 julia 侧加契约测试"，或在 Typst+Python+Julia 混合仓库中工作时使用。
---

# Python → Julia 渐进式迁移

**技能类型**：流程型 —— 六步一迁，每步有产物与可判定的验收，契约测试是双轨对齐的硬闸口。

## Overview

按"一章一迁"的节奏把 Python 绘图/数值脚本改为 Julia 实现，迁移期间用
**契约测试**（Python 导出数值基线 → Julia 侧断言）保证双轨数值一致，
全部验证通过后才删除对应 Python 代码。禁止一次性大爆炸重写。

**两条入口**：源脚本在本仓库内且被章节引用 → 走下方主线六步；源在另一仓库、
无章节引用与图片产物的「孤儿模块」→ 走
[跨仓库孤儿复现分支](references/cross-repo-orphan-port.md)（判定条件见其第 1 节）：
算法下沉为包 API + 薄章节脚本、固定 seed 单轨基线、删除范围先确认、并发改动隔离。

## 迁移流程（每章一轮）

### 1. 盘点与骨架

- 列出该章脚本对 `python/dynamics/`（或等价共享包）的依赖，映射到 Julia 模块文件
  （`systems.jl` / `integrators.jl` / `plotting.jl` / `style.jl` …）。
- 共享包 `julia/<Pkg>/` 用标准结构：`Project.toml`（固定 UUID）、`src/<Pkg>.jl`、
  `test/runtests.jl`。仓库根 `Project.toml` 加 `[sources] <Pkg> = {path = "julia/<Pkg>"}`
  （Julia ≥1.11）或 `Pkg.develop(path=...)`。
- 只把实际用到的依赖加进包的 `[deps]`（`Pkg.add --project=julia/<Pkg>`），保持轻量；
  教学场景下手写定步长积分器（Euler/RK4）往往比拉入 OrdinaryDiffEq 更贴合书中算法。

### 2. 移植约定

- 右端函数一律 out-of-place `f(u, p, t)`，`p` 用 `NamedTuple`；另提供 2 参便捷方法
  `f(u, t) = f(u, (a=1,), t)`。**不要给 `p` 加 `::NamedTuple` 约束**（`()::Tuple{}` 会 MethodError）。
- 所有算术用点运算（`.^ ./ .- .*`），使同一函数对标量、向量、meshgrid 矩阵都成立。
- 数值语义逐行对齐 Python 原实现（如累加 `t = t + h` 而非 `t0 + i*h`），浮点比较用 `≈`。
- `Dynamics.save` 之类的工具**不要 export `save`**（与 CairoMakie.save 撞名）。

### 3. 契约基线（双轨对齐的核心）

见 [references/contract-testing.md](references/contract-testing.md)。要点：

- `tests/export_baselines.py` 按章节导出少量代表数量（特征值、积分末态、RHS 取值），
  序列化成 Julia 字面量 `const CHNN = (...)` 写入 `julia/<Pkg>/test/baselines/`。
- `solve_ivp` 默认 `rtol=1e-3`，做基线必须收紧到 `rtol=1e-10, atol=1e-12`，
  否则 Julia 定步长 RK4 反而"更精确"而断言失败。
- 断言 rtol 分级：纯线性代数 1e-9、RHS 1e-12、长时积分在不稳定流形上放大后 1e-5。
- 基线缺失时 `runtests.jl` 优雅跳过（`@info` + return），方便逐章推进。

### 4. 移植脚本 + 视觉 QA

- 每个脚本一一对应移植到 `julia/chNN_*.jl`，文件头两行注释写明对应的已删 Python
  脚本与运行命令；`main()` 末尾裸调用（不用 `isdefined` 守卫），返回 `(fig, path)` 方便复用。
- 用一次性 QA 脚本把所有 figure 另存 PNG 到 `.tmp/check/`，与 `images/` 里旧图逐张比对
  （模式见 [references/makie-pitfalls.md](references/makie-pitfalls.md) 的"布局类坑"）。
- 矢量图箭头过大/过小时调 `lengthscale`，不要改数据。

### 5. 更新文档引用

- 正文里的 `genby("python/...")`、`companion("python/...")`、行内 `python/chNN_x.py`
  全部改为 `julia/chNN_x.jl`；先 grep 旧名确认无遗漏。
- 图片引用：Julia 侧统一产 SVG 的，把 `image("x.png")` 改为 `image("x.svg")`。
  ⚠️ CairoMakie 若内嵌大量位图，某些 Typst 版本解析 SVG 会失败——编译后立即肉眼验证该图。
- 更新 README/前言中的运行示例、测试命令；CI（如 `.github/workflows/build.yml`）在
  pytest 之后追加：`python tests/export_baselines.py` + `julia --project=julia/<Pkg> -e 'using Pkg; Pkg.test()'`。

### 6. 删除与终验

- **删除需用户明确授权**，且只删本轮已移植并验证的脚本；共享包和未迁章节不动。
- 终验三件套全绿才算完成：`pytest`、`Pkg.test`、文档全书编译（如 `typst compile`）。
- 不自动 git commit，把改动留在工作区供审阅；提醒用户新 SVG 属未跟踪文件需手动 add。

## 常见坑速查

| 症状                                         | 原因 → 修法                                                                             |
| -------------------------------------------- | --------------------------------------------------------------------------------------- |
| 特征向量颜色/顺序与 Python 图相反            | scipy `linalg.eig` 先给 λ=+1，Julia `eigen` 升序 → `vecs[:, sortperm(vals; rev=true)]`  |
| `Pkg.test` 契约失败但图正确                  | 基线容差太松 → 收紧 `solve_ivp` 的 `rtol/atol` 重新生成                                 |
| Makie API 报错（参数名/函数名不存在）        | CairoMakie 0.15/Makie 0.24 改名 → 见 references/makie-pitfalls.md                       |
| 编译出的 PDF 里图丢失/黑块                   | Typst 解析含内嵌位图的 SVG 失败 → 改导纯矢量或降分辨率 PNG                              |
| 预编译报 `UndefVarError: Random not defined` | stdlib 未在 Project.toml 声明 → 同时同步两个 Manifest 的 `deps` 数组，勿跑 `Pkg.update` |
| `searchsortedfirst` 报方法不存在             | `cumsum` 对元组返回元组 → `collect(cumsum(...))` 转成向量                               |
| 新 API 测了最终结果但覆盖率门禁仍红          | 元测试要求每个导出函数被直接调用 → 底层初始化/单步函数也要进测试                        |
| 忠实复现的图与正文符号约定冲突               | 只列入 `companion(...)` 不插正文，并在报告中说明；溯源 WARN 可接受但 FAIL 必须为零      |

## Resources

- [references/cross-repo-orphan-port.md](references/cross-repo-orphan-port.md)：跨仓库孤儿
  模块的判据、包 API 下沉、seed/stdlib 依赖三处同步、单轨基线、符号冲突处置、并发改动隔离与终验清单。
- [references/contract-testing.md](references/contract-testing.md)：基线导出、序列化、
  `contract_eq` 递归比较、CI 接入的完整代码模式，末尾附可直接复制改写的导出脚本骨架。
- [references/makie-pitfalls.md](references/makie-pitfalls.md)：matplotlib → CairoMakie
  的 API 对照与布局坑。

## 自检

```bash
python <this skill dir>/scripts/selfcheck.py
```

检查族：包内一致性（frontmatter 的 `name` 与目录名相同、`description` 带触发分支、正文开头声明了
技能类型）、指针与索引（`SKILL.md` 提到的每个 `references/` `scripts/` 路径在盘上存在，盘上每个
文件也都被正文指向）、分节引用（写「第 N 节」时那一节真存在）、围栏块（每个开栏都带语言标注，
否则 `rumdl` 报 `MD040`）、标准库边界（`scripts/*.py` 不得 import 第三方包；`references/` 里的
python 围栏块同样扫描，除非上文写明它是模板/示例——否则把脚本从 `scripts/` 挪进文档就等于绕过门禁）、
路径卫生（无机器本地绝对路径、无空目录）。退出码 0 为通过，1 为有自检失败；
自检自带一份写坏的临时副本与正反夹具，用来证明它真的会红。
