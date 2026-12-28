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
            self.assertEqual((cfg["after"],cfg["seq"],cfg["mode"]),("new",1,"smart"))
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

    def test_three_level_hierarchy_and_chapter_rollup(self):
        rich_plan = {
            "id": "linalg",
            "name": "线性代数进阶",
            "goal": "掌握行列式与方程组计算",
            "chapters": [
                {"id": "ch1", "title": "第一章 行列式", "summary": "定义、性质与展开"},
                {"id": "ch2", "title": "第二章 方程组", "summary": "秩与通解"},
            ],
            "nodes": [
                {"id": "det1", "stage": "第一章 行列式", "module": "基础", "title": "二三阶行列式与逆序数",
                 "summary": "逆序数与对角线法则", "requires": [], "task": "手算逆序数与三阶行列式。"},
                {"id": "det2", "stage": "第一章 行列式", "module": "化简", "title": "行列式性质与按行展开",
                 "summary": "性质化上三角与代数余子式展开", "requires": ["det1"], "task": "用性质化简四阶行列式。"},
                {"id": "sys1", "stage": "第二章 方程组", "module": "解结构", "title": "基础解系与通解",
                 "summary": "自由变量与齐次基础解系", "requires": ["det2"], "task": "写出基础解系。"},
            ],
        }
        append(self.root, "linalg", "create", "建三层计划", day="2026-12-20", plan=rich_plan)
        p = append(self.root, "linalg", "progress", "学完第一章", day="2026-12-21",
                   by="stage", unit="章", completed=1, current="第二章 方程组")
        ch1, ch2 = p["chapters"]
        self.assertEqual((ch1["study_percent"], ch1["mastery_percent"], ch1["pseudo_mastery"]), (100, 0, True))
        self.assertEqual(ch1["unassessed_count"], 2)
        self.assertEqual(ch2["study_percent"], 0)
        self.assertEqual(p["nodes"][0]["study_status"], "completed")
        self.assertEqual(p["nodes"][0]["mastery_status"], "unassessed")
        self.assertEqual(p["nodes"][2]["study_status"], "in_progress")
        self.assertIsNotNone(p["nodes"][0]["next_review"])

        # Independent mastery on det1 updates chapter rollup without inflating det2
        append(self.root, "linalg", "quiz", "独立1", day="2026-12-22", node="det1", score=90, task_id="d1a")
        p = append(self.root, "linalg", "verify", "独立2", day="2026-12-23", node="det1", score=95, task_id="d1b")
        self.assertEqual(p["chapters"][0]["mastery_percent"], 50)
        self.assertEqual(p["nodes"][0]["mastery_status"], "mastered")
        self.assertEqual(p["nodes"][1]["mastery_status"], "unassessed")

    def test_error_pattern_frequency_and_desensitization_flow(self):
        # Record same pitfall twice -> repeat_count increments to 2
        self.cli("error", "add", self.pid, "vector", "--date", "2025-01-01", "--category", "参数/边界分类遗漏",
                 "--symptom", "参数特殊值未单独讨论", "--tip", "先找使主元为零的参数临界值",
                 "--platform", "codex", "--capture-mode", "auto_agent")
        self.cli("error", "add", self.pid, "vector", "--date", "2025-01-01", "--category", "参数/边界分类遗漏",
                 "--symptom", "参数特殊值未单独讨论", "--tip", "先找使主元为零的参数临界值",
                 "--platform", "chatgpt", "--capture-mode", "nightly_sync")
        # Also verify custom category extension works
        self.cli("error", "add", self.pid, "matrix", "--date", "2025-01-01", "--category", "手写排版易串行",
                 "--symptom", "矩阵元素对齐混乱导致抄错数", "--tip", "每列留足空格对齐")
        p = load(self.root, self.pid)
        ep = next(e for e in p["error_patterns"] if e["node"] == "vector")
        self.assertEqual((ep["repeat_count"], ep["status"]), (2, "active"))
        self.assertEqual(p["nodes"][0]["mastery_status"], "weak")
        self.assertTrue(any(e["category"] == "手写排版易串行" for e in p["error_patterns"]))

        # Pass 1st independent quiz -> auto advances active -> improving
        self.assess("t1", "vector", score=88, day="2025-01-01")
        p = load(self.root, self.pid)
        ep = next(e for e in p["error_patterns"] if e["node"] == "vector")
        self.assertEqual(ep["status"], "improving")

        # Pass 2nd distinct verify -> mastered & auto advances improving -> resolved
        self.add("verify", "vector", task_id="t2", score=94, day="2025-01-02")
        p = load(self.root, self.pid)
        ep = next(e for e in p["error_patterns"] if e["node"] == "vector")
        self.assertEqual(ep["status"], "resolved")
        self.assertEqual(p["resolved_errors_count"], 1)

        # Explicit error status CLI update on custom error
        mat_ep = next(e for e in p["error_patterns"] if e["node"] == "matrix")
        self.cli("error", "status", self.pid, mat_ep["id"], "resolved", "--note", "连续三题书写清晰无抄错")
        p2 = load(self.root, self.pid)
        self.assertEqual(next(e for e in p2["error_patterns"] if e["id"] == mat_ep["id"])["status"], "resolved")

    def test_smart_dual_mode_extractor_and_fingerprint_dedup(self):
        import extractor
        import import_clipboard

        projs = projects(self.root)
        # 1. Marked summary mode
        marked_text = (
            "【学习小结】日期 2025-01-03\n"
            "项目：algebra\n"
            "知识点：向量加法\n"
            "活动与独立程度：闭卷独立测验，得分 72 分，题号 v-quiz-1\n"
            "错因类别：符号/计算粗心\n"
            "错因：坐标分量相加时漏掉负号\n"
            "避坑口诀：先圈出每个负号再逐维相加\n"
        )
        rec = extractor.extract_record(marked_text, projs, mode="marked", platform="chatgpt")
        self.assertIsNotNone(rec)
        self.assertEqual((rec["kind"], rec["node_id"], rec["fields"]["score"]), ("quiz", "vector", 72.0))
        self.assertEqual(rec["fields"]["errors"][0]["category"], "符号/计算粗心")

        # 2. Unmarked natural dialogue mode (no magic prefix required!)
        natural_text = "今天复习线性代数核心直觉的矩阵乘法，做习题练习时发现参数特殊值漏讨论，步骤跳步导致格式不规范。"
        rec2 = extractor.extract_record(natural_text, projs, mode="smart", platform="deepseek")
        self.assertIsNotNone(rec2)
        self.assertEqual((rec2["project_id"], rec2["node_id"]), (self.pid, "matrix"))
        self.assertGreaterEqual(rec2["errors_count"], 1)

        # 3. Dev noise & casual chat MUST be rejected (0 false positives)
        self.assertIsNone(extractor.extract_record("今天天气不错，中午吃什么？", projs, mode="smart"))
        dev_noise = (
            "请查看 D:\\repo\\test_app.py 的 git diff，刚才跑 unittest 回归测试 148 项通过，"
            "线性代数矩阵乘法模块在 MCP server 沙盒里没有报错。"
        )
        self.assertIsNone(extractor.extract_record(dev_noise, projs, mode="smart"))

        # 4. auto-record CLI + fingerprint deduplication
        out1 = self.cli("auto-record", "--text", natural_text, "--platform", "antigravity")
        self.assertIn("已自动存档", out1)
        out2 = self.cli("auto-record", "--text", natural_text, "--platform", "antigravity")
        self.assertIn("已跳过重复存档", out2)
        self.assertEqual(len(stream(self.root, self.pid)), 2)

        # 5. Clipboard importer deduplicates the same content too
        res_dup = import_clipboard.import_text(self.root, natural_text, platform="clipboard")
        self.assertEqual(res_dup["status"], "duplicate")
        res_new = import_clipboard.import_text(self.root, marked_text, platform="chatgpt")
        self.assertEqual(res_new["status"], "ok")
        self.assertEqual(len(stream(self.root, self.pid)), 3)

    def test_auto_sync_incremental_and_failure_preserves_cursor(self):
        import auto_sync

        inbox = self.root / "sync" / "inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        web_json = inbox / "chatgpt.json"
        web_json.write_text(
            encode(
                [
                    {"id": "m1", "timestamp": "2025-01-01T20:00:00", "role": "user", "text": "旧消息不应重复导入"},
                    {
                        "id": "m2",
                        "timestamp": "2025-01-02T21:00:00",
                        "role": "assistant",
                        "text": "今天复习线性代数核心直觉的向量加法，已学完并完成习题练习，符号粗心需要多核对正负号。",
                    },
                ]
            ),
            encoding="utf-8",
        )
        cfg = {
            "version": 1,
            "sources": [
                {
                    "name": "web-ok",
                    "type": "web",
                    "enabled": True,
                    "platform": "chatgpt",
                    "project": self.pid,
                    "mode": "smart",
                    "bridge_type": "inbox_file",
                    "inbox_file": str(web_json),
                    "after": "m1",
                },
                {
                    "name": "web-fail",
                    "type": "web",
                    "enabled": True,
                    "platform": "gemini",
                    "project": self.pid,
                    "mode": "smart",
                    "bridge_type": "command",
                    "command": [sys.executable, "-c", "import sys; sys.exit(2)"],
                    "after": "keep-me",
                },
            ],
        }
        atomic(self.root / "sync" / "sources.json", encode(cfg), replace=True)

        res1 = auto_sync.run_sync(self.root)
        self.assertEqual(res1["status"], "partial")
        self.assertEqual(res1["added"], 1)
        self.assertEqual(stream(self.root, self.pid)[-1]["kind"], "checkpoint")
        # web-ok cursor advanced to m2; web-fail preserved empty/old cursor
        ok_ckpt = read(self.root / "sync" / "checkpoints" / "web-ok.json")
        self.assertEqual(ok_ckpt["cursor"], "m2")
        self.assertFalse((self.root / "sync" / "checkpoints" / "web-fail.json").exists())

        # Re-running sync adds 0 duplicates
        res2 = auto_sync.run_sync(self.root)
        self.assertEqual(res2["added"], 0)

    def test_v1_legacy_data_lossless_migration(self):
        # Simulate pure v1 events on disk with zero v2 keys
        legacy_dir = self.root / "projects" / "legacy"
        legacy_dir.mkdir(parents=True, exist_ok=True)
        e1 = {
            "version": 1, "seq": 1, "date": "2025-01-01", "kind": "create",
            "note": "v1 建项", "recorded": "2025-01-01T10:00:00+08:00",
            "plan": {
                "id": "legacy", "name": "旧版线性代数", "goal": "期末复习",
                "nodes": [
                    {"id": "n1", "stage": "第一章", "module": "基础", "title": "行列式", "requires": [], "task": "算二阶"},
                    {"id": "n2", "stage": "第二章", "module": "易错", "title": "参数讨论", "requires": ["n1"], "task": "分情况"},
                ],
            },
        }
        e2 = {
            "version": 1, "seq": 2, "date": "2025-01-02", "kind": "review", "node": "n2",
            "note": "参数特殊值漏讨论，证明格式不规范", "recorded": "2025-01-02T11:00:00+08:00",
        }
        f1, f2 = legacy_dir / "00000001.json", legacy_dir / "00000002.json"
        atomic(f1, encode(e1))
        atomic(f2, encode(e2))
        b1, b2 = f1.read_bytes(), f2.read_bytes()

        p = load(self.root, "legacy")
        self.assertEqual(len(p["chapters"]), 2)
        self.assertEqual(p["nodes"][0]["mastery_status"], "unassessed")
        self.assertEqual(p["nodes"][1]["mastery_status"], "weak")
        # Legacy review auto-synthesizes inferred error pattern when no explicit errors exist
        self.assertEqual(len(p["error_patterns"]), 1)
        self.assertTrue(p["error_patterns"][0]["inferred"])
        # Original v1 files remain byte-for-byte identical
        self.assertEqual((f1.read_bytes(), f2.read_bytes()), (b1, b2))

    def test_v2_svg_dashboard_report_and_security(self):
        self.cli("error", "add", self.pid, "vector", "--category", "符号/计算粗心",
                 "--symptom", "负号漏写", "--tip", "逐项复查正负号")
        p = load(self.root, self.pid)
        file = dashboard(self.root, [p])
        page = file.read_text(encoding="utf-8")
        for token in (
            '<!doctype html><!-- learning-journey -->',
            "default-src 'none'",
            'id="graph"',
            'id="diagnostics"',
            'id="error-bar-wrap"',
            'id="error-donut-wrap"',
            'id="rhythm-wrap"',
            'id="chapter-chart-wrap"',
            'id="chapter-tree"',
            'id="top3-list"',
            'id="sync-pill"',
        ):
            self.assertIn(token, page)
        self.assertNotIn("fetch(", page)
        self.assertNotIn("<script src", page)
        self.assertNotIn("https://cdn", page)
        payload = json.loads(page.split('id="data">')[1].split("</script>")[0])
        self.assertEqual(payload["version"], 2)
        an = payload["projects"][0]["analytics"]
        self.assertEqual(len(an["activity_30d"]), 30)
        self.assertEqual(set(an["periods"]), {"week", "month", "all"})
        self.assertEqual(len(an["error_distribution"]), 1)

    def test_content_outline_formulas_and_mistake_anatomy(self):
        import extractor

        # 1. Auto-capture LaTeX formulas ($...$, $$...$$, \(...\), \[...\]) & reject currency
        sample = (
            "今天复习线性代数核心直觉的向量加法，做了练习。"
            "特征方程：$$\\det(\\lambda E - A) = 0$$ 其中 λ 为特征值，仅适用于 n 阶方阵。"
            "伴随公式：$A A^* = |A| E$，还有 \\(x_j = \\frac{D_j}{D}\\) 与 \\[|kA| = k^n |A|\\]。"
            "注意不要把 $100 美元或重复的 $A A^* = |A| E$ 当成新公式。"
        )
        captured = extractor.extract_formulas_from_text(sample)
        latexes = [f["latex"] for f in captured]
        self.assertIn(r"\det(\lambda E - A) = 0", latexes)
        self.assertIn(r"A A^* = |A| E", latexes)
        self.assertIn(r"x_j = \frac{D_j}{D}", latexes)
        self.assertIn(r"|kA| = k^n |A|", latexes)
        self.assertEqual(len(latexes), len(set(latexes)))  # deduplicated
        self.assertFalse(any("100" in x for x in latexes))

        # 2. auto-record merges auto-captured formulas into node.content_outline.formulas
        out = self.cli("auto-record", "--text", sample, "--platform", "chatgpt")
        self.assertIn("已自动存档", out)
        p = load(self.root, self.pid)
        vec_formulas = p["nodes"][0]["content_outline"]["formulas"]
        self.assertGreaterEqual(len(vec_formulas), 4)

        # 3. Mistake Anatomy fields round-trip & enrich via error_update without inflating repeat_count
        self.cli(
            "error", "add", self.pid, "vector", "--category", "符号/计算粗心",
            "--symptom", "交换两行漏写负号", "--tip", "交换前先写 (-1)",
            "--trigger-case", "四阶行列式三角化简",
            "--wrong-example", "r1 <-> r2 后直接照抄原符号",
            "--correct-approach", "先补写负号再做行交换",
            "--formula-latex", r"\begin{vmatrix} c & d \\ a & b \end{vmatrix} = -\begin{vmatrix} a & b \\ c & d \end{vmatrix}",
        )
        p1 = load(self.root, self.pid)
        ep = next(e for e in p1["error_patterns"] if e["symptom"] == "交换两行漏写负号")
        self.assertEqual((ep["repeat_count"], ep["trigger_case"]), (1, "四阶行列式三角化简"))
        self.assertIn("r1 <-> r2", ep["wrong_example"])

        # Enrich via error_update keeps repeat_count == 1
        self.cli(
            "error", "status", self.pid, ep["id"], "active", "--note", "补充完整判断标准",
            "--correct-approach", "每次行交换都在最左端补 (-1) 并于行尾标 r_i <-> r_j",
        )
        p2 = load(self.root, self.pid)
        ep2 = next(e for e in p2["error_patterns"] if e["id"] == ep["id"])
        self.assertEqual(ep2["repeat_count"], 1)
        self.assertIn("r_i <-> r_j", ep2["correct_approach"])

        # 4. Offline dashboard contains native offline math renderer & zero external MathJax/KaTeX CDN
        page = dashboard(self.root, [p2]).read_text(encoding="utf-8")
        for token in (
            "parseMath", "renderFormulaCard", "renderRichText", "m-xarrow",
            "复制 LaTeX", "anatomy-grid", "err-tip-visible", "定位到知识树", "report-footnote",
        ):
            self.assertIn(token, page)
        for forbidden in ("mathjax", "katex", "cdn.jsdelivr", "cdnjs.cloudflare"):
            self.assertNotIn(forbidden, page.lower())

    def test_markdown_split_modes_incremental_sync(self):
        import auto_sync

        notes_dir = self.root / "notes"
        notes_dir.mkdir(parents=True, exist_ok=True)
        table_md = notes_dir / "progress.md"
        table_md.write_text(
            "# 进度表\n\n| 日期 | Day | 内容 | 备注 |\n| :--- | :--- | :--- | :--- |\n"
            "| 2025-01-02 | Day 1 | 向量加法 完整打卡（复习 5/5） | 历史旧行不应重复导入 |\n",
            encoding="utf-8",
        )
        headings_md = notes_dir / "cheatsheet.md"
        headings_md.write_text(
            "# 小抄\n\n## 1. 旧章节\n- 线性变换历史旧记录不应导入。\n",
            encoding="utf-8",
        )
        cfg = {
            "version": 1,
            "sources": [
                {
                    "name": "md-table",
                    "type": "local",
                    "enabled": True,
                    "platform": "antigravity",
                    "project": self.pid,
                    "mode": "smart",
                    "split_mode": "table_rows",
                    "start_from_now": True,
                    "path": str(table_md),
                },
                {
                    "name": "md-headings",
                    "type": "local",
                    "enabled": True,
                    "platform": "antigravity",
                    "project": self.pid,
                    "mode": "smart",
                    "split_mode": "headings",
                    "start_from_now": True,
                    "path": str(headings_md),
                },
            ],
        }
        (self.root / "sync").mkdir(parents=True, exist_ok=True)
        (self.root / "sync" / "sources.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")

        # First run seeds existing blocks without importing history
        r0 = auto_sync.run_sync(self.root)
        self.assertEqual(r0["added"], 0)

        # Append one brand-new table row and one brand-new ## heading section (advance mtime explicitly)
        import os, time
        now_t = time.time() + 5
        table_md.write_text(
            table_md.read_text(encoding="utf-8")
            + "| 2025-01-03 | Day 2 | 向量加法 完整打卡（复习 4/5；选词 2/2） | 需巩固符号粗心 |\n",
            encoding="utf-8",
        )
        headings_md.write_text(
            headings_md.read_text(encoding="utf-8")
            + "\n## 2. 线性变换微课第 1 节\n- 已学完线性变换基础，打卡全对，演练路径 C:\\demo\\app.py 通过。\n",
            encoding="utf-8",
        )
        os.utime(table_md, (now_t, now_t))
        os.utime(headings_md, (now_t, now_t))

        r1 = auto_sync.run_sync(self.root)
        self.assertEqual(r1["added"], 2)
        # Re-running with no changes imports 0 duplicates
        r2 = auto_sync.run_sync(self.root)
        self.assertEqual(r2["added"], 0)

        # Real-time auto-record right after updating markdown acknowledges new block so nightly sync skips duplicate
        now_t2 = time.time() + 10
        table_md.write_text(
            table_md.read_text(encoding="utf-8")
            + "| 2025-01-04 | Day 3 | 向量加法 完整打卡（复习 5/5） | 实时钩子已写入 |\n",
            encoding="utf-8",
        )
        os.utime(table_md, (now_t2, now_t2))
        self.cli(
            "auto-record", "--project", self.pid, "--node", "vector", "--kind", "practice",
            "--note", "Day 3 实时自动存档完成", "--platform", "antigravity", "--capture-mode", "auto_agent",
        )
        r3 = auto_sync.run_sync(self.root)
        self.assertEqual(r3["added"], 0)


if __name__ == "__main__":
    unittest.main()
