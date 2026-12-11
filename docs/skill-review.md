# skill 审核报告

基线：commit `d3e3d37`（2026-11-29 12:28 实审）→ 两轮修复与复测：同日 12:49、12:58，同一工作区。
范围：仓库内 14 个带 `SKILL.md` 的包。
方法：逐包跑包自检、`ruff check --no-fix --no-fix-only`、`ruff format --check`、`ty check`、
`rumdl check` / `fmt --check`、`tools/parity_check.py`、`.workbuddy/tools/eolcheck.py`，
再逐份读 `SKILL.md` 比照 `docs/basics.md` 的 25 条硬规则。
**未做**：触发实测（要起真实对话逐条试说法）。

## 结果

原有 16 条未决项：**已修 16，留存 0**；复检又记 4 条，**已修 4，留存 0**。合计 20 条全部关闭。复测结果：

| 检查                             | 复测结果                                                          |
| :------------------------------- | :---------------------------------------------------------------- |
| `ruff check` / `ty check`        | 0 / 0                                                             |
| `ruff format --check`            | 47 个文件已格式化                                                 |
| `rumdl check` / `fmt --check`    | 56 个文件 0 问题 / 0                                              |
| 包自检                           | 14/14 退出码 0                                                    |
| `tools/parity_check.py`          | 0 失败、3 处已登记分歧（理由均写明边界）、2 条提示（doc-parity）  |
| `.workbuddy/tools/eolcheck.py`   | 158 个文件，无非纯行尾、无裸 CR                                   |
| `.workbuddy/tools/tablecheck.py` | `docs/` 3 份全部对齐；全仓只剩登记在 `RECORDED_MISALIGNED` 的旧表 |

上面的数字核对于本轮改动。原先尚未跟踪的 `fix_zorder.py` 已落定并记进所属包的 `SKILL.md`，
该例外随之消失；两个 drawio 包现已合并为 `svg2drawio`，自检入口随之改为单一一个。

仍超 5000 token 软门槛的只剩 2 个，且各自写了篇幅说明：`project-typ` 8.8k、`project-py` 5.8k。
`skill-inspect`（原 `skill-draft`，3.2k）与三个 scoop 包（3.7k–4.2k）已回到门槛内。

已验证、别改坏的部分：

- `project-typ` 的篇幅说明是「不拆」的范文：逐节说清这一节为什么必须留在正文。
- `drawio2vsdx` 的八步工序每条带可判定的完成标准，`rsvg-convert` / `magick` 缺失有回退。
- `media-merge` 的「第一轮只出表、等用户点头」是真闸口，脚本层把 `--run` 与预览分开。
- `skill-inspect` 的规则表与 `checkers.py` 双源结构（`file-types.json` 加数据即可扩类型）不要改回硬编码；它现在是只读审核引擎，`--fix` 才走修复阶段。
- 新加的 doc-parity 只比节骨架与 `references/` 索引，**不比措辞**，少一节或漏索引一段才算漂移。
  记录在 `DOC_DIVERGENCES` / `REF_DIVERGENCES` 里的例外每次运行都会打印。
- 分歧台账现在只剩三条，每条都写了「为什么不能直接统一」：`E012`/`E013` 是 main-plus 独有的两条 checkver
  内容规则（extras 用 `E005` 概括结构），`find_repo_root` 的优先级差异是「装好的副本优先 vs 当前 checkout
  优先」的设计选择，`insert_summary_row` 的签名差异源自两个桶 README 的列标签不同（`Language` vs `Note`）。
  `$Scoop` / `$SCOOP` 的查找已统一，那一条已从台账删除。

## 2026-12-11 轮（基线 HEAD `2f1f7d6`，15 个包）

基线 `2f1f7d6` 上的复测：`verify.py <15 包>` 退出码 0（Python 49 / Markdown 58 / JSON 8）、
`--run-selfchecks` 15 个包全部退出码 0、`parity_check` 0 失败（101 个共享定义逐字节一致）、
`tablecheck` 0、`eolcheck` 0。本轮收尾时另一会话在 11:01–11:07 连提三次（`6c626b4` /
`ee7d718` / `3897dbb`），**已把本节与其余 10 个文件的改动一并带进 HEAD，工作区现为 clean**——
我全程没有执行任何 `git add/commit`，改动入库不是我这边的动作。复跑全量：15 包「审计 + 包自检」
退出码 1，5 项告警全部落在 `article-scrape`（见下）；排除该包的 14 个包退出码 0；
`parity_check` 0 失败、`tablecheck` 0、`eolcheck` 0（168 个文件）、包自检 15/15 通过。
**仍未做**：触发实测。

这一轮的重点是给 `skill-inspect` 补盲区，四条新规则各自带正反样本，
引擎 self_check 由 `2f1f7d6` 实测的 32/32 扩到 41/41：

| 规则                     | 补掉什么                                                                                                                           |
| :----------------------- | :--------------------------------------------------------------------------------------------------------------------------------- |
| `package_selfcheck` 收紧 | 包内没有 `scripts/` 或没有注册入口时，以前静默返回「无问题」，现在直接报                                                           |
| `no_tool_versions`       | 正文把 CLI 工具钉成某个版本（`basics.md` 结构·硬规则 5）；运行时现取与「≥ 版本」的最低要求放行，库名不管——那是上游知识不是环境钉死 |
| `package_index`          | 索引以前只查 `references/`，`scripts/` 与 `assets/` 里的孤儿文件无人管                                                             |
| `self_size_claim`        | 正文自述的「N 行 / N KB」与文件实际值对账（行数 ±1、KB ±10%）；token 不判，仓内没有 tokenizer                                      |

修掉的内容：

- 正文数字不实：`project-py` 378→387 行；`svg2drawio`「约 430 行 / 25 KB」→「315 行 / 29 KB / ~8.8k token」。
- 版本号硬规则：`project-py/references/toolchain.md` 去掉 `ty 0.0.78`，改为 `ty --version` 现取。
- 指针歧义：`scoop-extras-cn` 把桶内文件 `scripts/AppsUtils.psm1` 的写法改成「桶里的文件，不在本包内」。
- 索引缺口：`article-scrape` 补脚本模块边界说明、`typ2drawio` 补 `assets/` 说明。
- 跨包重复：`drawio2vsdx` 与 `typ2drawio` 的安装约定段改为「公共约定见 README + 本包特有约束」。
- `README.md` 补 `png2julia`、`py2julia` 两节与目录两行（这两包 `docs/design.md` 尚无小节，设计列填 `—`，不留悬空锚点）。
- description 超 300 软门槛：`svg2drawio` 365→253、`png2julia` 323→268、`article-scrape` 436→281，触发分支、「不适用」反例句、主题前缀与 Title Case 两条分支全部保留。
- 8 个包内遗留的 `scripts/__pycache__` 与 `scripts/.ruff_cache`（12 个目录，`git ls-files` 确认
  未跟踪）已删除。

仍超 5000 token 软门槛的是 3 个，不是上一轮的 2 个：`project-typ` ~9.0k、`svg2drawio` ~8.8k、
`project-py` ~6.2k——`svg2drawio` 由两个 drawio 包合并而来并已涨过门槛，上一轮那句「只剩 2 个」对它已失效。

留存未决：

- `article-scrape` 由另一会话在本轮中途连续落盘（10:41–11:19）并自行提交为 `9d3ae95` /
  `6c626b4` / `ee7d718` / `3897dbb` / `d8b9187`（其间把本节覆盖回旧版一次，已重写）。它带来的
  6 处告警已清掉 5 处：`render.py` `SIM905`（改前改后用 AST 取词集比对，26 个虚词一字不差）、
  `selfcheck.py` `SIM300`、4 个文件未格式化、`topic.py` 的 ty 诊断（`_LOOKUP` 补
  `dict[str, str]` 标注即可，字面量元组的值类型是 Literal 并集）、`references/output.md:23`
  与 `docs/design.md:162` 的 MD038。
- 新规则在真实数据上的正反证据（对 `2f1f7d6` 的旧文件跑，避免自证）：`self_size_claim`
  对 `svg2drawio:315` 报「claims 430 行, the file has 315」与「claims 25.0 KB, the file is
  29.5 KB」、对 `project-py:382` 报「claims 378 行, the file has 387」；`no_tool_versions`
  对 `project-py/references/toolchain.md:178` 报 pins 'ty 0.0.78'。修后 15 个包三条新规则命中 0。
- **仍剩一处修不掉**：`article-scrape/scripts/pdf.py:240` 写成 `except OSError, ValueError:`，
  是无效 Python，且 **已在 HEAD 里**（`git show HEAD:article-scrape/scripts/pdf.py` 同样编译失败），
  该包自检在 `import pdf` 处直接崩，所以全量 `verify.py --run-selfchecks <15 包>` 退出码 1。
  修法只是加一对括号。我在 11:13 / 11:14 / 11:18 / 11:20 各写进去一次，对面有进程持续回存同一
  文件（mtime 11:12:44 → 11:15:39 → 11:19:56，最后一次在我写入后 1 秒内被还原），故停手。
- `docs/design.md` 与 `design.en.md` 已补 `### png2julia`、`### py2julia` 各一节（每份纯新增
  59 行，含 bash 块与 mermaid 流程图）；README 目录两个 `—` 换成真锚点并重排表块，
  `rumdl check` 三份文档 0 问题，README 33 个相对链接 broken=none。
- 本轮仓库又长出一个第 16 包 `doc-summarize`（`b739c24 doc-summarize: add`），不在批准范围内，未修。只读跑一遍就 22 项告警：`scripts/` 没有注册自检入口（正是本轮收紧的 `package_selfcheck` 报出来的，以前这种包会静默全绿）、`UP009` ×2、`I001`、`E702` ×11、`BLE001`、`PIE810`、`PERF102` 与 3 处 Markdown 问题。
- 触发实测（该触发 / 不该触发）两轮都没做：静态自检绿灯不等于它在宿主里被触发并跑过一次。
- 安装副本已同步：覆写 `checkers.py` 与 `file-types.json` 后两棵树 5 个文件 sha256 全等，
  安装位置跑 self_check 同样 41/41。
- 收尾门禁（11:21 实测）：排除 `article-scrape` 的 14 个包「审计 + 包自检」退出码 0
  （Python 42 / Markdown 54 / JSON 7，共 111 个文件全过）；`parity_check` 0 失败、
  `tablecheck` 0、`eolcheck` 0；`skill-inspect` self_check 41/41（基线 `2f1f7d6` 为 32/32）。
