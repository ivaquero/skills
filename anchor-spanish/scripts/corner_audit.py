"""一致性守卫：本技能包「文档 ↔ 配置 ↔ 身份」三者对齐，且不外泄他语言内容。

设计原则：**只看本包**。审计不做任何跨技能包比对（每个语言包是自包含单元），
只保证：

1. 身份：包内**恰好一个**配置，且文件名 == `DEFAULT_CONFIG_NAME`；
   `SKILL.md` frontmatter `name` == `SKILL_NAME` == `meta.skill_name`；
   frontmatter 只写 `name` / `description`（外加平台键 `agent_created` /
   `disable-model-invocation`）——展示字段与 `version` 都是启动时的冗余注入；
2. 编辑器 schema：`$schema` 指向包内真实存在的 JSON Schema，且配置满足其 `required`；
3. 文档 ↔ 配置：`SKILL.md` 与 `references/*.md` 中出现的取值必须与 JSON 一致
   （约束 / 时间分配 / 词性分组 / 词汇量 / 等级标签 / 提问编排 / 话题机制 / 场景与
   实地参数），且包内不得出现其它语言的配置文件名（防止误拷他语言资产）；
   版本号反过来——唯一真源是配置 `meta.version`，`SKILL.md` 不许再写一份；
4. 引用：正文里的题号必须在 `question_plan` 里、`submit()` 的实参必须是语义键或
   存在的题号、`field-visit.md` 必须列全配置里的每个场馆；
5. 题库：`assets/questions/*.json` 逐份过 `corner_bank.validate_bank`。

五段**全部跑完才收尾**，一次报全（某一段失败不截断后续段）。失败一律以一条 `✗` 报出，
不抛栈 —— 读不了的文件（非 UTF-8 / 不可读）与不合法的配置 JSON 也算一类发现；
`$schema` 指向远端时**不校验**，改以一条 `○` 说明（**跳过 ≠ 通过**）。

退出码：`0` 干净；`1` 有 finding（文档 ↔ 配置 ↔ 身份对不上）；
`2` **自检自身跑不下去** —— 包布局不对，或配置 / `SKILL.md` 正文读不了。两类必须分得开：
`1` 要你去改包，`2` 要你先修好自检的输入。后者直接收尾，因为配置与正文是其余各段的公共
输入，报一条比连带出一串无意义的假发现好。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from corner_config import (
    DEFAULT_CONFIG_NAME,
    LANG,
    RANDOM_SENTINEL,
    SKILL_MD_NAME,
    SKILL_NAME,
    ConfigError,
    assets_dir,
    read_text_or_error,
    skill_root,
)

# 有序元组：成员判定用它，报错文案里的顺序也用它
FRONTMATTER_KEYS = ("name", "description", "agent_created", "disable-model-invocation")

# 文档里的 `submit("X")`：X 必须是语义键或存在的题号。转义形式 `submit(\"Q7\")`
# 也要认（文档里的示例常带反斜杠）。只匹配字面量 —— `submit(chunk["id"])` 这种
# 变量引用不在其列。
SUBMIT_REF = re.compile(r"submit\(\s*\\?[\"']([A-Za-z_][\w]*)")

# 内容纯度扫描跳过的目录：缓存 / 版本控制 / 虚拟环境，都不是本包作者的源文件。
# 原先只排除 `.rumdl_cache`，可开发时 `.ruff_cache` / `.pytest_cache` / `.ty_cache`
# 里满是 `.json`，会被逐个读一遍（纯浪费），而 `.venv` / `node_modules` 里 vendored
# 的同名引用还会假报成「他语言配置」。按 relative_to(root) 的路径**分段**判定，
# 只看包内结构——仓库恰好装在 venv/.git 之类的目录下也不会误伤整包。
PURITY_SKIP_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".ruff_cache",
        ".ty_cache",
        ".mypy_cache",
        ".pytest_cache",
        ".rumdl_cache",
    }
)


def frontmatter_keys(md: str) -> list[str]:
    """frontmatter 块的顶层键；没有 frontmatter 时返回空表。

    只认顶格键——折叠块（如 `description: >`）里的缩进行不算键。
    """
    match = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---", md, re.DOTALL)
    if not match:
        return []
    return re.findall(r"^([A-Za-z][A-Za-z0-9_-]*):", match.group(1), re.MULTILINE)


def config_path() -> Path:
    """本包唯一配置：`<skill>/assets/<DEFAULT_CONFIG_NAME>`。"""
    return assets_dir() / DEFAULT_CONFIG_NAME


def _int_pair(value: object) -> tuple[int, int] | None:
    """`[下限, 上限]` 形态 -> `(lo, hi)`；不合形态返回 `None`。

    凡要拿区间去和正文做子串比对的地方都得先过这一关：倒置的 `5–3` 会是词汇量
    区间 `25–35` 的子串，直接比对会假报通过。返回元组而非布尔，是因为调用方
    还要拼 `f"{lo}–{hi}"`，而类型检查器不会因为一个 `-> bool` 的判断函数把
    `object` 窄化。取值合法性由解析层与 schema 另各管一遍，这里只管形态。
    """
    if not isinstance(value, list) or len(value) != 2:
        return None
    low, high = value
    if not (isinstance(low, int) and isinstance(high, int)):
        return None
    return (low, high) if 1 <= low <= high else None


def _is_hint_range(value: object) -> bool:
    """`hint_words_range` 形态判定：两元素整数数组，且 1 ≤ 下限 ≤ 上限。

    审计直读原始 JSON（不经过解析层的 `Constraint`），故自带一层形态校验；
    非法值不给 `need()` 喂 —— 倒置的 `5–3` 会因是词汇量区间 `25–35` 的子串
    而假报通过。
    """
    return _int_pair(value) is not None


def _read(path: Path, what: str) -> tuple[str, str]:
    """读文本；失败时返回 `("", 原因)`，由调用方折成一条 `✗`。

    审计器不抛栈 —— 「这个文件读不了」本身就是要报出来的一条发现。失败必须
    立即返回：空串参与后续逐条比对会连带出一串假发现。

    返回 `str` 而不是 `str | None` 是刻意的：类型检查器推不出「`err` 非空 ⇒
    文本为 None」，写成可选类型会让下游十几个调用点集体报 `str | None` 不接受。
    代价是失败时文本为空串 —— **调用方必须先看 `err`**。
    """
    try:
        return read_text_or_error(path, what), ""
    except ConfigError as exc:
        return "", str(exc)


def audit_identity(cfg: dict, md: str) -> list[str]:
    """包身份校验：一个配置、文件名正确、SKILL.md 与 meta 的名称一致。

    `md` 是 `main()` 读好的正文。正文读不了时 `main()` 就收尾了，所以这里能假定它
    是有效文本；也因此这一段不再自己去读 —— 各段各读一遍，同一个读失败会被报两次。
    """
    fails: list[str] = []
    found = sorted(p.name for p in assets_dir().glob("*-corner-config.json"))
    if found != [DEFAULT_CONFIG_NAME]:
        fails.append(
            f"[{SKILL_NAME}] assets/ 应恰好包含 {DEFAULT_CONFIG_NAME}，"
            f"实际: {found or '（无）'}"
        )
        if DEFAULT_CONFIG_NAME not in found:
            return fails  # 缺本包配置，后续检查无意义

    m = re.search(r"^name:\s*(\S+)", md, re.MULTILINE)
    fm_name = m.group(1) if m else "<none>"
    if fm_name != SKILL_NAME:
        fails.append(
            f"[{SKILL_NAME}] {SKILL_MD_NAME} frontmatter "
            f"name={fm_name!r} != {SKILL_NAME!r}"
        )
    meta_name = cfg["meta"]["skill_name"]
    if meta_name != SKILL_NAME:
        fails.append(f"[{SKILL_NAME}] meta.skill_name={meta_name!r} != {SKILL_NAME!r}")

    extra = [k for k in frontmatter_keys(md) if k not in FRONTMATTER_KEYS]
    if extra:
        allowed = " / ".join(FRONTMATTER_KEYS)
        fails.append(
            f"[{SKILL_NAME}] {SKILL_MD_NAME} frontmatter 多出键 {', '.join(extra)}"
            f"（只允许 {allowed}）；版本号请只留在 meta.version"
        )
    return fails


def _remote_schema_ref(cfg: dict) -> str | None:
    """`$schema` 指向远端 URL 时返回该 URL，否则 `None`（含缺失与本地相对路径）。

    判定只此一处：`audit_schema()` 用它决定跳不跳，`main()` 用它决定打不打那条 `○`。
    """
    ref = cfg.get("$schema")
    return ref if isinstance(ref, str) and "://" in ref else None


def audit_schema(cfg: dict) -> list[str]:
    """编辑器 schema：`$schema` 指向包内真实存在的 JSON Schema，
    且配置满足其 `required`。

    只做「引用可解析 + 顶层必填键齐备」这一层轻量校验（脚本仅依赖标准库，不引入
    JSON Schema 校验器）；取值域的完整校验交给编辑器的 schema 支持。远端 URL 本包
    不校验，由 `main()` 打一条 `○` 说明 —— 静默 `return []` 会让人把「跳过」读成
    「校验过」。
    """
    tag = f"[{SKILL_NAME}/{LANG}]"
    ref = cfg.get("$schema")
    if not ref:
        return [f"{tag} 配置缺少 $schema，编辑器无法补全 / 校验"]
    if _remote_schema_ref(cfg):
        return []
    target = (config_path().parent / ref).resolve()
    if not target.is_file():
        return [f"{tag} $schema 指向的文件不存在: {ref!r}"]
    text, err = _read(target, "$schema 目标")
    if err:
        return [f"{tag} {err}"]
    try:
        sch = json.loads(text)
    except json.JSONDecodeError as exc:
        return [f"{tag} $schema 目标不是合法 JSON: {ref!r}（{exc.msg}）"]
    if not isinstance(sch, dict) or not sch.get("title"):
        return [f"{tag} $schema 目标缺少 title: {ref!r}"]
    missing = [k for k in sch.get("required", []) if k not in cfg]
    if missing:
        return [f"{tag} 配置缺少 schema 要求的顶层键: {', '.join(missing)}"]
    return []


def audit_field_visit(cfg: dict, md: str) -> list[str]:
    """场景维度 + 实地场景参数：正文必须兑现配置里的每一个取值。

    配置没有 `scenarios` / `field_visit`（未启用该功能）时整段跳过 ——
    引擎三件套跨语言包字节相同，不能假定别包也有这份数据。
    """
    tag = f"[{SKILL_NAME}/{LANG}]"
    fails: list[str] = []

    scenarios = cfg.get("scenarios") or []
    for s in scenarios:
        label = str(s.get("label") or "")
        if label and label not in md:
            fails.append(
                f"{tag} scenarios[{s.get('id')}] 的文案 {label!r} 未出现在 {SKILL_MD_NAME}"
            )

    fv = cfg.get("field_visit") or {}
    if not fv:
        if scenarios:
            fails.append(
                f"{tag} 配置了 scenarios 但缺 field_visit（实地场景无环节分配）"
            )
        return fails

    known = {str(s.get("id")) for s in scenarios}
    stray = [s for s in (fv.get("applies_to") or []) if str(s) not in known]
    if stray:
        fails.append(f"{tag} field_visit.applies_to 引用未声明的场景: {stray}")

    slots = fv.get("time_allocation") or []
    want_minutes = cfg["constraints"]["duration_minutes"]
    minutes = sum(int(t["minutes"]) for t in slots)
    if minutes != want_minutes:
        fails.append(
            f"{tag} field_visit.time_allocation 分钟合计 {minutes} != {want_minutes}"
        )
    pct = sum(float(t["pct"]) for t in slots)
    if abs(pct - 1.0) > 0.02:
        fails.append(f"{tag} field_visit.time_allocation pct 合计 {pct:.3f} 偏离 1.0")
    for slot in slots:
        pct_txt = f"{float(slot['pct']) * 100:.1f}%"
        stem = str(slot["label"]).split("（")[0]
        row = re.search(
            rf"^\|\s*{re.escape(stem)}[^|]*\|\s*{re.escape(pct_txt)}\s*\|\s*"
            rf"{int(slot['minutes'])}\s*\|",
            md,
            re.MULTILINE,
        )
        if not row:
            fails.append(
                f"{tag} 实地场景环节表缺行或数值不符: "
                f"{stem} / {pct_txt} / {slot['minutes']} min"
            )

    stations = fv.get("stations")
    if stations is not None and f"{stations} 站" not in md:
        fails.append(
            f"{tag} field_visit.stations={stations} 未以「{stations} 站」出现在 "
            f"{SKILL_MD_NAME}"
        )
    per = fv.get("minutes_per_station")
    if per is not None and f"{per} 分钟" not in md:
        fails.append(
            f"{tag} field_visit.minutes_per_station={per} 未以「{per} 分钟」出现在 "
            f"{SKILL_MD_NAME}"
        )
    rng = _int_pair(fv.get("questions_per_station"))
    if rng is not None:
        if f"{rng[0]}–{rng[1]}" not in md:
            fails.append(
                f"{tag} field_visit.questions_per_station={rng[0]}–{rng[1]} 未出现在 "
                f"{SKILL_MD_NAME}"
            )
    else:
        fails.append(
            f"{tag} field_visit.questions_per_station 应为 [下限, 上限]，"
            f"实际 {fv.get('questions_per_station')!r}"
        )

    rhythm = fv.get("station_rhythm") or []
    if rhythm:
        want = " / ".join(f"{r['label']} {int(r['minutes'])} 分钟" for r in rhythm)
        if want not in md:
            fails.append(f"{tag} 站点节奏与配置不一致；正文应含 {want!r}")
    return fails


def audit_venues(cfg: dict, md: str) -> list[str]:
    """城市 / 场馆两级：正文必须写明题库命名规则。

    规则只有一句，但它一旦从正文消失，宿主就会自己发明文件名 —— 按需生成的
    题库从此不可复用，同一场馆每用一次多一份。故把规则文字当契约来比。
    """
    tag = f"[{SKILL_NAME}/{LANG}]"
    fails: list[str] = []
    if not (cfg.get("venues") or []):
        return fails
    if not (cfg.get("cities") or []):
        fails.append(f"{tag} 配了 venues 却缺 cities")
    if "assets/questions/<场地>-<城市>-<场馆>.json" not in md:
        fails.append(
            f'{tag} 正文缺题库命名规则 "assets/questions/<场地>-<城市>-<场馆>.json"'
        )
    return fails


def audit_memory(cfg: dict, md: str) -> list[str]:
    """运行期产物（记忆 + 简报）落包外：正文写明落点，包内不许出现它们。

    记忆只是「上次选了哪个城市 / 哪个馆 / 哪个水平」，简报只是这一次的参数清单，
    都属于运行产物。写进 `assets/` 后，整包同步到宿主技能目录时会被当资产带走；
    两头都拦：正文缺说明、包内多出这些文件，都算违约。

    简报也在这里：`export_brief()` 原先把文件写进 `cwd`，而正文让你「在技能包
    根目录执行」—— 默认路径正好落在包内。
    """
    tag = f"[{SKILL_NAME}/{LANG}]"
    fails: list[str] = []
    if cfg.get("venues"):
        name = f"{SKILL_NAME}-memory.json"
        if name not in md:
            fails.append(f'{tag} 正文缺记忆文件名 "{name}"（上次选择的落点）')
        if "CORNER_STATE_DIR" not in md:
            fails.append(f"{tag} 正文缺 CORNER_STATE_DIR（记忆目录改道用的环境变量）")
    patterns = ("*-location.json", "*-memory.json", "*-brief.md")
    stray = sorted(
        p.name
        for pattern in patterns
        for p in assets_dir().glob(pattern)
        if p.is_file()
    )
    if stray:
        fails.append(f"{tag} 包内出现运行期文件 {stray}；记忆与简报都应落在包外")
    # 产出 md 是同一个问题的另一面：它按 `style.output_path_template` 写
    # `docs/<lang>-<topic>.md`，在包根执行就正好落进包。包会被整包同步到宿主技能
    # 目录，塞进去的主持脚本会被当资产带走 —— 记忆有护栏，它原先没有。
    produced = sorted(
        p.relative_to(skill_root()).as_posix()
        for p in (skill_root() / "docs").glob(f"{LANG}-*.md")
        if p.is_file()
    )
    if produced:
        fails.append(
            f"{tag} 包内出现主持脚本 {produced}；产出 md 应写进文档仓库"
            "（模板路径相对文档仓库根，不是技能包根）"
        )
    return fails


def audit_reference_refs(cfg: dict, docs: dict[str, str]) -> list[str]:
    """`SKILL.md` + `references/*.md` ↔ 配置：题号、语义键、场馆清单。

    正文原先无人看守：上一轮「六问变八问」之后，题号在 `corner-architecture.md`
    里整体过期、场馆名还停在改名之前，而所有闸门照样是绿的。三条便宜但有效的
    规则：

    - 出现的 `Qn` 必须是 `question_plan` 里真有的题号（`Q1#2` 归到 `Q1`）；
    - `submit("X")` 的 X 必须是语义键或存在的题号 —— 题号会随加题顺延，键不会；
    - `field-visit.md` 必须列全配置里的每个场馆 —— 它是场馆清单的落点，加了一个
      馆而正文没加，宿主就会对着缺失的清单自造路线。
    """
    tag = f"[{SKILL_NAME}/{LANG}]"
    fails: list[str] = []
    plan = cfg.get("question_plan") or []
    ids = sorted(str(q.get("id")) for q in plan)
    keys = sorted(str(q.get("key")) for q in plan if q.get("key"))
    known = [str(v.get("label") or "") for v in (cfg.get("venues") or [])]
    for name, text in sorted(docs.items()):
        where = name if name == SKILL_MD_NAME else f"references/{name}"
        body = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
        found = sorted(set(re.findall(r"\bQ(\d+)\b", body)), key=int)
        stale = [m for m in found if f"Q{m}" not in ids]
        fails.extend(
            f"{tag} {where} 引用了不存在的题号 Q{m}；"
            f"现有 {ids}。题号会随加题顺延，正文请改用语义键。"
            for m in stale
        )
        bad = [
            r
            for r in sorted(set(SUBMIT_REF.findall(body)))
            if r not in keys and r not in ids
        ]
        fails.extend(
            f"{tag} {where} 里 submit({r!r}) 既不是语义键也不是题号；可用键 {keys}"
            for r in bad
        )
        if name == "field-visit.md" and known:
            missing = [label for label in known if label not in body]
            if missing:
                fails.append(
                    f"{tag} references/{name} 缺场馆 {missing}；"
                    "配置加馆后这张清单也要跟着加"
                )
    return fails


def audit_grammar_hints(cfg: dict, md: str) -> list[str]:
    """场地推荐语法点：正文必须有按场地分行的表，行内逐条兑现配置的 short。

    推荐只是排序提示，拼错不会让任何脚本报错 —— 只会让「★ 推荐」静默
    消失。故在此把「配置里的 short」与「正文表格同一行的文字」对上：写漏一个
    标签、漏掉一个场地，都在这里变红。

    配置没有 `scenarios` 或推荐全空（未启用该功能）时整段跳过 —— 引擎三件套
    跨语言包字节相同，不能假定别包也有这份数据。
    """
    tag = f"[{SKILL_NAME}/{LANG}]"
    fails: list[str] = []
    scenarios = cfg.get("scenarios") or []
    if not any(s.get("recommended_grammar") for s in scenarios):
        return fails
    for s in scenarios:
        label = str(s.get("label") or "")
        hints = s.get("recommended_grammar") or []
        if len(hints) < 2:
            fails.append(
                f"{tag} scenarios[{s.get('id')}].recommended_grammar 少于 2 条"
            )
            continue
        row = re.search(rf"^\|\s*{re.escape(label)}\s*\|([^\n]*)$", md, re.MULTILINE)
        if not row:
            fails.append(f"{tag} 「按场地推荐语法点」表缺 {label} 行")
            continue
        # 只比第二列（推荐点列）：说明列里往往也复述这些短标签，
        # 整行搜索会让「第一列被改成别的词」照样通过。
        cells = row.group(0).split("|")
        line = cells[2] if len(cells) > 2 else row.group(1)
        for h in hints:
            short = str(h.get("short") or "")
            if not short:
                fails.append(
                    f"{tag} scenarios[{s.get('id')}] 推荐项 {h.get('id')} 缺 short"
                )
            elif short not in line:
                fails.append(f"{tag} {label} 行缺推荐标签 {short!r}")
    return fails


def audit_scenario_topics(cfg: dict, md: str) -> list[str]:
    """场地默认话题：正文的「默认话题」表必须逐行兑现配置。

    派生值不是用户的选择，配置改了而正文没改，主持词就会照着旧话题展开 ——
    没有任何脚本会因此报错，属于必须靠比对拦住的静默漂移。
    表块按「表头含『默认话题』」定位，逐行读到非表格行为止。
    配置没有场地声明 `topics` 时整段跳过。
    """
    tag = f"[{SKILL_NAME}/{LANG}]"
    fails: list[str] = []
    pool = {
        str(o.get("id")): str(o.get("label")) for o in (cfg.get("topic_pool") or [])
    }
    expects: dict[str, list[str]] = {}
    for s in cfg.get("scenarios") or []:
        ids = [str(x) for x in (s.get("topics") or [])]
        if not ids:
            continue
        expects[str(s.get("label") or "")] = [pool.get(i, i) for i in ids]
    if not expects:
        return fails

    lines = md.splitlines()
    start = None
    for i, ln in enumerate(lines):
        if ln.startswith("|") and "默认话题" in ln:
            start = i + 2  # 跳过表头与分隔行
            break
    if start is None:
        fails.append(f"{tag} 正文缺「默认话题」表（表头需含『默认话题』）")
        return fails

    rows: dict[str, str] = {}
    for ln in lines[start:]:
        if not ln.startswith("|"):
            break
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) >= 2:
            rows[cells[0]] = cells[1]
    if len(rows) != len(expects):
        fails.append(
            f"{tag} 「默认话题」表 {len(rows)} 行，配置声明 {len(expects)} 个场地"
        )
    for label, topics in expects.items():
        if label not in rows:
            fails.append(f"{tag} 「默认话题」表缺 {label} 行")
            continue
        # 按分隔符切开再比整词：说明列与话题列都是自然语言，`Lecture` 是
        # `Lecture orale` 的子串，整串包含判断会把改名照样放过。
        cell = re.split(r"[·/、,]", rows[label])
        tokens = [x.strip() for x in cell if x.strip()]
        fails.extend(
            f"{tag} {label} 行缺默认话题 {topic!r}"
            for topic in topics
            if topic not in tokens
        )
    fails.extend(
        f"{tag} 「默认话题」表多出 {label} 行（未声明 topics）"
        for label in rows
        if label not in expects
    )
    return fails


def audit(cfg: dict, md: str) -> list[str]:
    """本包「SKILL.md ↔ 配置」逐项比对；`md` 由 `main()` 读好传进来。"""
    tag = f"[{SKILL_NAME}/{LANG}]"
    fails: list[str] = []

    def need(token: str, what: str) -> None:
        if token not in md:
            fails.append(f"{tag} {what}: 配置值 {token!r} 未出现在 {SKILL_MD_NAME}")

    # 1) 版本号：唯一真源是配置 meta.version（frontmatter 已不再写一份），
    #    没有第二处可对照，就自证形态。
    ver = str(cfg["meta"]["version"])
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        fails.append(f"{tag} meta.version={ver!r} 不是 X.Y.Z 形态")

    # 2) meta
    need(cfg["meta"]["brief_filename"], "meta.brief_filename")

    # 3) constraints
    c = cfg["constraints"]
    need(str(c["max_participants"]), "constraints.max_participants")
    need(str(c["duration_minutes"]), "constraints.duration_minutes")
    need(f"（{c['ask_options_per_question']}）", "constraints.ask_options_per_question")
    hint = c.get("hint_words_range")
    if _is_hint_range(hint):
        need(f"{hint[0]}–{hint[1]}", "constraints.hint_words_range")
    else:
        fails.append(
            f"{tag} constraints.hint_words_range 应为 [下限, 上限]"
            f"（1 ≤ 下限 ≤ 上限），实际 {hint!r}"
        )

    # 4) time_allocation：分钟 + 占比都必须在表里出现，且自身守恒
    minutes_sum = sum(s["minutes"] for s in cfg["time_allocation"])
    pct_sum = sum(s["pct"] for s in cfg["time_allocation"])
    if minutes_sum != c["duration_minutes"]:
        want = c["duration_minutes"]
        fails.append(
            f"{tag} time_allocation 分钟合计 {minutes_sum} != duration_minutes {want}"
        )
    if abs(pct_sum - 1.0) > 0.02:
        fails.append(f"{tag} time_allocation pct 合计 {pct_sum:.3f} 偏离 1.0")
    for slot in cfg["time_allocation"]:
        pct_txt = f"{slot['pct'] * 100:.1f}%"
        stem = slot["label"].split("（")[0]  # 「讨论（含 30 题 · 3 部分）」→「讨论」
        row = re.search(
            rf"^\|\s*{re.escape(stem)}[^|]*\|\s*{re.escape(pct_txt)}\s*\|\s*{slot['minutes']}\s*\|",
            md,
            re.MULTILINE,
        )
        if not row:
            fails.append(
                f"{tag} 「环节时间分配与规模备注」缺行或数值不符: "
                f"{stem} / {pct_txt} / {slot['minutes']} min"
            )

    # 5) style
    st = cfg["style"]
    need(st["output_path_template"], "style.output_path_template")
    for g in st["pos_groups"]:
        need(g, "style.pos_groups")
    for v in st["phase_labels"].values():
        need(v, "style.phase_labels")

    # 6) vocab_targets
    for lv, (lo, hi) in cfg["vocab_targets"].items():
        if f"{lo}–{hi}" not in md:
            fails.append(
                f"{tag} vocab_targets[{lv}] = {lo}–{hi} 未出现在 {SKILL_MD_NAME}"
            )

    # 7) exam：等级标签
    for lv in cfg["exam"]["levels"]:
        need(f"({lv})", "exam.levels")

    # 8) question_plan：ask=false 的题不得被描述为「询问」
    for q in cfg["question_plan"]:
        row = re.search(rf"^\|\s*{q['id']}\s*\|([^\n]*)$", md, re.MULTILINE)
        if not row:
            fails.append(f"{tag} 「交互契约」表缺 {q['id']} 行")
            continue
        line = row.group(1)
        if q["ask"] is False and "不询问" not in line:
            fails.append(f"{tag} {q['id']} ask=false，但「交互契约」表未标注「不询问」")
        if q["ask"] is True and "不询问" in line:
            fails.append(f"{tag} {q['id']} ask=true，但「交互契约」表标注了「不询问」")

    # 9) 话题机制：题库 + 随机 + 自定义
    pool = cfg.get("topic_pool", [])
    if not pool:
        fails.append(f"{tag} topic_pool 为空，话题题无题可选")
    else:
        if "topic_pool" not in md:
            fails.append(f"{tag} 配置了 topic_pool，但 {SKILL_MD_NAME} 未提及该键")
        if "题库" not in md:
            fails.append(
                f"{tag} 配置了 topic_pool，但 {SKILL_MD_NAME} 未出现「题库」说明"
            )
    label = cfg["style"]["i18n"].get("topic_random_label", "随机")
    rand_qs = [q["id"] for q in cfg["question_plan"] if q.get("allow_random")]
    if rand_qs and label not in md:
        fails.extend(
            f"{tag} {qid} 开启 allow_random，但 {SKILL_MD_NAME} 未出现"
            f"随机项文案 {label!r}"
            for qid in rand_qs
        )
    # 反方向同样要拦：文档写着「🎲 随机选一个」而配置里没有任何一题开 allow_random
    # 时，选项里根本没有这个哨兵 —— 照文档操作会拿到一个不存在的选项（fr 包此前
    # 丢掉 allow_random 却没报错，就是只查了单向）。
    if not rand_qs and (label in md or RANDOM_SENTINEL in md):
        fails.append(
            f"{tag} {SKILL_MD_NAME} 描述了随机项 {label!r}，但 question_plan 没有"
            "任何一题开启 allow_random：选项里不会出现哨兵，文档与配置对不上"
        )
    if "自定义" not in md:
        fails.extend(
            f"{tag} {q['id']} 开启 allow_custom，"
            f"但 {SKILL_MD_NAME} 未出现「自定义」说明"
            for q in cfg["question_plan"]
            if q.get("allow_custom")
        )

    # 10) 内容纯度：包内不得引用其它语言的配置文件名
    aliens: list[tuple[str, str]] = []
    root = skill_root()
    for f in sorted(root.rglob("*")):
        if not f.is_file() or f.suffix not in {".md", ".py", ".json"}:
            continue
        rel = f.relative_to(root)
        if any(part in PURITY_SKIP_DIRS for part in rel.parts):
            continue
        text, err = _read(f, "包内文件")
        if err:
            fails.append(f"{tag} {err}")
            continue
        aliens.extend(
            (rel.as_posix(), name)
            for name in sorted(set(re.findall(r"[\w-]+-corner-config\.json", text)))
            if name != DEFAULT_CONFIG_NAME
        )
    for rel, name in aliens:
        fails.append(f"{tag} {rel} 引用了其它语言的配置 {name!r}")

    fails.extend(audit_field_visit(cfg, md))
    fails.extend(audit_grammar_hints(cfg, md))
    fails.extend(audit_venues(cfg, md))
    fails.extend(audit_memory(cfg, md))
    fails.extend(audit_scenario_topics(cfg, md))
    return fails


def audit_banks(cfg: dict) -> list[str]:
    """题库段：`assets/questions/*.json` 逐份过 `corner_bank.validate_bank`。

    题库是问题的唯一真源 —— 它坏了，产出的 md 必然跟着坏，所以并入同一道闸门。
    包里还没有题库（新包）不算失败；有就必须全部通过。
    话题池取值直接拿本段手上的裸配置 dict 比对，不额外加载 `SkillConfig`。
    """
    try:
        from corner_bank import bank_paths, validate_bank
    except ImportError as exc:  # 题库模块缺失属于自检跑不下去，这里折成 finding 更直白
        return [f"[{SKILL_NAME}/{LANG}] 题库校验不可用: {exc}"]
    fails: list[str] = []
    for p in bank_paths():
        fails.extend(validate_bank(p, cfg))
    return fails


def _report(
    fails: list[str], notes: list[str] | None = None, *, code: int | None = None
) -> int:
    """统一收尾：逐条打 `✗`，再逐条打 `○` 说明；返回退出码。

    `✗` 是发现的不一致，决定退出码；`○` 是「这一段没验」的告知，不影响退出码 ——
    两种行必须看得出区别，否则「跳过」会被读成「通过」。
    `code=None` 时按「有 fails 即 1」推；`2` 留给「自检自身跑不下去」，那一档
    连表头也换掉，免得被读成「只是有 1 处不一致」。
    """
    if code is None:
        code = 1 if fails else 0
    if code == 2:
        head = "自检无法完成"
    elif fails:
        head = f"{len(fails)} 处不一致"
    else:
        head = "OK"
    print(f"{SKILL_NAME} ({LANG}): {head}")
    for line in fails:
        print("  ✗", line)
    for line in notes or []:
        print("  ○", line)
    return code


def main() -> int:
    """五段闸门：schema（引用 + 必填顶层键）→ 身份 → 文档 ↔ 配置 / 内容纯度 →
    引用（题号 / `submit()` / 场馆清单）→ 题库。

    **五段全部跑完再收尾**，一次报全所有不一致（某段失败不截断后续段）—— 否则使用者
    要经历「改一处 → 重跑 → 又冒出一类新问题」。退出码见模块 docstring：
    `1` 是包内容的 finding，`2` 是自检自己跑不下去。
    """
    # 以下五处都是「自检自身跑不下去」（退出码 2），不是包内容的 finding（1）：
    # 配置与正文是各段的公共输入，读不到就无从审起。
    try:
        cfg_path = config_path()
    except ConfigError as exc:
        return _report([str(exc)], code=2)
    if not cfg_path.is_file():
        return _report([f"缺少 {cfg_path.as_posix()}"], code=2)
    try:
        cfg = json.loads(read_text_or_error(cfg_path, "配置文件"))
    except ConfigError as exc:
        return _report([str(exc)], code=2)
    except json.JSONDecodeError as exc:
        return _report([f"配置不是合法 JSON（{exc.msg}）"], code=2)
    if not isinstance(cfg, dict):
        return _report(
            [f"配置顶层必须是 JSON 对象，实际为 {type(cfg).__name__}"], code=2
        )
    md, err = _read(skill_root() / SKILL_MD_NAME, "技能包正文")
    if err:
        return _report([f"[{SKILL_NAME}] {err}"], code=2)
    fails: list[str] = []
    refs: dict[str, str] = {}
    for path in sorted((skill_root() / "references").glob("*.md")):
        text, ref_err = _read(path, "参考文档")
        if ref_err:
            fails.append(f"[{SKILL_NAME}] {ref_err}")
        else:
            refs[path.name] = text
    fails.extend(audit_schema(cfg))
    fails.extend(audit_identity(cfg, md))
    fails.extend(audit(cfg, md))
    # `SKILL.md` 一并送去：它也要守「题号存在」「submit 引用合法」两条，
    # 而它原先只有逐项取值比对，没有引用检查。
    fails.extend(audit_reference_refs(cfg, {SKILL_MD_NAME: md, **refs}))
    fails.extend(audit_banks(cfg))
    notes: list[str] = []
    remote = _remote_schema_ref(cfg)
    if remote:
        notes.append(
            f"[{SKILL_NAME}/{LANG}] 未校验 schema 引用：$schema 指向远端 {remote}，"
            "本包只校验包内相对引用"
        )
    return _report(fails, notes)


if __name__ == "__main__":
    sys.exit(main())
