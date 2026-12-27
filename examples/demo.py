"""Create fictional, isolated example records through the public CLI."""
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
target = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else here.parents[1] / "learning-demo"
if target.exists():
    sys.exit("请指定一个尚不存在的演示目录，以保护已有数据。")


def run(*args):
    subprocess.run([sys.executable, "-B", here.parent / "scripts/journey.py",
                    "--data", target, *args], check=True)


run("create", here / "plan.json", "--note", "虚构示例 · 仅供演示")
for key, label in [("vec", "合位移"), ("basis", "更换坐标系")]:
    run("log", "intuition", "practice", key, "--note", "示例练习 · " + label)
    for trial, score, note in [("a", "90", "独立画图解释"), ("b", "100", "换情境独立验算")]:
        run("log", "intuition", "quiz", key, "--score", score, "--task-id", key+trial,
            "--note", "示例 · " + note + label)
run("log", "intuition", "practice", "map", "--note", "示例 · 已完成两次矩阵映射练习")
run("log", "intuition", "finish", "map", "--note", "示例 · 已学完矩阵映射，等待独立测验")
run("log", "intuition", "quiz", "area", "--task-id", "orientation", "--score", "60",
    "--note", "示例 · 忽略了交换两条边会改变方向")
run("log", "intuition", "read", "det", "--note", "示例 · 仅预习定义，前置待补")
run("dashboard")
