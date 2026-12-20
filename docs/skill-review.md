# skill 审核报告

基线：commit `d3e3d37`（2026-11-29 12:28 实审）→ 两轮修复与复测：同日 12:49、12:58，同一工作区。
范围：仓库内 14 个带 `SKILL.md` 的包。
方法：逐包跑包自检、`ruff check --no-fix --no-fix-only`、`ruff format --check`、`ty check`、
`rumdl check` / `fmt --check`、`tools/parity_check.py`、`.workbuddy/tools/eolcheck.py`，
再逐份读 `SKILL.md` 比照 `docs/basics.md` 的 25 条硬规则。
**未做**：触发实测（要起真实对话逐条试说法）。

> **本节是 2026-11-29 的基线快照，下面的数字已经过期，只作历史留痕。** 现量（本轮实测）：16 个包、受审 129 个文件、`tools/verify_all.py` 26 步且自检覆盖 16/16、eolcheck 174 文件、`checkers.py` self_check 47/47。基线之后 `article-scrape` 已改名 `doc-scrape`（commit `b2d41cc`），下面各小节里的旧包名按「不改历史」原则保留，检索时按新名对应。2026-12-21 起，六个 Typst/LaTeX 包（`typ-book`、`typ-slide`、`typ2drawio`、`typ2marimo`、`tex2typ`、`tex-doc`）迁出至独立仓库 `typst-tex-skills`，另有两个 Julia 包（`png2julia`、`py2julia`）迁出至独立仓库 `julia-skills`，本仓现为 8 个包；下文涉及这些包的记录均为迁出前的历史快照。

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

仍超 5000 token 软门槛的只剩 2 个，且各自写了篇幅说明：`typ-book` 8.8k、`project-py` 5.8k。
`skill-inspect`（原 `skill-draft`，3.2k）与三个 scoop 包（3.7k–4.2k）已回到门槛内。

已验证、别改坏的部分：

- `typ-book` 的篇幅说明是「不拆」的范文：逐节说清这一节为什么必须留在正文。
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

仍超 5000 token 软门槛的是 3 个，不是上一轮的 2 个：`typ-book` ~9.0k、`svg2drawio` ~8.8k、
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

## 2026-12-11 轮续（doc-summarize 修复与第 16 包登记）

范围经批准：A1 选路线 1（脚本移进 `references/` 的 python 围栏），修 A 档硬规则失败、
B 档正文与代码不一致、C 档登记缺口；D 档三项未批准，未动。

- **路线 1 落地**：`docx_to_marked_text.py`（158 行）与 `md_to_pdf.py`（476 行）原样搬进
  `references/docx-to-marked-text.md`、`references/md-to-pdf.md` 并标注为完整模板，
  `scripts/` 只剩纯标准库自检。搬出 `scripts/` 后引擎的 `script_stdlib_only` 看不见这段代码，
  所以自检改从围栏抽代码做三件事：`compile()` 验模板可还原、抽 `add_argument` 与正文长开关
  逐一对账、抽第三方 import 与 `pip install` 行对账。做法沿用 `py2julia` 的先例。
- **A 档清零**：补 `**技能类型**` 声明；两处围栏补 `bash`（MD040）；两个脚本的 ruff 16 项与
  format 归零（UP009×2 / I001 / PIE810 / PERF102 自动修，E702 拆行，E741 改名，BLE001 按仓库
  既有先例加 `# noqa: BLE001` 并写明理由）。
- **B 档**：安装行补 `pymupdf`，并把「没装也出 PDF、只是没有侧边书签」写进正文与模板文档。
  原先正文只在特性列表里宣称书签由 PyMuPDF 写入，而脚本缺库时仅打印一行提示就返回。
- **C 档登记**：README 目录新增 `doc-summarize` 行（分组 `文档`，紧跟 `doc-enhance`）与
  「调用 skill」小节；`docs/design.md` 增设 `## 文档` 组（把 `doc-enhance` 从 `## 工具` 移入）
  并补 `### doc-summarize`，`docs/design.en.md` 同步 `## Docs`；正文里五条「改脚本勿回退的坑」
  迁入 `references/md-to-pdf.md`。
- **本包首个自检入口**：`scripts/selfcheck.py`（211 行，只用标准库）。首跑抓出 7 项真实缺陷，
  与审查报告的 A/B 档逐条对应。三条反例证明它真的会红：摘掉 `pymupdf` 安装行报未声明；正文捏
  一个 `--peek-ghost` 报 argparse 里没有该开关；脚本自带写坏的临时副本自证指针与类型检查有效。
- **更正上一轮的归因**：`article-scrape/scripts/pdf.py:240` 的无效语法不是有人反复回存，而是
  `ruff format` 在 `target-version = "py314"` 下按 PEP 758 主动删掉 `except (A, B):` 的括号，
  本机 CPython 3.13 不接受——正是 `skill-inspect/references/gotchas.md` 记过的坑。按该文档的
  解法拆成两个 `except` 子句后，格式化与编译同时通过；此前四轮「刚修好又变回去」由此解释。
- 收尾门禁（12:21 实测）：16 个包「审计 + 包自检」退出码 0（Python 51 / Markdown 62 / JSON 8，
  共 129 文件）；不带 `--run-selfchecks` 同为 0；`parity_check` 0 失败（101 个共享定义逐字节
  一致）；`tablecheck`、`eolcheck`、`rumdl check docs` 全 0；引擎 `checkers.py` 自检 41/41。
- 遗留：本包两个模板脚本仍无任何成功运行证据——python-docx / reportlab / fontTools / pymupdf
  在本机均未安装，静态绿灯不等于跑过。依赖清单完整性的机器检查（import 名 ↔ 发行名映射）
  尚未立项。

## 2026-12-11 轮续（把 PEP 758 的坑做成引擎检查）

范围经批准：新增包级检查器 `except-clause-compat`，把上一轮记过的「`ruff format` 删掉
`except (A, B):` 括号」从文档提醒变成门禁。

- **判据来自实测**：ruff 0.17.7 七形态——`except (A, B):` 与 `except* (A, B):` 在 `py314` 下被删括号，
  `--target-version py313` 与 `--isolated` 保留；`except (A, B) as e:` 不动；带尾逗号的形态展开成多行
  但保留括号。故括号形态只在「最近的 ruff 配置会改写它」时报；配置按从包目录向上查找建模——
  临时文件在仓库目录内跑照样被删括号，说明 ruff 的有效配置取自运行目录而非文件自身位置。
- **扫描面**：`scripts/**/*.py` 加 `SKILL.md` 与 `references/*.md` 的 python 围栏（代码搬进围栏后正是
  盲区），围栏命中用 offset 还原真实行号；无括号形态任何配置都报。判定走 tokenize，字符串与注释里
  的字样不算代码。全仓按 AST 口径 fragile 形态为 0，纯文本口径另有 5 处命中，全在字符串或正文里，
  实跑确认不报——检查器没有把 5 处散文当成缺陷。
- **自检 +6 条**（41/41 → 47/47），其中一条是反向断言：同一段 `except (A, B):` 写进 `text` 围栏不扫，
  命中总数仍为 1。
- **自噬已排除**：新代码原先自己写着两处 `except (A, B):`，正是它要抓的形态，已拆成独立子句——
  引擎改坏会先红在自己身上。`checkers.py` 由 1236 行增至 1519 行，`file-types.json` 的
  `package_checks` 增至 9 条。
- **因果证据**（全程在仓库外的临时目录，不碰工作树）：`git show HEAD:article-scrape/scripts/pdf.py`
  报 1 处 `scripts/pdf.py:240` 的无括号形态；把括号还原后先报「target-version 会让格式化删括号」，
  再跑一次 `ruff format` 括号确实被删、改报无括号形态；工作树的修复版本前后皆 0 命中且格式稳定。
- 引擎的 checker id 在任何 md 里都没有清单，本轮无需同步 `SKILL.md` 与设计文档的规则列表；
  只在 `skill-inspect/references/gotchas.md` 补一条说明该坑现由引擎强制。
- 收尾门禁：`ruff format --check` / `ruff check --no-fix --no-fix-only` / `ty check` 全 0；16 包
  「审计 + 包自检」带与不带 `--run-selfchecks` 均为 0（仍为 129 文件：Python 51 / Markdown 62 /
  JSON 8）；安装副本 `checkers.py` 与 `file-types.json` 的 sha256 与仓库全等，安装位置
  self_check 同为 47/47。

## 2026-12-11 轮续（两个模板首次真跑，修掉跑出来的三处）

补上一轮遗留的「模板脚本无运行证据」：python-docx 1.2.0 / reportlab 5.1.3 / fonttools 4.69.1 /
pymupdf 2.2 在运行环境里本来就装着（先前记的「未安装」是拿另一个解释器探的），所以没装依赖，
把两个围栏原样落地到仓库外的临时目录直接跑。样本是两卷 docx（Title / H1 / H2 / H3、List Bullet
与 List Number、Source Code 段、5 行与 60 行两张表、合并单元格）加三章 md（带 BOM、CRLF、引用块、
有序与无序嵌套、表格、`SUBS` 全表字符、一个目标字体里没有的 U+1F71B），成品再用 PyMuPDF 反读校验。

- **正文的说法站得住**：`--peek` 不落盘、默认压成 `<<CODE>>`、每张表各取前 50 行（两块分别是 5 与
  50 行，不是全局 50）、合并单元格去重、不给 `--out` 时逐卷写 `.txt`；PDF 侧封面三要素、目录页码
  与真实页**逐条相等**（两轮收敛有效）、每条书签都落在自己的标题页上、缺字形日志格式与文档写的一致、
  `--paper letter` 生效、传目录按文件名排序、屏蔽 pymupdf 后照样出 PDF 且**无书签**——「没装也能出」
  此前只是代码分支，这次真跑出来了；两个脚本缺依赖时都打印安装命令后干净退出。
- **F1 `--index` 的行号对不上它自己写出的文件**，而第 3 步定位章界全靠它：旧写法枚举的是 `per_file`
  列表下标，每条标题串又自带前导换行，join 后每个标题多占一行。实测单卷打印 2/5/10、实际 3/7/14；
  合并模式打印 2/5/10、实际 5/9/16，**第二卷打印仍是 2/5/10、实际在 29/33/40**，照打印号去切
  merged.txt 会切进上一卷。改为枚举写出文本的物理行，并把 `===== FILE:` 分卷界一并列出；顺带删掉
  没人使用的 `lineno` / `marks` 记账，打印的行数也改成真实行数。
- **F2 输入文件不存在时抛裸 traceback**：`expand_inputs` 不校验存在性，`typo-volume.docx` 一路走到
  `Document()` 才炸 `PackageNotFoundError`。补一条存在性检查，报「找不到输入: 名」，不留半成品。
- **F3 有序列表的编号在 PDF 里整体消失**：`bullet = content if m.group(2)[0].isdigit() else "• " + content`
  对数字标记只留正文，源文件的 `1.` `2.` 全丢，步骤题分不出先后。改为把标记拼回正文。
- 两处打磨：「目录」标题原本复用 `H1` 样式，而 `afterFlowable` 按样式名收书签，于是目录页把自己
  写进了目录表和书签树，改用独立的 `TocHeading`；缩进档位由三个空格一档改成两个空格一档，md 的
  常见写法正是两空格嵌套（实测 69.9 → 83.9 → 97.9 三层）。坑清单因此由五条增至七条，
  `SKILL.md` 两处引用与 `docs/design.md`、`docs/design.en.md` 的表同步，en 表块重排后列宽一致。
- **自检加五条契约锁**：`scripts/selfcheck.py`（211 → 262 行）新增 `CONTRACTS`——真实行号、缺输入
  提示、编号保留、两空格档位、目录样式，每条都自带反证：把围栏改回出问题的旧写法，自检必须报红。
  本轮 22 项实跑断言全过（唯一一次 FAIL 是我把「第二卷起始行」的阈值写高了两行，非代码问题）。
- 本包现状：`SKILL.md` 85 行 6883 B、`references/docx-to-marked-text.md` 188 行 7370 B、
  `references/md-to-pdf.md` 519 行 18023 B、`scripts/selfcheck.py` 262 行 9283 B，全部 LF。
- 收尾门禁：16 包「审计 + 包自检」带与不带 `--run-selfchecks` 均为 0（仍是 129 文件），本包自检
  0 failure，引擎 self_check 仍 47/47；`ruff format --check` / `ruff check --no-fix --no-fix-only` /
  `ty check` 全 0；`rumdl check docs doc-summarize README.md` 0；`tablecheck` 四个文件全对齐；
  `eolcheck` 0（173 文件 CRLF=42 LF=128 NONE=3）；35 条相对链接无断链。`doc-summarize` 没装进
  `C:\Users\msain\DoubaoWork\skills`，故无安装副本需要同步。
- 仍未覆盖：`repeatRows=1` 的跨页表头（样本表太短没触发）、几百页真实图书与「页眉被误标成 H2」的
  形态；本轮与前几轮的改动一并仍未提交。

## 2026-12-11 轮续（图书规模压测，以及三类静默丢失）

- 用户批准压两处未覆盖形态。**跨页表头**：140 行表渲染成 7 页，表体占第 3–6 页，四页顶部都重现表头；
  把围栏里 `repeatRows=1` 改成 `0` 重跑，续页表头全裸——这条坑拿到因果证据，不是装饰。
  **图书规模**：40 章合成书出 129 页 PDF，打印目录 320 条页码与真实页码 0 处不符、书签同样全中；
  4332 段 / 60 表 / 9554 行输出的 docx 转换 2.0s，`--index` 2101 条行号全对，
  每章重复 28 次的「页眉误标 H2」在 index 里一眼可辨，每表 50 行上限对 60 张表都生效。
- 压测顺带抓出三类**静默丢失**（F4/F5/F6）：文本框边栏（`w:txbxContent`）、单元格里的内层表、
  独立 part 里的脚注尾注。机制清楚：`Paragraph.text` 只认段落的直接 run，`Cell.text` 不含内层表，
  注的正文压根不在 `document.xml` 的 body 里。图书的边栏定理、表内答案小表、脚注补充正是这三类。
- 用户选甲档：三个形态全补。围栏新增 `flat` / `box_lines` / `note_map` / `note_lines` / `cell_text` /
  `table_lines` / `nested_lines`，输出前缀为 `[框]`、`[嵌套表: 第r行第c列]`、`[脚注 n]` / `[尾注 n]`
  （编号按 part 内出现顺序重排，与 Word 的显示同源）；`--peek` 现在报 `表 / 文本框 / 注` 计数并提示
  段落之外还有内容。`references/docx-to-marked-text.md` 新增「抽取边界」一节，写明图片文字、OMML 公式、
  批注、页眉页脚仍不抽取；`SKILL.md` 的第 1 步、第 2 步、忠实性红线与资源索引同步。
- `scripts/selfcheck.py` 契约由 5 条增至 9 条（262 → 290 行），新增四条各自带旧写法反证。
- **引擎当场逮住我新写的代码**：`note_map` 里的 `except (KeyError, ValueError):` 被
  `except-clause-compat` 报在 `references/docx-to-marked-text.md:117`。上一轮做的那个检查器，
  第一个战果是作者自己。已按规则拆成两个 `except` 分支。
- 复验：压测 13/13、端到端 22/22、三类内容实跑补出、index 2101 条 0 处错位；本包自检 0 failure；
  16 包带与不带 `--run-selfchecks` 均 exit 0（129 文件）；`ruff format --check` /
  `ruff check --no-fix --no-fix-only` / `ty check` 全 0；`rumdl` 0；`tablecheck` 四文件对齐
  （两张表加宽后由 `tablefix --write` 重排）；`eolcheck` 0（173 文件 CRLF=42 LF=128 NONE=3）；
  35 条相对链接无断链；引擎 self_check 47/47。
- 本包现状：`SKILL.md` 91 行 7709 B（~2135 token）、`references/docx-to-marked-text.md` 310 行 12722 B、
  `references/md-to-pdf.md` 519 行未变、`scripts/selfcheck.py` 290 行，全部 LF。
- 仍未决：批注（`w:commentReference`）与 OMML 公式是否也补进抽取；真实出版 docx 样本仍缺，
  本轮全部结论建立在合成样本上；本轮与前几轮改动一并未提交。

## 2026-12-11 轮续（把批注与公式也接住）

- 用户回「1. 要」→ 批注与 OMML 公式两类也补进抽取。围栏新增 `math_text` / `formula_lines` / `comment_map` /
  `comment_lines`，`cell_text` 与 `table_lines` / `nested_lines` 随之带上 `cmts` 形参。
- 公式走**线性化**而非还原：分式 `(a+b)/(c-d)`、上下标 `x^(2)` / `a_(n)`、`sqrt(2)` 与 `root[3](8)`、
  `∑(i=1:n)(x)`、`ln(x)`、`(a , b)` 八种形态各自断言，实测八条全中；单元格里的公式同样出得来
  （`表内公式 | [公式] x^(2)`）。认不出的结构退化为按顺序拼 `m:t`——宁可糙，也不要整条消失。
- 批注从 `word/comments.xml` 回填成 `[批注 n] 作者: 内容`：编号按 part 内出现顺序（与 Word 同源），
  单条超 200 字截断加省略号（实测该行 213 字符），空段落的批注不占编号；`--peek` 计数扩为
  `表 / 文本框 / 注 / 公式 / 批注`。
- 反向风险同时写进文档：`[公式]` 只有结构没有排版，精确公式仍须回看原件；`[批注 n]` 是审阅者的话，
  只能当「此处有争议」的线索，**不得写进总结冒充书中论述**。`SKILL.md` 的忠实性红线由一条拆成两条，
  「抽取边界」改为五种已覆盖、四类仍抽不出（图片文字、嵌入对象、SmartArt、页眉页脚）。
- `selfcheck.py` 契约 9 → 11 条（290 → 304 行）。F5 的判据串随 `nested_lines` 签名同步改成
  `nested_lines(block, notes, cmts)`——「改围栏代码必改判据串」这条纪律第一次真的用上。
- 复验：压测 13/13、三类边界内容 ALL CAPTURED、批注与公式 ALL CAPTURED、端到端 22/22、index 2101 条 0 错位；
  16 包带与不带 `--run-selfchecks` 均 exit 0（129 文件）；`ruff format --check` / `ruff check --no-fix
  --no-fix-only` / `ty check` 全 0；`rumdl` 0；`tablecheck` 四文件对齐（两张表加宽后由 `tablefix --write`
  重排）；`eolcheck` 0（173 文件 CRLF=42 LF=128 NONE=3）；35 条相对链接无断链；引擎 self_check 47/47。
- 本包现状：`SKILL.md` 94 行 8150 B（~2257 token）、`references/docx-to-marked-text.md` 416 行 17507 B、
  `references/md-to-pdf.md` 519 行未变、`scripts/selfcheck.py` 304 行，全部 LF；description 仍 255 字符。
- 仍未决：真实出版 docx 样本——本轮所有结论都出自合成样本，SmartArt 与嵌入对象只写进边界说明、未实测；
  本轮与前几轮的改动一并仍未提交。

## 2026-12-11 轮续（复审 16 包：先红的是闸门和安装副本，不是包）

范围：16 个包全量重审。只读取证在前，报告批准后按 ①→⑤ 修复。基线 HEAD `83b9c57`。

### 审出来的结果

| 检查                                                    | 修前                                                                                 | 修后                                                     |
| :------------------------------------------------------ | :----------------------------------------------------------------------------------- | :------------------------------------------------------- |
| 包内 25 条硬规则                                        | 16 包 0 失败                                                                         | 同（未动包内容）                                         |
| `checkers.py` self_check                                | 47/47                                                                                | 47/47                                                    |
| `verify.py`（16 包 / 129 文件）只读、`--run-selfchecks` | exit 0、exit 0                                                                       | exit 0、exit 0                                           |
| `tools/verify_all.py`                                   | 21 步，自检只覆盖 **12 包**，缺 doc-enhance / doc-summarize / png2julia / py2julia   | 26 步，覆盖 **16/16**，26/26 绿                          |
| `tools/parity_check.py`                                 | 无 README 收录比对 → README.en.md 落后 3 个包无人察觉                                | 新增 `check_inventory_parity`，首跑即判红，补齐后 0 失败 |
| 宿主安装副本（13 个）                                   | 9 个落后 HEAD；4 个残留 `scripts\.ruff_cache\`                                       | 13/13 逐文件 sha256 一致，缓存残留 0                     |
| 篇幅门槛（5000 token / 500 行）                         | 无口径、无工具，判定不可复核                                                         | 口径落进 `tools/tokencheck.py`，进门禁第 21 步           |

包内容本身这次没挑出硬伤——问题全在「审的是不是跑的那份」这一层。

### 按批准顺序做了什么

1. **`tools/verify_all.py` 的名单改成扫出来的。** 包 = 带 `SKILL.md` 的顶层目录；自检入口按
   `selfcheck.py` → `sm_selftest.py` → `check_style.py --selfcheck` → `checkers.py` 四种约定回退查找。
   四条漏掉的自检补上后实跑均 exit 0。新增 `uncovered_packages()`、`--allow-gaps` 与汇总行的
   「自检覆盖 N/M 包」；红灯可亮已实测：往 `PACKAGES` 里塞一个假包，闸门立刻点名。
2. **`tools/parity_check.py` 加第四层：收录一致性。** README.md / README.en.md / docs/design.md /
   docs/design.en.md 必须收齐 16 包，锚点不得指向不存在的包。首跑报
   `README.en.md does not index: doc-summarize, png2julia, py2julia` → 补三节三行
   （`+60/−15`，`tablefix` 重排后 `tablecheck` 全对齐、`rumdl check` 68 文件 0 问题）。
3. **同步安装副本 + 清污染。** 18 个文件从仓库覆盖到 `DoubaoWork\skills`，删掉 project-py 与三个
   scoop 安装副本里的 `scripts\.ruff_cache\`（内含 0.17.3 目录，比当前 ruff 0.17.7 还旧，
   是手跑 ruff 没带 `--no-cache` 留下的）。复验：13/13 in sync，缺文件 0、多文件 0。
4. **`tools/tokencheck.py`（新）把软门槛变成命令。** 口径不新造，沿用仓库唯一已有的那条：
   `token = 字节数 ÷ 3.5`（`typ-book/scripts/selfcheck.py` 的注释即此，它用 ±5% 复核自己的声明）。
   按它复算：typ-book 8770、svg2drawio 8476、project-py 6069——与正文自报的
   8.5k / 8.8k / 6.2k 全在容差内，所以三处声明只补了口径出处，没改数字。
   **于是上一轮报告里那条「doc-scrape 与 media-merge 超线且无篇幅说明」是我的估算器偏高造成的误报**：
   按仓库口径它们分别是 4403 与 4131，在门槛内，不需要补说明。接近线只剩 scoop 两包（4621 / 4582）。
   `docs/basics.md` 规则 3 写明口径与命令，`skill-inspect` 的 Length 人工项改为「跑这条命令」，
   `checkers.py` 里「仓库没有 tokenizer」那段注释改为指向 `tools/tokencheck.py`。
5. **台账加基线快照的前向说明**（本节上面那条引用），历史小节不删不改。

### 本轮踩到的

- **估算口径不能当判据。** 我用「CJK×1.4 + 其余/4」算出 doc-scrape 6145 判它超线，
  按仓库既有口径（字节÷3.5）只有 4403；两套口径差 40%。教训：门槛类判据必须先固定到一个命令，
  再谈谁超线——否则报告里整条 FAIL 是假的。
- **门禁的汇总行会骗人。** `verify_all` 报「通过 21 · 失败 0」时，四包自检根本没进过名单。
  所以新加的是一句「自检覆盖 16/16 包」，把覆盖面本身变成输出。
- **改正文数字要连包内自检一起看。** 我把 typ-book 的「估算 ~8.5k」换成别的写法，
  它的自检立刻报 `[size] ... states no 「N 行 / 估算 ~X.Xk token」figure`——
  判据串和正文是一对，改一边就得同步另一边（与 doc-summarize 的围栏/契约同理）。

### 未决

- 触发实测仍未做：本轮 16 包的触发词只做了静态核对（长度 206–299、命中词齐全），没有起真实对话。
- `doc-summarize` / `png2julia` / `py2julia` 三个包没装到宿主目录，是不是有意，等一句确认。
- `.rumdl.toml` 只 lint `docs`、`doc-summarize`、`README.md`，其余 14 包的 md（含刚改名的 doc-scrape）
  不在 markdown 门禁内；扩围还是记成有意范围，待定。
- 压力测试仍全部基于合成样本，真实出版 docx 与 SmartArt / 嵌入对象未实测。
