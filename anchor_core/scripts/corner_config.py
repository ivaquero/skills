"""本包解析层：JSON → `SkillConfig` + 查询 API（仅标准库）。

这一层只做「读 JSON → 校验 → 归一化为 dataclass」，不硬编码任何面向人的文案，
也不调用 LLM。身份常量（`SKILL_NAME` / `LANG` / `DEFAULT_CONFIG_NAME`）在
`identity.py`，那里是同族语言包之间**唯一允许的差异**。

退出码（`python scripts/corner_config.py [配置路径]`，演示入口）：
`0` 加载并打印成功；`2` 包布局不对或配置读不了。作为库被 `corner_audit.py` /
`corner_skill.py` 导入时本模块不自行决定退出码 —— 错误一律以 `ConfigError` 抛出，
由调用方翻译成上面同一套约定。
"""

from __future__ import annotations

import contextlib
import json
import os
import random
import re
import unicodedata
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from identity import DEFAULT_CONFIG_NAME, LANG, SKILL_NAME

# AskUserQuestion 规范要求 header ≤ 12 字符（与宿主 UI 渲染一致）；
# 提为常量便于将来调整一处即可。
HEADER_MAX_LEN = 12

# ─────────────────── 本技能包身份（语言专属） ───────────────────
# 身份常量住在 `identity.py`：那是本技能包与同族其它语言包**唯一允许的差异**，
# 也是开发期守卫比对时的归一化锚点。本模块只做转出，好让既有调用方继续
# `from corner_config import LANG` —— 引擎文件因此可以逐字节相同。

__all__ = [
    "DEFAULT_CONFIG_NAME",
    "HEADER_MAX_LEN",
    "LANG",
    "RANDOM_SENTINEL",
    "SKILL_NAME",
    "STATE_DIR_ENV",
    "ConfigError",
    "Constraint",
    "GrammarPoint",
    "Option",
    "Place",
    "QuestionSpec",
    "Scale",
    "SkillConfig",
    "SkillMemory",
    "TimeSlot",
    "assets_dir",
    "legacy_memory_path",
    "load_config",
    "load_memory",
    "memory_path",
    "read_text_or_error",
    "remember_answers",
    "remember_location",
    "save_memory",
    "skill_root",
    "state_dir",
]


class ConfigError(Exception):
    """JSON 结构或取值非法时抛出，由调用方（skill 主体）捕获处理。"""


# 话题「随机选一个」哨兵：作为选项 value 出现时，由解析层从题库随机抽取替换。
RANDOM_SENTINEL = "__random__"

# ─────────────────── 技能包标准布局与路径解析 ───────────────────
# 标准布局（skill-creator 约定）：
#   <skill>/SKILL.md         工作流正文
#   <skill>/scripts/         本包脚本（本模块等）
#   <skill>/references/      按需加载的规范文档（corner-architecture.md）
#   <skill>/assets/          非上下文资产（DEFAULT_CONFIG_NAME）
# 本包只认这一种布局：脚本必须位于 <skill>/scripts/、与 SKILL.md 同级。

SKILL_MD_NAME = "SKILL.md"
SCRIPTS_DIRNAME = "scripts"
ASSETS_DIRNAME = "assets"


def skill_root() -> Path:
    """返回本技能包根目录（`<skill>/scripts/corner_*.py` → `<skill>`）。

    布局不符合标准（脚本不在 `<skill>/scripts/` 下，或同级缺 `SKILL.md`）
    直接抛 ConfigError —— 宁可失败也不静默降级到错误目录。
    """
    here = Path(__file__).resolve().parent
    root = here.parent
    if here.name != SCRIPTS_DIRNAME or not (root / SKILL_MD_NAME).is_file():
        raise ConfigError(
            f"非标准技能包布局：{here} 不是 <skill>/scripts/。"
            f"请把脚本放在 {SKILL_NAME}/scripts/ 下，并与 {SKILL_MD_NAME} 同级。"
        )
    return root


def assets_dir() -> Path:
    """返回资产目录 `<skill>/assets/`（唯一配置 DEFAULT_CONFIG_NAME 所在处）。"""
    return skill_root() / ASSETS_DIRNAME


# ───────────────── 运行期记忆的位置（包外状态） ─────────────────
# 包内只读是硬约定：技能包会被整体同步到宿主技能目录，运行产物写回包内等于污染
# 源仓库（`export_brief()` 落盘到 cwd 也是同一个理由）。城市 / 场馆的「上次选择」
# 同样属于运行产物，因此存在用户目录，`assets/` 里不出现任何状态文件。

STATE_DIRNAME = "anchor-state"
STATE_DIR_ENV = "CORNER_STATE_DIR"


def state_dir() -> Path:
    """记忆目录：`$CORNER_STATE_DIR`（自检 / 测试重定向）否则 `~/.workbuddy/anchor-state`。

    每次都重新读环境变量，不做缓存 —— 自检要能在已经 import 之后把目录改到临时区，
    否则一次自检就会把模拟选择写进真实记忆。
    """
    override = os.environ.get(STATE_DIR_ENV)
    if override:
        return Path(override)
    return Path.home() / ".workbuddy" / STATE_DIRNAME


def memory_path() -> Path:
    """本语言的记忆文件；一个包一份，同族语言包互不覆盖。"""
    return state_dir() / f"{SKILL_NAME}-memory.json"


def legacy_memory_path() -> Path:
    """旧版记忆文件名：只记城市 / 场馆时叫 `-location.json`。

    只读不写 —— 改文件名不该把用户已经记下的地点丢掉，读到就迁到新名。
    """
    return state_dir() / f"{SKILL_NAME}-location.json"


def read_text_or_error(path: Path, what: str) -> str:
    """以 UTF-8 读文本；读不了时统一抛 `ConfigError`。

    包内所有读文件都走这里，把失败面收成一种异常：裸 `read_text` 会抛 `OSError`
    （目录 / 权限 / 文件已删）或 `UnicodeDecodeError`（非 UTF-8 字节），调用方按
    「任何失败都是 ConfigError」的契约只捕捉后者就会漏接。

    两个 `except` 分开写：既为给出可区分的报错，也避开一个格式化器陷阱 ——
    `target-version = "py314"` 下，**不带** `as` 的 `except (A, B):` 会被改写成
    PEP 758 的裸形式 `except A, B:`，那种语法只在 3.14+ 能解析。
    """
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"{what}读取失败: {path}（{exc}）") from exc
    except UnicodeDecodeError as exc:
        raise ConfigError(f"{what}不是 UTF-8 文本: {path}（{exc}）") from exc


# ───────────────────────────── 值对象 ─────────────────────────────


_SLUG_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff]+")


def _slugify(text: str) -> str:
    """把任意标签压成文件名片段：小写、去重音、非字母数字换成 `-`，保留中日韩字符。

    先做 NFKD 再丢组合符：`Musée Imaginaire` 该是 `musee-imaginaire`，而不是
    `mus-e-imaginaire` —— 后者既猜不回原名，同一家馆的两种写法还会落成两份题库。
    `ß` / `œ` 这类不分解的字母仍按分隔符处理：宁可少认几种写法，也不在引擎里
    开语言特例。
    """
    decomposed = unicodedata.normalize("NFKD", str(text))
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _SLUG_RE.sub("-", plain.strip().lower()).strip("-")


def _require_id_label(d: dict, kind: str) -> None:
    """值对象通用校验：dict 必须含 id 与 label。"""
    if "id" not in d or "label" not in d:
        raise ConfigError(f"{kind} 缺少 id/label: {d!r}")


@dataclass(frozen=True)
class Option:
    """通用可选项（值/标签/备注/描述）。"""

    id: str
    label: str
    note: str | None = None
    desc: str | None = None
    # 只是排序提示（「★ 推荐」），不是预选：payload 里单独一列，state 里没有。
    recommended: bool = False

    @classmethod
    def from_dict(cls, d: dict) -> Option:
        _require_id_label(d, "Option")
        return cls(
            id=str(d["id"]),
            label=str(d["label"]),
            note=d.get("note"),
            desc=d.get("desc"),
        )


@dataclass(frozen=True)
class GrammarPoint:
    """一级语法点 + 其下二级条目。"""

    id: str
    label: str
    children: tuple[Option, ...] = ()

    @classmethod
    def from_dict(cls, d: dict) -> GrammarPoint:
        _require_id_label(d, "GrammarPoint")
        kids = tuple(Option.from_dict(c) for c in d.get("children", []))
        return cls(id=str(d["id"]), label=str(d["label"]), children=kids)


@dataclass(frozen=True)
class GrammarHint:
    """场地推荐语法点：指向 grammar_points 里的 id + 一句短标签（进选项描述）。"""

    id: str
    short: str

    @classmethod
    def from_dict(cls, d: dict) -> GrammarHint:
        if "id" not in d:
            raise ConfigError(f"GrammarHint 缺少 id: {d!r}")
        return cls(id=str(d["id"]), short=str(d.get("short") or ""))


@dataclass(frozen=True)
class Scenario:
    """场地：值 / 标签 / 描述 + 推荐语法点（语法点题据此置顶）+ 默认话题。

    推荐只是排序与标注，不改变选项集合 —— 用户仍可勾选任何语法点。
    `topics` 则是派生默认值：非圆桌场地据此跳过话题题，用户在简报里可覆盖。
    """

    id: str
    label: str
    desc: str | None = None
    recommended: tuple[GrammarHint, ...] = ()
    topics: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, d: dict) -> Scenario:
        _require_id_label(d, "Scenario")
        return cls(
            id=str(d["id"]),
            label=str(d["label"]),
            desc=d.get("desc"),
            recommended=tuple(
                GrammarHint.from_dict(h) for h in d.get("recommended_grammar", [])
            ),
            topics=tuple(str(x) for x in (d.get("topics") or ())),
        )


@dataclass(frozen=True)
class City:
    """城市：场馆两级定位的第一级（`city` 题）。

    城市本身不挂题库 —— 题库落在「城市 + 场馆」上，见 `Venue`。城市选项允许
    自定义输入：未收录的城市照样能把流程走完，只是它的场馆得靠自填。
    """

    id: str
    label: str
    note: str | None = None

    @classmethod
    def from_dict(cls, d: dict) -> City:
        _require_id_label(d, "City")
        return cls(id=str(d["id"]), label=str(d["label"]), note=d.get("note"))


@dataclass(frozen=True)
class Venue:
    """具体场馆：绑定「场地类型 + 城市」，是题库文件名的三段输入（`venue` 题）。

    `id` 全包唯一：场馆标签反查、题库 slug 拼装都只靠它。真正的文件名由
    `venue_bank_slug()` 拼，本 dataclass 只负责把三段存干净。
    """

    id: str
    scenario: str
    city: str
    label: str
    note: str | None = None

    @classmethod
    def from_dict(cls, d: dict) -> Venue:
        for key in ("id", "scenario", "city", "label"):
            if not str(d.get(key) or "").strip():
                raise ConfigError(f"Venue 缺 {key}: {d!r}")
        return cls(
            id=str(d["id"]),
            scenario=str(d["scenario"]),
            city=str(d["city"]),
            label=str(d["label"]),
            note=d.get("note"),
        )


@dataclass(frozen=True)
class Scale:
    """规模选项，含人数区间与总时长（供校验/呈现）。"""

    id: str
    label: str
    note: str | None = None
    people_min: int = 0
    people_max: int = 0
    minutes: int = 0

    @classmethod
    def from_dict(cls, d: dict) -> Scale:
        _require_id_label(d, "Scale")
        return cls(
            id=str(d["id"]),
            label=str(d["label"]),
            note=d.get("note"),
            people_min=int(d.get("people_min", 0)),
            people_max=int(d.get("people_max", 0)),
            minutes=int(d.get("minutes", 0)),
        )


@dataclass(frozen=True)
class Constraint:
    max_participants: int
    duration_minutes: int
    max_grammar_primary: int
    max_topics: int
    level_range: tuple[str, ...]
    level_mixed_label: str
    ask_options_per_question: int
    questions_max_per_call: int
    hint_words_range: tuple[int, ...]

    @classmethod
    def from_dict(cls, d: dict) -> Constraint:
        required = {
            "max_participants",
            "duration_minutes",
            "max_grammar_primary",
            "max_topics",
            "level_range",
            "level_mixed_label",
            "ask_options_per_question",
            "questions_max_per_call",
            "hint_words_range",
        }
        missing = required - set(d)
        if missing:
            raise ConfigError(f"constraints 缺失字段: {sorted(missing)}")
        hint = tuple(int(x) for x in d["hint_words_range"])
        if len(hint) != 2 or not (1 <= hint[0] <= hint[1]):
            raise ConfigError(
                f"constraints.hint_words_range 应为 [下限, 上限]（1 ≤ 下限 ≤ 上限），"
                f"实际 {list(hint)}"
            )
        return cls(
            max_participants=int(d["max_participants"]),
            duration_minutes=int(d["duration_minutes"]),
            max_grammar_primary=int(d["max_grammar_primary"]),
            max_topics=int(d["max_topics"]),
            level_range=tuple(str(x) for x in d["level_range"]),
            level_mixed_label=str(d["level_mixed_label"]),
            ask_options_per_question=int(d["ask_options_per_question"]),
            questions_max_per_call=int(d["questions_max_per_call"]),
            hint_words_range=hint,
        )


@dataclass(frozen=True)
class TimeSlot:
    phase: str
    label: str
    pct: float
    minutes: int


@dataclass(frozen=True)
class QuestionSpec:
    id: str
    key: str
    order: int
    ask: bool
    type: str  # "multi" | "single"
    title: str
    header: str
    source: str
    max_choices: int | None
    depends_on: str | None
    allow_custom: bool
    ask_if: tuple[str, tuple[str, ...]] | None = None  # (前置 key, 允许值)
    allow_random: bool = False  # 选项末尾追加「随机选一个」哨兵项
    mode: str = "select"  # "select" | "auto_recommend"


# ─────────────────────── 运行期记忆（地点与常用选项） ───────────────────────
# 只存「上次选了什么」，用于下次把那一项置顶并标注。它不是配置：不参与审计，
# 缺文件、坏 JSON、更高版本一律读成空记忆 —— 记忆是加速器，不该拦住 intake。

STATE_VERSION = 2


@dataclass(frozen=True)
class Place:
    """一次地点选择：id + 标签 + 是否在配置里。

    `known=False` 表示用户当时自填的值（城市或场馆）：它没有稳定的配置 id，
    下次只能按标签造一个合成选项，`venue_bank_slug()` 也走 slug 化那条路。
    """

    id: str
    label: str = ""
    known: bool = True

    @classmethod
    def from_dict(cls, d: object) -> Place | None:
        if not isinstance(d, dict):
            return None
        pid = d.get("id")
        if not isinstance(pid, str) or not pid:
            return None
        label = d.get("label")
        return cls(
            id=pid,
            label=label if isinstance(label, str) and label else pid,
            known=bool(d.get("known", True)),
        )

    def to_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "known": self.known}


@dataclass(frozen=True)
class SkillMemory:
    """按场景记录的「上次选择」：地点两级 + 静态选项题的答案 id。

    - `by_scenario[sid]["city" | "venue"]`：城市与场馆（只有博物馆类场地有）；
    - `answers[sid][key]`：该场景下静态选项题上次选的 id（`level` / `scale`），
      下次把那一项置顶。它只影响排序，**不代答**：题照问，答照收。
    """

    last_city: Place | None = None
    by_scenario: dict[str, dict[str, Place]] = field(default_factory=dict)
    answers: dict[str, dict[str, tuple[str, ...]]] = field(default_factory=dict)

    def city_for(self, scenario: str | None) -> Place | None:
        """该场景上次的城市；没有就回落到全局最近城市。

        回落到全局是刻意的：人通常还在同一个城市，只是换了个馆；先看场景记录
        是为了尊重「上次在巴黎看历史馆、在上海看科技馆」这种跨城使用。
        """
        rec = self.by_scenario.get(scenario or "") or {}
        return rec.get("city") or self.last_city

    def venue_for(self, scenario: str | None, city: str | None = None) -> Place | None:
        """该场景上次的场馆；给了城市且与记录不符时返回 None。

        换了城市就不能再拿旧场馆置顶（巴黎的卢浮宫不该出现在北京那一屏）。
        """
        rec = self.by_scenario.get(scenario or "") or {}
        spot = rec.get("venue")
        if spot is None:
            return None
        rec_city = rec.get("city")
        if city and rec_city is not None and rec_city.id != city:
            return None
        return spot

    def answers_for(self, scenario: str | None, key: str) -> tuple[str, ...]:
        """某题上次的答案 id：先看该场景，再看「与场地无关」那一桶。

        两层是有原因的：城市 / 场馆属于场地（换个馆就得重问），而水平与规模是
        人群属性 —— 这次 6 个 B2 在博物馆，下次同一批人来圆桌，还是 B2。旧记录
        一律按场景分桶，于是「博物馆选 B2 → 圆桌首项仍是 B1」；旧文件不迁移，
        先读场景桶即兼容（见 `remember_answers`）。
        """
        for bucket in dict.fromkeys((scenario or "", "")):
            values = self.answers.get(bucket, {}).get(key)
            if values:
                return values
        return ()

    def to_dict(self) -> dict:
        out: dict = {"version": STATE_VERSION, "skill": SKILL_NAME}
        if self.last_city:
            out["last_city"] = self.last_city.to_dict()
        if self.by_scenario:
            out["by_scenario"] = {
                sid: {k: v.to_dict() for k, v in rec.items() if v is not None}
                for sid, rec in self.by_scenario.items()
            }
        kept = {sid: rec for sid, rec in self.answers.items() if any(rec.values())}
        if kept:
            out["answers"] = {
                sid: {k: list(v) for k, v in rec.items() if v}
                for sid, rec in kept.items()
            }
        return out

    @classmethod
    def from_dict(cls, d: object) -> SkillMemory:
        if not isinstance(d, dict):
            return cls()
        # 版本比本模块新：含义未知，宁可当没记过，也不按旧语义猜。
        ver = d.get("version")
        if isinstance(ver, int) and ver > STATE_VERSION:
            return cls()
        last = Place.from_dict(d.get("last_city"))
        raw = d.get("by_scenario")
        by_scenario: dict[str, dict[str, Place]] = {}
        if isinstance(raw, dict):
            for sid, rec in raw.items():
                if not isinstance(rec, dict) or not isinstance(sid, str):
                    continue
                parsed = {
                    key: Place.from_dict(rec.get(key)) for key in ("city", "venue")
                }
                clean = {k: v for k, v in parsed.items() if v is not None}
                if clean:
                    by_scenario[sid] = clean
        answers: dict[str, dict[str, tuple[str, ...]]] = {}
        raw_ans = d.get("answers")
        if isinstance(raw_ans, dict):
            for sid, rec in raw_ans.items():
                if not isinstance(rec, dict) or not isinstance(sid, str):
                    continue
                parsed_ans = {
                    str(key): tuple(str(x) for x in values)
                    for key, values in rec.items()
                    if isinstance(values, list)
                    and values
                    and all(isinstance(x, str) and x for x in values)
                }
                if parsed_ans:
                    answers[sid] = parsed_ans
        return cls(last_city=last, by_scenario=by_scenario, answers=answers)


def _read_memory(path: Path) -> SkillMemory | None:
    """读一份记忆文件；读不了返回 None（不抛 —— 记忆是加速器）。"""
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None
    except UnicodeDecodeError:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return SkillMemory.from_dict(data)


def load_memory(path: str | Path | None = None) -> SkillMemory:
    """读记忆；读不了就当没有。

    刻意不抛 `ConfigError`：记忆文件是运行产物，用户删了、截断了、被更高版本
    写坏都不该让 intake 起不来。真要看错误原因，`save_memory()` 的返回值更直接。

    `path=None` 时先看现名、再看旧名（`-location.json`）：换文件名不该把已经
    记下的城市与场馆丢掉，读到的旧文件下次写盘时自然迁到新名。
    """
    if path is not None:
        return _read_memory(Path(path)) or SkillMemory()
    for candidate in (memory_path(), legacy_memory_path()):
        memory = _read_memory(candidate)
        if memory is not None:
            return memory
    return SkillMemory()


def save_memory(memory: SkillMemory, path: str | Path | None = None) -> bool:
    """原子写入记忆文件，返回是否成功（失败不抛）。

    先写 `.tmp` 再 `os.replace`：避免掉电 / 并发写留下半截 JSON，那会被
    `load_memory()` 读成空记忆 —— 悄无声息地把用户的上次选择弄丢。
    """
    target = Path(path) if path is not None else memory_path()
    payload = json.dumps(memory.to_dict(), ensure_ascii=False, indent=2) + "\n"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, target)
    except OSError:
        return False
    if path is None:
        # 旧文件名（`-location.json`）里那份是同一批数据的上一代副本。留着两份，
        # 「删掉新文件重新开始」会把过期值复活 —— 新文件写成功了就送走旧的。
        # 删不掉（只读目录等）不算失败：迁移已经完成，旧文件顶多躺在原地。
        with contextlib.suppress(OSError):
            legacy_memory_path().unlink()
    return True


def _tag_note(note: str | None, tag: str) -> str:
    """把「上次」标注并进已有备注，而不是覆盖掉配置里写的那句。"""
    return f"{tag} · {note}" if note else tag


def _promote(options: list[Option], spot: Place | None, tag: str) -> list[Option]:
    """把记忆里的那一项挪到最前并标注；自填值则造一个合成选项放在最前。

    合成选项只出现在城市 / 场馆这两题（都 `allow_custom`），id 就是标签本身：
    自填值没有配置 id 可用，`venue_bank_slug()` 本来也会对非配置值做 slug 化。
    记忆指向一个已经从配置里删掉的 id 时静默丢掉 —— 拿它置顶只会给出一个
    提交即报错的幽灵选项。
    """
    if spot is None:
        return options
    hit = next((o for o in options if o.id == spot.id), None)
    if hit is not None:
        promoted = Option(hit.id, hit.label, _tag_note(hit.note, tag))
        return [promoted] + [o for o in options if o.id != spot.id]
    if spot.known:
        return options
    return [Option(spot.id, spot.label or spot.id, tag), *options]


def _promote_ids(options: list[Option], ids: tuple[str, ...], tag: str) -> list[Option]:
    """把记忆里选过的几项按原顺序挪到最前并标注；已删掉的 id 静默丢掉。

    与 `_promote` 的分工：地点只有一个值、允许造合成选项；这里是选项题，
    只认配置里现存的 id，绝不凭空造一个提交就会被拒的选项。
    """
    if not ids:
        return options
    rank = {oid: i for i, oid in enumerate(ids)}
    picked = sorted((o for o in options if o.id in rank), key=lambda o: rank[o.id])
    if not picked:
        return options
    head = [Option(o.id, o.label, _tag_note(o.note, tag)) for o in picked]
    return [*head, *(o for o in options if o.id not in rank)]


def remember_location(
    memory: SkillMemory,
    *,
    scenario: str | None,
    city: Place | None = None,
    venue: Place | None = None,
) -> SkillMemory:
    """把这次的地点选择并进记忆，返回新实例（原实例不变）。

    与 `remember_answers()` 分家：这里只处理城市 / 场馆的**两级结构** —— 换城市
    要连带作废旧场馆；那边记的是单一键值（水平 / 规模），彼此不作废。

    - 只给城市（换了城市）：该场景的旧场馆作废 —— 它属于上一个城市；
    - 给场馆：城市一并记下（场馆自带城市，免得两处不一致）；
    - `scenario` 为空时不写：不知道属于哪类场地，记下来只会误导下一次。
    """
    if scenario is None:
        return memory
    by_scenario = {sid: dict(rec) for sid, rec in memory.by_scenario.items()}
    rec = by_scenario.setdefault(scenario, {})
    last_city = memory.last_city
    if venue is not None:
        rec["venue"] = venue
        if city is not None:
            rec["city"] = city
            last_city = city
    elif city is not None:
        # 同一城市不必清场馆：用户重复确认城市是常态，清了等于每轮都把场馆记忆作废
        same_city = rec.get("city")
        rec["city"] = city
        last_city = city
        if same_city is None or same_city.id != city.id:
            # 换了城市：旧场馆属于上一个城市，留着会被下一次置顶误用
            rec.pop("venue", None)
    by_scenario[scenario] = rec
    return SkillMemory(
        last_city=last_city, by_scenario=by_scenario, answers=memory.answers
    )


def remember_answers(
    memory: SkillMemory,
    *,
    scenario: str | None,
    key: str,
    values: list[str],
) -> SkillMemory:
    """记下某场景里一道静态选项题本次的答案 id；空答案等于没选。

    只给 `level` / `scale` 这类「每周重复、与场地无关」的题调用：语法点与话题
    各有自己的置顶规则（★ 推荐 / 随机哨兵），再插一条只会互相插队。

    `scenario=None` 写进空串桶（`answers[""]`）：这两项是人群属性，换场地仍该
    置顶。传了场景则照旧写该场景的桶 —— 旧版记忆文件就是那种形态，读的时候
    `answers_for()` 两层都看，不需要迁移脚本。
    """
    if not values:
        return memory
    bucket = scenario or ""
    answers = {sid: dict(rec) for sid, rec in memory.answers.items()}
    rec = answers.setdefault(bucket, {})
    rec[key] = tuple(values)
    return SkillMemory(
        last_city=memory.last_city,
        by_scenario=memory.by_scenario,
        answers=answers,
    )


# ─────────────────────────── SkillConfig ───────────────────────────


@dataclass(frozen=True)
class SkillConfig:
    meta: dict
    constraints: Constraint
    grammar_points: tuple[GrammarPoint, ...]
    participant_levels: tuple[Option, ...]
    scales: tuple[Scale, ...]
    topic_dimensions: tuple[Option, ...]
    topic_pool: tuple[Option, ...]  # 话题题库（可选题库 / 随机 / 自定义）
    scenarios: tuple[Scenario, ...]  # 场地（圆桌 / 户外 / 三类博物馆）
    cities: tuple[City, ...]  # 城市（只有博物馆类场地才问）
    venues: tuple[Venue, ...]  # 场馆 → 题库文件名的三段输入
    time_allocation: tuple[TimeSlot, ...]
    vocab_targets: dict
    exam: dict  # 本包的评分/等级体系（levels / rules / rubric），值由 assets 提供
    field_visit: dict  # 实地场景参数（站点数 / 单站时长 / 环节分配）；空 dict 即未启用
    question_plan: tuple[QuestionSpec, ...]
    style: dict

    @cached_property
    def _grammar_index(self) -> dict:
        """一级语法点 id -> GrammarPoint 索引（首次访问构建，后续 O(1) 复用）。

        改用 cached_property 的动机：secondary_grammar_options() 在循环内
        反复 _grammar_index.get(pid)，原本作为 @property 每次调用都重建整个
        dict。语法点条目很少，但语义上「重建 vs 缓存」的区别更清晰：派生数据
        不属于 SkillConfig 的不可变状态，独立缓存更符合 frozen dataclass 语义。
        """
        return {g.id: g for g in self.grammar_points}

    # ─────────────── 选项查询 API ───────────────

    def primary_grammar_options(self) -> list[Option]:
        """一级语法点选项（`grammar_primary`，最多 max_grammar_primary 个）。"""
        return [Option(g.id, g.label) for g in self.grammar_points]

    def secondary_grammar_options(self, primary_ids: list[str]) -> list[Option]:
        """依据 `grammar_primary` 所选一级点，汇集其下二级条目（去重）。

        全部命中失败时回退到**全部**二级条目，避免「一级点全为自定义输入」导致
        这一题无选项，进而让 ask_next() 返回空与 is_intake_done() 互相矛盾的
        死锁（详见 build_ask_payload 与 skill 主体约束）。
        """
        valid = [pid for pid in (primary_ids or []) if pid in self._grammar_index]
        if not valid:
            return [c for gp in self.grammar_points for c in gp.children]
        out: list[Option] = []
        seen = set()
        for pid in valid:
            for child in self._grammar_index[pid].children:
                if child.id not in seen:
                    seen.add(child.id)
                    out.append(child)
        return out

    def level_options(self) -> list[Option]:
        return list(self.participant_levels)

    def scale_options(self) -> list[Option]:
        """规模选项。把人数区间与总时长并入 note，便于用户直观选择。"""
        out: list[Option] = []
        for s in self.scales:
            cap = f"{s.people_min}–{s.people_max} 人 / {s.minutes} 分钟"
            note = f"{cap}｜{s.note}" if s.note else cap
            out.append(Option(s.id, s.label, note))
        return out

    def topic_options(self) -> list[Option]:
        """话题**维度**选项（区别于 `topic_pool` 的具体话题题库）。

        - 作为公共 API：配置作者可直接取 `topic_dimensions` 数据（如「旅行 / 工作 /
          文化」等维度，而非具体话题），用于自定义展示或校验；
        - 作为选项来源：question_plan 中某题设 `source: "topic_dimensions"` 时，
          `_resolve_options` 会分派到本方法（已在 `_VALID_SOURCES` 登记）。

        与 `topic_pool_options()` 互补：后者是 `topics` 用的具体话题题库，前者是维度层。
        本包 assets 保留了 `topic_dimensions` 数据，故本方法恒可用。
        """
        return list(self.topic_dimensions)

    def topic_pool_options(self) -> list[Option]:
        """话题题库选项（topic_pool）。随机哨兵项由 _resolve_options 按需追加。"""
        return list(self.topic_pool)

    def scenario_options(self) -> list[Option]:
        """场地选项；desc 末尾附该场地的推荐语法点摘要。首项为默认场地。"""
        out: list[Option] = []
        for s in self.scenarios:
            short = " · ".join(h.short for h in s.recommended if h.short)
            desc = s.desc
            if short:
                desc = f"{desc}　推荐：{short}" if desc else f"推荐：{short}"
            out.append(Option(id=s.id, label=s.label, desc=desc))
        return out

    def recommended_grammar(self, sid: str) -> tuple[GrammarHint, ...]:
        """取某场地的推荐语法点；场地未声明则返回空元组（不报错）。"""
        for s in self.scenarios:
            if s.id == sid:
                return s.recommended
        return ()

    def label_of_grammar_any(self, gid: str) -> str:
        """按 id 取一级或二级语法点的标签；未知 id 原样返回。"""
        gp = self._grammar_index.get(gid)
        if gp:
            return gp.label
        for g in self.grammar_points:
            for c in g.children:
                if c.id == gid:
                    return c.label
        return gid

    def label_of_scenario(self, sid: str) -> str:
        for o in self.scenarios:
            if o.id == sid:
                return o.label
        return sid

    def label_of_city(self, cid: str) -> str:
        for c in self.cities:
            if c.id == cid:
                return c.label
        return cid

    def label_of_venue(self, vid: str) -> str:
        for v in self.venues:
            if v.id == vid:
                return v.label
        return vid

    def venue_by_id(self, vid: str) -> Venue | None:
        for v in self.venues:
            if v.id == vid:
                return v
        return None

    def place_of_city(self, cid: str) -> Place:
        """城市 id → 记忆项；配置里没有（用户自填）时 `known=False`。"""
        for c in self.cities:
            if c.id == cid:
                return Place(c.id, c.label, True)
        return Place(cid, cid, False)

    def place_of_venue(self, vid: str) -> Place:
        """场馆 id → 记忆项；配置里没有（用户自填）时 `known=False`。"""
        known = self.venue_by_id(vid)
        if known:
            return Place(known.id, known.label, True)
        return Place(vid, vid, False)

    def key_of_source(self, source: str) -> str | None:
        """按 `source` 找这道题声明的语义键；配置里没有这道题时返回 None。

        用途是容错而非改名：`cities` / `venues` 这类题在纯圆桌包里可以整题不放，
        调用方（`_resolve_options` / `options_ready`）据此决定用哪个键，而不是先
        假定它一定存在。键名本身不可改 —— 见 `SOURCE_KEYS`。
        """
        for q in self.question_plan:
            if q.source == source:
                return q.key
        return None

    def options_ready(self, q: QuestionSpec, state: dict) -> bool:
        """该题的选项此刻是否已经定型 —— 能不能和别的题拼进同一轮。

        - `depends_on` 指向的键还没落 state：二级语法点属此类；
        - 语法点题（`grammar_points(keys)`）还要等场地：选项顺序按场地推荐重排，
          场地没答就问，等于让用户对着旧顺序挑；
        - 场馆题（`venues`）还要等城市：选项按城市收窄，城市没答就问，用户会
          对着跨城的一份清单挑（卢浮宫与国博同屏），选中即与最终城市矛盾。

        只是「能不能同屏」的判据，不影响单独提问 —— `next_question()` 不看它。
        """
        if q.depends_on and q.depends_on not in state:
            return False
        if q.source == "grammar_points(keys)" and not self.scenario_of(state):
            return False
        if q.source == "venues":
            ckey = self.key_of_source("cities")
            return not ckey or bool(state.get(ckey))
        return True

    def scenario_of(self, state: dict) -> str:
        """当前 state 里已选的场地 id；未答返回空串。

        `cities` / `venues` 的选项要按场地过滤，而场地题在只有圆桌的包里可能整题
        不存在 —— 所以按 `source` 反查，取不到就返回空串，不硬取 `state["scenario"]`。
        """
        key = self.key_of_source("scenarios")
        return str((state.get(key) or [""])[0]) if key else ""

    def remember_tag(self) -> str:
        """「上次」标注的文案，走 `style.i18n.remember_tag`；未配时用中性兜底。"""
        i18n = self.style.get("i18n", {}) or {}
        tag = i18n.get("remember_tag")
        return str(tag) if tag else "上次"

    def _with_last_pick(
        self, q: QuestionSpec, options: list[Option], state: dict
    ) -> list[Option]:
        """静态选项题：把该场景上次选的那几项置顶并标「上次」。

        只在 `level` / `scale` 上生效：它们每周重复、与场地无关，记住最省事。
        语法点已有「★ 推荐」占着置顶位，话题在 state 里存的是标签而不是 id ——
        两处都不掺和，免得两条置顶规则互相插队。
        """
        scenario = self.scenario_of(state)
        if not scenario:
            return options
        memory = load_memory()
        ids = memory.answers_for(scenario, q.key)
        return _promote_ids(options, ids, self.remember_tag())

    def city_options(
        self, scenario: str | None = None, memory: SkillMemory | None = None
    ) -> list[Option]:
        """城市选项。上次选过的城市置顶并标注「上次」，其余原序不动。

        `memory=None` 时现场读记忆文件：让 `build_ask_payload()` / `preview_brief()`
        这些既有调用点不必各自穿一层参数，也让「重新开始一轮」自动拿到最新记忆。
        置顶只改顺序与备注，不改选项集合 —— 与「★ 推荐」同一条纪律。
        """
        mem = memory if memory is not None else load_memory()
        out = [Option(c.id, c.label, c.note) for c in self.cities]
        return _promote(out, mem.city_for(scenario), self.remember_tag())

    def venues_of(self, scenario: str, city: str | None = None) -> list[Venue]:
        """某场地类型下的场馆；给了城市就优先只看该城。

        城市没收录场馆时**回落到该类型的全部场馆**而不是空列表：空列表会让
        `build_ask_payload` 抛「无可选项」，用户自填的城市反倒把流程卡死。
        """
        out = [v for v in self.venues if v.scenario == scenario]
        if city:
            hit = [v for v in out if v.city == city]
            if hit:
                return hit
        return out

    def venue_options(
        self,
        scenario: str,
        city: str | None = None,
        memory: SkillMemory | None = None,
    ) -> list[Option]:
        """场馆选项；note 给城市，跨城回落时仍看得出归属。

        上次在同一城市选过的场馆置顶并标注「上次」；换了城市就不置顶
        （巴黎的卢浮宫不该出现在北京那一屏，见 `SkillMemory.venue_for`）。
        """
        mem = memory if memory is not None else load_memory()
        out = [
            Option(v.id, v.label, self.label_of_city(v.city))
            for v in self.venues_of(scenario, city)
        ]
        return _promote(out, mem.venue_for(scenario, city), self.remember_tag())

    def venue_bank_slug(self, scenario: str, city: str, venue: str) -> str:
        """题库文件名（不含扩展名）= 场地类型-城市-场馆。

        已知场馆一律走配置 id，同一场馆在任何机器上都指向同一个文件；自填的
        城市 / 场馆只能 slug 化标签（保留中日韩字符，免得被清成空串）。
        """
        known = self.venue_by_id(venue)
        if known:
            return f"{_slugify(scenario)}-{known.city}-{known.id}"
        city_part = city if any(c.id == city for c in self.cities) else _slugify(city)
        venue_part = _slugify(venue)
        if not venue_part:
            raise ConfigError(f"场馆 {venue!r} 无法生成题库文件名")
        return f"{_slugify(scenario)}-{city_part}-{venue_part}"

    def question_applies(self, q: QuestionSpec, state: dict) -> bool:
        """`ask_if` 判据：前置键已答且命中允许值之一；未声明即恒适用。

        与 `depends_on` 分工不同：`depends_on` 说的是「这题的选项依赖谁」，
        `ask_if` 说的是「这题问不问」—— 城市与场馆只在三类博物馆场地下才问，
        圆桌与户外不该被追问。
        """
        if not q.ask_if:
            return True
        key, allowed = q.ask_if
        chosen = {str(c) for c in (state.get(key) or [])}
        return bool(chosen & set(allowed))

    def ask_if_contradicted(self, q: QuestionSpec, state: dict) -> bool:
        """前置题**已答**、答案又不在 `ask_if.in` 里 —— 这题此刻明确不该问。

        与 `question_applies()` 的差别在「前置未答」这一态：那里返回 False（问不了
        选项），这里返回 False（还谈不上矛盾）。`submit()` 只拦「明确不该问」的
        情况，才敢在用户先答城市后答场地时放行。
        """
        if not q.ask_if:
            return False
        key, allowed = q.ask_if
        chosen = {str(c) for c in (state.get(key) or [])}
        return bool(chosen) and not (chosen & set(allowed))

    def key_applies(self, key: str, state: dict) -> bool:
        """按语义键问「这题此刻适用吗」；配置里没这题时恒 True。

        `_resolve_answers` 用它给城市 / 场馆的取值把关：场地改成圆桌后，state 里
        残留的巴黎与卢浮宫不该再被算进简报（否则会写出
        `table-paris-louvre.json` 这种不存在的题库名）。
        """
        q = next((q for q in self.question_plan if q.key == key), None)
        return True if q is None else self.question_applies(q, state)

    def scenario_topics(self, sid: str) -> list[str]:
        """场地声明的默认话题 id；未声明（如圆桌）返回空列表。"""
        for s in self.scenarios:
            if s.id == sid:
                return list(s.topics)
        return []

    def derive_scenario_answers(self, answers: dict) -> list[str]:
        """按当前场地校准派生话题，返回被改动的语义键（无改动即空列表）。

        三种情况：

        - 场地声明了默认话题，而 state 里空着 / 正好是上一次的派生值：写成本次默认值；
        - 场地声明了默认话题，但话题是用户自己选的（不等于任何默认值）：不动；
        - 场地没声明（圆桌）：若 state 里那组话题正好是别的场地的派生值，撤掉它，
          让话题题重新问 —— 否则「先选历史博物馆、再改圆桌」会带着 Lecture 出稿。

        换场地必须重新校准：只按「state 非空就不写」判断，话题会停在上一场的
        默认值，而简报里 `topics_derived` 判否 —— 看起来像用户自己挑的。
        与 `submit()` 的「不替用户拍板」不冲突：这里只填空位、只替换自己上次
        派生的值，用户显式选过的永远不动。
        """
        chosen = answers.get("scenario") or []
        if not chosen:
            return []
        defaults = self.scenario_topics(str(chosen[0]))
        current = list(answers.get("topics") or [])
        if current == defaults:
            return []
        if current and not self._is_derived_topics(current):
            return []
        if defaults:
            answers["topics"] = defaults
            return ["topics"]
        answers.pop("topics", None)
        return ["topics"]

    def _is_derived_topics(self, topics: list[str]) -> bool:
        """这组话题是否正好等于某个场地声明的默认值（= 上一轮派生出来的）。

        用户自己输入的话题是标签，配置里的默认值是 id —— 两者恰好相同只可能
        是用户照着默认值填了一遍，此时按派生处理，结果一致。
        """
        return any(s.topics and list(s.topics) == list(topics) for s in self.scenarios)

    def field_scenario_ids(self) -> tuple[str, ...]:
        """实地场景 id（取自 `field_visit.applies_to`）；空元组表示未启用实地场景。"""
        return tuple(str(x) for x in (self.field_visit.get("applies_to") or ()))

    def is_field_scenario(self, sid: str) -> bool:
        return sid in self.field_scenario_ids()

    def scenario_time_slots(self, sid: str) -> list[TimeSlot]:
        """按场景取环节时间分配。

        圆桌场景走顶层 `time_allocation`；实地场景走 `field_visit.time_allocation`。
        两个表各自的分钟合计都须等于 `constraints.duration_minutes`，由加载期校验。
        """
        if not self.is_field_scenario(sid):
            return list(self.time_allocation)
        return [
            TimeSlot(
                phase=t["phase"],
                label=t["label"],
                pct=float(t["pct"]),
                minutes=int(t["minutes"]),
            )
            for t in self.field_visit.get("time_allocation", [])
        ]

    def random_topics(
        self, count: int = 1, exclude: list[str] | None = None
    ) -> list[str]:
        """从题库随机取 count 个话题标签（不重复，尽量避开 exclude 中的标签）。"""
        if not self.topic_pool:
            return []
        banned = set(exclude or ())
        candidates = [o for o in self.topic_pool if o.label not in banned]
        if not candidates:
            candidates = list(self.topic_pool)
        k = max(1, min(count, len(candidates)))
        return [o.label for o in random.sample(candidates, k)]

    def expand_choices(self, choices: list[str]) -> list[str]:
        """把含随机哨兵的选择解析为最终话题文本列表（去重保序）。

        - RANDOM_SENTINEL  -> 从题库随机抽取（避开同批已明确选中的话题）
        - 题库中的 id      -> 转成对应 label
        - 其它文本         -> 视为用户自定义话题，原样保留
        """
        picked: list[str] = []
        n_random = 0
        for c in choices:
            if c == RANDOM_SENTINEL:
                n_random += 1
            else:
                picked.append(self._label_of_topic(c))
        if n_random:
            picked.extend(self.random_topics(n_random, exclude=picked))
        return list(dict.fromkeys(picked))

    def vocab_range(self, level: str) -> tuple[int, int]:
        if level not in self.vocab_targets:
            raise ConfigError(f"未知水平 '{level}'，可选: {list(self.vocab_targets)}")
        lo, hi = self.vocab_targets[level]
        return int(lo), int(hi)

    def time_slots(self) -> list[TimeSlot]:
        return list(self.time_allocation)

    # ─────────────── 流程 / 依赖 API ───────────────

    def next_question(
        self, state: dict, skip: set[str] | None = None
    ) -> QuestionSpec | None:
        """依据已答 state（{语义key: [choice_ids]}），返回下一个待问问题；
        全部完成（含 auto_recommend）则返回 None。

        注意：state 以 question_plan 的 `key`（语义键）为索引，而非 `id`，
        与 submit() 写入的键保持一致。depends_on 也引用语义键。

        `skip` 是「这一轮已经拼进负载、还没回填」的语义键：`ask_next()` 一轮
        多题时靠它推进到下一道，而不是反复拿到同一题。
        """
        for q in sorted(self.question_plan, key=lambda x: x.order):
            if skip and q.key in skip:
                continue
            if not self.question_applies(q, state):
                continue
            if q.ask is False:
                # auto_recommend 仅在依赖已答且自身未生成时视为「待产出」
                if q.depends_on and q.depends_on not in state:
                    continue
                if q.key in state:
                    continue
                return q
            if q.key not in state:
                return q
        return None

    def build_ask_payload(self, state: dict) -> list[dict]:
        """构造当前「下一题」的 AskUserQuestion 兼容负载（含 ≤5 选项分组）。

        返回结构（每元素对应一个子问题，最多 questions_max_per_call 个）：
            {
              "id": str,                 # 主体据此回填 state
              "question": str,
              "header": str,
              "multiSelect": bool,
              "options": [{"label": str, "description": str}, ...]
            }
        注意：当选项数 > ask_options_per_question 时，按 ask_options_per_question
        个一组拆成多个子问题，子问题共享同一父 key（父 id 形如 "<id>#1"、"<id>#2"），
        由主体合并回父问题的 state 条目。
        """
        q = self.next_question(state)
        if q is None:
            return []
        return self.payload_for(q, state)

    def payload_for(self, q: QuestionSpec, state: dict) -> list[dict]:
        """构造**指定问题**的 AskUserQuestion 负载（含 ≤5 选项分组）。

        与 `build_ask_payload()` 的分工：那个取「下一题」，这个只把一道已知的题
        渲染出来 —— `ask_next()` 一轮拼多题时要用它。
        """
        options = self._resolve_options(q, state)
        # 兜底：next_question 返回了非空问题，但解析器算不出选项。这通常意味着
        # 运行时输入全为非法自定义、或 source/depends_on 配置错误。返回 [] 会被
        # 宿主读作「intake 完成」，与 is_intake_done() 互相矛盾 → 死锁；显式抛错
        # 让宿主立刻知道卡在哪一题、如何恢复。
        if not options:
            raise ConfigError(
                f"[{q.key} {q.id}] {q.title}：无可选项；"
                "通常是场地 / 前置题选到了全自定义输入，或 question_plan.source 配置错误。"
            )

        chunks = self._chunk(options, self.constraints.ask_options_per_question)
        # 分组数超出单次提问上限会导致尾部分组被丢弃、其选项永远不可达且无任何提示。
        # 与其静默截断，不如让配置作者立刻看见问题。
        if len(chunks) > self.constraints.questions_max_per_call:
            raise ConfigError(
                f"[{q.key} {q.id}] 共 {len(options)} 个选项需拆成 {len(chunks)} 组，"
                "超过 questions_max_per_call="
                f"{self.constraints.questions_max_per_call}；"
                "尾部选项将无法触达。请提高 questions_max_per_call 或减少选项数。"
            )
        payload = []
        for i, chunk in enumerate(chunks):
            sub_id = q.id if len(chunks) == 1 else f"{q.id}#{i + 1}"
            group_hint = "" if len(chunks) == 1 else f"（{i + 1}/{len(chunks)}）"
            payload.append(
                {
                    "id": sub_id,
                    "parent_key": q.key,
                    "question": f"{q.title}{group_hint}",
                    "header": q.header[:HEADER_MAX_LEN],
                    "multiSelect": (q.type == "multi"),
                    "maxChoices": q.max_choices,
                    "allowCustom": q.allow_custom,
                    "options": [
                        {
                            "value": o.id,
                            "label": o.label,
                            "description": o.desc or o.note or "",
                            "recommended": o.recommended,
                        }
                        for o in chunk
                    ],
                }
            )
        return payload

    def auto_recommend_choices(self, q: QuestionSpec, state: dict) -> list[str]:
        """为 auto_recommend 节点（ask=false）生成自动推荐值，作为「无需询问」的填充。

        与 `ask_next()` 共用：节点被 `next_question()` 以 `ask is False` 触发后，
        skill 主体调用本方法填值并继续。返回值形态与用户正常选择完全一致：

        - topic_pool / allow_random 来源：走随机话题推荐（`random_topics`），
          返回可读话题标签（与正常流程里 submit→expand_choices 落库的标签形态一致）；
        - 其它来源：取 `_resolve_options` 解析出的前 N 个候选（返回选项 id）。

        N 的选择：单选题固定 1 个；多选题取该题自身 `max_choices`，回退全局
        `max_topics`。单选/多选依据 `q.type` 判定，而非依赖 `max_choices` 是否设置，
        避免单选项漏设 max_choices 时误取多个。
        """
        is_single = q.type == "single"
        if q.source == "topic_pool" or q.allow_random:
            n = 1 if is_single else (q.max_choices or self.constraints.max_topics)
            return self.random_topics(count=n)
        n = 1 if is_single else (q.max_choices or self.constraints.max_topics)
        return [o.id for o in self._resolve_options(q, state)[:n]]

    def _label_of_topic(self, tid: str) -> str:
        """话题 id -> 题库 label；不在题库中则视为自定义话题，原样返回。"""
        for o in self.topic_pool:
            if o.id == tid:
                return o.label
        return tid

    def _label_of_option_id(self, oid: str) -> str:
        """按 id 在全部一级语法点下查找二级条目标签（供简报渲染）。"""
        for gp in self.grammar_points:
            for child in gp.children:
                if child.id == oid:
                    return child.label
        return oid

    def _require_complete(self, answers: dict) -> None:
        """简报前置：必答题都答过、答案非空、且选项在配置里。

        `next_question` 只看 key 在不在，`submit(key, [])` 也会留下 key；
        真正的「答过」要在这一层补验。依赖题（如 `grammar_secondary`）允许留空。
        """
        pending = self.next_question(answers)
        if pending is not None:
            raise ConfigError(
                f"intake 未完成：[{pending.key} {pending.id}] {pending.title}：尚未作答，"
                "不能生成简报。"
            )
        for q in self.question_plan:
            if q.ask is False or q.depends_on:
                continue
            if not self.question_applies(q, answers):
                continue
            chosen = answers.get(q.key) or []
            if not chosen:
                raise ConfigError(
                    f"[{q.key} {q.id}] {q.title}：答案为空，不能生成简报；先让用户选择。"
                )
            # 自填题此前整段跳过校验：`submit("topics", ["__random__"])` 在没开
            # allow_random 的包里、或把 B1 抄进语法点，都会原样进简报。
            self.check_choices(q, chosen, answers)
        # 城市与场馆分两题问，各自都「合法」，组合起来却可能矛盾：巴黎的卢浮宫
        # 配北京。两题都 allow_custom，只能在这里做交叉校验。
        venue_id = self._scalar_answer("venue", answers)
        known = self.venue_by_id(venue_id) if venue_id else None
        city_id = self._scalar_answer("city", answers)
        if known and city_id and city_id != known.city:
            raise ConfigError(
                f"场馆 {known.label!r} 在 {self.label_of_city(known.city)!r}，"
                f"与所选城市 {self.label_of_city(city_id)!r} 不符；请重选其一。"
            )

    def _scalar_answer(self, key: str, answers: dict) -> str:
        """取某道**当前适用**的题的单项答案；不适用就当没答过。

        「先选艺术博物馆、答了巴黎与卢浮宫，再改成圆桌」是正常操作：残留答案
        留在 state 里不该被清（换回博物馆还得重答），但也绝不能进简报 ——
        否则圆桌稿会带上 `table-paris-louvre.json` 这个并不存在的题库名。
        """
        if not self.key_applies(key, answers):
            return ""
        values = answers.get(key) or []
        return str(values[0]) if values else ""

    def _resolve_answers(self, answers: dict) -> dict:
        """把原始 answers（{语义key: [choice_id]}）解析为可读标签字典。

        先过 `_require_complete`：简报的每一行都必须来自用户的选择。缺场地就
        取 `scenarios[0]`、`level` 非法就退成 `mixed`，都会让「没问」和「选了
        默认项」在简报里长得一模一样 —— 这正是「场地没问就出圆桌稿」的成因。
        """
        self._require_complete(answers)
        level = answers["level"][0]
        scenario_id = answers["scenario"][0]
        scale_id = answers["scale"][0]
        city_id = self._scalar_answer("city", answers)
        venue_id = self._scalar_answer("venue", answers)
        grammar_primary = answers["grammar_primary"]
        grammar_secondary = answers.get("grammar_secondary", [])
        topics = [self._label_of_topic(t) for t in answers["topics"]]
        # 派生默认值 = 话题集合与场地声明完全一致。用户换成别的话题就不再标
        # （换成「恰好相同」的那一个时仍标，但那与「按默认值出稿」结果一致）。
        defaults = self.scenario_topics(scenario_id)
        topics_derived = bool(defaults) and list(answers["topics"]) == defaults
        is_field = self.is_field_scenario(scenario_id)
        vocab = self.vocab_range(level)
        field = self.field_visit
        lo, hi = field.get("questions_per_station", [0, 0])
        field_summary = (
            f"{field.get('stations')} 站 / 每站 {field.get('minutes_per_station')} 分钟"
            f" / {lo}–{hi} 题"
        )
        return {
            "scenario_id": scenario_id,
            "scenario_label": self.label_of_scenario(scenario_id),
            "city_label": self.label_of_city(city_id) if city_id else "",
            "venue_label": self.label_of_venue(venue_id) if venue_id else "",
            "venue_bank": (
                self.venue_bank_slug(scenario_id, city_id, venue_id) if venue_id else ""
            ),
            "recommend_labels": [
                self.label_of_grammar_any(h.id)
                for h in self.recommended_grammar(scenario_id)
            ],
            "is_field": is_field,
            "field_summary": field_summary,
            "level_label": self.label_of_level(level),
            "grammar_primary_labels": [
                self._label_of_grammar(g) for g in grammar_primary
            ],
            "grammar_secondary_labels": [
                self._label_of_option_id(g) for g in grammar_secondary
            ],
            "topics": topics,
            "topics_derived": topics_derived,
            "scale_label": self.label_of_scale(scale_id),
            "vocab": vocab,
            "phases": [
                self.style.get("phase_labels", {}).get(s.phase, s.phase)
                for s in self.scenario_time_slots(scenario_id)
            ],
            "pos_groups": self.style.get("pos_groups", []),
            "exam_levels": self.exam.get("levels", []),
            "exam_rules": self.exam.get("rules", ""),
            "exam_rubric": self.exam.get("rubric", []),
        }

    def build_markdown_brief(self, answers: dict) -> str:
        """把 intake 收集的参数整理为清晰的 Markdown 简报，交给 skill 主体读取。

        返回 Markdown 字符串（不调用任何 LLM / openai）。所有展示文本均取自
        `style.i18n`，本模块不硬编码任何语言文案。

        简报由 skill 主体读取后，据此产出完整主持脚本，把「参数收集」与
        「内容生成」彻底解耦。
        """
        i18n = self.style.get("i18n", {}) or {}
        t = i18n.get

        r = self._resolve_answers(answers)
        L: list[str] = []
        L.extend((t("brief_title", "# Corner 主持简报（brief）"), ""))
        intro = t("brief_intro")
        if intro:
            L.extend((intro, ""))
        L.append(t("constraints_header", "## 基础约束"))
        form = t("constraint_form")
        if form:
            L.append(form)
        lang = t("constraint_output_lang")
        if lang:
            L.append(lang)
        exam_levels = "、".join(r["exam_levels"]) or "—"
        L.extend(
            (
                f"- {t('exam_label', '评分体系标签')}：{exam_levels}",
                "",
                t("collected_header", "## 已收集参数"),
            )
        )
        L.append(t("scenario_line", "- **场景**：{v}").format(v=r["scenario_label"]))
        rec = r["recommend_labels"]
        if rec:
            L.append(
                t("recommend_line", "- **推荐语法点（{site}）**：{v}").format(
                    site=r["scenario_label"], v="、".join(rec)
                )
            )
        if r["city_label"]:
            L.append(t("city_line", "- **城市**：{v}").format(v=r["city_label"]))
        if r["venue_label"]:
            L.append(t("venue_line", "- **场馆**：{v}").format(v=r["venue_label"]))
            L.append(
                t("venue_bank_line", "- **题库**：{v}").format(
                    v=f"assets/questions/{r['venue_bank']}.json"
                )
            )
        L.append(t("level_line", "- **水平**：{v}").format(v=r["level_label"]))
        gp1 = ", ".join(r["grammar_primary_labels"]) or "—"
        L.append(t("grammar1_line", "- **一级语法点**：{v}").format(v=gp1))
        gp2 = ", ".join(r["grammar_secondary_labels"]) or "—"
        L.append(t("grammar2_line", "- **二级语法点**：{v}").format(v=gp2))
        sujets = ", ".join(r["topics"]) or "—"
        if r["topics_derived"]:
            sujets += t("topic_derived_note", "")
        L.extend(
            (
                t("topics_line", "- **话题**：{v}").format(v=sujets),
                t("scale_line", "- **规模**：{v}").format(v=r["scale_label"]),
            )
        )
        L.append(
            t("vocab_line", "- **词汇量目标**：{lo}–{hi} 词").format(
                lo=r["vocab"][0], hi=r["vocab"][1]
            )
        )
        L.extend(
            (
                t("phases_line", "- **阶段**：{v}").format(
                    v=", ".join(r["phases"]) or "—"
                ),
                t("pos_line", "- **词性分组**：{v}").format(
                    v=", ".join(r["pos_groups"]) or "—"
                ),
                "",
                t("output_req_header", "## 产出要求（交给 skill 主体）"),
            )
        )
        ori = t("output_req_intro")
        if ori:
            L.append(ori)
        structure = t("structure_line_field" if r["is_field"] else "structure_line")
        if structure:
            if r["is_field"]:
                structure = structure.format(v=r["field_summary"])
            L.append(f"- {structure}")
        vocab_note = t("vocab_note_line")
        if vocab_note:
            L.append(f"- {vocab_note}")
        if r["is_field"]:
            field_note = t("field_note_line")
            if field_note:
                L.append(f"- {field_note}")
        rules = r.get("exam_rules", "")
        if rules:
            # 前缀以全角「：」结尾，其后不再补空格（避免渲染出「： 」）
            L.append(f"{t('exam_rules_prefix', '- **评分标注规则**：')}{rules}")
        L.extend(
            t("rubric_line", "- **{level}**：{abilities}（{feature}）").format(
                level=rb.get("level", ""),
                abilities=rb.get("abilities", ""),
                feature=rb.get("feature", ""),
            )
            for rb in r.get("exam_rubric", [])
        )
        no_hr = t("no_hr_rule")
        if no_hr:
            L.append(no_hr)
        return "\n".join(L) + "\n"

    # ─────────────── 内部工具 ───────────────

    def grammar_options_with_hint(self, state: dict) -> list[Option]:
        """语法点选项：场地已答时，把该场地推荐语法点的**所属一级点**置顶并标注。

        配置里的推荐点多半是二级条目（«多重形容词排序»、«被动全时态» 才是真正
        要练的东西），而这一题只列一级点。故按父级聚合：一个一级点下有几条被推荐，
        描述里就并列几条短标签（«★ 推荐：形容词叠用 · 作品对比»）。

        只调顺序与描述，不删选项 —— 用户仍可选任何语法点；场地未答、未声明
        推荐、或推荐 id 拼错时原样返回（拼错由加载期 `_validate_scenarios` 拦）。
        """
        opts = self.primary_grammar_options()
        # 与 `_resolve_options` / `options_ready` 同一个取法：场地的语义键按
        # `source` 反查，不假定它叫 `scenario`（只有圆桌的包里这一题可以整题缺席）。
        hints = self.recommended_grammar(self.scenario_of(state))
        if not hints:
            return opts
        parent_of = {c.id: g.id for g in self.grammar_points for c in g.children}
        # 推荐 id → 所属一级点；一级点自身被推荐时归属自己
        grouped: dict[str, list[str]] = {}
        ordered: list[str] = []
        for h in hints:
            pid = parent_of.get(h.id, h.id)
            if pid not in grouped:
                grouped[pid] = []
                ordered.append(pid)
            grouped[pid].append(h.short or self.label_of_grammar_any(h.id))
        i18n = self.style.get("i18n", {}) or {}
        tag = i18n.get("recommend_tag", "★ 推荐：{v}")
        rank = {pid: i for i, pid in enumerate(ordered)}
        tagged = [
            Option(
                id=o.id,
                label=o.label,
                note=o.note,
                desc=tag.format(v=" · ".join(grouped[o.id]))
                if o.id in grouped
                else o.desc,
                recommended=o.id in grouped,
            )
            for o in opts
        ]
        return sorted(tagged, key=lambda o: rank.get(o.id, len(rank)))

    def options_for(self, q: QuestionSpec, state: dict) -> list[Option]:
        """某题在当前 state 下的可选项（公共入口）。

        `submit()` 要用它校验回传的 id 是否合法；公开而不是让调用方去碰
        `_resolve_options`，免得私有名一改就断。
        """
        return self._resolve_options(q, state)

    def foreign_id_sources(self, q: QuestionSpec) -> dict[str, str]:
        """全配置的选项 id -> 它属于哪一类，**去掉本题这一源**。

        自填题（`allow_custom: true`）合法值既可以是本题选项 id，也可以是任意
        文字；唯一的坏值是「别的题的 id」—— 把 `B1` 填进语法点、把随机哨兵填进
        没开随机的话题题，都属于抄错了字段。这类值在简报里会被当成自定义话题 /
        自定义场馆原样渲染，看不出是错的，所以要在这里点名。
        """
        pools: dict[str, list[str]] = {
            "scenarios": [o.id for o in self.scenarios],
            "cities": [o.id for o in self.cities],
            "venues": [o.id for o in self.venues],
            "grammar_points(keys)": [gp.id for gp in self.grammar_points],
            "grammar_points[chosen].children": [
                c.id for gp in self.grammar_points for c in gp.children
            ],
            "participant_levels": [o.id for o in self.participant_levels],
            "scales": [o.id for o in self.scales],
            "topic_dimensions": [o.id for o in self.topic_dimensions],
            "topic_pool": [o.id for o in self.topic_pool],
        }
        out: dict[str, str] = {}
        for source, ids in pools.items():
            if source == q.source:
                continue
            for oid in ids:
                out.setdefault(oid, source)
        # 哨兵不是任何一题的配置选项：没开 allow_random 却收到它，就是抄错了字段。
        out.setdefault(RANDOM_SENTINEL, "随机哨兵")
        return out

    def check_choices(self, q: QuestionSpec, choices: list[str], state: dict) -> None:
        """拒绝不属于本题的值；自填题只拒「别的题的 id」，不拦自由文本。

        两个入口共用：`submit()` 在回填时拦（错得早、有上下文），
        `_require_complete()` 在出简报前再拦一次（挡住绕过 submit 的直接改 state）。
        自填题此前整段跳过校验，于是 `submit("grammar_primary", ["b1"])` 一路到
        简报，语法点一行写着 `b1`。
        """
        legal = {o.id for o in self._resolve_options(q, state)}
        illegal = [c for c in choices if c not in legal]
        if not illegal:
            return
        head = f"[{q.key} {q.id}] {q.title}："
        if not q.allow_custom:
            raise ConfigError(f"{head}收到非法选项 {illegal}；可选 {sorted(legal)}")
        foreign = self.foreign_id_sources(q)
        stray = [(c, foreign[c]) for c in illegal if c in foreign]
        if stray:
            detail = "、".join(f"{c!r}（属 {src}）" for c, src in stray)
            raise ConfigError(
                f"{head}{detail} 是别题的选项 id，不能当本题的自填值；"
                "自填请直接写文字，别抄选项 id。"
            )

    def _resolve_options(self, q: QuestionSpec, state: dict) -> list[Option]:
        if q.source == "grammar_points(keys)":
            return self.grammar_options_with_hint(state)
        if q.source == "grammar_points[chosen].children":
            dep = q.depends_on
            chosen = state.get(dep, []) if dep else []
            return self.secondary_grammar_options(chosen)
        if q.source == "participant_levels":
            return self._with_last_pick(q, self.level_options(), state)
        if q.source == "scales":
            return self._with_last_pick(q, self.scale_options(), state)
        if q.source == "topic_dimensions":
            return self.topic_options()
        if q.source == "scenarios":
            return self.scenario_options()
        if q.source == "cities":
            return self.city_options(self.scenario_of(state) or None)
        if q.source == "venues":
            ckey = self.key_of_source("cities")
            cid = str((state.get(ckey) or [""])[0]) if ckey else ""
            return self.venue_options(self.scenario_of(state), cid or None)
        if q.source == "topic_pool":
            opts = self.topic_pool_options()
            if q.allow_random:
                i18n = self.style.get("i18n", {}) or {}
                # 随机项置顶：题库超出单屏上限会拆成分组展示，置顶可保证首组即可见
                opts.insert(
                    0,
                    Option(
                        RANDOM_SENTINEL,
                        i18n.get("topic_random_label", "随机选一个"),
                        i18n.get("topic_random_desc", ""),
                    ),
                )
            return opts
        # 未知 source 不再静默返回空列表：那会被 build_ask_payload 当作「无选项」
        # 进而被 ask_next() 判定为 intake 完成，最终导出缺字段的简报。
        raise ConfigError(
            f"question_plan[{q.id}].source = {q.source!r} 无法解析选项；"
            f"可选: {sorted(_VALID_SOURCES)}"
        )

    @staticmethod
    def _chunk(items: list, size: int) -> list[list]:
        size = max(1, size)
        return [items[i : i + size] for i in range(0, len(items), size)]

    def _label_of_grammar(self, gid: str) -> str:
        gp = self._grammar_index.get(gid)
        return gp.label if gp else gid

    def label_of_level(self, lid: str) -> str:
        for o in self.participant_levels:
            if o.id == lid:
                return o.label
        return lid

    def label_of_scale(self, sid: str) -> str:
        for o in self.scales:
            if o.id == sid:
                return o.label
        return sid


# ─────────────────────────── 加载器 ───────────────────────────


def _validate_consistency(config: SkillConfig) -> None:
    """跨字段一致性校验（结构解析之外的语义约束）。

    JSON 是唯一数据源，但字段之间仍可能互相矛盾——例如 time_allocation 的
    minutes 合计与 scales 声明的总时长不一致、pct 合计不为 1。这类错误不会
    触发结构解析失败，若不拦截会一路静默传导到最终脚本。
    """
    slots = config.time_allocation
    if not slots:
        return

    total = sum(s.minutes for s in slots)
    declared = {s.minutes for s in config.scales if s.minutes}
    if len(declared) == 0:
        pass  # 无规模声明时长，跳过分钟校验（仍校验 pct）
    elif len(declared) == 1:
        want = next(iter(declared))
        if total != want:
            raise ConfigError(
                f"time_allocation 分钟合计 {total}，与 scales 声明的总时长 {want} 不符"
            )
    else:
        # 各规模时长不一致时，原「取唯一声明值」分支会整体跳过分钟校验，
        # 导致 time_allocation 与总时长脱节却无人发现——此处显式报错。
        raise ConfigError(
            f"scales 各规模时长不一致（{sorted(declared)}）；本格式假设固定总时长，"
            "请让所有 scale.minutes 相同，否则 time_allocation 分钟校验失效"
        )

    pct = sum(s.pct for s in slots)
    if abs(pct - 1.0) > 0.005:
        raise ConfigError(f"time_allocation 的 pct 合计 {pct:.4f}，应 ≈ 1.0")


def _validate_required_data(config: SkillConfig) -> None:
    """必填集合非空校验：intake 依赖的数组若为空，收集流程会静默产出空选项
    （如话题在 topic_pool 为空时无题可选却仍视为「完成」）。"""
    required = {
        "grammar_points": config.grammar_points,
        "participant_levels": config.participant_levels,
        "scales": config.scales,
        "topic_pool": config.topic_pool,
        "scenarios": config.scenarios,
    }
    for name, val in required.items():
        if not val:
            raise ConfigError(f"{name} 为空，intake 无法生成选项；请至少配置一项")


def _validate_venues(config: SkillConfig) -> None:
    """城市 / 场馆校验：两级定位错一个字母，题库文件名就跟着错、却谁都不报。

    要求：城市 id 唯一；场馆 id 全包唯一、`scenario` 与 `city` 都指向已声明项；
    若 question_plan 里有一题 `source: "venues"`，它 `ask_if` 里的每个场景都必须
    至少有一个场馆 —— 否则那条分支的 `venue` 题会以「无可选项」在运行期炸掉。
    """
    seen: set[str] = set()
    for c in config.cities:
        if c.id in seen:
            raise ConfigError(f"cities 里 id 重复: {c.id!r}")
        seen.add(c.id)
    scen = {s.id for s in config.scenarios}
    cities = {c.id for c in config.cities}
    seen_venue: set[str] = set()
    for v in config.venues:
        if v.id in seen_venue:
            raise ConfigError(f"venues 里 id 重复: {v.id!r}（场馆 id 全包唯一）")
        seen_venue.add(v.id)
        if v.scenario not in scen:
            raise ConfigError(
                f"venues[{v.id}].scenario={v.scenario!r} 未在 scenarios 声明"
            )
        if v.city not in cities:
            raise ConfigError(f"venues[{v.id}].city={v.city!r} 未在 cities 声明")
    askers = [q for q in config.question_plan if q.source == "venues"]
    if not askers:
        return
    if not config.venues:
        raise ConfigError("question_plan 声明了 source='venues' 的题，但 venues 为空")
    for q in askers:
        for sid in q.ask_if[1] if q.ask_if else ():
            if not any(v.scenario == sid for v in config.venues):
                raise ConfigError(
                    f"[{q.key} {q.id}] 会在场景 {sid!r} 下提问，但 venues 里没有该场景的场馆；"
                    "该分支会以「无可选项」在运行期失败"
                )


def _validate_field_visit(config: SkillConfig) -> None:
    """实地场景参数校验（缺省即未启用，直接跳过）。

    三处互锁必须成立，否则「90 分钟」只是正文里的一句话：
    `applies_to` 指向已声明的场景、每站三段合计等于单站时长、
    环节分钟合计等于 `constraints.duration_minutes` 且占比合计 ≈ 1.0。
    """
    fv = config.field_visit
    if not fv:
        return
    known = {o.id for o in config.scenarios}
    unknown = [s for s in fv.get("applies_to", []) if s not in known]
    if unknown:
        raise ConfigError(
            f"field_visit.applies_to 含未在 scenarios 声明的场景: {unknown}"
        )
    per_station = int(fv.get("minutes_per_station", 0))
    rhythm = fv.get("station_rhythm") or []
    if rhythm and per_station:
        total = sum(int(r["minutes"]) for r in rhythm)
        if total != per_station:
            raise ConfigError(
                f"field_visit.station_rhythm 合计 {total} 分钟，"
                f"与 minutes_per_station {per_station} 不符"
            )
    slots = [
        TimeSlot(t["phase"], t["label"], float(t["pct"]), int(t["minutes"]))
        for t in fv.get("time_allocation", [])
    ]
    if not slots:
        raise ConfigError("field_visit.time_allocation 为空，实地场景无环节分配")
    minutes = sum(s.minutes for s in slots)
    want = config.constraints.duration_minutes
    if minutes != want:
        raise ConfigError(
            f"field_visit.time_allocation 分钟合计 {minutes} != duration_minutes {want}"
        )
    pct = sum(s.pct for s in slots)
    if abs(pct - 1.0) > 0.005:
        raise ConfigError(
            f"field_visit.time_allocation 的 pct 合计 {pct:.4f}，应 ≈ 1.0"
        )


def _validate_scenarios(config: SkillConfig) -> None:
    """场地推荐语法点校验：推荐只是排序提示，但必须指向真实存在的语法点。

    id 拼错不会让任何闸门变红 —— 它只会让「★ 推荐」静默消失。故在此
    逐条反查 grammar_points（一级与二级皆可），并要求每个场地至少 2 条、同场地
    内不重复、short 非空（选项描述要用它）。
    """
    known = {g.id for g in config.grammar_points}
    known |= {c.id for g in config.grammar_points for c in g.children}
    for s in config.scenarios:
        if len(s.recommended) < 2:
            raise ConfigError(
                f"scenarios[{s.id}].recommended_grammar 少于 2 条，"
                "语法点题无法体现该场地的语法侧重"
            )
        seen: list[str] = []
        for h in s.recommended:
            if h.id not in known:
                raise ConfigError(
                    f"scenarios[{s.id}].recommended_grammar 引用了未知语法点 {h.id!r}"
                )
            if h.id in seen:
                raise ConfigError(
                    f"scenarios[{s.id}].recommended_grammar 重复引用 {h.id!r}"
                )
            if not h.short:
                raise ConfigError(
                    f"scenarios[{s.id}].recommended_grammar[{h.id}] 缺 short"
                )
            seen.append(h.id)

    # 默认话题：拼错只会让话题题被跳过却填进一个不存在的话题，简报上看不出来。
    pool = {o.id for o in config.topic_pool}
    field_ids = config.field_scenario_ids()
    for s in config.scenarios:
        ids = list(s.topics)
        if not ids:
            continue
        if s.id not in field_ids:
            raise ConfigError(
                f"scenarios[{s.id}].topics 只允许出现在实地场景上；"
                "圆桌声明它会让话题题被静默跳过，用户失去选话题的机会"
            )
        if len(ids) > config.constraints.max_topics:
            raise ConfigError(
                f"scenarios[{s.id}].topics 有 {len(ids)} 条，"
                f"超过 constraints.max_topics={config.constraints.max_topics}"
            )
        for tid in ids:
            if tid not in pool:
                raise ConfigError(
                    f"scenarios[{s.id}].topics 引用了 topic_pool 中不存在的话题 {tid!r}"
                )
        if len(set(ids)) != len(ids):
            raise ConfigError(f"scenarios[{s.id}].topics 有重复项: {ids}")


# i18n 模板渲染用占位符超集；验证时全部提供即可，多余键会被 str.format 忽略
_I18N_DUMMY: dict = {
    "v": "X",
    "lo": 0,
    "hi": 1,
    "level": "X",
    "abilities": "X",
    "feature": "X",
    "site": "X",
}


def _validate_i18n(config: SkillConfig) -> None:
    """i18n 模板占位符校验：含花括号的文案必须经 str.format 可解析，否则运行期
    生成简报时会抛异常。配置里若出现未转义的字面 { 或未知占位符，在此提前报错。
    """
    i18n = config.style.get("i18n", {}) or {}
    for key, val in i18n.items():
        if "{" not in val:
            continue
        try:
            val.format(**_I18N_DUMMY)
        except (KeyError, IndexError, ValueError) as e:
            raise ConfigError(
                f"style.i18n['{key}'] 占位符无法解析（字面花括号须写成 {{ 与 }}）：{e}"
            ) from e


# question_plan.source 合法取值白名单（_resolve_options 据此分派选项来源）
_VALID_SOURCES = frozenset(
    {
        "grammar_points(keys)",
        "grammar_points[chosen].children",
        "participant_levels",
        "scales",
        "topic_dimensions",
        "topic_pool",
        "scenarios",
        "cities",
        "venues",
    }
)


# 简报渲染写死取这几题的值（见 `_resolve_answers`）：缺一个就是运行期裸 KeyError。
# 加题随便加，但这几个语义键是契约 —— 改名必须同时改引擎。
REQUIRED_KEYS = ("scenario", "level", "scale", "grammar_primary", "topics")


# `source` → 它必须用的语义键。键名是**契约**：`_resolve_answers()` 直接按名取
# `answers["level"]`，`derive_scenario_answers()` 直接读写 `answers["topics"]`。
# 允许配置改名，就等于把「哪道题对应哪个键」分散到两处实现里 —— 一旦不同步，
# 表现为「简报里某一栏空的」，而不是报错。所以改名这条路直接封死：
# 想换措辞改 `title` / `desc`，键名不动。
SOURCE_KEYS = {
    "scenarios": "scenario",
    "cities": "city",
    "venues": "venue",
    "participant_levels": "level",
    "scales": "scale",
    "topic_pool": "topics",
    "grammar_points(keys)": "grammar_primary",
    "grammar_points[chosen].children": "grammar_secondary",
}


def _parse_ask_if(raw: object) -> tuple[str, tuple[str, ...]] | None:
    """`ask_if` 归一化：`{"key": ..., "in": [...]}` → (key, values)；缺省 None。"""
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise ConfigError(f"question_plan.ask_if 应为对象，实际 {raw!r}")
    key = str(raw.get("key") or "").strip()
    vals = raw.get("in")
    if not key or not isinstance(vals, list) or not vals:
        raise ConfigError(f"question_plan.ask_if 需要非空 key 与 in 数组，实际 {raw!r}")
    return key, tuple(str(v) for v in vals)


def _static_ids(config: SkillConfig, source: str) -> set[str]:
    """某 source 的静态 id 全集；动态 source（依赖用户选择）返回空集，跳过校验。"""
    table = {
        "scenarios": {o.id for o in config.scenarios},
        "participant_levels": {o.id for o in config.participant_levels},
        "scales": {o.id for o in config.scales},
        "topic_dimensions": {o.id for o in config.topic_dimensions},
        "topic_pool": {o.id for o in config.topic_pool},
        "cities": {o.id for o in config.cities},
    }
    return table.get(source, set())


def _validate_question_plan(config: SkillConfig) -> None:
    """question_plan 校验：必需语义键齐备、source 在分派白名单内、ask 与 mode 一致。

    前两条都是「静默失败」的来源：缺 `level` / `scale` 这类键时，`_resolve_answers`
    会抛裸 `KeyError`（宿主按 `ConfigError` 捕获就漏接）；未知 source 会让
    `_resolve_options` 返回空选项，进而被误判为「intake 完成」，导出缺字段的简报。
    ask / mode 不一致则走错分支，同样产出坏简报。载入期校验让错误提前暴露。
    """
    keys = {q.key for q in config.question_plan}
    missing = [k for k in REQUIRED_KEYS if k not in keys]
    if missing:
        raise ConfigError(
            f"question_plan 缺必需语义键 {missing}；简报按这些键取值，"
            f"缺了会抛裸 KeyError。可以加题，键名不能改（对应关系见 SOURCE_KEYS）。"
        )
    for q in config.question_plan:
        if q.source not in _VALID_SOURCES:
            raise ConfigError(
                f"question_plan[{q.id}].source = {q.source!r} 不受支持；"
                f"可选: {sorted(_VALID_SOURCES)}"
            )
        want = SOURCE_KEYS.get(q.source)
        if want and q.key != want:
            raise ConfigError(
                f"question_plan[{q.id}] 的 source={q.source!r} 必须配 key={want!r}，"
                f"实际 {q.key!r}。语义键是引擎与题单之间的契约（简报按名取值），"
                "改措辞请改 title / desc，键名不动。"
            )
        is_auto = q.mode == "auto_recommend"
        if q.ask is is_auto:
            raise ConfigError(
                f"question_plan[{q.id}] ask={q.ask} 与 mode={q.mode!r} 不一致；"
                "应为 ask=True ↔ mode='select'，或 ask=False ↔ mode='auto_recommend'。"
            )
        if not q.ask_if:
            continue
        key, allowed = q.ask_if
        ref = next((x for x in config.question_plan if x.key == key), None)
        if ref is None or ref.order >= q.order:
            raise ConfigError(
                f"question_plan[{q.id}].ask_if.key={key!r} 必须是更靠前的问题的 key；"
                "指错会让这题永不生效或读到尚未产生的答案"
            )
        legal = _static_ids(config, ref.source)
        stray = [a for a in allowed if legal and a not in legal]
        if stray:
            raise ConfigError(
                f"question_plan[{q.id}].ask_if.in 含 {ref.id}.source="
                f"{ref.source!r} 不存在的取值: {stray}"
            )


def load_config(path: str | Path | None = None) -> SkillConfig:
    """输入：JSON 文件路径；输出：校验后的 SkillConfig。

    解析步骤：读文件 → json.loads → 结构校验 → 归一化为 dataclass。
    任何读取 / JSON / 结构 / 取值错误统一包装为 ConfigError。

    `path=None` 时固定读取本包资产目录下的 `DEFAULT_CONFIG_NAME`
    （即 `<skill>/assets/` 下唯一那份配置），不做任何跨语言探测 ——
    本包只承载一种语言，误读到别的语言配置本身就是错误。
    """
    path = assets_dir() / DEFAULT_CONFIG_NAME if path is None else Path(path)

    if not path.exists():
        raise ConfigError(f"配置文件不存在: {path}")

    try:
        raw: dict = json.loads(read_text_or_error(path, "配置文件"))
    except json.JSONDecodeError as e:
        raise ConfigError(f"JSON 解析失败: {e}") from e

    try:
        grammar = tuple(
            GrammarPoint.from_dict(g) for g in raw.get("grammar_points", {}).values()
        )
        constraints = Constraint.from_dict(raw.get("constraints", {}))
        time_alloc = tuple(
            TimeSlot(
                phase=t["phase"],
                label=t["label"],
                pct=float(t["pct"]),
                minutes=int(t["minutes"]),
            )
            for t in raw.get("time_allocation", [])
        )
        plan = tuple(
            QuestionSpec(
                id=q["id"],
                key=q["key"],
                order=int(q["order"]),
                ask=bool(q.get("ask", True)),
                type=q["type"],
                title=q["title"],
                header=q["header"],
                source=q["source"],
                max_choices=q.get("max_choices"),
                depends_on=q.get("depends_on"),
                ask_if=_parse_ask_if(q.get("ask_if")),
                allow_custom=bool(q.get("allow_custom", False)),
                allow_random=bool(q.get("allow_random", False)),
                mode=q.get("mode", "select"),
            )
            for q in raw.get("question_plan", [])
        )
        config = SkillConfig(
            meta=raw.get("meta", {}),
            constraints=constraints,
            grammar_points=grammar,
            participant_levels=tuple(
                Option.from_dict(o) for o in raw.get("participant_levels", [])
            ),
            scales=tuple(Scale.from_dict(o) for o in raw.get("scales", [])),
            topic_dimensions=tuple(
                Option.from_dict(o) for o in raw.get("topic_dimensions", [])
            ),
            topic_pool=tuple(Option.from_dict(o) for o in raw.get("topic_pool", [])),
            scenarios=tuple(Scenario.from_dict(o) for o in raw.get("scenarios", [])),
            cities=tuple(City.from_dict(o) for o in raw.get("cities", [])),
            venues=tuple(Venue.from_dict(o) for o in raw.get("venues", [])),
            time_allocation=time_alloc,
            vocab_targets=raw.get("vocab_targets", {}),
            exam=raw.get("exam", {}),
            field_visit=raw.get("field_visit", {}),
            question_plan=plan,
            style=raw.get("style", {}),
        )
    except (KeyError, TypeError, ValueError) as e:
        raise ConfigError(f"字段结构非法: {e}") from e

    # 跨字段一致性校验 + 必填集合 + i18n 模板占位符
    _validate_consistency(config)
    _validate_required_data(config)
    _validate_i18n(config)
    _validate_question_plan(config)
    _validate_scenarios(config)
    _validate_venues(config)
    _validate_field_visit(config)
    return config


def _demo() -> None:
    # 自检：加载并打印关键派生结果（默认在资产目录内探测配置）
    import sys

    print("技能包根目录:", skill_root())
    print("资产目录:", assets_dir())
    cfg_path = sys.argv[1] if len(sys.argv) > 1 else None
    cfg = load_config(cfg_path)
    print("✓ 加载成功:", cfg.meta.get("skill_name"), cfg.meta.get("version"))
    print("一级语法点:", [o.label for o in cfg.primary_grammar_options()])
    print(
        "二级(首章):",
        [o.label for o in cfg.secondary_grammar_options([cfg.grammar_points[0].id])],
    )
    print("水平选项:", [o.label for o in cfg.level_options()])
    print("词汇量 B2:", cfg.vocab_range("B2"))
    print("时间分配:", [(t.label, t.minutes) for t in cfg.time_slots()])
    print("每题提示词条数:", cfg.constraints.hint_words_range)
    print("首题负载(≤分组):", [p["id"] for p in cfg.build_ask_payload({})])
    print("题库话题:", [o.label for o in cfg.topic_pool_options()])
    print("场景选项:", [o.label for o in cfg.scenario_options()])
    print("话题维度(topic_options):", [o.label for o in cfg.topic_options()])
    print("随机话题:", cfg.random_topics())
    print("随机展开:", cfg.expand_choices([RANDOM_SENTINEL]))
    print(
        "混合展开:",
        cfg.expand_choices([cfg.topic_pool[0].id, RANDOM_SENTINEL, "自定义话题X"]),
    )
    sample = {
        "grammar_primary": [g.id for g in cfg.grammar_points[:2]],
        "grammar_secondary": [
            c.id for g in cfg.grammar_points[:2] for c in g.children[:1]
        ],
        "level": ["B1"],
        "topics": [d.id for d in cfg.topic_pool[:2]],
        "scale": [cfg.scales[0].id],
        "scenario": [cfg.scenarios[0].id],
    }
    print("=== Markdown 简报预览 ===")
    print(cfg.build_markdown_brief(sample))


if __name__ == "__main__":
    # 演示入口；加载失败以一条 ✗ + 退出码 2 收尾（与另两个脚本同一约定），不抛栈。
    try:
        _demo()
    except ConfigError as exc:
        print(f"{SKILL_NAME} ({LANG}): 加载失败")
        print("  ✗", exc)
        raise SystemExit(2) from None
