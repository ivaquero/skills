# skill 审核报告

基线：commit `d3e3d37`（2026-11-29 12:28 实审）→ 两轮修复与复测：同日 12:49、12:58，同一工作区。
范围：仓库内 14 个带 `SKILL.md` 的包。
方法：逐包跑包自检、`ruff check --no-fix --no-fix-only`、`ruff format --check`、`ty check`、
`rumdl check` / `fmt --check`、`tools/parity_check.py`、`.workbuddy/tools/eolcheck.py`，
再逐份读 `SKILL.md` 比照 `docs/basics.md` 的 25 条硬规则。
**未做**：触发实测（要起真实对话逐条试说法）；`anchor-*` 的题库 ↔ md 回查（`D:/GitHub/langs` 不在本次范围）。

## 结果

原有 16 条未决项：**已修 16，留存 0**；复检又记 4 条，**已修 4，留存 0**。合计 20 条全部关闭。复测结果：

| 检查                             | 复测结果                                                          |
| :------------------------------- | :---------------------------------------------------------------- |
| `ruff check` / `ty check`        | 0 / 0                                                             |
| `ruff format --check`            | 47 个文件已格式化                                                 |
| `rumdl check` / `fmt --check`    | 56 个文件 0 问题 / 0                                              |
| 包自检                           | 13/14 退出码 0（`drawio-repair` 见下）                            |
| `tools/parity_check.py`          | 0 失败、3 处已登记分歧（理由均写明边界）、2 条提示（doc-parity）  |
| `.workbuddy/tools/eolcheck.py`   | 158 个文件，无非纯行尾、无裸 CR                                   |
| `.workbuddy/tools/tablecheck.py` | `docs/` 3 份全部对齐；全仓只剩登记在 `RECORDED_MISALIGNED` 的旧表 |

上面的数字核对于本轮改动。唯一例外是并行会话正在写的 `drawio-repair/scripts/fix_zorder.py`：它是未跟踪文件，
尚未记进该包 `SKILL.md`，所以 `drawio-repair` 自检报 1 项 `FAIL SKILL.md 点名 scripts/fix_zorder.py`，
`ruff` / `ty` 也各有几条落在它身上。这不在本轮范围，等它落定后再跑一次即可。

仍超 5000 token 软门槛的只剩 4 个，且各自写了篇幅说明：`project-typ` 8.8k、
`anchor-spanish` 6.8k、`anchor-french` 6.6k、`project-py` 5.8k。`skill-draft`（3.2k）与
三个 scoop 包（3.7k–4.2k）已回到门槛内。

已验证、别改坏的部分：

- `project-typ` 的篇幅说明是「不拆」的范文：逐节说清这一节为什么必须留在正文。
- `drawio2vsdx` 的八步工序每条带可判定的完成标准，`rsvg-convert` / `magick` 缺失有回退。
- `media-merge` 的「第一轮只出表、等用户点头」是真闸口，脚本层把 `--run` 与预览分开。
- `anchor-*` 的 `corner_audit.py` / `corner_bank.py` / `corner_skill.py` 仍字节级相同，退出码三段制完好。
- `skill-draft` 的规则表与 `checkers.py` 双源结构（`file-types.json` 加数据即可扩类型）不要改回硬编码。
- 新加的 doc-parity 只比节骨架与 `references/` 索引，**不比措辞**：两个 anchor 包在标题里写自己的语言是合法的，
  少一节或漏索引一段才算漂移。记录在 `DOC_DIVERGENCES` / `REF_DIVERGENCES` 里的例外每次运行都会打印。
- 分歧台账现在只剩三条，每条都写了「为什么不能直接统一」：`E012`/`E013` 是 main-plus 独有的两条 checkver
  内容规则（extras 用 `E005` 概括结构），`find_repo_root` 的优先级差异是「装好的副本优先 vs 当前 checkout
  优先」的设计选择，`insert_summary_row` 的签名差异源自两个桶 README 的列标签不同（`Language` vs `Note`）。
  `$Scoop` / `$SCOOP` 的查找已统一，那一条已从台账删除。
