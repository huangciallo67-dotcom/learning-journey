import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
from ledger import STATES, append, atomic, encode, load, projects, read, replay, stream, validate
from journey import data_root
from views import dashboard, markdown, mermaid, periods, report


class Journey(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "个人 记录"
        self.plan = read(BASE / "templates/plan.json")
        self.pid = self.plan["id"]
        self.add("create", plan=self.plan)

    def add(self, kind, node=None, day="2024-12-31", note="真实练习摘要", **args):
        if node:
            args["node"] = node
        return append(self.root, self.pid, kind, note, day, **args)

    def assess(self, task, node="vector", score=92, **kw):
        return self.add("quiz", node, task_id=task, score=score, **kw)

    def master(self, node="vector"):
        self.assess("A", node)
        return self.add("verify", node, task_id="B", score=80)

    def cli(self, *args):
        env = dict(os.environ, LEARNING_JOURNEY_DATA=str(self.root))
        r = subprocess.run([sys.executable, "-B", BASE / "scripts/journey.py", *args],
                           capture_output=True, encoding="utf-8", env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_private_dir_resolution(self):
        with patch("pathlib.Path.home", return_value=self.root), patch.dict(os.environ, {"LEARNING_JOURNEY_DATA": ""}):
            self.assertEqual(data_root(), self.root.resolve() / "learning-data")
            destination = (self.root / "private").resolve()
            atomic(self.root / ".learning-journey/data-dir.txt", str(destination))
            self.assertEqual(data_root(), destination)
            os.environ["LEARNING_JOURNEY_DATA"] = str(self.root / "env")
            self.assertEqual(data_root(), (self.root / "env").resolve())
            self.assertEqual(data_root(self.root), self.root.resolve())

    def test_refuse_nested_data(self):
        for folder in [BASE, BASE / "data", BASE / "assets", BASE.parent]:
            with self.assertRaises(ValueError):
                data_root(folder)

    def test_source_import_is_idempotent(self):
        source = "opaque-demo-id"
        self.cli("log", self.pid, "read", "vector", "--note", "预习", "--source-id", source)
        with self.assertRaisesRegex(ValueError, "已登记"):
            self.add("practice", "vector", source_id=source)
        events = stream(self.root, self.pid)
        self.assertEqual(len(events), 2)
        self.assertNotIn(source, encode(events))
        self.assertEqual(replay(events)["done"], 0)

    def test_progress_and_assessment_are_independent(self):
        p = self.add("progress", completed=1, by="stage", unit="章", current="矩阵")
        self.assertEqual((p["learning"]["percent"], p["percent"], p["stage"]), (50, 0, "矩阵"))
        self.assertEqual(p["focus"], "matrix")
        self.assertIn("前置", p["next"])
        self.assertIn("1/2章", markdown(p, True))
        self.assertEqual(self.add("finish", "matrix")["learning"]["percent"], 100)
        self.assertEqual(self.add("review", "vector")["learning"]["percent"], 100)
        self.assertEqual(load(self.root,self.pid)["done"], 0)

    def test_provisional_plan_and_confirmed_scope(self):
        plan = {**self.plan, "course": dict(basis="自学",scope="入门两章",confirmed=False)}
        p = self.add("replan",plan=plan)
        self.assertTrue(p["learning"]["provisional"])
        self.assertIn("暂定",markdown(p,True))
        plan["course"]["confirmed"]=True
        self.assertFalse(self.add("replan",plan=plan)["learning"]["provisional"])
        plan["course"]["confirmed"]="yes"
        with self.assertRaises(ValueError):
            self.add("replan",plan=plan)

    def test_history_import_cli(self):
        self.cli("log",self.pid,"progress","--by","stage","--unit","章","--completed","1",
                 "--current","矩阵","--note","旧记录补记","--source-id","previous-study")
        p=json.loads(self.cli("show",self.pid))
        self.assertEqual((p["stage"],p["learning"]["percent"],p["assessed"]),("矩阵",50,0))
        self.assertIn("旧记录补记",Path(self.cli("dashboard")).read_text(encoding="utf-8"))

    def test_progress_rejects_bad_range(self):
        for count, current in [(3,None),(-1,None),(1,"向量")]:
            with self.assertRaises(ValueError):
                self.add("progress", completed=count, by="stage", unit="章", current=current)
        p = self.add("read", "vector")
        self.assertEqual(p["learning"]["done"], 0)
        self.assertEqual(self.master()["learning"]["done"], 1)
        self.assertEqual(self.assess("bad", score=40)["learning"]["done"], 1)

    def test_sync_sources_and_checkpoint(self):
        for source in ("codex","chatgpt"):
            self.cli("sync","bind",source,"--source",source,"--project",self.pid,
                     "--thread","demo-thread","--after","old","--time","22:30")
            self.cli("sync","advance",source,"--expected","old","--after","new")
            cfg=json.loads(self.cli("sync","status",source))
            self.assertEqual((cfg["after"],cfg["seq"],cfg["mode"]),("new",1,"marked"))
            self.assertTrue((self.root/"dashboard.html").is_file())
            self.assertNotIn("demo-thread",(self.root/"dashboard.html").read_text(encoding="utf-8"))

    def test_failed_sync_preserves_cursor(self):
        import sync
        from argparse import Namespace
        self.cli("sync","bind","study","--source","codex","--project",self.pid,
                 "--thread","demo-thread","--after","a","--time","21:30","--mode","explicit")
        args = Namespace(link="study",action="advance",expected="a",after="b")
        with patch("sync.dashboard",side_effect=OSError("disk full")), self.assertRaises(OSError):
            sync.run(self.root,args)
        args.expected="stale"
        with self.assertRaises(ValueError):
            sync.run(self.root,args)
        self.assertEqual(sync.binding(self.root,"study")["after"],"a")

    def test_roundtrip_and_isolation(self):
        self.add("practice", "vector", note="画图 ✓")
        plan = {**self.plan, "id": "two"}
        append(self.root, "two", "create", "第二门", plan=plan)
        self.assertEqual(len(projects(self.root)), 2)
        self.assertEqual(len(stream(self.root, "two")), 1)
        self.assertEqual(load(self.root, self.pid)["history"][1]["note"], "画图 ✓")
        with self.assertRaises(ValueError):
            self.add("create", plan=self.plan)

    def test_five_states_and_no_shortcut(self):
        self.assertEqual(len(STATES), 5)
        for kind, status in [("read","learning"), ("claim","learning"), ("practice","practiced")]:
            p = self.add(kind, "vector")
            self.assertEqual(p["nodes"][0]["status"], status)
            self.assertEqual(p["percent"], 0)
        self.assess("same")
        self.assertEqual(self.assess(" SAME ")["done"], 0)
        self.assertEqual(self.assess("new")["percent"], 50)

    def test_failure_requires_fresh_evidence(self):
        self.master()
        self.assertEqual(self.assess("bad", score=79.9)["weak"], ["vector"])
        self.assertEqual(self.assess("c")["done"], 0)
        self.assertEqual(self.assess("d")["done"], 1)

    def test_blocked_and_cascade(self):
        self.assertEqual(self.master("matrix")["done"], 0)
        self.assertEqual(self.master()["focus"], "matrix")
        self.assertEqual(self.master("matrix")["percent"], 100)
        p = self.add("review", "vector")
        self.assertEqual(p["done"], 0)
        self.assertEqual(p["weak"], ["vector", "matrix"])
        self.assertEqual(self.master()["done"], 1)

    def test_no_invalid_plan_or_score(self):
        for value in ("../bad","CON","con","Bad","a/b",""):
            with self.assertRaises(ValueError):
                validate({**self.plan, "id": value})
        for dep in (["matrix"],["vector"],["lost"]):
            plan = copy.deepcopy(self.plan)
            plan["nodes"][0]["requires"] = dep
            with self.assertRaises(ValueError):
                validate(plan)
        for score in (True, -1, 101, float("nan"), None):
            with self.assertRaises(ValueError):
                self.assess("bad", score=score)
        with self.assertRaises(ValueError):
            self.add("quiz", "vector", score=100)
        self.assertEqual(len(stream(self.root, self.pid)), 1)

    def test_pause_resume_goal(self):
        self.add("goal", note="新目标")
        self.add("pause")
        with self.assertRaises(ValueError):
            self.add("read", "vector")
        p = self.add("resume")
        self.assertEqual(p["goal"], "新目标")
        self.assertIsNone(p["last"])

    def test_replan_retains_history(self):
        self.master()
        revised = copy.deepcopy(self.plan)
        revised["nodes"].pop()
        p = self.add("replan", plan=revised)
        self.assertEqual(p["percent"], 100)
        self.assertEqual(p["history"][-2]["total"], 2)
        self.assertEqual(stream(self.root, self.pid)[0]["plan"], self.plan)

    def test_interrupted_write_preserves_history(self):
        path = self.root / "projects" / self.pid
        first = path / "00000001.json"
        original = first.read_bytes()
        with patch("ledger.os.replace", side_effect=OSError("disk error")), self.assertRaises(OSError):
            self.add("practice", "vector")
        self.assertEqual(list(path.iterdir()), [first])
        self.add("read", "vector")
        self.assertEqual(first.read_bytes(), original)
        with self.assertRaises(FileExistsError):
            atomic(first, "refuse")

    def test_gaps_and_lock(self):
        folder = self.root / "projects" / self.pid
        lock = folder.with_suffix(".lock")
        lock.mkdir()
        with self.assertRaises(ValueError):
            self.add("practice", "vector")
        lock.rmdir()
        atomic(folder / "00000003.json", encode({"seq": 3}))
        with self.assertRaises(ValueError):
            self.add("read", "vector")

    def test_reports_across_new_year(self):
        self.master()
        p = self.assess("bad", score=40, day="2025-01-02")
        d = date(2025, 1, 5)
        r = periods(p, d)
        self.assertIn("净变化 +1", r["上月"])
        self.assertIn("净变化 -1", r["本月"])
        self.assertIn("测评 3 次", r["本周"])
        self.assertIn("40 分", report([p],"week",d))
        with self.assertRaises(ValueError):
            self.add("practice", "vector")

    def test_dashboard_escaping_and_rebuild(self):
        text = '</script><script>alert("⚠")</script>'
        p = self.add("read","vector",note=text)
        file = dashboard(self.root,[p])
        page = file.read_text(encoding="utf-8")
        self.assertNotIn(text,page)
        self.assertNotIn("fetch(",page)
        self.assertNotIn("<script src",page)
        self.assertIn('<svg id="graph"',page)
        self.assertEqual(page, dashboard(self.root,projects(self.root)).read_text(encoding="utf-8"))
        payload = json.loads(page.split('id="data">')[1].split("</script>")[0])
        self.assertEqual(payload["projects"][0]["history"][-1]["note"], text)

    def test_protect_other_html(self):
        path = self.root / "dashboard.html"
        atomic(path,"personal")
        with self.assertRaises(ValueError):
            dashboard(self.root,[])
        self.assertEqual(path.read_text(), "personal")

    def test_cli_and_exports(self):
        self.cli("log", self.pid, "practice", "vector", "--note", "独立画图")
        p = json.loads(self.cli("show",self.pid))
        self.assertIn("独立画图", markdown(p,True))
        for cmd in [("brief",self.pid),("export",self.pid,"md"),("export",self.pid,"mermaid")]:
            text = Path(self.cli(*cmd)).read_text(encoding="utf-8")
            self.assertIn("向量加法", text)
        self.assertIn("k_vector --> k_matrix",mermaid(p))
        obj = read(Path(self.cli("export",self.pid,"json")))
        self.assertEqual(replay(obj["events"]),p)
        self.assertTrue(Path(self.cli("dashboard")).is_file())

    def test_example_end_to_end(self):
        demo = self.root.parent / "演示"
        subprocess.run([sys.executable,"-B",BASE / "examples/demo.py",demo],
                       check=True,capture_output=True)
        p = load(demo,"intuition")
        self.assertEqual((p["done"],p["percent"],p["focus"]),(2,33,"area"))
        self.assertEqual({n["status"] for n in p["nodes"]},set(STATES))
        self.assertEqual(p["learning"]["percent"], 50)
        self.assertTrue((demo / "dashboard.html").is_file())


if __name__ == "__main__":
    unittest.main()
