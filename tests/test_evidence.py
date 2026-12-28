"""Real evidence is required to grant study or mastery credit."""
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
from extractor import extract_record, extract_from_messages
from import_clipboard import import_text
from ledger import append, load, read, stream


class Evidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        plan = read(BASE / "templates/plan.json")
        for i, n in enumerate(plan["nodes"]):
            n["stage"] = ["第一章", "第二章"][i]
        self.p = append(self.root, "algebra", "create", "建档", "2024-11-01", plan=plan)

    def parse(self, text, **kw):
        return extract_record(text, [self.p], explicit_project="algebra", **kw)

    def test_finished_prefix_does_not_finish_current_chapter(self):
        for text in ("前一章学完了，第二章刚开始", "已经学完前 1 章，学到第二章矩阵乘法",
                     "【学习小结】前一章已学完，正在学第二章"):
            with self.subTest(text=text):
                r = self.parse(text)
                self.assertEqual(r["kind"], "progress")
                self.assertEqual((r["fields"]["completed"], r["fields"]["current"]), (1, "第二章"))
                self.assertNotIn("node", r["fields"])

    def test_no_credit_for_requests_templates_or_future_plans(self):
        for text in ("请帮我出一道向量加法练习，满分100分，做一次闭卷测验。",
                     "明天准备学完向量加法，做三道练习。",
                     "向量加法学完了吗？", "向量加法练习已推送，等待作答",
                     "你可以复制【学习小结】向量加法已学完",
                     "【学习小结】日期 YYYY-MM-DD\n项目：<学科名>\n知识点：向量加法\n活动：<学完 / 练习>"):
            with self.subTest(text=text):
                self.assertIsNone(self.parse(text))
        self.assertIsNone(self.parse("示范【学习小结】向量加法已学完", mode="marked"))

    def test_progress_requires_explicit_completion(self):
        for phrase in ("还没学完", "没有学完", "作业已完成", "感觉自己已经掌握了这节", "刚读完课本"):
            r = self.parse("【学习小结】向量加法" + phrase)
            self.assertNotIn((r or {}).get("kind"), ("finish", "progress", "quiz", "verify"))
        self.assertEqual(self.parse("今天学完了向量加法。")["kind"], "finish")

    def test_only_independent_score_with_real_task_can_change_mastery(self):
        texts = ("测验得分 99 分，题号：A", "闭卷测验得分 90 分",
                 "独立测验得分 90 分，题号：A，但看了提示", "未独立完成闭卷测验，得分 98 分，题号：A",
                 "提示练习得分 3/4\n下一步：闭卷复测，题号：P2",
                 "闭卷测验用了 30 分钟，试题满分 100 分，题号：A",
                 "今天阅读课本，学到 4/5 章，下一次进行闭卷测验，题号：A",
                 "闭卷自测，题号：A，第一题用到 $1/2 + 1/4$。")
        for text in texts:
            with self.subTest(text=text):
                r = self.parse("【学习小结】知识点：向量加法\n" + text)
                self.assertNotIn((r or {}).get("kind"), ("quiz", "verify"))
        actual = self.parse("【学习小结】向量加法，闭卷测验得分 8/10，题号 q-1")
        self.assertEqual((actual["kind"], actual["fields"]["task_id"], actual["fields"]["score"]),
                         ("quiz", "q-1", 80))

    def test_two_different_valid_tasks_required(self):
        for task, expected in (("Q1", 0), ("Q1", 0), ("Q2", 1)):
            text = f"【学习小结】项目：algebra\n知识点：向量加法\n闭卷独立测验，得分 90 分，题号：{task}\n错因：无\n下一步：复测。"
            import_text(self.root, text)
            p = load(self.root, "algebra")
            self.assertEqual(p["done"], expected)
            self.assertEqual(p["active_errors_count"], 0)
        self.assertEqual(len(stream(self.root, "algebra")), 3)

    def test_generic_symbols_and_review_plans_are_not_mistakes(self):
        for content in ("阅读向量加法的符号表", "复测全对", "错因：暂无", "错因：无。", "没有混淆，全部正确"):
            r = self.parse("【学习小结】向量加法练习\n" + content)
            self.assertEqual(r["errors_count"], 0)
            self.assertNotEqual(r["kind"], "review")

    def test_no_guessing_a_topic_from_chapter_or_project(self):
        r = self.parse("【学习小结】第二章，错因：遗漏条件。")
        self.assertEqual(r["kind"], "checkpoint")
        self.assertEqual(r["errors_count"], 0)
        self.assertIn("遗漏条件", r["note"])
        self.assertIsNone(self.parse("【学习小结】向量加法已经学完", explicit_node="does-not-exist"))

    def test_natural_summary_preserves_actual_error_details(self):
        r = self.parse("【学习小结】向量加法练习\n错因：漏掉负号\n场景：负坐标相加\n具体错法：照抄为正数\n正确步骤：逐项带符号相加")
        err = r["fields"]["errors"][0]
        self.assertEqual((err["trigger_case"], err["wrong_example"], err["correct_approach"]),
                         ("负坐标相加", "照抄为正数", "逐项带符号相加"))

    def cli(self, *args, success=True):
        import subprocess
        result = subprocess.run([sys.executable, "-B", "-S", BASE / "scripts/journey.py", "--data",
                                 self.root, *args], capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout if success else result.stderr

    def test_auto_record_same_note_different_tasks_and_practice_days(self):
        cmd = ("auto-record", "--project", "algebra", "--node", "vector", "--note", "独立完成本题")
        for day in ("2025-01-03", "2025-01-03", "2025-01-04"):
            self.cli(*cmd, "--kind", "practice", "--date", day)
        self.assertEqual(len(stream(self.root, "algebra")), 3)
        for task in ("T1", "T1", "T2"):
            self.cli(*cmd, "--kind", "quiz", "--score", "90", "--task-id", task, "--date", "2025-01-04")
        self.assertEqual(len(stream(self.root, "algebra")), 5)
        self.assertEqual(load(self.root, "algebra")["done"], 1)

    def test_cli_writes_rebuild_and_preserve_an_unrelated_dashboard(self):
        self.cli("log", "algebra", "finish", "vector", "--note", "本次已学完")
        html = self.root / "dashboard.html"
        self.assertIn("本次已学完", html.read_text(encoding="utf-8"))
        html.write_text("用户文件", encoding="utf-8")
        failure = self.cli("log", "algebra", "practice", "matrix", "--note", "应保留", success=False)
        self.assertIn("记录已保存", failure)
        self.assertEqual(stream(self.root, "algebra")[-1]["note"], "应保留")
        self.assertEqual(html.read_text(encoding="utf-8"), "用户文件")

    def test_entering_a_chapter_does_not_start_every_topic(self):
        plan = read(BASE / "templates/plan.json")
        plan["nodes"].append({**plan["nodes"][1], "id": "transpose", "title": "转置"})
        append(self.root, "algebra", "replan", "增加转置", "2024-12-15", plan=plan)
        p = append(self.root, "algebra", "progress", "学到矩阵", "2025-01-01",
                   by="stage", unit="章", completed=1, current="矩阵")
        self.assertEqual([n["study_status"] for n in p["nodes"]], ["completed", "in_progress", "not_started"])

    def test_future_work_is_not_past_evidence(self):
        self.assertEqual(self.parse("向量加法已学完，没有错误。")["kind"], "finish")
        self.assertIsNone(self.parse("我想学完向量加法练习，请给一份学习计划。"))
        r = self.parse("【学习小结】向量加法闭卷测验\n成绩与题号：95 分")
        self.assertEqual(r["kind"], "practice")

    def test_late_score_is_history_only(self):
        append(self.root, "algebra", "quiz", "独立解答", day="2025-02-01",
               node="vector", task_id="A", score=95)
        text = "【学习小结】2025-01-01 项目：algebra\n知识点：向量加法\n闭卷测验得分 50 分，题号：OLD。"
        result = import_text(self.root, text)
        self.assertEqual(result["record"]["kind"], "checkpoint")
        p = load(self.root, "algebra")
        self.assertIn("[原日期 2025-01-01]", p["history"][-1]["note"])
        self.assertEqual(p["nodes"][0]["score"], 95)

    def test_bound_chat_requires_answer_and_scoring_evidence(self):
        summary = "【学习小结】向量加法闭卷测验，题号：A，得分 100 分。"
        fields = dict(platform="chatgpt", capture_mode="nightly_sync")
        self.assertEqual(self.parse(summary, **fields)["kind"], "practice")
        full = summary + "\n作答摘要：两个坐标分别相加，得到 (1, 2)。\n评分依据：方法和两项数值均正确。"
        self.assertEqual(self.parse(full, **fields)["kind"], "quiz")

    def test_message_timestamp_and_tool_filter(self):
        msg = dict(role="user", text="【学习小结】向量加法练习", timestamp="2025-04-16T08:30:00")
        records = extract_from_messages([msg, dict(msg, role="tool")], [self.p], explicit_project="algebra")
        self.assertEqual([r["date"] for r in records], ["2025-04-16"])


if __name__ == "__main__":
    unittest.main()
