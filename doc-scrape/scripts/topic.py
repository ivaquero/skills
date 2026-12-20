#!/usr/bin/env python3
"""topic —— 挑一个主题词，放进文件名前缀（`AI - 标题.md`、`Life - 标题.md`）。

三条规矩：

1. **词表封闭。** 前缀取自 `CANONICAL` 这十几档，别写 `ai` / `AI 笔记` / `人工智能` 三种
   标签指同一件事——前缀是拿来排序与成堆浏览的，一致比精确更重要。
2. **判不出就不加。** 分数不够、或两档咬得很近，`pick()` 返回空串。文件名少一个前缀只是
   朴素，多一个错前缀会被当成真分类，以后想按主题筛就筛不动了。
3. **只服务文件名。** 不写进正文，不参与抓取通道；`metadata.json.topic` 记一份，
   补打 PDF 时从那里（或从已有文件名的前缀）继承，同一个目录里三件套前缀必须一致。
"""

import re

from render import title_case

#: 允许的前缀（也是给人看的写法）。要加档就往这里加，别在调用处现编。
CANONICAL = (
    "AI",
    "Dev",
    "Data",
    "Science",
    "Health",
    "Education",
    "Language",
    "Career",
    "Finance",
    "Business",
    "Culture",
    "Travel",
    "Hardware",
    "Life",
)

#: 用户/自动判定写来的别名 -> 前缀。中英都收，因为 `--topic 人工智能` 也想落到 `AI`。
ALIASES = {
    "ai": "AI",
    "ml": "AI",
    "llm": "AI",
    "agent": "AI",
    "人工智能": "AI",
    "大模型": "AI",
    "机器学习": "AI",
    "智能体": "AI",
    "dev": "Dev",
    "programming": "Dev",
    "software": "Dev",
    "编程": "Dev",
    "开发": "Dev",
    "数据": "Data",
    "数据分析": "Data",
    "数据库": "Data",
    "科研": "Science",
    "科学": "Science",
    "论文": "Science",
    "health": "Health",
    "medical": "Health",
    "健康": "Health",
    "医学": "Health",
    "教育": "Education",
    "教学": "Education",
    "课程": "Education",
    "lang": "Language",
    "语言": "Language",
    "外语": "Language",
    "career": "Career",
    "job": "Career",
    "职场": "Career",
    "职业": "Career",
    "求职": "Career",
    "finance": "Finance",
    "investing": "Finance",
    "经济": "Finance",
    "理财": "Finance",
    "投资": "Finance",
    "business": "Business",
    "startup": "Business",
    "商业": "Business",
    "创业": "Business",
    "culture": "Culture",
    "history": "Culture",
    "人文": "Culture",
    "历史": "Culture",
    "文化": "Culture",
    "travel": "Travel",
    "trip": "Travel",
    "旅游": "Travel",
    "旅行": "Travel",
    "出游": "Travel",
    "硬件": "Hardware",
    "数码": "Hardware",
    "device": "Hardware",
    "life": "Life",
    "living": "Life",
    "生活": "Life",
    "随笔": "Life",
    "人生": "Life",
}

#: 各档的命中词。英文带词边界，中文原样匹配；权重在 `pick()` 里按标题 / 小标题 / 正文分。
#: 刻意不收 `market`、`model of ...` 这类到处都能撞见的泛词，宁可让分数低一点。
KEYWORDS = {
    "AI": (
        "ai",
        "artificial intelligence",
        "llm",
        "llms",
        "gpt",
        "claude",
        "gemini",
        "chatgpt",
        "copilot",
        "prompt",
        "prompting",
        "agent",
        "agents",
        "multi-agent",
        "rag",
        "fine-tune",
        "finetune",
        "transformer",
        "diffusion",
        "embedding",
        "machine learning",
        "deep learning",
        "neural",
        "multimodal",
        "inference",
        "大模型",
        "智能体",
        "提示词",
        "机器学习",
        "深度学习",
        "多模态",
        "人工智能",
        "推理",
        "训练",
    ),
    "Dev": (
        "code",
        "coding",
        "software",
        "developer",
        "programming",
        "python",
        "javascript",
        "typescript",
        "rust",
        "golang",
        "java",
        "open source",
        "api",
        "sdk",
        "git",
        "github",
        "refactor",
        "debug",
        "debugging",
        "compiler",
        "framework",
        "backend",
        "frontend",
        "deploy",
        "代码",
        "编程",
        "开发者",
        "软件",
        "开源",
        "前端",
        "后端",
        "调试",
        "部署",
        "架构",
    ),
    "Data": (
        "database",
        "postgres",
        "sqlite",
        "clickhouse",
        "sql",
        "dataframe",
        "pandas",
        "analytics",
        "data warehouse",
        "etl",
        "dashboard",
        "statistics",
        "dataset",
        "benchmark",
        "数据库",
        "数据仓库",
        "数据分析",
        "可视化",
        "数据集",
        "指标",
    ),
    "Science": (
        "research",
        "study",
        "studies",
        "arxiv",
        "physics",
        "biology",
        "chemistry",
        "astronomy",
        "neuroscience",
        "quantum",
        "experiment",
        "hypothesis",
        "科研",
        "论文",
        "实验",
        "物理",
        "生物",
        "化学",
        "天文",
        "脑科学",
        "宇宙",
    ),
    "Health": (
        "health",
        "medical",
        "medicine",
        "doctor",
        "hospital",
        "disease",
        "cancer",
        "therapy",
        "vaccine",
        "nutrition",
        "sleep",
        "workout",
        "mental health",
        "健康",
        "医学",
        "医疗",
        "医生",
        "医院",
        "疾病",
        "睡眠",
        "锻炼",
        "饮食",
    ),
    "Education": (
        "education",
        "teacher",
        "teaching",
        "course",
        "curriculum",
        "student",
        "school",
        "university",
        "classroom",
        "lesson",
        "syllabus",
        "exam",
        "教育",
        "老师",
        "教学",
        "课程",
        "学生",
        "学校",
        "课堂",
        "教案",
        "考试",
    ),
    "Language": (
        "language",
        "grammar",
        "vocabulary",
        "pronunciation",
        "bilingual",
        "spanish",
        "french",
        "german",
        "italian",
        "portuguese",
        "japanese",
        "korean",
        "english",
        "mandarin",
        "russian",
        "turkish",
        "ielts",
        "toefl",
        "dele",
        "delf",
        "translation",
        "语言",
        "语法",
        "词汇",
        "单词",
        "发音",
        "口语",
        "听力",
        "翻译",
        "法语",
        "西语",
        "西班牙语",
        "德语",
        "日语",
        "英语",
    ),
    "Career": (
        "career",
        "hiring",
        "interview",
        "resume",
        "promotion",
        "salary",
        "manager",
        "leadership",
        "workplace",
        "remote work",
        "layoff",
        "职场",
        "求职",
        "面试",
        "简历",
        "职业",
        "招聘",
        "涨薪",
        "升职",
    ),
    "Finance": (
        "finance",
        "invest",
        "investment",
        "investing",
        "stock",
        "stocks",
        "bond",
        "portfolio",
        "economy",
        "inflation",
        "interest rate",
        "tax",
        "mortgage",
        "crypto",
        "savings",
        "投资",
        "理财",
        "股票",
        "基金",
        "经济",
        "通胀",
        "利率",
        "汇率",
        "房价",
    ),
    "Business": (
        "business",
        "startup",
        "entrepreneur",
        "company",
        "strategy",
        "marketing",
        "sales",
        "growth",
        "revenue",
        "fundraising",
        "venture",
        "consulting",
        "brand",
        "product management",
        "商业",
        "创业",
        "公司",
        "产品",
        "增长",
        "营销",
        "运营",
        "融资",
        "品牌",
    ),
    "Culture": (
        "culture",
        "history",
        "historical",
        "art",
        "artist",
        "literature",
        "novel",
        "poetry",
        "philosophy",
        "religion",
        "museum",
        "film",
        "cinema",
        "music",
        "heritage",
        "civilization",
        "历史",
        "文化",
        "文学",
        "艺术",
        "哲学",
        "电影",
        "音乐",
        "博物馆",
        "小说",
        "诗歌",
    ),
    "Travel": (
        "travel",
        "travelling",
        "traveling",
        "trip",
        "itinerary",
        "flight",
        "airport",
        "hotel",
        "visa",
        "destination",
        "tourism",
        "hiking",
        "guidebook",
        "旅行",
        "旅游",
        "行程",
        "机票",
        "航班",
        "酒店",
        "签证",
        "景点",
        "自驾",
        "攻略",
    ),
    "Hardware": (
        "hardware",
        "laptop",
        "smartphone",
        "phone",
        "gpu",
        "cpu",
        "chip",
        "macbook",
        "ipad",
        "iphone",
        "android",
        "keyboard",
        "monitor",
        "camera",
        "ssd",
        "memory",
        "硬件",
        "电脑",
        "笔记本",
        "手机",
        "平板",
        "键盘",
        "显示器",
        "芯片",
        "显卡",
    ),
    "Life": (
        "life",
        "living",
        "habit",
        "habits",
        "productivity",
        "focus",
        "motivation",
        "burnout",
        "family",
        "friendship",
        "marriage",
        "parenting",
        "home",
        "cooking",
        "recipe",
        "minimalism",
        "journal",
        "everyday",
        "生活",
        "人生",
        "日常",
        "习惯",
        "效率",
        "拖延",
        "家庭",
        "情绪",
        "心态",
        "成长",
        "做饭",
    ),
}

#: 标题命中最值钱（作者写标题时最清楚自己在讲什么），小标题次之，正文只算弱信号。
WEIGHTS = {"title": 3, "heading": 2, "body": 1}

#: 判得出的下限：总分要够，且要比第二名明显高一截。
MIN_SCORE = 4
MIN_MARGIN = 2


def _boundary(word):
    """英文词加词边界，中文串直接匹配（`\b` 对 CJK 无意义）。"""
    quoted = re.escape(word)
    if word.isascii():
        return rf"\b{quoted}\b"
    return quoted


#: 每档合成一条正则，导入时编好；`pick()` 只跑十几条，不逐词扫。
_PATTERNS = {
    name: re.compile("|".join(_boundary(word) for word in words), re.IGNORECASE)
    for name, words in KEYWORDS.items()
}

#: 非 ASCII 的中文别名在前缀里不常见，但 `--topic 人工智能` 该落到 `AI`。
_LOOKUP: dict[str, str] = {name.lower(): name for name in CANONICAL}
_LOOKUP.update(ALIASES)


def normalize(raw):
    """任意写法 -> 前缀。认得的归到封闭词表，认不出的按 Title Case 收着（允许自创档）。"""
    text = re.sub(r"\s+", " ", (raw or "").strip()).strip(" -—–:：")
    if not text:
        return ""
    hit = _LOOKUP.get(text.lower())
    if hit:
        return hit
    for alias, name in ALIASES.items():  # `人工智能方向` 这种带后缀的写法
        if len(alias) > 2 and alias in text.lower():
            return name
    # 自创档：交给 render 的 Title Case，只改大小写，`iot` -> `Iot`、`IoT` 原样
    return title_case(text)


def score(title, headings=(), body=""):
    """每档的加权分：命中的词去重后按所在区域计权，避免长文靠刷词取胜。"""
    fields = (
        ("title", title or ""),
        ("heading", " \n ".join(headings or ())),
        ("body", body or ""),
    )
    table = {}
    for name, pattern in _PATTERNS.items():
        total = 0
        for where, text in fields:
            if not text:
                continue
            total += WEIGHTS[where] * len(
                {m.group().lower() for m in pattern.finditer(text)}
            )
        if total:
            table[name] = total
    return table


def pick(title, headings=(), body=""):
    """按内容挑前缀；判不出返回空串（宁缺毋滥）。"""
    return explain(title, headings, body)[0]


def explain(title, headings=(), body=""):
    """`pick()` 的判定过程，返回 (前缀, 给人看的一句原因)。

    命令行要把原因打出来：自动判定错成这样那种看不出来的问题，只有当场报分数
    才拦得住——看到 `Travel 4 分与 Life 4 分太近` 就知道该手工指定了。
    """
    table = score(title, headings, body)
    if not table:
        return "", "一档都没命中"
    ranked = sorted(
        table.items(), key=lambda item: (-item[1], CANONICAL.index(item[0]))
    )
    best, best_score = ranked[0]
    runner = ranked[1] if len(ranked) > 1 else None
    detail = f"{best} {best_score} 分" + (
        f"，次高 {runner[0]} {runner[1]} 分" if runner else ""
    )
    if best_score < MIN_SCORE:
        return "", f"{detail}，不到 {MIN_SCORE} 分下限，不加前缀"
    if runner and best_score - runner[1] < MIN_MARGIN:
        return "", f"{detail}，两档太近，不加前缀"
    return best, detail
