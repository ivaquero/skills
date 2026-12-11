"""正文长度门禁：把「5000 token / 500 行」这条软门槛变成一条命令的输出。

口径沿用仓库里唯一已有的算法（`project-typ/scripts/selfcheck.py` 的注释即此）：

    token = 文件字节数 ÷ 3.5

3.5 是本仓中英混排下的均值：汉字约 3 字节按 1 token 计，代码与西文走 BPE 约
3.5~4 字节一 token。它比逐字符估算低约三成，好处是任何工具都算得出同一个数——
正文里那几个自报值（6.2k / 8.5k / 8.8k）就是按它来的，`project-typ` 的自检还用
±5% 复核自己那句声明。口径改在这里改，别在正文里各算各的。

判定：`>5000 token` 或 `>500 行` 即超线；超线必须在文末 30 行内出现「篇幅说明」，
否则红灯。`>=4500 token` 只提示，给一轮迭代留余量。

用法（在仓库根执行）：

    python tools/tokencheck.py             # 16 个包的 SKILL.md
    python tools/tokencheck.py --top       # 附 token 前五名
    python tools/tokencheck.py <文件> ...   # 只查指定文件

退出码：`0` 全部合规；`1` 有超线且文末无说明的包。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BYTES_PER_TOKEN = 3.5
TOKEN_LIMIT = 5000
LINE_LIMIT = 500
WARN_AT = 4500
NOTE_WINDOW = 30
NOTE_MARK = "篇幅说明"


def measure(path: Path) -> tuple[int, int, bool]:
    """返回 (token, 行数, 文末窗口内是否有篇幅说明)。"""
    data = path.read_bytes()
    lines = data.decode("utf-8-sig").splitlines()
    tail = "\n".join(lines[-NOTE_WINDOW:])
    return int(len(data) / BYTES_PER_TOKEN), len(lines), NOTE_MARK in tail


def rel_of(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def verdict(tokens: int, lines: int, noted: bool) -> str:
    """`ok` / `near` / `noted` / `FAIL`。"""
    over = tokens > TOKEN_LIMIT or lines > LINE_LIMIT
    if over and not noted:
        return "FAIL"
    if over:
        return "noted"
    return "near" if tokens >= WARN_AT else "ok"


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    files = [Path(a) for a in args] if args else sorted(ROOT.glob("*/SKILL.md"))
    rows = sorted(((f, *measure(f)) for f in files), key=lambda r: r[1], reverse=True)
    width = max(len(rel_of(r[0])) for r in rows) + 2
    marks = {"ok": "—", "noted": "已说明", "near": "接近线", "FAIL": "超线无说明"}

    print(f"{'文件':<{width}}{'token':>7}{'行':>6}  {'说明':<5}{'判定':<6}")
    for path, tokens, lines, noted in rows:
        state = verdict(tokens, lines, noted)
        print(
            f"{rel_of(path):<{width}}{tokens:7}{lines:6}  "
            f"{'有' if noted else '—':<5}{marks[state]:<6}"
        )

    if "--top" in argv:
        print("\n前 5 名：")
        for path, tokens, lines, _ in rows[:5]:
            print(f"  {tokens:6} token / {lines:4} 行  {path.parent.name}")

    counts = [verdict(t, n, x) for _, t, n, x in rows]
    fails = [path for path, t, n, x in rows if verdict(t, n, x) == "FAIL"]
    print(
        f"\n口径：字节数 ÷ {BYTES_PER_TOKEN}；门槛 {TOKEN_LIMIT} token / {LINE_LIMIT} 行，"
        f"超线须在文末 {NOTE_WINDOW} 行内写「{NOTE_MARK}」。"
        f"共 {len(rows)} 个文件，超线已说明 {counts.count('noted')}，"
        f"接近线 {counts.count('near')}，超线无说明 {len(fails)}。"
    )
    if fails:
        print("需要补说明：" + "、".join(f.parent.name for f in fails))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
