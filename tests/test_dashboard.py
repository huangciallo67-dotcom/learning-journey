"""Offline overview, study evidence and reporting boundaries."""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
from auto_sync import record_sync_status
from ledger import append, read, stream
from views import analytics, dashboard, markdown


class Dashboard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "学习资料"
        self.plan = read(BASE / "templates/plan.json")
        self.pid = self.plan["id"]
        self.add("create", "2024-12-20", plan=self.plan)

    def add(self, kind, day, note="记一笔", **fields):
        self.p = append(self.root, self.pid, kind, note, day, **fields)

    def page(self):
        html = dashboard(self.root, [self.p]).read_text(encoding="utf-8")
        return html, json.loads(html.split('id="data">')[1].split("</script>")[0])

    def test_recent_window_is_not_reset_on_monday(self):
        self.add("finish", "2024-12-30", node="vector")
        self.add("practice", "2024-12-31", node="matrix")
        self.add("quiz", "2025-01-05", node="vector", task_id="q", score=92)
        report = analytics(self.p, date(2025, 1, 6))
        self.assertEqual(report["recent"]["range"], "2024-12-31 至 2025-01-06")
        self.assertEqual(report["recent"]["previous"]["studied_delta"], 1)
        self.assertEqual(report["recent"]["current"]["studied_delta"], 0)
        self.assertEqual(report["recent"]["current"]["activity_count"], 2)
        self.assertEqual(report["periods"]["week"]["current"]["activity_count"], 0)
        self.assertEqual(report["periods"]["month"]["current"]["scores"], [92])

    def test_editing_error_notes_does_not_count_as_study(self):
        self.add("error", "2024-12-24", node="vector", category="符号", symptom="正负号遗漏")
        eid = self.p["error_patterns"][0]["id"]
        self.add("practice", "2024-12-25", "练习向量减法", node="vector")
        self.add("error_update", "2025-01-02", "修订旧错题说明",
                 error_id=eid, status="active", tip="先画箭头")
        self.assertEqual(self.p["last"], "2024-12-25")
        self.assertEqual(self.p["error_patterns"][0]["last_seen"], "2024-12-24")
        report = analytics(self.p, date(2025, 1, 2))
        self.assertEqual(report["recent"]["current"]["activity_count"], 0)
        self.assertEqual(report["activity_30d"][-1]["total"], 0)
        self.assertIn("修订旧错题说明", markdown(self.p))
        self.assertNotIn("修订旧错题说明", markdown(self.p, brief=True))
        _, data = self.page()
        self.assertEqual(data["projects"][0]["recent_seqs"], [3])

    def test_position_is_not_an_exercise_or_mastery(self):
        self.add("practice", "2024-12-24", node="vector")
        self.add("progress", "2025-01-01", "第一章已学完", by="stage", completed=1,
                 unit="章", current=self.plan["nodes"][1]["stage"])
        self.add("replan", "2025-01-02", plan=self.plan)
        week = analytics(self.p, date(2025, 1, 2))["recent"]["current"]
        self.assertTrue(week["replanned"])
        self.assertEqual((week["progress_updates"], week["activity_count"], week["tests"]), (1, 0, 0))
        self.assertIn("待测", markdown(self.p, brief=True))
        self.assertIn("第一章已学完", markdown(self.p, brief=True))
        _, data = self.page()
        self.assertEqual(data["projects"][0]["recent_seqs"], [2, 3])

    def test_count_resolutions_separately_from_recurrences(self):
        fields = dict(node="vector", category="计算", symptom="漏负号")
        self.add("error", "2024-12-21", **fields)
        eid = self.p["error_patterns"][0]["id"]
        self.add("error_update", "2024-12-22", error_id=eid, status="resolved")
        self.add("error", "2025-01-02", **fields)
        self.add("error_update", "2025-01-03", error_id=eid, status="resolved")
        cur = analytics(self.p, date(2025, 1, 4))["recent"]["current"]
        self.assertEqual((cur["resolved_delta"], cur["exposed_count"]), (1, 1))

    def test_missing_files_not_reported_as_success_or_exposed(self):
        self.add("read", "2024-12-24", node="vector", source_id="private-thread")
        before = stream(self.root, self.pid)
        record_sync_status(self.root, "nightly_sync", "ok", message="private-status",
                           sources=[dict(name="private-a", status="ok", detail="待导入文件尚未生成：private.json"),
                                    dict(name="private-b", status="waiting")])
        page, data = self.page()
        self.assertEqual(data["sync_status"]["waiting"], 2)
        for word in ("private.", "private-", before[-1]["source_digest"], "fetch(", "<script src="):
            self.assertNotIn(word, page)
        self.assertEqual(before, stream(self.root, self.pid))
        self.assertIn('id="project-switch"', page)
        self.assertIn('data-period="recent"', page)


if __name__ == "__main__":
    unittest.main()
