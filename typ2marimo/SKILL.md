---
name: typ2marimo
description: "把 Typst 章节文件(.typ)转换成 marimo notebook(.py)，支持多章整合、公式/定义/插图/代码块迁移、变量冲突修复，并适配 marimo-book 成书。触发词：typ 转 marimo、Typst 章节转 .py notebook、把若干 .typ 合并为一个 notebook、把章节接入 marimo-book 目录、修复转换后的 multiple-definitions 或图片路径失效。不用于 Typst 整书排版(见 project-typ)或 LaTeX 版面复刻(见 tex2typ)。"
agent_created: true
---

# typ2marimo

**技能类型**：流程型。输入一组 `.typ` 章节，按规划、转换、校验、接入的工序产出可直接被 `marimo edit` 打开、可被 `marimo-book` 构建的 `.py` notebook。

## 边界与输入判据

- 处理的是**文本型章节**：正文、标题、定义/例子、公式、图片、代码块。不是通用 Typst 编译器，不处理复杂布局、表格、自定义 show 规则。
- 开工前先确认四件事：源文件清单、整合成几个 notebook、输出目录与文件名、图片前缀（`images/` 相对 notebook 的路径）。缺失就问，不要猜章节归属。
- 完成标志：每个输出 notebook 通过 `marimo check`，导出执行无 error 输出，`marimo-book build` 无图片链接警告。

## 工序

### 1. 规划分组

按主题把 `.typ` 分配到目标 notebook，并记录顺序。例如：`11-随机图.typ + 14-全网分析.typ → 04a-random-graphs-and-global-metrics.py`；`12-节点分析.typ + 13-群分析.typ → 04b-node-and-group-analysis.py`。分组决定 TOC 顺序，先定再转。完成标志：分组表落定，每个 `.typ` 有唯一归属与目标文件名。

### 2. 运行转换脚本

```bash
python <skill>/scripts/typ2marimo.py \
  --chapter 11-随机图.typ --chapter 14-全网分析.typ \
  --output python/04a-random-graphs-and-global-metrics.py \
  --title "随机图与全网分析" --subtitle "两章整合说明" \
  --image-prefix ../
```

- `--chapter` 可重复；同一命令里的章节合并进一个 notebook，章节之间插入 `---`。
- `--image-prefix` 默认 `../`，适用于 notebook 在 `python/`、图片在根目录 `images/` 的布局。
- 默认生成共享导入单元 `import networkx as nx`。用 `--shared-import "import numpy as np"` 覆盖（可重复），或 `--no-shared-import` 关闭。
- 脚本会做四件关键事：Typst 数学转 LaTeX；`#definition`/`#example` 转 admonition；`#code` 合并为每章一个代码单元并把单元格级变量改成 `_` 前缀；图片写为引用式链接。原因见 `references/typst-subset.md`。完成标志：脚本打印 `wrote <output> (<n> blocks)` 且输出文件存在。

### 3. 静态校验

```bash
uv run marimo check --fix <output.py>
uv run marimo check <output.py>
```

`--fix` 只用于修正格式（如 markdown 缩进）；如果它改了变量绑定，优先检查是否仍有重复定义。目标是零 issue。常见报错与对策见 `references/runtime-patches.md`。

### 4. 运行校验

```bash
uv run marimo export ipynb <output.py> --include-outputs -o /tmp/check.ipynb
```

检查导出的 ipynb 是否含 `output_type: error`。这一步能抓到静态检查抓不到的问题：废弃 API、`input()` 阻塞、数据形状不匹配。修复后再导出一次。

### 5. 接入书籍并构建

在 `book.yml` 的 `toc` 中按第 1 步的位置加入新 notebook，然后：

```bash
MPLBACKEND=Agg uv run marimo-book build --clean
```

确认构建日志没有 `contains a link ... but the target ... is not found` 一类图片警告。只有转换产物全部验证通过后，才删除源 `.typ` 文件。

## 完成判据

1. 生成文件顶部有 `import marimo` 与 `app = marimo.App(...)`，底部有 `if __name__ == "__main__": app.run()`。
2. `marimo check` 无 issue；导出 ipynb 无 error 输出。
3. 正文中不再出现 `#figure(`、`#code(`、`#definition[`、`binom(`、`sum_` 等原始 Typst 语法。
4. 图片引用形如 `[img-n]: ../images/...`，书籍构建无缺失图片警告。
5. 已在 `book.yml` 中登记，TOC 顺序与规划一致。

## 踩坑点

- **现象**：`marimo-book` 把 `](../images/` 重写为 `](images/` → 图片 404。**原因**：notebook 在 `python/` 时重写后的路径指向错误目录。**对策**：写引用式链接 `[img-n]: ../images/...`，引用定义不被重写。
- **现象**：`marimo check` 报 `multiple-definitions` → 多个单元定义同名变量。**原因**：同一代码单元变量在多个 notebook 单元重复绑定。**对策**：确认代码已按章合并，脚本把单元格级变量改为 `_` 前缀；仍有冲突则用共享导入单元。
- **现象**：`marimo export` 永久阻塞 → 代码里的 `input()` 等非交互调用。**原因**：导出环境没有 stdin。**对策**：改成固定示例值，如 `_user = 1`。
- **现象**：Windows 上 `marimo-book build` 卡死 → `asyncio.run` 死锁。**原因**：marimo 0.25 的导出 runner 与事件循环冲突。**对策**：把 `_export_runner.py` 里的 `asyncio.run(_run(...))` 改为 `asyncio_run(_run(...))`；重建 venv 后需重做。
- **现象**：书籍构建后图片仍缺失 → 前缀算错。**原因**：`--image-prefix` 与实际目录层级不符。**对策**：按 notebook 到 `images/` 的相对层级重设前缀，再用构建日志验证。

完整清单见 `references/runtime-patches.md`。

## 资源

- `scripts/typ2marimo.py`：转换脚本，CLI 见 `--help`。
- `scripts/selfcheck.py`：无依赖自检，先用它确认脚本未被改坏。
- `references/typst-subset.md`：Typst 构件到 marimo 的映射与设计理由。
- `references/runtime-patches.md`：转换后常见的运行时/环境兼容问题与修复清单。
- `evals/evals.json`：回归测试提示词。
