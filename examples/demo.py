"""Create fictional, isolated example records through the public CLI (v2 showcase)."""
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

here = Path(__file__).resolve().parent
target = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else here.parents[1] / "learning-demo"
if target.exists():
    sys.exit("请指定一个尚不存在的演示目录，以保护已有数据。")


def run(*args):
    subprocess.run(
        [sys.executable, "-B", here.parent / "scripts/journey.py", "--data", target, *args],
        check=True,
    )


today = date.today()
d = lambda offset: (today - timedelta(days=offset)).isoformat()

run("create", here / "plan.json", "--date", d(12), "--note", "虚构示例 · 仅供演示 v2 三层知识树与诊断舱")

# vec: practiced + 2 independent quizzes -> mastered
run("log", "intuition", "practice", "vec", "--date", d(10), "--platform", "codex", "--capture-mode", "auto_agent", "--note", "示例练习 · 合位移")
run("log", "intuition", "quiz", "vec", "--date", d(9), "--score", "90", "--task-id", "veca", "--platform", "codex", "--capture-mode", "auto_agent", "--note", "示例 · 独立画图解释合位移")
run("log", "intuition", "quiz", "vec", "--date", d(8), "--score", "100", "--task-id", "vecb", "--platform", "codex", "--capture-mode", "auto_agent", "--note", "示例 · 换情境独立验算合位移")

# basis: initial error -> then passes 2 quizzes -> error auto-resolves (脱敏)!
run("log", "intuition", "practice", "basis", "--date", d(7), "--platform", "chatgpt", "--capture-mode", "nightly_sync", "--note", "示例练习 · 更换坐标系",
    "--error-category", "概念混淆", "--error-symptom", "把新基坐标与标准坐标的转换矩阵方向写反", "--error-tip", "先用特殊基向量代入检验乘积结果是否为标准坐标")
run("log", "intuition", "quiz", "basis", "--date", d(5), "--score", "90", "--task-id", "basisa", "--platform", "codex", "--capture-mode", "auto_agent", "--note", "示例 · 独立画图解释更换坐标系")
run("log", "intuition", "quiz", "basis", "--date", d(4), "--score", "100", "--task-id", "basisb", "--platform", "antigravity", "--capture-mode", "auto_agent", "--note", "示例 · 换情境独立验算更换坐标系")

# map: practiced & finished -> studied=True, mastery=unassessed (假性熟练/待测示例)
run("log", "intuition", "practice", "map", "--date", d(3), "--platform", "gemini", "--capture-mode", "clipboard", "--note", "示例 · 已完成两次矩阵映射练习")
run("log", "intuition", "finish", "map", "--date", d(2), "--platform", "antigravity", "--capture-mode", "auto_agent", "--note", "示例 · 已学完矩阵映射，等待独立测验")

# area: failed quiz + recurring error (repeat x2 -> triggers High-Frequency Alert!)
run("log", "intuition", "quiz", "area", "--date", d(1), "--task-id", "orientation", "--score", "60",
    "--platform", "chatgpt", "--capture-mode", "nightly_sync",
    "--note", "示例 · 忽略了交换两条边会改变方向",
    "--error-category", "符号/计算粗心", "--error-symptom", "交换两列向量顺序时漏掉负号，忽略定向反转", "--error-tip", "每次交换相邻两行或两列前，先在式子最左端写上 (-1)")
run("error", "add", "intuition", "area", "--date", d(0), "--platform", "codex", "--capture-mode", "auto_agent",
    "--category", "符号/计算粗心", "--symptom", "交换两列向量顺序时漏掉负号，忽略定向反转",
    "--tip", "每次交换相邻两行或两列前，先在式子最左端写上 (-1)",
    "--trigger-case", "交换行列式两列或将向量顺序互换求有向面积",
    "--wrong-example", "把 det([v2, v1]) 直接写成与 det([v1, v2]) 相同的正值，未补负号",
    "--correct-approach", "交换任意两行或两列立即在行列式外乘以 (-1)，再计算 ad - bc",
    "--formula-latex", r"\begin{vmatrix} b & a \\ d & c \end{vmatrix} = -\begin{vmatrix} a & b \\ c & d \end{vmatrix}",
    "--note", "示例 · 二次变式练习再次漏写定向负号")

# det: read only -> learning / unassessed
run("log", "intuition", "read", "det", "--date", d(0), "--platform", "deepseek", "--capture-mode", "clipboard", "--note", "示例 · 仅预习定义，前置待补")
run("dashboard")
