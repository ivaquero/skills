# 转换后常见兼容问题

按发生阶段排列。优先用静态/运行校验定位，再按表处理；不要一上来就改源码。

## 转换阶段

| 现象                   | 原因                                             | 对策                                                                                     |
| ---------------------- | ------------------------------------------------ | ---------------------------------------------------------------------------------------- |
| `unparsable-cells`     | `#code("...")` 的字符串内有 `)` 或有尾逗号       | 转换脚本的 `matching()` 已跳过字符串并 `rstrip(",")`；若仍失败，检查是否用了单引号字符串 |
| `multiple-definitions` | 多个单元定义同名变量                             | 确认代码已按章合并；脚本会把单元格级变量改为 `_` 前缀                                    |
| `private-import-alias` | 多个单元重复 `import networkx as _nx`            | 用共享导入单元，代码单元签名 `def _(nx):`                                                |
| 图片 404               | marimo-book 把 `](../images/` 重写为 `](images/` | 用引用式链接 `[img-n]: ../images/...`                                                    |
| 公式渲染失败           | Typst 数学语法残留                               | 补 `UMAP` / `convert_func`；检查 `binom(`、`sum_`、`frac(` 是否已转换                    |

## 运行阶段

| 报错                                                             | 原因                                           | 对策                                                                                        |
| ---------------------------------------------------------------- | ---------------------------------------------- | ------------------------------------------------------------------------------------------- |
| `input()` 永久阻塞                                               | 非交互导出没有 stdin                           | 改为固定示例值，如 `_user = 1`，并加注释说明                                                |
| `module 'networkx' has no attribute 'to_numpy_matrix'`           | NetworkX 3.x 移除                              | 改 `nx.to_numpy_array`                                                                      |
| `'generator' object is not subscriptable`                        | `nx.shortest_path` 无 target 时返回生成器      | 包成 `dict(nx.shortest_path(...))`                                                          |
| ``interp2d has been removed``                                    | SciPy ≥1.14                                    | 用 `RegularGridInterpolator` 写兼容函数，保持原调用签名                                     |
| `stem() got an unexpected keyword 'use_line_collection'`         | Matplotlib 新版                                | 删除该参数                                                                                  |
| `boxplot(labels=...)`                                            | Matplotlib 新版                                | 改 `tick_labels=...`                                                                        |
| `ndtr() takes from 1 to 2 positional arguments but 3 were given` | SciPy `norm.cdf(x, loc, scale)` 位置参数被弃用 | 改 `norm.cdf(x, loc=..., scale=...)`；`kstest` 用冻结分布 `ss.norm(loc=..., scale=...).cdf` |
| `unsupported format string passed to numpy.ndarray.__format__`   | 预测返回数组                                   | 取 `float(...[0])` 再格式化                                                                 |
| `NDFrame.to_excel() takes 2 positional arguments`                | pandas 3                                       | 位置参数改 `sheet_name=`                                                                    |
| `'OpenpyxlWriter' object has no attribute 'save'`                | pandas 3                                       | `writer.save()` 改 `writer.close()`                                                         |
| `check_array(force_all_finite=...)`                              | factor_analyzer 与 sklearn 1.10 不兼容         | 在 venv 内把该包中的 `force_all_finite=` 改成 `ensure_all_finite=`                          |
| `The solver CPLEX/ECOS_BB is not installed`                      | 求解器缺失                                     | 能用线性近似就改 `GLPK_MI`；否则补装对应求解器                                              |

## 书籍构建阶段

- Windows 上设置 `MPLBACKEND=Agg`，否则 `plt.show()` 可能用 GUI 后端。
- `marimo-book` 的导出 runner 在 Windows + marimo 0.25 上可能因 `asyncio.run` 死锁：把 `.venv/Lib/site-packages/marimo_book/_export_runner.py` 中的 `asyncio.run(_run(...))` 改为 marimo 的 `asyncio_run(_run(...))`。重建 venv 后需重做。
- 依赖版本约束：`marimo-book 0.1.x` 要求 `marimo<0.26`；Windows 上 `loro 1.19` 无 wheel，需 `loro<1.19`。
- 源 notebook 自带的数据形状错误（下标越界、广播不匹配）不属于转换问题。构建会把 traceback 发布到页面；如用户要求零错误，再逐单元修业务代码。
- 删除源 `.typ` 前，先确认输出 notebook 已通过静态检查、运行检查与书籍构建。
