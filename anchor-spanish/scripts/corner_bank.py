"""题库闸门：问题先落 JSON，md 再从 JSON 取用并回查（不调用任何 LLM）。

题库文件固定放 `assets/questions/<slug>.json`，一个话题一份；schema 是同目录的
`question-bank.schema.v1.json`（本模块只做结构 / 取值校验，不依赖第三方库）。

子命令（`python scripts/corner_bank.py ...`）：

- `check [PATH ...]`：校验题库结构、取值、与话题池对齐；缺省校验全部题库。
- `new SLUG [--kind K] [--stations N] [--topic ID] [--force]`：从配置生成题库骨架（meta + phases + parts）。
  骨架的 `questions` 为空，`check` 会点名「还是骨架」，不当成结构错误。`--force` 覆盖前先把
  原文件复制到记忆目录的备份区（包外），复制失败就放弃覆盖 —— 空骨架盖掉手写的 30 题是不可逆的。
- `append BANK [--count K] [--part N] [--phase ID] [--cefr C]`：在题库末尾追加 K 道**空题干**，
  题号顺延，并同步 `question_count` / `phases[].question_count` / `parts[].question_ids`。
- `dump BANK [--part N]`：按 md 语法输出题目块（题文 + 等级 + 提示词）。
- `verify BANK MD`：回查 md 的题目与题库逐条一致（题文 / 等级 / 提示词 / 顺序 / 站点）。

退出码：`0` 通过；`1` 有发现；`2` 用法错或文件读不了。
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

from corner_config import LANG, SKILL_NAME, assets_dir, load_config, state_dir
from identity import (
    EXAM_TAGS,
    INDEX_HEADING as INDEX_HEADING_PATTERN,
)

__all__ = [
    "BankError",
    "append_questions",
    "build_skeleton",
    "dump_questions",
    "load_bank",
    "validate_bank",
    "verify_md",
]

QUESTIONS_DIRNAME = "questions"

# 与 schema 同步的取值域（schema 是给人看的，这里是给闸门用的）。
KINDS = frozenset({"corner_script", "drill", "field_script"})
RANK = {"B1": 1, "B2": 2, "C1": 3, "C2": 4}
LEVEL_BANDS = re.compile(r"[A-C][12]")
# 等级标签里的考试家族（DELF / DELE / …）是与语言绑定的，取自 `identity.py`：
# 引擎里写死一份，第三个语言包要么漏认、要么被逼着改一份「逐字节相同」的文件。
LEVEL_TAG = re.compile(
    rf"[（(]\s*((?:{EXAM_TAGS})\s+[A-C][12](?:\s*(?:→|->)\s*[A-C][12])?)\s*[）)]"
)
CJK = re.compile(
    r"[\u2e80-\u2fff\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]"
)
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
QUESTION_LINE = re.compile(r"^(\d+)\.\s+(.*?)\s*$")
QUOTE_LINE = re.compile(r"^>\s+(.*?)\s*$")
FENCE = re.compile(r"^\s*(?:```|~~~)")

# 文档里「问题总览」小节的标题：其后是纯题文索引，不该参与逐条比对。
# 同样是语言相关的 —— 正则取自 `identity.py`；没有这种小节的语言给一个永不匹配的
# 正则（`(?!)`），调用方不必再判 None。
INDEX_HEADING = re.compile(INDEX_HEADING_PATTERN, re.IGNORECASE)
# 站点 / 章节标题行：回查 md 时用来判断「这一题落在哪一站」。
SECTION_HEAD = re.compile(r"^#{2,6}\s+(.+?)\s*$")

META_KEYS = (
    "skill_name",
    "lang",
    "kind",
    "slug",
    "topic_id",
    "topic_in_pool",
    "topic_label",
    "title",
    "source_doc",
    "source_title",
    "extracted_on",
    "exam_family",
    "levels",
    "level_span",
    "cefr_span",
    "grammar",
    "hint_label",
    "hint_count_range",
    "question_count",
    "part_count",
)
QUESTION_KEYS = (
    "id",
    "src_no",
    "phase",
    "part",
    "text",
    "cefr",
    "hints",
)


class BankError(Exception):
    """题库读不了 / 解析不了；由 `main()` 折成退出码 2。"""


# ─────────────────────────── 读取 ───────────────────────────


def bank_paths() -> list[Path]:
    """`assets/questions/` 下全部题库，按文件名排序。"""
    d = assets_dir() / QUESTIONS_DIRNAME
    return sorted(d.glob("*.json")) if d.is_dir() else []


def load_bank(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        raise BankError(f"题库不存在: {p}")
    text = p.read_text(encoding="utf-8")
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as e:
        raise BankError(f"{p.name} 不是合法 JSON: {e}") from e
    if not isinstance(doc, dict):
        raise BankError(f"{p.name} 顶层应为对象")
    doc["_text"] = text  # 供「整篇不得有中文」与路径提示复用
    return doc


# ─────────────────────────── 校验 ───────────────────────────


def _norm(text: str) -> str:
    """比对用归一：去零宽、压空白、去行尾硬换行符。"""
    s = text.replace("\u200b", "").rstrip("\\").strip()
    return re.sub(r"\s+", " ", s)


def _pool_of(cfg) -> dict[str, str]:
    """话题池 id → label；`cfg` 可以是 `SkillConfig`，也可以是裸配置 dict。

    审计那一段手上只有裸 dict。
    """
    if cfg is None:
        return {}
    pool = getattr(cfg, "topic_pool", None)
    if pool is not None:
        return {o.id: o.label for o in pool}
    if isinstance(cfg, dict):
        return {
            str(o.get("id")): str(o.get("label"))
            for o in cfg.get("topic_pool", [])
            if isinstance(o, dict)
        }
    return {}


def _field_spec(cfg) -> dict:
    """实地场景参数；`cfg` 可以是 `SkillConfig`，也可以是裸配置 dict。

    引擎三件套（skill / bank / audit）在语言包之间逐字节相同，故这里一律用
    `getattr` + dict 双通道读取，不假定别包的 `SkillConfig` 也有该字段；
    缺省返回空 dict，等同于「该包未启用实地场景」。
    """
    if cfg is None:
        return {}
    spec = getattr(cfg, "field_visit", None)
    if isinstance(spec, dict):
        return spec
    if isinstance(cfg, dict):
        return cfg.get("field_visit") or {}
    return {}


def _level_tag(meta: dict, cefr: str | None) -> str:
    """按 `cefr` 反查源文档里的等级标注（家族前缀 + 档位）。

    `meta.levels` 是家族前缀唯一的家；区间项（`DELF B1 → B2`）不参与反查，
    因为题库记的 `cefr` 是首档，用同档的单值项即可唯一确定。
    """
    if not cefr:
        return ""
    for tag in meta.get("levels") or []:
        text = str(tag)
        if "→" in text or "->" in text:
            continue
        bands = LEVEL_BANDS.findall(text)
        if bands and bands[0] == cefr:
            return text
    return str(cefr)


def _family_by_band(cfg) -> dict[str, str]:
    """档位 → 家族前缀，取自配置 `exam.levels`（权威，不硬编码）。

    法语 B1/B2 属 DELF、C1/C2 属 DALF；西语全档 DELE。写死任何一套都会让
    另一个包误报，所以只认配置那一份。区间项（`DELF B1 → B2`）首档不唯一，跳过。
    """
    if cfg is None:
        return {}
    exam = getattr(cfg, "exam", None)
    if not isinstance(exam, dict):
        exam = cfg.get("exam") if isinstance(cfg, dict) else None
    out: dict[str, str] = {}
    for lv in (exam or {}).get("levels") or []:
        text = str(lv)
        if "→" in text or "->" in text:
            continue
        words = text.split()
        bands = LEVEL_BANDS.findall(text)
        if len(words) >= 2 and bands:
            out.setdefault(bands[0], words[0])
    return out


def _validate_meta(meta: dict, path: Path, doc: dict, cfg, fails: list[str]) -> None:
    tag = path.name
    missing = [k for k in META_KEYS if k not in meta]
    if missing:
        fails.append(f"{tag} meta 缺键: {', '.join(missing)}")
    if meta.get("skill_name") != SKILL_NAME:
        fails.append(
            f"{tag} meta.skill_name={meta.get('skill_name')!r} 应为 {SKILL_NAME!r}"
        )
    if meta.get("lang") != LANG:
        fails.append(f"{tag} meta.lang={meta.get('lang')!r} 应为 {LANG!r}")
    if meta.get("kind") not in KINDS:
        fails.append(f"{tag} meta.kind={meta.get('kind')!r} 不在 {sorted(KINDS)}")
    if meta.get("slug") != path.stem:
        fails.append(f"{tag} meta.slug={meta.get('slug')!r} 应与文件名一致")
    if not DATE.fullmatch(str(meta.get("extracted_on", ""))):
        fails.append(f"{tag} meta.extracted_on 应为 YYYY-MM-DD")
    if meta.get("topic_in_pool") is not (meta.get("topic_id") is not None):
        fails.append(f"{tag} meta.topic_in_pool 与 topic_id 是否为 null 不一致")
    fails.extend(
        f"{tag} meta.{k} 为空"
        for k in ("topic_label", "title", "source_doc")
        if not str(meta.get(k) or "").strip()
    )
    if not meta.get("levels") and meta.get("kind") in {"corner_script", "field_script"}:
        fails.append(f"{tag} {meta.get('kind')} 应有 meta.levels")
    families = {
        f.strip() for f in str(meta.get("exam_family", "")).split("/") if f.strip()
    }
    for lv in meta.get("levels") or []:
        if not LEVEL_TAG.fullmatch(f"({lv})"):
            fails.append(f"{tag} meta.levels 的 {lv!r} 不是等级标签")
        elif families and str(lv).split()[0] not in families:
            fails.append(
                f"{tag} meta.levels 的 {lv!r} 家族不在 "
                f"meta.exam_family={meta.get('exam_family')!r} 内"
            )
    # 档位 ↔ 家族：exam_family 只是集合（DELF/DALF），分不出 C1 该写 DALF。
    # 逐项对照配置 exam.levels 里同档那一项的家族前缀，C 档写成 DELF 才拦得住。
    family_of = _family_by_band(cfg)
    for lv in meta.get("levels") or []:
        text = str(lv)
        if "→" in text or "->" in text:
            continue
        bands = LEVEL_BANDS.findall(text)
        words = text.split()
        if not bands or len(words) < 2:
            continue
        want = family_of.get(bands[0])
        if want and words[0] != want:
            fails.append(
                f"{tag} meta.levels 的 {lv!r}：{bands[0]} 档应属 {want}，"
                f"实际写 {words[0]}"
            )
    # 话题池对齐：入池话题的 id 必须在配置里，label 也应能对上配置那一项的文案。
    tid = meta.get("topic_id")
    if tid is not None and cfg is not None:
        pool = _pool_of(cfg)
        if tid not in pool:
            fails.append(f"{tag} topic_id={tid!r} 不在配置 topic_pool")
        elif str(meta.get("topic_label")) not in pool[tid]:
            fails.append(
                f"{tag} topic_label={meta.get('topic_label')!r} 与配置 label "
                f"{pool[tid]!r} 对不上（应为其中本语言那一段）"
            )
    # 场馆题库：scenario / city / venue 三段必须同时给，且 slug 正好是
    # 「类型-城市-场馆」。拼错一段不会有任何脚本报错，只会让同一场馆每次
    # 生成一个新文件名 —— 复用就此失效。
    venue_keys = ("scenario", "city", "venue")
    present = [k for k in venue_keys if meta.get(k)]
    if present and len(present) != len(venue_keys):
        fails.append(f"{tag} meta 的 scenario/city/venue 必须同时给或同时省")
    elif len(present) == len(venue_keys):
        want = f"{meta['scenario']}-{meta['city']}-{meta['venue']}"
        if str(meta.get("slug")) != want:
            fails.append(f"{tag} meta.slug 应为 {want!r}（类型-城市-场馆）")
        if meta.get("kind") != "field_script":
            fails.append(f"{tag} 带场馆三段的题库应为 field_script")
        venues = getattr(cfg, "venues", None)
        if venues is None and isinstance(cfg, dict):
            venues = cfg.get("venues") or ()
        pairs: set[tuple[str, str, str]] = set()
        for v in venues or ():
            # 两通道：审计器传裸 dict，自检传 SkillConfig
            if isinstance(v, dict):
                pairs.add(
                    (str(v.get("scenario")), str(v.get("city")), str(v.get("id")))
                )
            else:
                pairs.add((v.scenario, v.city, v.id))
        if pairs and (meta["scenario"], meta["city"], meta["venue"]) not in pairs:
            # 三段是「登记过的场馆」的身份证：报错只说「不存在」的话，作者要么以为
            # 工具坏了，要么去改 slug —— 两条出路都不对。把它们写出来。
            fails.append(
                f"{tag} 指向配置里不存在的场馆 "
                f"{meta['scenario']}/{meta['city']}/{meta['venue']}：三段只属于登记过的"
                "场馆 —— 要么把 id/scenario/city/label 加进配置 venues（new 随即自动带上"
                "三段），要么删掉 meta 的这三段（自填场馆的题库靠文件名认领）"
            )
    # 整篇不得出现中文：题库只存目标语言。
    hits = CJK.findall(doc.get("_text", ""))
    if hits:
        fails.append(f"{tag} 含 {len(hits)} 个中日韩字符/全角标点，题库应为纯目标语言")


def _validate_questions(bank: dict, path: Path, fails: list[str]) -> None:
    tag = path.name
    qs = bank.get("questions")
    if not isinstance(qs, list) or not qs:
        fails.append(f"{tag} questions 应为非空数组")
        return
    phases = {p.get("id") for p in bank.get("phases", [])}
    parts = {p.get("index") for p in bank.get("parts", [])}
    meta = bank.get("meta", {})
    hint_label = meta.get("hint_label")
    rng = meta.get("hint_count_range")
    levels = meta.get("levels") or []
    # 等级标签只由 meta.levels 决定（与逐题内容无关），档位集合也一样：提到循环外一次
    # 算好，省掉「题数 × 档位数」次 LEVEL_BANDS 扫描和每轮重建的比对列表。下面的 elif
    # 分支仅在 cefr ∈ RANK 时到达，故按 RANK 键预建映射即覆盖循环里查到的全部取值。
    level_set = {str(lv) for lv in levels}
    tag_of_cefr = {c: _level_tag(meta, c) for c in RANK}
    # 30 题手写，重复一道不会有任何脚本报错，只会让同一场活动问两遍同一句话。
    # 归一化只压空白与大小写：题文里的标点、括号都参与比对，不剥。
    seen_text: dict[str, int] = {}
    for i, q in enumerate(qs, 1):
        if not isinstance(q, dict):
            fails.append(f"{tag} 第 {i} 题不是对象")
            continue
        missing = [k for k in QUESTION_KEYS if k not in q]
        if missing:
            fails.append(f"{tag} 第 {i} 题缺键: {', '.join(missing)}")
            continue
        extra = sorted(set(q) - set(QUESTION_KEYS) - {"answer"})
        if extra:
            fails.append(f"{tag} 第 {i} 题多出未知键: {', '.join(extra)}")
        if q["id"] != i:
            fails.append(f"{tag} 第 {i} 题 id={q['id']} 不连续")
        text = str(q["text"]).strip()
        if not text:
            fails.append(f"{tag} 第 {i} 题正文为空")
        else:
            norm = " ".join(text.split()).casefold()
            if norm in seen_text:
                fails.append(
                    f"{tag} 第 {i} 题与第 {seen_text[norm]} 题正文重复：{text[:40]!r}"
                )
            else:
                seen_text[norm] = i
        if q["phase"] not in phases:
            fails.append(f"{tag} 第 {i} 题 phase={q['phase']!r} 不在 phases")
        if q["part"] is not None and q["part"] not in parts:
            fails.append(f"{tag} 第 {i} 题 part={q['part']} 不在 parts")
        cefr = q["cefr"]
        if cefr not in RANK:
            fails.append(f"{tag} 第 {i} 题 cefr 非法: {cefr!r}")
        elif tag_of_cefr[cefr] not in level_set:
            fails.append(
                f"{tag} 第 {i} 题 cefr={cefr} 在 meta.levels 里没有同档的等级标签"
            )
        if not isinstance(q["hints"], list):
            fails.append(f"{tag} 第 {i} 题 hints 应为数组")
        elif q["hints"] and not hint_label:
            fails.append(f"{tag} 第 {i} 题有提示词，但 meta.hint_label 为空")
        elif (
            q["hints"]
            and isinstance(rng, list)
            and len(rng) == 2
            and not rng[0] <= len(q["hints"]) <= rng[1]
        ):
            fails.append(
                f"{tag} 第 {i} 题提示词 {len(q['hints'])} 条，越界 {rng[0]}–{rng[1]}"
            )
    ids = {q.get("id") for q in qs if isinstance(q, dict)}
    for p in bank.get("parts", []):
        idx = p.get("index")
        declared = list(p.get("question_ids") or [])
        ghost = [i for i in declared if i not in ids]
        if ghost:
            fails.append(f"{tag} part {idx} 引用不存在的题号 {ghost}")
            continue
        # 站点归属有两处可写：`parts[].question_ids` 与每题的 `part`。`dump` /
        # `verify` 只认后者，所以前者是纯粹的手抄副本 —— 抄漏了不会有人发现，
        # 只会让「按站导题」少一段。给了就必须与投影一致，不给由 `part` 推出。
        actual = [q["id"] for q in qs if isinstance(q, dict) and q.get("part") == idx]
        if declared and declared != actual:
            fails.append(
                f"{tag} part {idx} 的 question_ids 与题目 part 字段不一致："
                f"写的是 {declared}，按 part 应为 {actual}"
            )
    counts = {pid: sum(1 for q in qs if q.get("phase") == pid) for pid in phases}
    fails.extend(
        f"{tag} phase {p.get('id')} 的 question_count 与实题数不符"
        for p in bank.get("phases", [])
        if p.get("question_count") != counts.get(p.get("id"))
    )


def _validate_field_stations(bank: dict, path: Path, fails: list[str], cfg) -> None:
    """`field_script`：站点数不超过配置、每站题数落在区间内。

    实地场景的题量不是「3 部分 × 10 题」——某站多塞两题，现场节奏就散了；而这类
    偏移结构上完全合法，只有对着配置比对才拦得住。

    站点数**只卡上限**：正文写明「雨天可缩到四站」，少一站是许可的现场调整；
    多一站则超出 90 分钟的时间分配，必须拦。
    """
    if bank.get("meta", {}).get("kind") != "field_script":
        return
    tag = path.name
    parts = bank.get("parts") or []
    if not parts:
        fails.append(f"{tag} field_script 的 parts 应为站点列表，实际为空")
        return
    spec = _field_spec(cfg)
    want = spec.get("stations")
    if isinstance(want, int) and len(parts) > want:
        fails.append(
            f"{tag} field_script 有 {len(parts)} 个站点，超过配置 "
            f"field_visit.stations={want}（可缩站，不可加站）"
        )
    rng = spec.get("questions_per_station")
    if isinstance(rng, list) and len(rng) == 2 and all(isinstance(x, int) for x in rng):
        # 按题目的 part 计数，不数 `parts[].question_ids`：后者是手抄副本，
        # `dump` / `verify` 根本不读，数它等于给一个没人用的字段做校验。
        counts: dict[object, int] = {}
        for q in bank.get("questions") or []:
            pid = q.get("part")
            if pid is not None:
                counts[pid] = counts.get(pid, 0) + 1
        for p in parts:
            n = counts.get(p.get("index"), 0)
            if not rng[0] <= n <= rng[1]:
                fails.append(
                    f"{tag} 站点 {p.get('index')} 有 {n} 题，越界 {rng[0]}–{rng[1]}"
                )


def validate_bank(path: str | Path, cfg=None) -> list[str]:
    """校验单个题库；返回不一致条目（空列表即通过）。"""
    p = Path(path)
    try:
        bank = load_bank(p)
    except BankError as e:
        return [str(e)]
    fails: list[str] = []
    missing = [k for k in ("meta", "phases", "parts", "questions") if k not in bank]
    fails.extend(f"{p.name} 缺顶层键 {k}" for k in missing)
    if fails:
        return fails
    _validate_meta(bank["meta"], p, bank, cfg, fails)
    if not bank["questions"]:
        # `new` 产出的骨架：结构全对、只是还没写题。若照常往下跑，报的是
        # 「站点 1 有 0 题，越界 2–3」——读起来像工具坏了，而不是「该写题了」。
        fails.append(
            f"{p.name} 还是骨架（questions 为空）：先写 questions[]，再跑 check"
        )
        return fails
    _validate_questions(bank, p, fails)
    _validate_field_stations(bank, p, fails, cfg)
    meta = bank["meta"]
    if meta.get("question_count") != len(bank["questions"]):
        fails.append(f"{p.name} meta.question_count 与题数不符")
    if meta.get("part_count") != len(bank["parts"]):
        fails.append(f"{p.name} meta.part_count 与 parts 数不符")
    return fails


# ─────────────────────────── 生成骨架 ───────────────────────────


def _primary_phase(cfg, kind: str) -> tuple[str, str]:
    """骨架用的主阶段：取该场景时间分配里最长的一环。

    阶段 id 各语言不同（`station` / `estacion` / `discussion` / `discusion`），
    所以不写死名字 —— 按配置里分钟数最长的那一环反查，标签取自 `style.phase_labels`，
    这样骨架天然是本包语言的写法。
    """
    labels = cfg.style.get("phase_labels", {}) or {}
    if kind == "field_script":
        slots = [
            (
                str(s["phase"]),
                str(s.get("label") or s["phase"]),
                int(s.get("minutes") or 0),
            )
            for s in (cfg.field_visit.get("time_allocation") or [])
        ]
    else:
        slots = [(s.phase, s.label, s.minutes) for s in cfg.time_allocation]
    if not slots:
        return ("discussion", labels.get("discussion", "discussion"))
    phase_id, fallback, _ = max(slots, key=lambda t: t[2])
    return (phase_id, labels.get(phase_id, fallback))


def _norm_slug(text: str) -> str:
    """比对用：忽略大小写与分隔符（`vie-urbaine` 与 `vie_urbaine` 是同一话题）。"""
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", text.lower())


def build_skeleton(
    slug: str,
    cfg,
    *,
    kind: str | None = None,
    stations: int | None = None,
    topic: str | None = None,
) -> dict:
    """按配置生成题库骨架：`meta` + `phases` + `parts` 齐备，`questions` 留空。

    手工写这二十来行时最容易错的三处 —— `slug` 与场馆三段对不上、`levels` 的
    家族前缀写错、`hint_count_range` 与 `constraints` 不一致 —— 全部从配置推出，
    作者只需要填 `questions[]` 与每站的题号。

    `kind=None` 时按 slug 判定：首段是实地场景 id（或整个 slug 对得上某个场馆
    的题库名）→ `field_script`，否则 `corner_script`。
    `topic` 用于 slug 与池 id 命名不一致的场合（`apprendre-anglais` 对应
    `apprentissage_anglais`）：归一化对不上时自动推断只能是空的。
    """
    if not re.fullmatch(r"[0-9a-z\u4e00-\u9fff][0-9a-z\u4e00-\u9fff-]*", slug):
        raise BankError(
            f"slug {slug!r} 只能由小写字母 / 数字 / 连字符 / 中日韩字符组成"
        )
    venue = next(
        (
            v
            for v in cfg.venues
            if cfg.venue_bank_slug(v.scenario, v.city, v.id) == slug
        ),
        None,
    )
    pool = {o.id: o.label for o in cfg.topic_pool}
    # 池 id 与文件名的分隔符未必一致（`vie_urbaine` / `vie-urbaine`）：只比字面
    # 会让自建话题被判成实地题库，`topic_id` 也跟着丢。
    pool_hit = (
        slug
        if slug in pool
        else next((k for k in pool if _norm_slug(k) == _norm_slug(slug)), None)
    )
    if kind is None:
        # 判据是「slug 首段是不是实地场景 id」而不是「在不在一级池里」：后者会把
        # 尚未入池的自建话题（`projets-5ans`）当成实地题库，给出一份 5 站的骨架。
        head = slug.split("-", 1)[0]
        kind = (
            "field_script"
            if venue is not None or head in cfg.field_scenario_ids()
            else "corner_script"
        )
    if kind not in KINDS:
        raise BankError(f"kind={kind!r} 不在 {sorted(KINDS)}")
    if topic is not None and topic not in pool:
        raise BankError(f"--topic {topic!r} 不在配置 topic_pool；可选 {sorted(pool)}")
    if venue is not None:
        topic_id, label = None, venue.label
    elif topic is not None:
        topic_id, label = topic, pool[topic]
    elif pool_hit is not None:
        topic_id, label = pool_hit, pool[pool_hit]
    else:
        topic_id, label = None, slug

    levels = [
        str(lv)
        for lv in cfg.exam.get("levels", [])
        if "→" not in str(lv) and "->" not in str(lv)
    ]
    bands = [LEVEL_BANDS.findall(lv) for lv in levels]
    flat = [b[0] for b in bands if b]
    span = f"{flat[0]}–{flat[-1]}" if flat else ""
    families = list(dict.fromkeys(lv.split()[0] for lv in levels if " " in lv))
    phase_id, phase_label = _primary_phase(cfg, kind)

    if kind == "field_script":
        want = stations or int(cfg.field_visit.get("stations") or 3)
        parts = [
            {
                "index": i,
                "label": f"{phase_label} {i}",
                "heading": f"### {phase_label} {i} — ",
                "question_ids": [],
            }
            for i in range(1, max(1, want) + 1)
        ]
    elif kind == "corner_script":
        parts = [
            {
                "index": i,
                "label": f"{phase_label} {i}",
                "heading": f"## {phase_label} {i}",
                "question_ids": [],
            }
            for i in range(1, 4)
        ]
    else:  # drill：没有分段
        parts = []

    return {
        "$schema": "./question-bank.schema.v1.json",
        "meta": {
            "skill_name": SKILL_NAME,
            "lang": LANG,
            "kind": kind,
            "slug": slug,
            "topic_id": topic_id,
            "topic_in_pool": topic_id is not None,
            "topic_label": label,
            "title": label,
            "source_doc": f"docs/{LANG}-{slug}.md",
            "source_title": f"{SKILL_NAME} — {label}",
            "extracted_on": date.today().isoformat(),  # noqa: DTZ011 —— 抄录日期按本地日历记
            "exam_family": "/".join(families),
            "levels": levels,
            "level_span": span,
            "cefr_span": span,
            "grammar": [],
            "hint_label": "",
            "hint_count_range": list(cfg.constraints.hint_words_range),
            "question_count": 0,
            "part_count": len(parts),
            **(
                {"scenario": venue.scenario, "city": venue.city, "venue": venue.id}
                if venue is not None
                else {}
            ),
        },
        "phases": [
            {"id": phase_id, "label": phase_label, "order": 1, "question_count": 0}
        ],
        "parts": parts,
        "questions": [],
    }


def append_questions(
    bank: dict,
    *,
    count: int,
    part: int | None = None,
    phase: str | None = None,
    cefr: str | None = None,
) -> list[int]:
    """在 `questions[]` 末尾追加 `count` 道空题干，返回新题号。

    加题本身不难，难在四处联动：题号必须连续（`check` 卡）、`meta.question_count`、
    `phases[].question_count`、`parts[].question_ids` 三份副本都得跟着改。手抄一遍
    三十行 JSON 不出错是运气；这里一次改齐，改完 `check` 只会剩「题干为空」。
    """
    qs = bank.get("questions")
    if not isinstance(qs, list):
        raise BankError("questions 不是数组，先修正题库结构再追加")
    phases = [str(p.get("id")) for p in bank.get("phases") or []]
    if not phases:
        raise BankError("phases 为空：题库缺阶段定义，先用 new 重建骨架")
    parts = [p.get("index") for p in bank.get("parts") or []]
    if part is not None and part not in parts:
        raise BankError(f"--part {part} 不在 parts {parts}；先补齐站点再追加")
    last = qs[-1] if qs else None
    part = part if part is not None else (last or {}).get("part")
    phase = phase or (last or {}).get("phase") or phases[0]
    if phase not in phases:
        raise BankError(f"--phase {phase!r} 不在 phases {phases}")
    cefr = cefr or (last or {}).get("cefr")
    if cefr not in RANK:
        raise BankError(
            "题库里还没有题可参照，--cefr 必填（可选 " + "/".join(sorted(RANK)) + "）"
        )
    start = max((int(q["id"]) for q in qs if isinstance(q, dict)), default=0) + 1
    new_ids = list(range(start, start + count))
    qs.extend(
        {
            "id": i,
            "src_no": None,
            "phase": phase,
            "part": part,
            "text": "",
            "cefr": cefr,
            "hints": [],
        }
        for i in new_ids
    )
    meta = bank.setdefault("meta", {})
    meta["question_count"] = len(qs)
    for p in bank.get("phases") or []:
        p["question_count"] = sum(1 for q in qs if q.get("phase") == p.get("id"))
    for p in bank.get("parts") or []:
        # 只维护已经存在的那份副本；空列表说明作者没写，由 part 字段推出即可。
        if p.get("question_ids"):
            p["question_ids"] = [q["id"] for q in qs if q.get("part") == p.get("index")]
    return new_ids


def _backup_bank(target: Path) -> Path:
    """把即将被覆盖的题库复制到记忆目录的备份区，返回副本路径。

    备份落包外（`$CORNER_STATE_DIR/<skill>-bank-backup/`）：包是会被整体同步到宿主
    技能目录的只读副本，往里塞备份文件既是污染也保不住。写不进去让调用方放弃覆盖。
    """
    dest_dir = state_dir() / f"{SKILL_NAME}-bank-backup"
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")  # noqa: DTZ005 —— 备份名按本地时钟
    dest = dest_dir / f"{target.stem}.{stamp}{target.suffix}"
    shutil.copy2(target, dest)
    return dest


# ─────────────────────────── 输出题目块 ───────────────────────────


def _question_lines(q: dict, meta: dict) -> list[str]:
    """一条题按 md 语法展开：题文 + 等级标注 + 下一行提示词。"""
    num = f"{q['id']}."
    tag = _level_tag(meta, q.get("cefr"))
    suffix = f" ({tag})" if tag else ""
    out = [f"{num} {q['text']}{suffix}\\"]
    hint_label = meta.get("hint_label")
    if q.get("hints") and hint_label:
        pad = " " * (len(num) + 1)
        out.append(f"{pad}{hint_label} : {' · '.join(q['hints'])}")
    return out


def dump_questions(bank: dict, part: int | None = None) -> str:
    """把题库（可只取一部分）渲染成可直接粘进主持脚本的 md 片段。"""
    meta = bank["meta"]
    label_of_part = {
        p["index"]: p["heading"].lstrip("#").strip() for p in bank["parts"]
    }
    out: list[str] = []
    # 分组键取 (phase, part) 而非只用 phase：圆桌的三部分 phase 同为
    # `discusion`、实地的五个站点 phase 同为站内环节，只看 phase 会让
    # 后两部分 / 后四站的小标题全部丢失，题号连成一片。
    current_key: tuple[object, object] | None = None
    for q in bank["questions"]:
        if part is not None and q["part"] != part:
            continue
        key = (q["phase"], q["part"])
        if key != current_key:
            current_key = key
            if q["part"] is not None:
                out.append("### " + label_of_part.get(q["part"], q["phase"]))
            else:
                out.append("## " + q["phase"])
        out.extend(_question_lines(q, meta))
    return "\n".join(out) + "\n"


# ─────────────────────────── 回查 md ───────────────────────────


def _parse_md_questions(md: str, hint_label: str | None) -> list[dict]:
    """抽出 md 里的题目条目：编号 / 题文 / 等级 / 提示词。

    跳过代码块与「问题总览」索引段；破冰题允许写成引用块（无编号）。
    """
    stop = INDEX_HEADING
    items: list[dict] = []
    lines = md.splitlines()
    in_fence = False
    section = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if FENCE.match(line):
            in_fence = not in_fence
            i += 1
            continue
        if in_fence:
            i += 1
            continue
        if stop.match(line):
            break
        head = SECTION_HEAD.match(line)
        if head:
            section = _norm(head.group(1))
            i += 1
            continue
        numbered = None if line.startswith((" ", "\t")) else QUESTION_LINE.match(line)
        quoted = QUOTE_LINE.match(line)
        body = None
        if numbered:
            body = numbered.group(2)
        elif quoted and LEVEL_TAG.search(quoted.group(1)):
            body = quoted.group(1)
        if body is None:
            i += 1
            continue
        tag = LEVEL_TAG.search(body)
        level = re.sub(r"\s*(?:→|->)\s*", " → ", tag.group(1)) if tag else None
        text = LEVEL_TAG.sub("", body).replace("`", "")
        hints: list[str] = []
        j = i + 1
        while j < len(lines) and lines[j].strip():
            nxt = lines[j]
            if not nxt.startswith((" ", "\t")) or QUESTION_LINE.match(nxt.lstrip()):
                break
            chunk = nxt.strip()
            if hint_label and chunk.startswith(hint_label):
                chunk = chunk.split(":", 1)[-1] if ":" in chunk else chunk
                hints.extend(h.strip() for h in chunk.split("·") if h.strip())
            elif hints:
                hints.extend(h.strip() for h in chunk.split("·") if h.strip())
            j += 1
        items.append(
            {
                "no": int(numbered.group(1)) if numbered else None,
                "text": _norm(text),
                "level": level,
                "hints": hints,
                "section": section,
            }
        )
        i = j
    return items


GLOSS_TAIL = re.compile(r"\s*\([^()]*\)\s*$")


def _strip_gloss(hint: str) -> str:
    """剥掉提示词末尾的括号夹注（双语呈现层用），题库只存单语。"""
    return GLOSS_TAIL.sub("", hint).strip()


def _hints_match(md_hints: list[str], bank_hints: list[str]) -> bool:
    """逐条比对；md 允许在词条后加一层括号夹注，题库原文仍须逐字在场。"""
    if len(md_hints) != len(bank_hints):
        return False
    return all(
        md == bank or _strip_gloss(md) == bank for md, bank in zip(md_hints, bank_hints)
    )


def verify_md(bank: dict, md_path: str | Path) -> list[str]:
    """md 的题目必须逐条来自题库：题文、等级、提示词、顺序全对齐。

    提示词允许在末尾带一层括号夹注，比对前剥掉；题库原文仍须逐字在场。
    题库按站分组时，md 里的题也必须落在对应标题下 —— 只查编号连续性的话，把第 3 题
    搬到 Station 3 报的是「编号不连续」，看不出真正错在站点。
    """
    p = Path(md_path)
    if not p.exists():
        return [f"md 不存在: {p}"]
    md = p.read_text(encoding="utf-8")
    meta = bank["meta"]
    items = _parse_md_questions(md, meta.get("hint_label"))
    qs = bank["questions"]
    parts = {p.get("index"): p for p in bank.get("parts") or []}
    sections = {it.get("section") or "" for it in items}

    def _mentions(section: str, part: dict | None) -> bool:
        """这一节的标题里有没有该站的标识（heading 或 label，忽略大小写）。"""
        if not part:
            return False
        for key in ("heading", "label"):
            token = str(part.get(key) or "").lstrip("#").strip()
            if token and token.casefold() in section.casefold():
                return True
        return False

    # 站点比对只在 md 真的按站分节时做：老脚本可能整段只有一个大标题，这时
    # 「找不到 Partie 2」不是错位，而是这份文档没有站点层。
    has_part_heads = any(
        _mentions(section, part) for section in sections for part in parts.values()
    )
    fails: list[str] = []
    if len(items) != len(qs):
        fails.append(
            f"{p.name} 有 {len(items)} 条题目，"
            f"题库 {bank['meta']['slug']} 有 {len(qs)} 条"
            f"（md 的问题必须与题库一致，多出或缺失都不行）"
        )
    for idx, (item, q) in enumerate(zip(items, qs), 1):
        where = f"{p.name} 第 {idx} 条"
        if item["text"] != _norm(q["text"]):
            fails.append(
                f"{where}题文与题库不符\n"
                f"    md  : {item['text']}\n"
                f"    题库: {_norm(q['text'])}"
            )
        expected = _level_tag(meta, q["cefr"])
        bands = LEVEL_BANDS.findall(item["level"] or "")
        if not item["level"]:
            fails.append(f"{where}缺等级标注（题库 cefr={q['cefr']}）")
        elif expected and item["level"].split()[0] != expected.split()[0]:
            fails.append(
                f"{where}等级标注={item['level']!r} 的家族应为 {expected.split()[0]!r}"
            )
        elif bands and bands[0] != q["cefr"]:
            fails.append(
                f"{where}等级标注={item['level']!r} 的首档与题库 cefr={q['cefr']} 不符"
            )
        if q["hints"] and not _hints_match(item["hints"], q["hints"]):
            fails.append(
                f"{where}提示词与题库不符\n    md  : {' · '.join(item['hints'])}\n"
                f"    题库: {' · '.join(q['hints'])}"
            )
        if has_part_heads and q.get("part") is not None:
            part = parts.get(q["part"])
            if not _mentions(item.get("section") or "", part):
                fails.append(
                    f"{where}落在「{item.get('section') or '（无标题）'}」下，"
                    f"题库却把它归到第 {q['part']} 站"
                    f"（{str((part or {}).get('label') or '').strip() or '未命名站'}）"
                    " —— 站点错位"
                )
        prev_no = items[idx - 2]["no"] if idx > 1 else None
        if item["no"] is not None and prev_no is not None and item["no"] != prev_no + 1:
            fails.append(f"{where}编号 {item['no']} 与上一条不连续")
    numbers = [it["no"] for it in items if it["no"] is not None]
    if numbers and numbers[0] != 1:
        fails.append(f"{p.name} 题目编号应从 1 起，实际从 {numbers[0]} 起")
    return fails


# ─────────────────────────── CLI ───────────────────────────


def _report(fails: list[str], ok_line: str, *, code: int | None = None) -> int:
    if code is None:
        code = 1 if fails else 0
    if code == 2:
        head = "无法完成"
    elif fails:
        head = f"{len(fails)} 处不一致"
    else:
        head = ok_line
    print(f"[{SKILL_NAME}/{LANG}] {head}")
    for f in fails:
        print(f"  ✗ {f}")
    return code


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "check"
    rest = args[1:]

    if cmd in ("-h", "--help", "help"):
        print(__doc__)
        return 0

    try:
        cfg = load_config()
    except Exception as e:  # noqa: BLE001 —— 配置坏了就没法比对话题池，直接报
        return _report([f"配置读不了，无法校验题库: {e}"], "", code=2)

    if cmd == "check":
        targets = [Path(a) for a in rest] or bank_paths()
        if not targets:
            return _report([f"assets/{QUESTIONS_DIRNAME}/ 下没有题库"], "", code=2)
        fails: list[str] = []
        for t in targets:
            fails.extend(validate_bank(t, cfg))
        return _report(fails, f"题库 {len(targets)} 份全部通过")

    if cmd == "append":
        parser = argparse.ArgumentParser(
            prog="corner_bank.py append", add_help=False, allow_abbrev=False
        )
        parser.add_argument("bank")
        parser.add_argument("--count", type=int, default=1)
        parser.add_argument("--part", type=int)
        parser.add_argument("--phase")
        parser.add_argument("--cefr", type=str.upper, choices=sorted(RANK))
        try:
            ns = parser.parse_args(rest)
        except SystemExit:
            return _report(
                ["用法: append BANK [--count K] [--part N] [--phase ID] [--cefr C]"],
                "",
                code=2,
            )
        if ns.count < 1:
            return _report(["--count 至少为 1"], "", code=2)
        target = Path(ns.bank)
        try:
            bank = load_bank(target)
        except BankError as exc:
            return _report([str(exc)], "", code=2)
        try:
            ids = append_questions(
                bank, count=ns.count, part=ns.part, phase=ns.phase, cefr=ns.cefr
            )
        except BankError as exc:
            return _report([str(exc)], "", code=2)
        payload = json.dumps(
            {k: v for k, v in bank.items() if k != "_text"},
            ensure_ascii=False,
            indent=2,
        ).replace("\n", "\r\n")
        target.write_bytes((payload + "\r\n").encode("utf-8"))
        print(
            f"[{SKILL_NAME}/{LANG}] {target.name} 追加 {len(ids)} 题"
            f"（#{ids[0]}–#{ids[-1]}），已同步题数与站点归属"
        )
        print("  题干留空：填完 text / hints 再跑 check，它会逐条点名。")
        return 0

    if cmd == "new":
        # 手写解析会把 `new --kind field_script slug` 的 `--kind` 当 slug（报「slug
        # 只能由小写字母…」）；argparse 让 flag 与位置参数谁先谁后都行。
        parser = argparse.ArgumentParser(
            prog="corner_bank.py new", add_help=False, allow_abbrev=False
        )
        parser.add_argument("slug")
        parser.add_argument("--kind", choices=sorted(KINDS))
        parser.add_argument("--stations", type=int)
        parser.add_argument(
            "--topic", help="入池话题 id（slug 与池 id 命名不一致时用）"
        )
        parser.add_argument("--force", action="store_true")
        try:
            ns = parser.parse_args(rest)
        except SystemExit:
            # argparse 已把具体错因写到 stderr，这里补一行本包统一格式的用法
            return _report(
                ["用法: new SLUG [--kind K] [--stations N] [--topic ID] [--force]"],
                "",
                code=2,
            )
        try:
            bank = build_skeleton(
                ns.slug, cfg, kind=ns.kind, stations=ns.stations, topic=ns.topic
            )
        except BankError as exc:
            return _report([str(exc)], "", code=2)
        target = assets_dir() / QUESTIONS_DIRNAME / f"{ns.slug}.json"
        if target.exists() and not ns.force:
            return _report([f"{target.name} 已存在；确认覆盖就加 --force"], "", code=2)
        backup: Path | None = None
        if target.exists():
            # `--force` 拿一份空骨架盖掉手写题库，是不可逆的破坏；先备份再覆盖，
            # 备份失败就放弃 —— 宁可这次生成不出来，也不能把 30 题弄丢。
            try:
                backup = _backup_bank(target)
            except OSError as exc:
                return _report(
                    [f"覆盖前的备份失败（{exc}）：已放弃覆盖，原题库未动"], "", code=2
                )
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(bank, ensure_ascii=False, indent=2).replace("\n", "\r\n")
        target.write_bytes((payload + "\r\n").encode("utf-8"))
        print(f"[{SKILL_NAME}/{LANG}] 已生成 {target.as_posix()}")
        if backup is not None:
            print(f"  原文件已备份：{backup.as_posix()}")
        print("  下一步：写 questions[]（每题的 part 指向对应站点），再跑 check。")
        print("  提醒：meta.levels 先给全档，按实际用到的裁剪；hint_label 按本语言补。")
        if bank["meta"]["kind"] == "field_script" and not bank["meta"].get("venue"):
            print(
                "  注意：该场馆不在配置 venues，题库不带 scenario/city/venue 三段 —— "
                "靠文件名认领；要登记就先把它加进 venues 再重跑 new。"
            )
        elif bank["meta"]["topic_id"] is None:
            print(
                "  注意：没推断出入池话题（topic_id 为 null）。属池内话题就加 "
                "--topic <池 id> 重跑。"
            )
        return 0

    if cmd == "dump":
        if not rest:
            return _report(["用法: dump BANK [--part N]"], "", code=2)
        bank = load_bank(rest[0])
        part = None
        if "--part" in rest:
            idx = rest.index("--part")
            raw = rest[idx + 1] if idx + 1 < len(rest) else ""
            try:
                part = int(raw)
            except ValueError:
                return _report(["--part 需要一个整数"], "", code=2)
            # 越界的编号会筛出 0 题、照样 exit 0 —— 读起来像「这一站没有题」。
            # 站点索引写错是最常见的用法错误，这里必须点名。
            indexes = [p.get("index") for p in bank.get("parts") or []]
            if part not in indexes:
                return _report(
                    [
                        (
                            f"--part {part} 不在本题库的站点索引 {indexes}；"
                            "不写 --part 即输出全部"
                        )
                    ],
                    "",
                    code=2,
                )
        sys.stdout.write(dump_questions(bank, part))
        return 0

    if cmd == "verify":
        if len(rest) != 2:
            return _report(["用法: verify BANK MD"], "", code=2)
        bank = load_bank(rest[0])
        fails = verify_md(bank, rest[1])
        return _report(
            fails, f"{Path(rest[1]).name} 与题库 {bank['meta']['slug']} 逐条一致"
        )

    return _report([f"未知子命令: {cmd}"], "", code=2)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BankError as exc:
        raise SystemExit(_report([str(exc)], "", code=2)) from exc
