# 工作流细节

这里是动手时的查询手册：计划文件格式、重编号规则、守恒校验原理、分层判定与三重校验的项目适配。SKILL.md 只保留工序骨架，具体参数在此查。

## 1 摸清全貌：要收集什么

| 项       | 命令 / 工具           | 用途                                                |
| :------- | :-------------------- | :-------------------------------------------------- |
| 文档清单 | `Glob **/*.md`        | 确定改动边界，不漏文档                              |
| 行数     | `wc -l <files>`       | 判断是否值得拆分；技术文档超过 400 行通常是拆分候选 |
| 全文     | `Read` 逐篇读         | 记录章节结构、交叉引用、读者对象                    |
| 事实源   | 测试命令、`grep` 源码 | 核对文档里的数字与断言                              |

把「文档声称 X」与「命令实际给出 Y」并列记录成清单，逐条处置。

## 2 定方向：一次问清

语言、拆分边界这类决策用一次 `AskUserQuestion` 解决，给 2–3 个选项：

- 语言：保持原语言 / 全量中文化 / 混合（README 中文、技术文档英文）
- 结构：保持单文件 / 按读者拆分 / 仅精简 README
- 边界：若拆分，按「设计 / 开发」还是其他轴线

推荐项放第一并写明理由（例如项目带 GitHub Release/CI，面向国际用户，推荐保持英文）。用户答完不要再追问其他设定。

## 3 核事实：权威来源清单

文档里的数字没有「大概」，只有「跑出来是多少」：

```bash
# Python / unittest 项目
uv run python -m unittest discover -s tests -t .
grep -c "def test_" tests/test_*.py
grep -rn "expectedFailure\|^from PySide6\|^import PySide6" tests/ *.py

# 通用：把文档里的每个数字变成一条可复算的查询
```

事实核查的三类高频失配：

1. **测试数量/状态**：新增测试后文档没跟上；`expectedFailure` 修复后没摘掉。
2. **依赖断言**：模块后来新增了顶层 import，旧断言「无需某依赖」失效。
3. **配置键数量**：键增删后文档里的「N 个键」变成谎言。

判定原则是「代码与运行结果说了算」，不是「文档历来这么写」。

## 4 分层判定表

| 文档        | 服务读者       | 必含                                                                       | 禁含                                   |
| :---------- | :------------- | :------------------------------------------------------------------------- | :------------------------------------- |
| README      | 首次使用者     | 一句话定位、Quick start、使用步骤、配置入口、构建/测试各一行命令、文档导航 | 内部流程图、模块图、键表、平台打包细节 |
| design      | 想理解系统的人 | 模块分层、执行模型、算法、状态机、UI 内部                                  | 构建命令、环境变量、CI 表              |
| development | 维护与发布的人 | 配置参考、日志、打包签名、CI、测试分布                                     | 用户使用步骤、算法推导                 |

README 里每一处工程细节都换成指向对应章节的链接，链接必须带锚点。

## 5 split_doc.py：plan.json 格式

```json
{
  "source": "docs/technical.md",
  "parts": [
    {
      "out": "docs/design.md",
      "intro": ["# Cotcher — Design", "", "一段读者定位。"],
      "contents": ["## Contents", "", "- [1. Module map](#1-module-map)"],
      "start": "## 1. Module map and dependency layering",
      "end": "## 7. Configuration reference",
      "renumber": {}
    },
    {
      "out": "docs/development.md",
      "intro": ["# Cotcher — Development", "", "一段读者定位。"],
      "contents": ["## Contents", "", "- [1. Configuration](#1-configuration)"],
      "start": "## 7. Configuration reference",
      "end": null,
      "renumber": {"7": "1", "8": "2", "9": "3", "10": "4"}
    }
  ],
  "stub": {
    "out": "docs/technical.md",
    "content": ["# Cotcher — Technical Documentation", "", "已拆分：", "", "- [design.md](design.md)", "- [development.md](development.md)"]
  }
}
```

字段含义：

- `source`：待拆文件，相对 `--root`。
- `parts[].start` / `parts[].end`：切分边界，**必须与源文件中的整行完全一致**（含二级标题前缀与句点）；`end: null` 表示读到文件末尾。
- `parts[].intro` / `parts[].contents`：新文件的头部行，脚本会追加一个空行再接正文；由调用方撰写，不从源文件猜。
- `parts[].renumber`：旧章节号 → 新章节号，只写「变号」的章节。切片之内未列出的章节保持原号。
- `stub`：拆完写回 `source` 的短索引；不写 stub 时必须显式传 `--no-stub`。

执行顺序固定：

```bash
python <this skill dir>/scripts/split_doc.py --plan plan.json --root <project-root> --dry-run
python <this skill dir>/scripts/split_doc.py --plan plan.json --root <project-root>
```

### 重编号规则

脚本对切片内的每一行套用三类替换：

| 对象          | 例子                                   | 结果                                   |
| :------------ | :------------------------------------- | :------------------------------------- |
| 标题          | `## 9.3 PyInstaller arguments`         | `## 3.3 PyInstaller arguments`         |
| Contents 标签 | `[7. Configuration](#7-configuration)` | `[1. Configuration](#1-configuration)` |
| 锚点          | `[Logging](#8-logging)`                | `[Logging](#2-logging)`                |

锚点里的连号也要处理：`#71-matcher-tuning-files`（对应 `### 7.1`）在 `7 → 1` 下变成 `#11-matcher-tuning-files`。映射键按长度降序匹配，所以 `10 → 4` 不会被 `1 → X` 抢先命中。

### 守恒校验

写文件之前脚本先做三件事：

1. 每个 `start` / `end` 边界在源文件中**恰好出现一次**（重复或缺失直接报错）。
2. 所有切片 `start < end`，且不重叠。
3. 相邻切片首尾相接；若中间有空洞，报出空洞行号并拒绝执行。

因此计划写错一个边界不会造成「内容静默丢失」。校验通过后才会写盘。

## 6 锚点 slug 规则

`check_docs.py` 用 GitHub 风格生成锚点：

1. 去反引号，转小写。
2. 删除所有非 `[字母数字下划线空白连字符]` 的字符（Unicode 字母保留，中文标题可用）。
3. 空白折叠为单个 `-`。

例如 `### 1.1 Matcher tuning files` → `11-matcher-tuning-files`。注意**句点被删除而不变成连字符**，所以带小数的章节锚点是连写的数字；手工改锚点时尤其容易写成 `1-1-...` 而失效。

## 7 三重校验的项目适配

三条命令里的项目专用部分按实际替换：

```bash
# ① 链接与锚点（本 skill 脚本，通用）
python <this skill dir>/scripts/check_docs.py README.md docs/*.md

# ② 测试：换成项目所用 runner
uv run python -m unittest discover -s tests -t .
# uv run pytest -q
# npm test

# ③ 格式与检查：固定 rumdl，路径按项目替换
rumdl fmt --check README.md docs/*.md   # 只校验；需实际改写时用 rumdl fmt
rumdl check README.md docs/*.md
```

Markdown 的格式与检查固定走 `rumdl`：`rumdl fmt` 负责格式化，`rumdl fmt --check` 校验格式，`rumdl check` 负责 lint；不引入其他格式化器。校验失败时的回退路径：链接错误回第 6 步，事实错误回第 3 步，结构错误回第 4–5 步。不得降级或关闭规则来换绿。

## 8 交付

`present_files` 打开全部改动文档；回复中列出：文件清单、修正的事实失配（旧值 → 新值）、三重校验结果。若保留了重定向占位，说明其位置与用途。
