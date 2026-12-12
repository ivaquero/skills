# 跨仓库孤儿模块复现：Python → Julia 包 API 分支

主线（SKILL.md 的六步）适用于「源 Python 在本仓库内、被章节实际引用」的逐章迁移。
当源模块在**另一个仓库**、且是**无引用的孤儿原型**时，目标不是「逐章替换」，而是
「忠实复现全部图 + 清理源侧源码」。六步骨架仍适用，但**盘点、基线、删除**三处的判据不同。

## 1. 触发条件与分支判定

| 信号 | 主线：逐章迁移 | 本分支：跨仓库孤儿复现 |
|---|---|---|
| 源位置 | 当前仓库 `python/` | 另一仓库的 `python/`（或等价目录） |
| 章节是否引用源图 | 是，`genby` / `companion` 指向源 | 否，源码注册了 chart ID 但正文与 `images/` 均无对应物 |
| 源是否可运行 | 可运行，能导出双轨基线 | 常不可运行（缺依赖、无人维护），只能单轨固定 seed |
| 交付形态 | 章节脚本一一替换 | 计算核心下沉为共享包 API，章节脚本只出图 |
| 删除范围 | 本仓库内已验证的旧脚本 | 跨仓库删源文件 + 改源 README 显式清单 |

判定孤儿模块的三项证据（三项齐备才走本分支）：

```bash
# 1) 源码里注册的 chart ID
grep -h "@chart" <source-repo>/python/<module>.py
# 2) images/ 下无对应产物目录
ls <source-repo>/images/<topic> 2>&1
# 3) 正文无引用
grep -rln "<topic>/\|<chart-id>" <source-repo> --include="*.typ" 2>/dev/null
```

若第 3 项有引用，回到主线：那不是孤儿，删除会破坏书稿。

## 2. 先澄清落点与删除范围，再动手

跨仓库且以删除收尾，属于不可逆的越界操作。用一次结构化提问把两件事一次问清：

- **复现落点**：目标仓库的 Julia 目录，还是源仓库内重做？
- **删除范围**：复现验证后删源文件，还是先只复现、删除另列清单待确认？

给出「推荐项 + 后果」而不是开放式追问；得到明确选择后才建任务清单。
源文件若被 Git 跟踪，删除可恢复——在最终报告中写明这一点，但**不自动 commit**。

## 3. 计算核心下沉：包 API + 薄章节脚本

不要一比一翻译出七个大脚本。把可测的算法函数放进共享包并导出，章节脚本只做
参数装配、渲染、保存：

| Python 侧 | Julia 侧 |
|---|---|
| `python/<module>.py` 的算法函数 | `julia/<Pkg>/src/<module>.jl` 的导出函数 |
| `@chart` 注册 + `main()` 出图 | `julia/chNN_<name>.jl` 薄脚本，调包 API 后 `save` |

判据：一个函数若值得被契约测试直接调用，就属于包 API；只有绘图布局属于脚本。
这样新增导出函数天然获得单测入口，也便于复用（同一 API 可被多章调用）。

## 4. RNG 对齐与依赖同步（本分支最高频坑）

Python 的 `np.random.seed(s)` / `default_rng(s)` 对应 Julia 的 `MersenneTwister(s)`。
所有随机 API 都显式接受 `seed` 关键字并把 RNG 作为参数下传，不要用全局随机态：

```julia
function barnsley_fern(n; seed::Integer=1)
    rng = MersenneTwister(seed)
    # ... 每一步都从同一个 rng 取样
end
```

依赖改动要**手工同步三处**，不要跑 `Pkg.update` 引入无关升级：

1. `julia/<Pkg>/Project.toml` 的 `[deps]` 加 `Random = "9a3f8284-a2c9-5f02-9a11-845980a1fd5c"`。
2. 仓库根 `Manifest.toml` 里 `[[Dynamics]]`（或对应包）的 `deps` 数组加 `"Random"`。
3. `julia/<Pkg>/Manifest.toml` 同一位置加 `"Random"`（该 stdlib 条目通常已存在，无需新增）。

忘记第 1 步的症状是预编译时 `UndefVarError: Random not defined`；
只做第 1 步而漏掉 Manifest 的症状是包能加载但环境快照与锁定文件不一致。

Julia 侧两个具体类型坑（本次实测）：

- `cumsum` 作用于元组仍返回元组，`searchsortedfirst` 要求 `AbstractVector`：
  写 `cum = collect(cumsum(probs_tuple))`，不要直接把元组传进去。
- 包源码用到 `Random` / `Base64` 等 stdlib 时，Project 与两个 Manifest 必须同时声明，
  这是本仓库既有约定（此前修过 `Base64`），不要只改一处。

## 5. 基线：双轨导出 vs 单轨固定 seed

| 源状态 | 基线来源 | 写入位置 | 断言含义 |
|---|---|---|---|
| Python 可运行、依赖齐全 | Python 导出（见 contract-testing.md） | `baselines/chNN.jl` | 双轨数值一致性 |
| 源是孤儿且不可运行 | Julia 自身固定 seed 生成 | `baselines/repro.jl` | 回归锁定，不是双轨证明 |

单轨基线的生成方式：用 `@printf("%.17g", x)` 打印少量代表量（点数、极值、
序列前几项、末态），固定 seed 与网格尺寸，把输出粘进基线文件。
在测试文件头部注释中写明「基线由 Julia 固定 seed 生成，非 Python 双轨对齐」，
避免后来者误读为双轨证据。

覆盖率元测试：若仓库有「每个导出函数必须被测试直接调用」的门禁，新增 API 必须
全部在测试里出现（包括底层网格初始化与单步更新函数），否则 `Pkg.test` 会红。
新增包 API 时同步扩充测试与基线，不要只测最终结果。

## 6. 文档引用：数值对齐不等于语义一致

忠实复现 Python 算法可能与目标书正文的**符号约定**冲突（例：多重分形 τ 的正负号
两套写法）。此时：

- 把新脚本列入章节的 `companion(...)` 清单，但**不要把图插入正文**；
- 在最终报告中明确说明冲突原因，避免用户以为遗漏；
- 溯源检查会把这类图标为「有脚本、无章节引用」的 WARN。若仓库已有同类 WARN，
  该状态是可接受的，不是 FAIL；但要确认 FAIL 数为零。

## 7. 删除与并发改动隔离

删除前做一次完整引用审计（排除 `.tmp` 等临时目录），然后才执行：

```bash
git ls-files <source-repo>/python/<module>.py         # 确认可恢复
grep -rln "<module>\|<chart-id>" <source-repo> \
  --include="*.py" --include="*.typ" --include="*.md" --include="*.toml"
```

两个关键判断：

- **自动发现 vs 显式清单**：若源仓库的主题表由文件名自动发现（如 `TOPICS` 从
  `python/*.py` 派生），删文件即自动移除条目，**不要改发现代码**；只有 README
  等处的显式列表需要手工删项。
- **并发改动隔离**：若 `git status` 出现本轮未碰过的修改或新目录，说明有外部进程
  在同时工作。只删授权文件、只改确属本次的那一行，其余一律不动，并在报告中说明。

## 8. 终验清单

| 检查 | 判据 |
|---|---|
| 新章节脚本逐个实跑 | 全部出图，无异常 |
| `Pkg.test()` | 全绿；新增 testset 全通过；覆盖率元测试通过 |
| 溯源检查 | OK；新图 WARN 级别与仓库既有状态一致，FAIL 为零 |
| 全书编译 | 退出码 0 |
| 源仓库包导入 | 主题表正确缩减，无残留引用 |
| 工作区 | 改动未提交；新图属未跟踪文件需手动 add |

## 流程总览

```mermaid
flowchart TD
    A[源仓库审计: chart ID / images / 正文引用] --> B{三项皆空?}
    B -- 否 --> M[回主线: 逐章双轨迁移]
    B -- 是 --> C[一次澄清: 复现落点 + 删除范围]
    C --> D[算法下沉为包 API + 薄章节脚本]
    D --> E[seed / Random 依赖三处同步]
    E --> F{源可运行?}
    F -- 是 --> G[Python 导出双轨基线]
    F -- 否 --> H[Julia 固定 seed 单轨基线]
    G --> I[契约 + 覆盖率测试]
    H --> I
    I --> J[文档 companion 更新; 符号冲突则不插正文]
    J --> K[引用审计 + 隔离并发改动]
    K --> L[删除源文件 + 改显式清单]
    L --> N[终验六项]
```
