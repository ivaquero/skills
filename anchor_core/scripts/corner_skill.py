"""skill 主体：intake 状态机 + 简报导出（不调用任何 LLM）。

语言身份（技能包名 / 语言键 / 默认配置名）全部由 `corner_config` 里的常量决定，
本模块不做任何语言分派，也不会去探测别的语言配置。

退出码（`python scripts/corner_skill.py [selftest]`）：
`0` 干净（演示跑完 / 自检全过）；`1` 自检报出不一致；`2` 用法错（只认 `selftest`）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from corner_config import (
    DEFAULT_CONFIG_NAME,
    RANDOM_SENTINEL,
    SKILL_NAME,
    STATE_DIR_ENV,
    ConfigError,
    Place,
    QuestionSpec,
    SkillConfig,
    SkillMemory,
    assets_dir,
    load_config,
    load_memory,
    memory_path,
    remember_answers,
    remember_location,
    save_memory,
    skill_root,
)

__all__ = ["SkillSession", "init_skill"]

# submit 的合法来源：用户点选 / 用户消息里已给出。刻意不含「recommended」——
# 置顶的「★ 推荐」只改选项顺序与描述，永远不写 state。
SUBMIT_ORIGINS = frozenset({"user", "message"})

# 可以记「上次选了什么」的选项题：每周重复、与场地无关、选项是静态列表。
# 语法点已有「★ 推荐」占着置顶位，话题在 state 里存的是标签而不是 id —— 都不在这里。
ANSWER_MEMORY_SOURCES = frozenset({"participant_levels", "scales"})

# ─────────────────────────── Skill 主体 ───────────────────────────


@dataclass
class SkillSession:
    """skill 主体运行时实例：持有配置 + 交互状态。"""

    config: SkillConfig
    answers: dict = field(default_factory=dict)

    # ---------- intake 流程 ----------

    def ask_next(self, *, batch: bool = True) -> list[dict]:
        """返回这一轮的 AskUserQuestion 兼容负载；空列表表示 intake 完成。

        进入下一题前先落场地派生的默认话题（如「博物馆 → Lecture」）：写进 state
        后话题那一题就不再向用户提问，非圆桌场地的 intake 少问一题。
        对 ask=false 的节点（auto_recommend），自动填值并继续取下一题。

        `batch=True` 时一轮拼多题，上限是 `constraints.questions_max_per_call`
        （按子问题数算，不是按题数）。只拼**选项已定型**的题（见
        `SkillConfig.options_ready()`）：场馆要等城市、二级语法点要等一级、语法点
        要等场地（推荐顺序），提前渲染出来的都是一份会变的选项；这些题本轮跳过、
        等前置题落 state 后再单问。`batch=False` 退回一问一答（调试用）。
        """
        self.config.derive_scenario_answers(self.answers)
        budget = 1 if not batch else self.config.constraints.questions_max_per_call
        payload: list[dict] = []
        taken: set[str] = set()
        while len(payload) < budget:
            nxt = self.config.next_question(self.answers, skip=taken)
            if nxt is None:
                break
            # 自动产出节点：以 `ask is False` 触发（与 next_question 同一判据，
            # 不依赖 mode），由 auto_recommend_choices 依据 source 填值，不向用户提问。
            if nxt.ask is False:
                self.answers[nxt.key] = self.config.auto_recommend_choices(
                    nxt, self.answers
                )
                continue
            if not self.config.options_ready(nxt, self.answers):
                # 本轮不问，但也不该卡住后面独立的题：记进 skip 继续往下找。
                taken.add(nxt.key)
                continue
            group = self.config.payload_for(nxt, self.answers)
            # 单题自己就超预算的情况由 build_ask_payload 报错；这里只保证
            # 「已经拼了一题」时不再叠加超限的组 —— 否则尾部选项不可达。
            if payload and len(payload) + len(group) > budget:
                # 这一题的组数放不进本轮：留给下一轮，不截断尾部选项。
                taken.add(nxt.key)
                continue
            payload.extend(group)
            taken.add(nxt.key)
        return payload

    def submit(
        self,
        question_ref: str,
        choices: list[str],
        *,
        origin: str = "user",
        replace: bool = False,
    ) -> None:
        """回填用户选择。

        `question_ref` 可以是**语义键**（`scenario` / `topics`），也可以是题号
        （`Q1` 或分组的 `Q1#2`），两者等价、统一归并到父 key。文档里一律写语义键：
        题号是展示层编号，加一道题就整体顺延，语义键不会。

        跨分组累计校验：超长题目（如话题题拆 3 组）若仅校验单组，单组选满 + 后续组
        再选会累计越过 max_choices。本方法按「existing + choices」合并去重后校验
        投影长度，任一组合越界立刻拒绝。

        `replace=True` 表示「换掉已有答案」而不是追加：用于改掉场地派生的默认话题
        （默认话题先落 state，用户要换就得覆盖，追加会变成两个话题）。
        """
        if origin not in SUBMIT_ORIGINS:
            raise ConfigError(
                f"submit 的 origin={origin!r} 不受支持；只接受 "
                f"{sorted(SUBMIT_ORIGINS)}。「★ 推荐」只是选项排序提示，"
                "不是用户的选择，不能作为答案来源。"
            )
        parent = question_ref.split("#", 1)[0] if "#" in question_ref else question_ref
        spec = next((q for q in self.config.question_plan if q.id == parent), None)
        if spec is None:
            spec = next((q for q in self.config.question_plan if q.key == parent), None)
        if spec is None:
            raise ConfigError(
                f"未知的题目 {question_ref!r}；可用语义键 "
                f"{sorted(q.key for q in self.config.question_plan)}，或题号 Q1…Qn"
            )
        # 问不问：场地已经明确不需要的题（圆桌收到城市 / 场馆）直接拒 —— 否则那
        # 两个值会一路走到简报，拼出 `table-paris-louvre.json` 这种不存在的题库名。
        # 清空（choices 为空）照常放行：换场地后要能把残留答案撤掉。
        if choices and self.config.ask_if_contradicted(spec, self.answers):
            raise ConfigError(
                f"[{spec.key} {spec.id}] {spec.title}：当前场地不适用这道题"
                "（ask_if 未命中），已拒绝写入；换成博物馆类场地再答。"
            )
        # 不接受配置里没有的选项：非法 id 会一路静默退化（level 变 mixed、
        # 场地回落圆桌），简报上看不出「没问」与「选了默认项」的区别。自填题
        # 不能整段放行 —— 只放自由文本，别题的 id 与随机哨兵仍要拦。
        self.config.check_choices(spec, choices, self.answers)
        existing = [] if replace else self.answers.get(spec.key, [])
        projected = list(dict.fromkeys(list(existing) + list(choices)))
        if spec.max_choices and len(projected) > spec.max_choices:
            raise ConfigError(
                f"{spec.title} 累计上限 {spec.max_choices} 个"
                f"（含已有 {len(existing)} 个 + 本次 {len(choices)} 个"
                f"去重后 {len(projected)} 个）；请减少本次选择。"
            )
        # 支持「随机选一个」的题目：哨兵 -> 题库随机话题，id -> 可读标签。
        # 反方向也要管住：没开 allow_random 的题收到哨兵说明抄错了字段，
        # 原样落库会在简报里写出 `__random__` 这个并不存在的话题。
        if spec.allow_random:
            projected = self.config.expand_choices(projected)
        elif RANDOM_SENTINEL in projected:
            raise ConfigError(
                f"[{spec.key} {spec.id}] {spec.title}：收到随机哨兵 "
                f"{RANDOM_SENTINEL!r}，但本题未开启 allow_random。"
            )
        self.answers[spec.key] = projected
        self._remember_choice(spec)

    # ---------- 运行期记忆（地点 + 常用选项） ----------

    def _scalar(self, key: str | None) -> str | None:
        """取某题的单项答案；未答、或该题不是单选时返回 None。"""
        if not key:
            return None
        values = self.answers.get(key) or []
        return str(values[0]) if values else None

    def _remember_choice(self, spec: QuestionSpec) -> None:
        """把这次提交写进运行期记忆：地点两级 + `level` / `scale` 这类静态选项题。

        记为运行产物：写盘失败只当没记，绝不打断 intake —— 记忆是加速器，
        不是流程的一环；用户把记忆目录删了、设成只读，流程也照常走完。

        两种口径：城市 / 场馆绑定场地 —— 不知道属于哪类场地就不写，否则「上次在
        博物馆选巴黎、这次圆桌也置顶巴黎」会替用户记下一个他没选过的值；水平与
        规模是人群属性，写进「与场地无关」那一桶 —— 同一批人换到圆桌还是同一批人。
        """
        if spec.source not in {"cities", "venues"} | ANSWER_MEMORY_SOURCES:
            return
        memory = load_memory()
        if spec.source in {"cities", "venues"}:
            scenario = self._scalar(self.config.key_of_source("scenarios"))
            if not scenario:
                return
            chosen = self._scalar(spec.key)
            if not chosen:
                return
            if spec.source == "cities":
                memory = remember_location(
                    memory, scenario=scenario, city=self.config.place_of_city(chosen)
                )
            else:
                known = self.config.venue_by_id(chosen)
                city_key = self.config.key_of_source("cities")
                city_id = known.city if known else self._scalar(city_key)
                memory = remember_location(
                    memory,
                    scenario=scenario,
                    city=self.config.place_of_city(city_id) if city_id else None,
                    venue=self.config.place_of_venue(chosen),
                )
        else:
            memory = remember_answers(
                memory,
                scenario=None,
                key=spec.key,
                values=list(self.answers.get(spec.key) or []),
            )
        save_memory(memory)

    def is_intake_done(self) -> bool:
        return self.config.next_question(self.answers) is None

    # ---------- 导出简报（交给 skill 主体读取） ----------

    def preview_brief(self) -> str:
        """返回将写入简报的 Markdown 字符串（不落盘），供宿主检查。"""
        # 与 ask_next() 同样先派生默认值：宿主若在 submit("scenario") 后直接出简报，
        # 不补这一步会因话题题未答而抛「intake 未完成」。
        self.config.derive_scenario_answers(self.answers)
        return self.config.build_markdown_brief(self.answers)

    def export_brief(self, path: str | None = None) -> str:
        """把已收集参数整理为 Markdown 简报并落盘，返回文件路径。

        该文件交给 skill 主体读取并产出主持脚本，不依赖任何 LLM / openai ——
        「参数收集」与「内容生成」经此文件彻底解耦。

        `path=None` 时落盘到**记忆目录**（`$CORNER_STATE_DIR`，默认
        `~/.workbuddy/anchor-state/`）里的 `meta.brief_filename`。技能包会被整体
        同步到宿主的技能目录，包内只读 —— 写进 `cwd` 等于「在包根目录执行就写进包」，
        所以默认落点直接放包外；显式给包内路径会报错，不悄悄写进去。
        """
        if not self.is_intake_done():
            raise ConfigError(
                "intake 未完成，不能导出；先 ask_next()/submit() 收集全部答案。"
            )
        md = self.preview_brief()
        if path is None:
            brief_name = self.config.meta.get(
                "brief_filename",
                f"{self.config.meta.get('skill_name', 'corner')}-brief.md",
            )
            out_path = memory_path().parent / brief_name
        else:
            out_path = Path(path)
            if out_path.resolve().is_relative_to(skill_root().resolve()):
                raise ConfigError(
                    f"简报不能写进技能包（{out_path}）：包内只读，"
                    "整包会被同步到宿主的技能目录；换到包外路径，或直接省略 path。"
                )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md, encoding="utf-8")
        return str(out_path)


# ─────────────────────────── 便捷入口 ───────────────────────────


def init_skill(*, config_path: str | None = None) -> SkillSession:
    """初始化 skill 主体：加载本包配置 -> 构造会话。

    - `config_path=None`（默认）：读取本包资产目录下的 `DEFAULT_CONFIG_NAME`
      ——本包只服务一种语言，不接受语言参数，也不会去探测别的语言配置；
    - `config_path`：可选，显式指定配置文件路径（如测试或多套配置场景）。

    单一入口；不依赖任何 LLM，intake 完成后由 export_brief() 导出 Markdown 简报，
    交给 skill 主体读取并产出主持脚本。
    """
    return SkillSession(config=load_config(config_path))


# ─────────────────────── 自检工具（供 __main__ 使用） ───────────────────────


def _check(cond: object, message: str) -> None:
    """自检断言。不用 `assert` —— `python -O` 会把 `assert` 整条删掉，
    自检会照旧打印「全部通过 ✓」并退出 0，实际一条都没验。"""
    if not cond:
        print(f"  ✗ {message}")
        raise SystemExit(1)


if __name__ == "__main__":
    # 用法：
    #   python scripts/corner_skill.py            # 演示：初始化 -> intake -> 简报
    #   python scripts/corner_skill.py selftest   # 自检：auto_recommend 配对 + 公共 API
    import os
    import sys
    import tempfile

    argv = sys.argv[1:]
    if argv and argv[0] != "selftest":
        print(f"用法: python scripts/corner_skill.py [selftest]（收到: {argv[0]!r}）")
        raise SystemExit(2)
    # 直跑一律用临时记忆目录：演示与自检都是「模拟选中首选项」，写进真实记忆
    # 等于替用户记下了一个他从未选过的城市。只有库调用（init_skill + submit）
    # 才写真实位置 —— 那是真的有人做了选择。
    os.environ[STATE_DIR_ENV] = tempfile.mkdtemp(prefix="corner-state-")
    session = init_skill()

    def drive(s: SkillSession, *, verbose: bool = False) -> None:
        """模拟用户走完 intake：按 max_choices 限流，使累计不超限。

        自检与演示共用同一份循环 —— 两份写法会各自漂移（改了一处忘了另一处）。
        `verbose=True` 逐题打印取到的分组与选择（演示用）；自检只要最终答案。
        """
        while True:
            payload = s.ask_next()  # 一轮可能含多题，每题又有多个分组(chunk)
            if not payload:
                break
            groups: dict[str, list[dict]] = {}
            for chunk in payload:
                groups.setdefault(chunk["id"].split("#", 1)[0], []).append(chunk)
            for parent_id, chunks in groups.items():
                spec = next(q for q in s.config.question_plan if q.id == parent_id)
                budget = spec.max_choices or 1
                already = len(s.answers.get(spec.key, []))
                if verbose:
                    head = chunks[0]
                    print(f"· 提问 {head['id']} ({head['header']}): {head['question']}")
                for chunk in chunks:
                    chosen = [chunk["options"][0]["value"]]
                    if already >= budget:
                        if verbose:
                            print(
                                f"    · 分组 {chunk['id']} → 跳过（已达 "
                                f"{spec.key} 上限 {budget}）"
                            )
                        continue
                    if verbose:
                        print(f"    · 分组 {chunk['id']} → 模拟选择: {chosen}")
                    s.submit(chunk["id"], chosen)
                    already += 1

    def _qid(key: str) -> str:
        """按语义键取题号：自检不写死 Qn —— 加减问题后题号会整体顺延。"""
        return next(q.id for q in session.config.question_plan if q.key == key)

    # 自检模式：验证 auto_recommend + ask=false 配对 与 topic_options 公共 API
    if argv:
        import dataclasses as _dc

        print("=== auto_recommend 配对自检 ===")

        base_plan = session.config.question_plan

        # 1) topic 源（`topics`）→ auto_recommend
        plan_a = tuple(
            _dc.replace(q, ask=False, mode="auto_recommend") if q.key == "topics" else q
            for q in base_plan
        )
        s_a = SkillSession(_dc.replace(session.config, question_plan=plan_a))
        drive(s_a)
        _check(s_a.is_intake_done(), "intake 未完成")
        _check(s_a.answers.get("topics"), "auto_recommend 未自动填值 topics")
        print("  ✓ topic 源 auto_recommend：topics =", s_a.answers["topics"])

        # 2) 非 topic 源（`level`）→ auto_recommend，验证走 _resolve_options 前 N 分支
        plan_b = tuple(
            _dc.replace(q, ask=False, mode="auto_recommend") if q.key == "level" else q
            for q in base_plan
        )
        s_b = SkillSession(_dc.replace(session.config, question_plan=plan_b))
        drive(s_b)
        _check(s_b.answers.get("level"), "auto_recommend 未自动填值 level")
        print("  ✓ 非 topic 源 auto_recommend：level =", s_b.answers["level"])

        # 3) topic_options() 公共 API 可用（assets 保留了 topic_dimensions 数据）
        _check(session.config.topic_options(), "topic_options() 返回空")
        print(
            "  ✓ topic_options() 公共 API：",
            [o.label for o in session.config.topic_options()],
        )

        # 4) 流程纪律：未答不出稿、★ 推荐不写 state、必答题为空不出稿
        print("=== intake 纪律自检 ===")
        s_c = SkillSession(session.config)
        payload = s_c.ask_next()
        _check(payload and payload[0]["id"] == _qid("scenario"), "首题应为场地")
        try:
            s_c.preview_brief()
        except ConfigError as exc:
            _check(
                _qid("scenario") in str(exc),
                f"未答场地的报错应点名场地：{exc}",
            )
        else:
            _check(False, "场地未答却生成了简报（静默取 scénarios[0]）")
        try:
            s_c.submit(_qid("scenario"), ["__nope__"])
        except ConfigError:
            pass
        else:
            _check(False, "非法场地被 submit 接受")
        _check("scenario" not in s_c.answers, "非法提交污染了 state")
        print("  ✓ 未答场地：拒绝出稿；非法选项：submit 拒绝")

        s_d = SkillSession(session.config)
        s_d.ask_next()
        s_d.submit(_qid("scenario"), ["table"])
        q2 = s_d.ask_next()
        first = q2[0]["options"][0]
        _check(first.get("recommended") is True, "场地推荐项未打 recommended 标记")
        _check("grammar_primary" not in s_d.answers, "★ 推荐被写进了 state")
        try:
            s_d.submit(_qid("grammar_primary"), [first["value"]], origin="recommended")
        except ConfigError:
            pass
        else:
            _check(False, "origin='recommended' 被 submit 接受")
        print("  ✓ ★ 推荐：只打标记，不写 state，不能当来源")

        print("=== 场地派生默认话题自检 ===")
        field_ids = [
            s.id
            for s in session.config.scenarios
            if session.config.scenario_topics(s.id)
        ]
        if field_ids:
            s_f = SkillSession(session.config)
            s_f.ask_next()
            s_f.submit(_qid("scenario"), [field_ids[0]])
            asked = [p["id"].split("#", 1)[0] for p in s_f.ask_next()]
            _check(
                asked and asked[0] == _qid("grammar_primary"),
                f"场地落定后应问语法点，实为 {asked}",
            )
            _check(
                s_f.answers.get("topics")
                == session.config.scenario_topics(field_ids[0]),
                "场地未派生默认话题",
            )
            _check(_qid("topics") not in asked, "非圆桌场地仍在问话题")
            drive(s_f)  # 答完其余各题，才能出简报
            note = session.config.style.get("i18n", {}).get("topic_derived_note", "")
            _check(bool(note) and note in s_f.preview_brief(), "简报未标出话题来源")
            # 覆盖路径：用户显式指定话题后，派生值不再生效
            s_f.submit(_qid("topics"), ["__custom_topic__"], replace=True)
            _check(
                s_f.answers["topics"] == ["__custom_topic__"],
                "用户显式话题没有替换掉派生值",
            )
            _check(note not in s_f.preview_brief(), "覆盖后简报仍在标场地派生")
            _check(
                session.config.derive_scenario_answers(s_f.answers) == [],
                "用户已选话题后仍在派生",
            )
            print("  ✓ 非圆桌：话题题跳过、默认话题落 state、简报标来源、可被显式覆盖")
        else:
            print("  · 本包未声明 scenarios[].topics，跳过")

        print("=== 城市 → 场馆两级自检 ===")
        cfg = session.config
        venue_scen = sorted({v.scenario for v in cfg.venues})
        if venue_scen and cfg.cities:
            sid = venue_scen[0]
            first_venue = cfg.venues_of(sid)[0]
            s_v = SkillSession(cfg)
            s_v.ask_next()
            s_v.submit(_qid("scenario"), [sid])
            ask_city = s_v.ask_next()
            _check(
                ask_city and ask_city[0]["id"] == _qid("city"),
                f"场馆场景应先问城市，实为 {[p['id'] for p in ask_city]}",
            )
            _check(bool(ask_city[0]["options"]), "城市选项为空")
            s_v.submit(_qid("city"), [first_venue.city])
            ask_venue = s_v.ask_next()
            _check(
                ask_venue and ask_venue[0]["id"] == _qid("venue"),
                f"城市答完应问场馆，实为 {[p['id'] for p in ask_venue]}",
            )
            got = [o["value"] for o in ask_venue[0]["options"]]
            want = [v.id for v in cfg.venues_of(sid, first_venue.city)]
            _check(got == want, f"场馆选项未按城市过滤: {got} != {want}")
            s_v.submit(_qid("venue"), [first_venue.id])
            slug = cfg.venue_bank_slug(sid, first_venue.city, first_venue.id)
            _check(
                slug == f"{sid}-{first_venue.city}-{first_venue.id}",
                f"题库文件名不合「类型-城市-场馆」: {slug}",
            )
            drive(s_v)
            brief = s_v.preview_brief()
            _check(first_venue.label in brief, "简报缺场馆行")
            _check(
                f"assets/questions/{slug}.json" in brief,
                f"简报缺题库文件名 {slug}",
            )
            print(f"  ✓ {sid}：城市 → 场馆 → 题库 {slug}.json")
            # 圆桌不问城市 / 场馆
            s_t = SkillSession(cfg)
            s_t.ask_next()
            s_t.submit(_qid("scenario"), ["table"])
            nxt_t = s_t.ask_next()
            _check(
                nxt_t and nxt_t[0]["id"] != _qid("city"),
                "圆桌不应追问城市",
            )
            # 自填场馆：文件名退化为 slug 化标签，不能清成空串
            slug2 = cfg.venue_bank_slug(sid, "Vienne", "Kunsthistorisches Museum")
            _check(
                slug2 == f"{sid}-vienne-kunsthistorisches-museum",
                f"自填场馆的文件名不合规则: {slug2}",
            )
            print("  ✓ 圆桌不追问；自填场馆文件名 =", slug2)
        else:
            print("  · 本包未声明 cities / venues，跳过")

        print("=== 城市 / 场馆记忆自检 ===")
        mcfg = session.config
        mem_scen = sorted({v.scenario for v in mcfg.venues})
        if mem_scen and mcfg.cities:
            probes = Path(tempfile.mkdtemp(prefix="corner-mem-"))
            probe = probes / "loc.json"

            # 1) 缺文件 / 坏 JSON → 空记忆且不抛：记忆坏了不能拦 intake
            _check(load_memory(probe).last_city is None, "缺失文件应读成空记忆")
            probe.write_text("{ 这不是 json", encoding="utf-8")
            _check(load_memory(probe).last_city is None, "坏 JSON 应读成空记忆")

            # 2) 往返：城市与场馆都能落盘再读回
            sid_m = mem_scen[0]
            v = mcfg.venues_of(sid_m)[0]
            mem = remember_location(
                SkillMemory(),
                scenario=sid_m,
                city=mcfg.place_of_city(v.city),
                venue=mcfg.place_of_venue(v.id),
            )
            _check(save_memory(mem, probe), f"记忆写盘失败: {probe}")
            back = load_memory(probe)
            _check(
                back.last_city is not None and back.last_city.id == v.city,
                "城市没写进记忆",
            )
            got_v = back.venue_for(sid_m, v.city)
            _check(got_v is not None and got_v.id == v.id, "场馆没写进记忆")

            # 3) 置顶 + 「上次」标注；换城市则旧场馆不再置顶
            tag = mcfg.remember_tag()
            cities = mcfg.city_options(sid_m, memory=back)
            _check(
                cities[0].id == v.city, f"记住的城市未置顶: {[o.id for o in cities]}"
            )
            _check(tag in (cities[0].note or ""), "置顶的城市没标「上次」")
            venues = mcfg.venue_options(sid_m, v.city, memory=back)
            _check(venues[0].id == v.id, f"记住的场馆未置顶: {[o.id for o in venues]}")
            _check(tag in (venues[0].note or ""), "置顶的场馆没标「上次」")
            # 记忆指向已从配置删掉的 id：不能造出提交即报错的幽灵选项
            ghost = SkillMemory(last_city=Place("__gone__", "已删城市", True))
            _check(
                all(o.id != "__gone__" for o in mcfg.city_options(sid_m, memory=ghost)),
                "已从配置删掉的城市仍被置顶",
            )
            # 自填值：合成选项置顶（id 就是标签），题库文件名届时走 slug 化
            custom = SkillMemory(last_city=Place("Vienne", "Vienne", False))
            first_city = mcfg.city_options(sid_m, memory=custom)[0]
            _check(
                first_city.id == "Vienne" and tag in (first_city.note or ""),
                "自填城市没作为合成选项置顶",
            )
            moved = remember_location(
                back, scenario=sid_m, city=Place("__other__", "别处", False)
            )
            _check(moved.venue_for(sid_m) is None, "换城市后旧场馆还记着")
            # 每轮都会重答城市：同一城市不该把场馆记忆清掉
            same = back.by_scenario[sid_m]["city"]
            kept = remember_location(back, scenario=sid_m, city=same)
            _check(kept.venue_for(sid_m) is not None, "重答同一城市把场馆记忆清掉了")

            # 4) 端到端：submit 之后默认路径上的记忆确实更新（自检已重定向到临时区）
            s_m = SkillSession(mcfg)
            s_m.ask_next()
            s_m.submit(_qid("scenario"), [sid_m])
            s_m.ask_next()
            s_m.submit(_qid("city"), [v.city])
            s_m.ask_next()
            s_m.submit(_qid("venue"), [v.id])
            live = load_memory()
            _check(
                live.last_city is not None and live.last_city.id == v.city,
                "submit 之后没写记忆（城市）",
            )
            got_live = live.venue_for(sid_m)
            _check(
                got_live is not None and got_live.id == v.id,
                "submit 之后没写记忆（场馆）",
            )
            lv_key_live = mcfg.key_of_source("participant_levels")
            if lv_key_live:
                lv_choice = mcfg.participant_levels[-1].id
                s_m.submit(_qid(lv_key_live), [lv_choice])
                _check(
                    load_memory().answers_for(sid_m, lv_key_live) == (lv_choice,),
                    "submit 之后没写记忆（水平）",
                )
            print(
                f"  ✓ 记录 → 置顶 → 换城市作废；目标文件 {memory_path().name}",
                "（自检写入临时目录）",
            )

            # 5) level / scale 也记：人群属性与场地无关，换场地照样置顶
            lv_key = mcfg.key_of_source("participant_levels")
            sc_key = mcfg.key_of_source("scales")
            if lv_key and sc_key:
                lv_spec = next(q for q in mcfg.question_plan if q.key == lv_key)
                sc_spec = next(q for q in mcfg.question_plan if q.key == sc_key)
                lv_pick = mcfg.participant_levels[-1].id
                sc_pick = mcfg.scales[-1].id
                mem_a = remember_answers(
                    back, scenario=None, key=lv_key, values=[lv_pick]
                )
                mem_a = remember_answers(
                    mem_a, scenario=None, key=sc_key, values=[sc_pick]
                )
                _check(save_memory(mem_a), "选项记忆写盘失败")
                got_lv = mcfg.options_for(lv_spec, {"scenario": [sid_m]})
                got_sc = mcfg.options_for(sc_spec, {"scenario": [sid_m]})
                _check(got_lv[0].id == lv_pick, "记住的水平未置顶")
                _check(tag in (got_lv[0].note or ""), "置顶的水平没标「上次」")
                _check(got_sc[0].id == sc_pick, "记住的规模未置顶")
                other = next((s.id for s in mcfg.scenarios if s.id != sid_m), None)
                if other:
                    _check(
                        mcfg.options_for(lv_spec, {"scenario": [other]})[0].id
                        == lv_pick,
                        "换了场景，记住的水平不再置顶（人群属性不该绑场地）",
                    )
                print("  ✓ level / scale：同一桶记忆，换场地照样置顶")

            # 6) 版本门：更高版本读成空记忆，旧版本（无 answers）照常读
            probe.write_text(
                '{"version": 99, "last_city": {"id": "paris"}}', encoding="utf-8"
            )
            _check(load_memory(probe).last_city is None, "更高版本的记忆应读成空")
            probe.write_text(
                '{"version": 1, "last_city": {"id": "paris", "label": "Paris"}}',
                encoding="utf-8",
            )
            _check(load_memory(probe).last_city is not None, "旧版本记忆应能读")

            # 7) 旧文件名迁移：只换名字不能把已记的地点丢掉
            saved_dir = os.environ[STATE_DIR_ENV]
            legacy = Path(tempfile.mkdtemp(prefix="corner-legacy-"))
            os.environ[STATE_DIR_ENV] = str(legacy)
            try:
                (legacy / f"{SKILL_NAME}-location.json").write_text(
                    '{"version": 1, "last_city": {"id": "paris", "known": true}}',
                    encoding="utf-8",
                )
                _check(load_memory().last_city is not None, "旧文件名没被读到")
                # 读过不等于迁完：不下一次写盘，旧文件会一直躺在旁边 ——
                # 「删掉新文件重新开始」时它把过期值复活。
                _check(save_memory(load_memory()), "迁移写盘失败")
                _check(
                    not (legacy / f"{SKILL_NAME}-location.json").exists(),
                    "迁移写盘后旧记忆文件仍在（应随新文件落盘一并删除）",
                )
            finally:
                os.environ[STATE_DIR_ENV] = saved_dir
            print("  ✓ 更高版本读成空；旧版本能读，旧文件名随写盘删除")
        else:
            print("  · 本包未声明 cities / venues，跳过")

        s_e = SkillSession(session.config)
        s_e.submit(_qid("scenario"), ["table"])
        s_e.submit(_qid("grammar_primary"), [session.config.grammar_points[0].id])
        s_e.submit(_qid("grammar_secondary"), [])
        s_e.submit(_qid("level"), ["B1"])
        s_e.submit(_qid("topics"), [])
        s_e.submit(_qid("scale"), [session.config.scales[0].id])
        try:
            s_e.preview_brief()
        except ConfigError as exc:
            _check(
                _qid("topics") in str(exc),
                f"空话题应点名话题那一题：{exc}",
            )
        else:
            _check(False, "必答题为空仍生成了简报")
        print("  ✓ 必答题为空：拒绝出稿")

        print("=== 提交与派生自检 ===")
        cfg_s = session.config
        s_key = SkillSession(cfg_s)
        s_key.ask_next()
        s_key.submit("scenario", ["table"])  # 语义键，不用题号
        _check(s_key.answers.get("scenario") == ["table"], "按语义键提交没有落 state")
        try:
            s_key.submit("__nope__", ["table"])
        except ConfigError:
            pass
        else:
            _check(False, "未知语义键被 submit 接受")
        print("  ✓ submit 认语义键；未知键报 ConfigError")

        s_b1 = SkillSession(cfg_s)
        first = s_b1.ask_next()
        _check(
            first and first[0]["parent_key"] == "scenario",
            f"首轮第一题应是场地，实为 {[p['id'] for p in first]}",
        )
        _check(
            "grammar_primary" not in {p["parent_key"] for p in first},
            "场地未答就问语法点（推荐顺序还没算出来）",
        )
        s_b1.submit("scenario", ["table"])
        nxt = s_b1.ask_next()
        keys = {p["parent_key"] for p in nxt}
        _check(
            {"grammar_primary", "level"} <= keys,
            f"互不依赖的题没有合并提问：{sorted(keys)}",
        )
        _check(
            len(nxt) <= cfg_s.constraints.questions_max_per_call,
            f"一轮 {len(nxt)} 个子问题，超过 questions_max_per_call",
        )
        _check("grammar_secondary" not in keys, "一级点未答就问了二级条目")
        print(f"  ✓ 一轮多题：{sorted(keys)}")

        scen_with_topics = [s for s in cfg_s.scenarios if s.topics]
        scen_plain = [s for s in cfg_s.scenarios if not s.topics]
        if scen_with_topics and scen_plain:
            a, b = scen_with_topics[0], scen_plain[0]
            s_sw = SkillSession(cfg_s)
            s_sw.ask_next()
            s_sw.submit("scenario", [a.id])
            s_sw.ask_next()
            _check(
                s_sw.answers.get("topics") == list(a.topics),
                "首次派生没写进 state",
            )
            s_sw.submit("scenario", [b.id], replace=True)
            s_sw.ask_next()
            _check(
                "topics" not in s_sw.answers,
                f"换成 {b.id} 后仍带着上一个场地的派生话题",
            )
            s_sw.submit("scenario", [a.id], replace=True)
            s_sw.ask_next()
            _check(
                s_sw.answers.get("topics") == list(a.topics),
                "换回原场地后没重新派生",
            )
            print("  ✓ 换场地：派生话题跟着换 / 撤回")

        # 城市与场馆是两级：城市没答时场馆选项跨城（卢浮宫与国博同屏），选中即与
        # 最终城市矛盾。两题都 allow_custom，legal 校验会跳过，只能各自把关。
        has_venues = [q for q in cfg_s.question_plan if q.source == "venues"]
        has_cities = [q for q in cfg_s.question_plan if q.source == "cities"]
        scen = next((s.id for s in cfg_s.scenarios if cfg_s.venues_of(s.id)), None)
        if has_venues and has_cities and scen and len(cfg_s.cities) > 1:
            s_loc = SkillSession(cfg_s)
            s_loc.ask_next()
            s_loc.submit("scenario", [scen])
            keys_loc = {p["parent_key"] for p in s_loc.ask_next()}
            _check(
                "venue" not in keys_loc,
                f"城市未答就把场馆题拼进同一轮（选项会跨城）：{sorted(keys_loc)}",
            )
            venue = cfg_s.venues_of(scen)[0]
            other = next(
                (c for c in cfg_s.cities if c.id != venue.city),
                None,
            )
            if other is not None:
                bad = {
                    "scenario": [scen],
                    "city": [other.id],
                    "venue": [venue.id],
                    "level": [cfg_s.level_options()[0].id],
                    "scale": [cfg_s.scales[0].id],
                    "grammar_primary": [cfg_s.grammar_points[0].id],
                    "grammar_secondary": [],
                    "topics": [cfg_s.topic_pool[0].id],
                }
                try:
                    cfg_s._require_complete(bad)
                except ConfigError as exc:
                    _check("不符" in str(exc), f"交叉校验报的不是城市不符：{exc}")
                else:
                    _check(False, "场馆与城市矛盾仍生成了简报")
            print("  ✓ 场馆等城市：不同屏、矛盾组合被拦")

        s_br = SkillSession(cfg_s)
        drive(s_br)
        out = Path(s_br.export_brief())
        _check(out.is_file(), f"简报没落盘: {out}")
        _check(
            not out.resolve().is_relative_to(skill_root().resolve()),
            f"简报写进了技能包: {out}",
        )
        try:
            s_br.export_brief(str(skill_root() / "should-not-exist-brief.md"))
        except ConfigError:
            pass
        else:
            _check(False, "简报允许写进技能包")
        _check(
            not (skill_root() / "should-not-exist-brief.md").exists(),
            "被拒的简报仍然落盘了",
        )
        print(f"  ✓ 简报默认落包外：{out.name}")

        print("=== 选项归属自检 ===")
        s_own = SkillSession(cfg_s)
        s_own.ask_next()
        s_own.submit("scenario", [cfg_s.scenarios[0].id])
        foreign = cfg_s.level_options()[0].id
        try:
            s_own.submit("grammar_primary", [foreign])
        except ConfigError as exc:
            _check("别题" in str(exc), f"把水平 id 填进语法点，报错应点名归属：{exc}")
        else:
            _check(False, "水平 id 被当作语法点的自填值收下")
        _check("grammar_primary" not in s_own.answers, "被拒的值仍写进了 state")
        print("  ✓ 自填题只放自由文本：别题的选项 id 被拒")

        topics_q = next(q for q in cfg_s.question_plan if q.key == "topics")
        try:
            cfg_s.check_choices(
                _dc.replace(topics_q, allow_random=False), [RANDOM_SENTINEL], {}
            )
        except ConfigError as exc:
            _check("随机" in str(exc), f"未开随机的话题题收到哨兵，应点名：{exc}")
        else:
            _check(False, "随机哨兵被未开 allow_random 的题收下")
        cfg_s.check_choices(topics_q, [RANDOM_SENTINEL], {})  # 开了就合法
        print("  ✓ 随机哨兵：开了 allow_random 才收，否则点名拒绝")

        cities_q = next((q for q in cfg_s.question_plan if q.source == "cities"), None)
        allowed = set(cities_q.ask_if[1]) if cities_q and cities_q.ask_if else set()
        plain = next((s.id for s in cfg_s.scenarios if s.id not in allowed), None)
        if cfg_s.cities and cfg_s.venues and plain is not None:
            s_rt = SkillSession(cfg_s)
            s_rt.ask_next()
            s_rt.submit("scenario", [plain])
            try:
                s_rt.submit("city", [cfg_s.cities[0].id])
            except ConfigError as exc:
                _check("不适用" in str(exc), f"圆桌收下城市，报错应说「不适用」：{exc}")
            else:
                _check(False, f"{plain} 场地下城市题仍被写入")
            s_rt.submit("city", [], replace=True)  # 清空照常放行
            _check(not s_rt.answers.get("city"), "清空城市没生效")
            # 换场地后残留的城市 / 场馆不得进简报（否则拼出 table-paris-louvre.json）
            stale = {
                "scenario": [plain],
                "city": [cfg_s.cities[0].id],
                "venue": [cfg_s.venues[0].id],
                "level": [cfg_s.level_options()[0].id],
                "scale": [cfg_s.scales[0].id],
                "grammar_primary": [cfg_s.grammar_points[0].id],
                "grammar_secondary": [],
                "topics": [cfg_s.topic_pool[0].id],
            }
            resolved = cfg_s._resolve_answers(stale)
            _check(
                not resolved["city_label"] and not resolved["venue_bank"],
                "不适用的城市 / 场馆进了简报："
                f"{resolved['city_label']!r} / {resolved['venue_bank']!r}",
            )
            print("  ✓ 圆桌不带城市 / 场馆：写入被拒、清空放行、残留不进简报")

        print("=== 题单契约自检 ===")
        import json as _json

        raw_cfg = _json.loads(
            (assets_dir() / DEFAULT_CONFIG_NAME).read_text(encoding="utf-8")
        )
        raw_cfg["question_plan"] = [
            q for q in raw_cfg["question_plan"] if q["key"] != "level"
        ]
        tmp_cfg = Path(tempfile.mkdtemp(prefix="corner-cfg-")) / "no-level.json"
        tmp_cfg.write_text(_json.dumps(raw_cfg, ensure_ascii=False), encoding="utf-8")
        try:
            load_config(tmp_cfg)
        except ConfigError as exc:
            _check("level" in str(exc), f"缺 level 的报错应点名语义键：{exc}")
        else:
            _check(False, "缺必需语义键的题单被接受")
        print("  ✓ 缺必需语义键：load_config 抛 ConfigError 并点名")

        # 键名是契约：`_resolve_answers` 直接按名取 `answers["level"]`，允许配置改
        # 名只会让简报某一栏悄悄变空。改 `cities` 的 key（不在 REQUIRED_KEYS 里，
        # 不会被上一条规则先拦）才能单独验到 SOURCE_KEYS 这条。
        raw_cfg = _json.loads(
            (assets_dir() / DEFAULT_CONFIG_NAME).read_text(encoding="utf-8")
        )
        renamed = 0
        for q in raw_cfg["question_plan"]:
            if q["source"] == "cities":
                q["key"] = f"{q['key']}_x"
                renamed += 1
        if renamed:
            tmp_cfg = Path(tempfile.mkdtemp(prefix="corner-key-")) / "renamed.json"
            tmp_cfg.write_text(
                _json.dumps(raw_cfg, ensure_ascii=False), encoding="utf-8"
            )
            try:
                load_config(tmp_cfg)
            except ConfigError as exc:
                _check(
                    "SOURCE_KEYS" in str(exc) or "契约" in str(exc),
                    f"改名报错应说明键名是契约：{exc}",
                )
            else:
                _check(False, "语义键改名被接受")
            print("  ✓ 语义键不可改：改名被 ConfigError 拦下")

        print("auto_recommend 配对自检全部通过 ✓")
        raise SystemExit(0)

    print(f"=== intake 流程（{SKILL_NAME}） ===")
    drive(session, verbose=True)

    print("\n=== 是否收集完成 ===", session.is_intake_done())
    print("\n=== 导出 Markdown 简报 ===")
    brief_path = session.export_brief()
    print("已写入:", brief_path)
