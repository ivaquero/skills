"""本技能包的身份常量：同族语言包之间唯一允许的差异（仅标准库）。

五个引擎文件（`corner_config` / `corner_skill` / `corner_bank` / `corner_pdf` /
`corner_audit`）逐字节相同，单一真源在仓库根的 `anchor_core/scripts/`；本文件是
那条规则的例外 —— 每个语言包各持一份，取值不同。引擎只从这里读身份，所以
「加一门语言」= 复制整包 + 改本文件，不用碰任何引擎代码。

改完引擎跑 `python tools/sync_core.py` 同步到各语言包，`--check` 只比不改。
"""

from __future__ import annotations

__all__ = [
    "DEFAULT_CONFIG_NAME",
    "EXAM_TAGS",
    "INDEX_HEADING",
    "LANG",
    "PDF_DEFAULT_LANG",
    "PDF_KICKER",
    "PDF_KICKER_FALLBACK",
    "SKILL_NAME",
]

# 包名必须等于目录名与 SKILL.md frontmatter 的 name，否则宿主不会加载。
SKILL_NAME = "anchor-french"
# 语言键，仅用于日志、错误信息与 PDF 断词。
LANG = "fr"
# 本包资产的唯一配置文件名；审计会拦下引用了其它语言配置的文件。
DEFAULT_CONFIG_NAME = "fr-corner-config.json"

# PDF 页眉小字，按语言键取。本包只保留自己这一支：别的语言角由各自的包持有
# 同名脚本，互不交叉；留着别人的页眉只会让「本包只服务法语」变成一句空话。
PDF_KICKER = {"fr": "CERCLE DE CONVERSATION FRANÇAISE"}
# 文件名推断不出语言时的回落语言，以及表里查不到时的页眉兜底文案。
PDF_DEFAULT_LANG = "fr"
PDF_KICKER_FALLBACK = "CERCLE DE CONVERSATION FRANÇAISE"

# 等级标签里的考试家族：`1. 题干 (DELF B1→C1)` 只认本语言的考试名。
EXAM_TAGS = "DELF|DALF"
# 「问题总览」小节的标题正则（不含忽略大小写）；其后是纯题文索引，不参与比对。
INDEX_HEADING = r"^##+\s+.*(?:Aperçu|Résumé).*questions?\s*$"
