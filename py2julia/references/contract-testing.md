# 契约测试模式（Python 基线 → Julia 断言）

双轨迁移期间，每迁一章就把该章的"黄金数值"从 Python 侧导出为 Julia 字面量，
Julia 测试用相对容差比对。基线文件自动生成、勿手改。

## 目录约定

```
tests/export_baselines.py            # 基线导出（Python 侧）
julia/<Pkg>/test/baselines/chNN.jl   # 生成物：const CHNN = (...)
julia/<Pkg>/test/runtests.jl         # 消费方：contracts/chNN 测试集
```

## 导出侧要点

- 在仓库根运行；顶部注入 `sys.path`（pytest 的 conftest 机制对直接运行不生效）。
- 每章挑 3~6 个有代表性的量：矩阵特征值（排序后）、定步长积分末态、
  右端函数在若干点的取值、短时/长时轨迹终点。
- `solve_ivp` 做参考解必须收紧容差，否则默认 `rtol=1e-3` 比 Julia 定步长 RK4 还粗：

```python
sol = integrate.solve_ivp(
    derivatives, (0, 10), [2.0, 1.0], args=coefs,
    dense_output=True, rtol=1e-10, atol=1e-12,
)
traj_end = sol.sol(10.0)
```

- 序列化为 Julia 字面量：浮点用 `repr(float(x))`（保证 round-trip），
  嵌套序列递归加方括号，字典展开成 `key = value,` 行，包进
  `const CHNN = ( ... )`。完整骨架见 `scripts/export_baselines.template.py`。

## 消费侧：递归比较

`contract_eq` 要处理 Real / AbstractArray / NamedTuple / Tuple / Dict 的任意嵌套：

```julia
_flatten(x::Real) = Float64[x]
_flatten(x::AbstractArray) = vcat(_flatten.(vec(x))...)
_flatten(x::NamedTuple) = vcat(_flatten.(values(x))...)
_flatten(x::Tuple) = vcat(_flatten.(x)...)

contract_eq(a, b; rtol) = all(isapprox.(collect(Float64, a), _flatten(b); rtol=rtol, atol=0.0))
```

（`collect(Float64, ...)` 对 `Vector{Vector}` 会 MethodError，务必先 `_flatten` 拍平。）

## runtests.jl 模式

```julia
const BASELINE = joinpath(@__DIR__, "baselines", "ch01.jl")
if isfile(BASELINE)
    include(BASELINE)
    @testset "contracts/ch01" begin
        @test contract_eq(eigen(M).values, CH01.eigvals; rtol=1e-9)
        @test contract_eq(traj[:, end], CH01.critical_traj_end; rtol=1e-5)
        # ...
    end
else
    @info "跳过 contracts/ch01：先运行 python tests/export_baselines.py 生成基线"
end
```

## rtol 分级经验值

| 量的类型 | rtol | 说明 |
|---|---|---|
| 特征值 / 线性代数 | 1e-9 | 双侧算法差异仅舍入级 |
| 右端函数取值 | 1e-12 | 纯算术，应近乎精确 |
| 定步长积分（同 h 同步数） | 1e-8 | 只允许累加顺序差异 |
| 定步长 RK4 vs 自适应参考解 | 1e-5，不稳定流形上再放宽 | 误差按 e^(λT) 放大 |

失败先量实际相对误差再决定：是收紧基线容差、加大 `n_points`，还是放宽该条断言并注明原因。

## CI 接入

在既有 pytest 步骤后追加（setup-julia 版本与本地主版本可以不同，只要下限满足包要求）：

```yaml
- uses: julia-actions/setup-julia@v2
  with: { version: "1.11" }
- run: python tests/export_baselines.py
- run: julia --project=julia/<Pkg> -e 'using Pkg; Pkg.test()'
```
