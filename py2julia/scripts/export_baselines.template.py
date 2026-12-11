"""chNN 数值基线导出模板 —— 复制到仓库 tests/ 后按章节改写。

运行（仓库根目录）：
    python tests/export_baselines.py

产出 julia/<Pkg>/test/baselines/chNN.jl（Julia 字面量 NamedTuple）。
每迁一章，在 sections 里追加对应章节的条目；本文件只依赖被迁仓库的
python 侧包，Julia 侧不 import 任何东西。
"""

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT = ROOT / "julia" / "<Pkg>" / "test" / "baselines"  # 改成实际包名


def jl(x):
    """浮点/嵌套序列 -> Julia 字面量（repr(float) 保证 round-trip）。"""
    if isinstance(x, (float, np.floating)):
        return repr(float(x))
    if isinstance(x, (int, np.integer)):
        return repr(int(x))
    return "[" + ", ".join(jl(v) for v in x) + "]"


def ch01():
    """示例：按章挑选 3~6 个代表量。移植时替换为实际依赖与计算。"""
    from scipy import integrate, linalg

    from python.dynamics.integrators import euler_fixed  # 换成本仓库的包
    from python.dynamics.systems import clarinet

    m = np.array([[9 / 7, -4 / 7], [8 / 7, -9 / 7]])
    eigvals = sorted(linalg.eig(m)[0].real)  # 排序后比，避免顺序假阳性

    traj, _ = euler_fixed(lambda t, z: clarinet(t, z, 1), [2.0, 1.0], 0.01, 500)
    clarinet_last = traj[-1]

    # 参考解必须收紧容差（solve_ivp 默认 rtol=1e-3 比定步长 RK4 还粗）
    sol = integrate.solve_ivp(
        lambda t, u, a: [u[1], -u[0] - (a * u[1] ** 3 - u[1])],
        (0, 10),
        [2.0, 1.0],
        args=(1.0,),
        dense_output=True,
        rtol=1e-10,
        atol=1e-12,
    )
    traj_end = sol.sol(10.0)

    return {
        "eigvals": eigvals,
        "clarinet_euler_last": clarinet_last,
        "traj_end": traj_end,
    }


def main():
    sections = {"ch01": ch01()}  # 每迁一章追加
    for name, data in sections.items():
        lines = [
            "# 自动生成，勿手改：python tests/export_baselines.py",
            f"const {name.upper()} = (",
        ]
        lines += [f"    {k} = {jl(v)}," for k, v in data.items()]
        lines.append(")")
        path = OUT / f"{name}.jl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
