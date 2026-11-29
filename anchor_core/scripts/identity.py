"""占位身份 —— 本目录是引擎主源，不是任何一门语言的技能包。

`anchor_core/scripts/` 只存 5 份与语言无关的引擎文件，它们 `from identity import ...`
读身份；真实取值在各语言包的 `scripts/identity.py`（由 `tools/sync_core.py` 唯一例外
地放过、不参与同步）。这里给一份「无语言」的身份，只为了让 lint 与类型检查能把主源
本身也跑一遍 —— 否则引擎要等同步进某个包之后才第一次被检查。

于是 `python anchor_core/scripts/corner_config.py` 会以退出码 `2` 报「非标准技能包布局」：
这个目录没有 `SKILL.md`，本来就不该被当成包运行。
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

# `und` 是 ISO 639-2 的「未定语言」，正好描述这个地方：没有语言，也不该被加载。
SKILL_NAME = "anchor-core"
LANG = "und"
DEFAULT_CONFIG_NAME = "und-corner-config.json"

PDF_KICKER = {"und": "CONVERSATION CIRCLE"}
PDF_DEFAULT_LANG = "und"
PDF_KICKER_FALLBACK = "CONVERSATION CIRCLE"

# 占位：主源不跑真实题库，只给一个形态合法的值让 lint / 类型检查能过。
EXAM_TAGS = "CEFR|HSK"
# 占位：永不匹配 —— 主源没有「问题总览」小节，也不跑真实文档。
INDEX_HEADING = r"(?!)"
