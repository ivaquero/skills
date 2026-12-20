# touying deck 的包能力

来源是课件仓库的 `references/packages.md`，只保留 touying-quick 与 theorion 两段
（qooklet 书稿与其它 preview 包仍留在 typ-book 技能包）。

```text
Windows : %APPDATA%\typst\packages\local     （本地开发版，可直接改写）
          %APPDATA%\typst\packages\preview   （已发布版，只读参考）
```

两个目录都要查；`local` 会遮蔽同名 `preview` 包。

## touying-quick —— 幻灯片模板

位置：`packages/local/touying-quick/<version>/`，entrypoint `src/lib.typ`。

### 主入口

```typst
#show: touying-quick.with(
  title: "标题",
  subtitle: "",              // 留空则用 info.series
  heading-idx: true,         // 是否给 heading 加 "1.1." 编号
  bgimg: bgsky,              // bgsky | bghexagon | bgbook | bgyellowish
  theme: "blue",             // blue | red | green
  info: default-info,        // 见下
  styles: default-styles,
  names: default-names,
  logo: emoji.bookmark,
  supplement: [],            // 结束页之后的补充页
  lang: none,                // 默认取 info.lang
)
```

它自动产出：标题页 → 目录（depth 1）→ 正文 → 结束页（`info.ending`）。

### `src/config/info.toml` 的字段

```toml
[default]  # 或任意自定义节名
footer = "..."          # 每页页脚文字
header = "..."          # 页眉（touying-quick 未直接使用，qooklet 会用）
lang = "zh"             # "zh" | "en"
author = "主讲：..."
series = "系列课程名"    # subtitle 留空时顶上
institution = "..."
ending = "谢谢大家"      # 结束页大字
```

### `bgimg` 常量

`bgsky`、`bghexagon`、`bgbook`、`bgyellowish` —— 对应 `src/config/*.png`。

### `src/config/styles.toml` 的颜色主题

`[colors.blue]` / `[colors.red]` / `[colors.green]`，每节含 20 个键：
`primary`、`primary-light`、`primary-lightest`、`primary-dark`、`primary-darkest`，
`secondary`*、`tertiary`*、`neutral`* 同构。

映射到 touying 的 `config-colors()`：`primary` → heading level 1，`secondary` → level 2，
`tertiary` → level 3，`neutral` → 正文。

### `utils.typ` 导出（与 qooklet 的同名，deck 场景生效）

```typst
#ctext(label, size: .8em, font: <zh 数学字体>, ..options)
#tableq(data, k, inset: 0.3em, stroke-color: rgb("000"))
#table-three-line(color) / #table-no-left-right(color)
#code(text, lang: "python", breakable: true, width: 100%)

// 提示框（本体来自 theorion）
#tip[...]  #note[...]  #quote[...]  #warning[...]  #caution[...]
```

### `referable.typ` —— 公式编号与引用

公式编号格式为 `(章节号.序号)`，序号**在同一 level-1 标题内重新计数**。

```typst
$
  V(s) = max_a sum_(s') P(s' | s, a) (R(s, a, s') + gamma V(s'))
$ <bellman>

见 @bellman
```

`code-block-style(body)` 会把 `codly` 初始化好（`display-name: false`、灰底、无斑马纹），
所以 deck 里直接用 ``` 围栏代码块也会带行号。

`bibx(bib, main: false)` 用于参考文献：同一文档里只有第一处 `bibx` 或标记 `main: true` 的那处会渲染。

---

## theorion —— 提示框本体

由 touying-quick 的 `deps.typ` 转发：

```typst
#import "@preview/theorion:0.6.0": *
```

在 `touying-quick` 里通过 `show: show-theorion` 挂上默认样式，
所以 deck 中直接写 `#note[...]` / `#warning[...]` 即可。

`set-theorion-numbering("A.1")` 可改编号格式（qooklet 的 appendix 会调用）。
