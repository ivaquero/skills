# Typst 构件到 marimo 的映射

## 映射表

| Typst                                                  | marimo / Markdown                              | 说明                              |
| ------------------------------------------------------ | ---------------------------------------------- | --------------------------------- |
| `#import "lib/lib.typ": *` / `#show: chapter-style...` | 丢弃                                           | 书籍样式由 `book.yml` 与主题承担  |
| `= 标题` / `== 标题`                                   | `# 标题` / `## 标题`                           | 最多三级                          |
| `<label>` 独立行                                       | 丢弃                                           | 章节内锚点由markdown标题生成      |
| 正文中的 `*强调*`                                      | `**强调**`                                     | Typst 星号即加粗                  |
| `@引用`                                                | 纯文本                                         | 跨页引用需在书籍侧另行配置        |
| `#definition[...]` / `#example[...]`                   | `!!! note "定义"` / `!!! example "例"`         | Material admonition，正文缩进四格 |
| `#definition(title: [...])[...]`                       | admonition 标题带 `：...`                      | 支持 `ctext("...")` 形式          |
| `$...$` 行内                                           | `$...$`                                        | 数学转 LaTeX                      |
| 单独的 `$` 包裹的多行公式                              | `$$ ... $$`                                    | KaTeX 块级公式                    |
| `#figure(image(...), caption: [...])`                  | `![caption][img-n]` + `[img-n]: ../images/...` | 引用式链接，避免路径重写          |
| `#code("...")` / `#code(```python ... ```)`            | `@app.cell` 代码单元                           | 需处理尾逗号、`\"` 转义、嵌套括号 |

## 数学转换要点

Typst 数学不是 LaTeX，直接搬运会渲染失败。脚本处理：

- 函数：`binom(a, b) → \binom{a}{b}`、`frac(a, b) → \frac{a}{b}`。
- 上下标：`_(...)` / `^(...)` → `_{...}` / `^{...}`；`d_"out"` → `d_{\text{out}}`。
- 符号：`∈ ≤ ≥ ∞ ∼ ⋅ × 𝔼 → \in \le \ge \infty \sim \cdot \times \mathbb{E}`；希腊字母与 `𝑨/𝒙/𝒑` 粗体映射。
- 文本：`"PR"(u) → \text{PR}(u)`；`quad → \quad`。
- 函数词：`sum_/ln/log/max/min/exp/sin/cos` 补反斜杠。

未覆盖的 Typst 数学宏会原样保留，需要在校验阶段人工补进 `UMAP` 或 `convert_func`。

## 为什么这样设计

1. **代码每章合并成一个单元**：Typst 章节里的多个 `#code` 片段往往依赖前面片段的变量（例如先定义 `g` 再算中心度）。marimo 不允许同一变量在多个单元定义，合并后 Python 顺序赋值是合法的，同时保留章内逻辑连续性。
2. **单元格变量加 `_` 前缀**：marimo 把单元格函数体的顶层赋值视为全局定义。加 `_` 后变成私有变量，既不影响本单元执行，也不会与其他单元冲突。
3. **共享导入单元**：若每个代码单元都写 `import networkx as nx` 并私有化成 `_nx`，marimo 会报 `private-import-alias`。把导入提到一个单元并保留 `nx` 名，代码单元通过参数接收即可。
4. **引用式图片链接**：marimo-book 会把 `](../images/` 重写为 `](images/`；若 notebook 位于 `python/` 子目录，这会指向 `python/images/...` 而失效。引用定义 `[img-n]: ../images/...` 不会被重写，构建后路径正确。
5. **markdown 单元格缩进**：marimo 期望 `mo.md(r"""` 后的内容另起一行并缩进四格；脚本按此生成，避免 `markdown-indentation` 告警。

## 已知限制

- 不处理 Typst 表格、图注编号、`#figure` 中的子图网格。
- 定义/例子中的多级列表会按普通行处理，缩进可能被压平；遇到这种情况先转出初稿，再手工整理 Markdown。
- 代码块里的 `input()` 必须改成固定示例值，否则非交互导出会永久阻塞。
