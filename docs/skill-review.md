# skill 审核报告

基线：commit `d3e3d37`（2026-11-29 12:28 实审）→ 修复与复测：同日 12:49，同一工作区。
范围：仓库内 14 个带 `SKILL.md` 的包。
方法：逐包跑包自检、`ruff check --no-fix --no-fix-only`、`ruff format --check`、`ty check`、
`rumdl check` / `fmt --check`、`tools/parity_check.py`、`.workbuddy/tools/eolcheck.py`，
再逐份读 `SKILL.md` 比照 `docs/basics.md` 的 25 条硬规则。
**未做**：触发实测（要起真实对话逐条试说法）；`anchor-*` 的题库 ↔ md 回查（`D:/GitHub/langs` 不在本次范围）。

## 结果

原有 16 条未决项：**已修 16，留存 0**。复测全绿：

| 检查                             | 复测结果                                               |
| :------------------------------- | :----------------------------------------------------- |
| `ruff check` / `ty check`        | 0 / 0                                                  |
| `ruff format --check`            | 47 个文件已格式化                                      |
| `rumdl check` / `fmt --check`    | 56 个文件 0 问题 / 0                                   |
| 包自检                           | 14/14 退出码 0                                         |
| `tools/parity_check.py`          | 0 失败、4 处已登记分歧、2 条提示（已加 doc-parity 层） |
| `.workbuddy/tools/eolcheck.py`   | 157 个文件，无非纯行尾、无裸 CR                        |
| `.workbuddy/tools/tablecheck.py` | `docs/` 3 份全部对齐                                   |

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

## 建议

| 严重度 | 问题                                                                                                                                   | 建议改法                                                      | 落点                                                                                                                            |
| :----- | :------------------------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------ | :------------------------------------------------------------------------------------------------------------------------------ |
| P3     | 仓库外有一处改动未提交：`C:/Scoop/buckets/extras-plus/README.md` 已归一成 `_render_table` 的居中形态（10 行），该桶仓库尚未 commit     | 确认后在该仓提交，信息写明「README 表格对齐归一」             | `C:/Scoop/buckets/extras-plus`                                                                                                  |
| P3     | 四个包正文仍写死宿主安装路径 `~/.workbuddy/skills/<pkg>`，与本轮统一的口径不一致                                                       | 改成「安装位置由宿主决定」，本机 junction 形态留在 README     | `anchor-french/SKILL.md:33`、`:202`、`anchor-spanish/SKILL.md:33`、`:204`、`drawio2vsdx/SKILL.md:109`、`typ2drawio/SKILL.md:81` |
| P3     | `tablecheck.py --all` 还有 1 处未登记的参差表块（默认只扫 `docs/`，不影响门禁）                                                        | 重排该表，或登记进 `RECORDED_MISALIGNED`                      | `typ2drawio/references/output-contract.md`                                                                                      |
| P3     | scoop 三包仍有 4 处已登记的代码分歧（E012/E013、env-var 查找、`find_repo_root` 签名、`insert_summary_row` 签名），闸门目前只是记录它们 | 收敛一处就删一条 `RECORDED_DIVERGENCES`；不收敛则把理由写具体 | `scoop-*/scripts/sm_lib.py`、`tools/parity_check.py`                                                                            |
