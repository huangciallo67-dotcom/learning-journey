"""Regressions for incremental reads, duplicate handling and private sync state."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import auto_sync
from extractor import is_duplicate, remember_fingerprint
from ledger import append, atomic, encode, load, read, stream


class SyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "私有档案"
        self.sync = self.root / "sync"
        self.cfg = self.sync / "sources.json"
        self.notes = Path(tmp.name) / "学习笔记"
        self.notes.mkdir()
        self.plan = read(BASE / "templates/plan.json")
        self.pid = self.plan["id"]
        append(self.root, self.pid, "create", "测试", day="2024-10-01", plan=self.plan)

    def local(self, **params):
        return {**dict(type="local", name="cli", mode="marked", project=self.pid,
                       path=str(self.notes), start_from_now=True), **params}

    def web(self, **params):
        return {**dict(type="web", name="web", mode="marked", project=self.pid, platform="chatgpt",
                       bridge_type="inbox_file", inbox_file=str(self.notes / "web.json")), **params}

    def sources(self, *config):
        atomic(self.cfg, encode(dict(sources=config)), replace=True)

    def snapshot(self):
        return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def log(self, *messages, name="course.jsonl"):
        file = self.notes / name
        with file.open("a", encoding="utf-8") as out:
            for msg in messages:
                out.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.touch(file)
        return file

    def touch(self, file):
        t = file.stat().st_mtime + 2
        os.utime(file, (t, t))

    @staticmethod
    def msg(i, text=None):
        return dict(id=str(i), role="user", text=text or f"【学习小结】向量加法练习第 {i} 题已提交。")

    def test_dry_run_writes_nothing_including_default_config(self):
        before = self.snapshot()
        result = auto_sync.run_sync(self.root, dry_run=True)
        self.assertEqual(result["added"], 0)
        self.assertEqual(before, self.snapshot())
        self.assertFalse(self.sync.exists())

    def test_first_snapshot_then_append_one_never_imports_old_messages(self):
        self.sources(self.local())
        self.log(self.msg("old"))
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 0)
        self.log(self.msg("new"))
        before = self.snapshot()
        preview = auto_sync.run_sync(self.root, dry_run=True)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(preview["added"], 1)
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 1)
        self.assertIn("new", stream(self.root, self.pid)[-1]["note"])
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 0)

    def test_jsonl_valid_trailing_message_waits_for_completion(self):
        self.sources(self.local(start_from_now=False))
        f = self.log(self.msg(1))
        raw = json.dumps(self.msg(2), ensure_ascii=False)
        with f.open("a", encoding="utf-8") as out:
            out.write(raw[:12])
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 1)
        with f.open("a", encoding="utf-8") as out:
            out.write(raw[12:] + "\n")
        self.touch(f)
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 1)
        self.assertEqual(len(stream(self.root, self.pid)), 3)

    def test_legacy_checkpoint_uses_real_message_times(self):
        self.sources(self.local())
        f = self.log(dict(self.msg("old"), timestamp="2024-12-25T10:00:00Z"),
                     dict(self.msg("new"), timestamp="2024-12-27T10:00:00Z"))
        auto_sync._save_checkpoint(self.root, "cli", {"seen_files": {str(f): 1735171200.0}})
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 1)
        self.assertIn("new", stream(self.root, self.pid)[-1]["note"])

    def test_json_export_only_imports_appended_messages(self):
        self.sources(self.local())
        f = self.notes / "messages.json"
        atomic(f, encode([self.msg(1)]))
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 0)
        atomic(f, encode([self.msg(1), self.msg(2)]), replace=True)
        self.touch(f)
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 1)

    def test_tool_messages_are_not_learning_records(self):
        self.sources(self.local(start_from_now=False))
        self.log({"type": "response_item", "payload": {"type": "function_call_output",
                  "content": [{"type": "output_text", "text": self.msg("tool")["text"]}]}},
                 {"type": "response_item", "payload": {"type": "message", "role": "assistant",
                  "phase": "commentary", "content": [{"type": "output_text", "text": self.msg("tmp")["text"]}]}},
                 {"type": "response_item", "payload": {"type": "message", "role": "assistant",
                  "phase": "final_answer", "content": [{"type": "output_text", "text": self.msg("ok")["text"]}]}})
        result = auto_sync.run_sync(self.root)
        self.assertEqual(result["added"], 1)
        self.assertIn("ok", stream(self.root, self.pid)[-1]["note"])

    def test_marked_web_file_not_accepted_by_generic_smart_inbox(self):
        self.sources(self.local(mode="smart", start_from_now=False), self.web(after="old"))
        atomic(self.notes / "web.json", encode([self.msg("old"), self.msg(2, "向量加法今天练习了几道题。"), self.msg(3)]))
        result = auto_sync.run_sync(self.root)
        self.assertEqual([s["added"] for s in result["sources"]], [0, 1])
        self.assertEqual(stream(self.root, self.pid)[-1]["platform"], "chatgpt")

    def test_waiting_for_web_dump_preserves_cursor(self):
        self.sources(self.web())
        checkpoint = auto_sync._checkpoint_path(self.root, "web")
        atomic(checkpoint, encode(dict(cursor="m1")))
        before = checkpoint.read_bytes()
        result = auto_sync.run_sync(self.root)
        self.assertEqual(result["sources"][0]["status"], "waiting")
        self.assertEqual(checkpoint.read_bytes(), before)

    def test_unreadable_checkpoint_is_not_overwritten(self):
        self.sources(self.local(start_from_now=False))
        self.log(self.msg(1))
        checkpoint = auto_sync._checkpoint_path(self.root, "cli")
        atomic(checkpoint, "{")
        result = auto_sync.run_sync(self.root)
        self.assertEqual(result["status"], "deferred")
        self.assertEqual(checkpoint.read_bytes(), b"{")
        self.assertEqual(len(stream(self.root, self.pid)), 1)

    def test_realtime_record_never_acknowledges_unrelated_table_row(self):
        f = self.notes / "log.md"
        header = "|日期|内容|\n|----|----|\n"
        self.sources(self.local(path=str(f), mode="smart", split_mode="table_rows"))
        atomic(f, header)
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 0)
        atomic(f, header + "|Day 3|今天练习向量加法|\n|Day 4|今天练习矩阵乘法|\n", replace=True)
        self.touch(f)
        auto_sync.acknowledge_markdown_sources(self.root, self.pid, note="Day 3 练习向量加法")
        result = auto_sync.run_sync(self.root)
        self.assertEqual(result["added"], 1)
        self.assertIn("Day 4", stream(self.root, self.pid)[-1]["note"])

    def test_failed_refresh_preserves_count_and_skips_on_retry(self):
        self.sources(self.local(start_from_now=False))
        self.log(self.msg(1))
        with patch("views.dashboard", side_effect=ValueError("本次不可写")):
            result = auto_sync.run_sync(self.root)
        self.assertEqual((result["added"], result["status"]), (1, "deferred"))
        self.assertFalse(auto_sync._checkpoint_path(self.root, "cli").exists())
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 0)
        self.assertEqual(len(stream(self.root, self.pid)), 2)

    def test_preview_deduplicates_batch_without_updating_fingerprints(self):
        self.sources(self.local(start_from_now=False))
        self.log(self.msg(1), self.msg(2, self.msg(1)["text"]))
        before = self.snapshot()
        preview = auto_sync.run_sync(self.root, dry_run=True)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual((preview["added"], preview["skipped"]), (1, 1))

    def test_external_ids_are_scoped_to_project(self):
        remember_fingerprint(self.root, "different-course", "章节练习", external_id="m1")
        self.assertFalse(is_duplicate(self.root, load(self.root, self.pid), "向量作业", external_id="m1"))


    def test_long_web_export_overlapping_pages(self):
        self.sources(self.web(mode="smart", after="0"))
        pages = [[self.msg(i, "今天练习了向量加法第 %s 道题。" % i) for i in range(n, n+3)]
                 for n in range(60, -1, -2)]
        atomic(self.notes / "web.json", encode({"pages": pages}))
        self.assertEqual(auto_sync.run_sync(self.root, dry_run=True)["added"], 62)
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 62)
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 0)
        self.assertEqual(read(auto_sync._checkpoint_path(self.root, "web"))["cursor"], "62")

    def test_command_backfills_until_anchor(self):
        self.sources(self.web(mode="smart", after="0", bridge_type="command", command=["example"]))
        calls = []
        def run(cmd, **kw):
            env = kw["env"]
            calls.append((env["LJ_SYNC_AFTER"], env["LJ_SYNC_BEFORE"]))
            i = 1 if not env["LJ_SYNC_BEFORE"] else 0
            return auto_sync.subprocess.CompletedProcess(cmd, 0, encode(dict(
                messages=[self.msg(i), self.msg(i+1)], has_more=bool(i))))
        with patch.object(auto_sync.subprocess, "run", run):
            self.assertEqual(auto_sync.run_sync(self.root)["added"], 2)
        self.assertEqual(calls, [("0", ""), ("0", "1")])

    def test_gaps_and_incomplete_exports_preserve_position(self):
        self.sources(self.web(max_pages=2))
        ckpt = auto_sync._checkpoint_path(self.root, "web")
        atomic(ckpt, encode(dict(cursor="0")))
        before = ckpt.read_bytes()
        a, b, c, d = [self.msg(i) for i in range(4)]
        for dump in ([b,c], [], [a,{}], [a,b,b], [a,dict(b, text="")], [a,dict(b, role=None)],
                     {"messages":[a,b], "complete":False}, {"pages":[[a,b]], "complete":False},
                     {"pages":[[c,d],[a,b]]}, {"pages":[[b,c],[a,dict(b,text="changed")]]},
                     {"pages":[[c,d],[b,c],[a,b]]}, {"pages":[[b,c],[b,c]]}):
            with self.subTest(dump=dump):
                atomic(self.notes / "web.json", encode(dump), replace=True)
                self.assertEqual(auto_sync.run_sync(self.root)["status"], "deferred")
                self.assertEqual(ckpt.read_bytes(), before)
                self.assertEqual(len(stream(self.root,self.pid)),1)

    def test_smart_short_answer_and_long_lesson(self):
        self.sources(self.web(after="0",mode="smart"))
        ask = dict(id="q",role="assistant",text="向量加法选择题，请选择 A 或 B？")
        lesson = dict(id="lesson",role="assistant",text="矩阵乘法定义及示例："+"逐行说明。"*900)
        dump = dict(pages=[[ask,self.msg(2,"B"),self.msg(3,"请讲讲矩阵乘法"),lesson],
                           [self.msg(0),ask]])
        atomic(self.notes / "web.json",encode(dump))
        self.assertEqual(auto_sync.run_sync(self.root)["added"],2)
        p=load(self.root,self.pid)
        self.assertEqual([e["kind"] for e in p["history"][1:]],["practice","read"])
        self.assertEqual((p["assessed"],p["done"]),(0,0))
        self.assertNotIn("逐行说明", encode(p["history"]))

    def test_smart_no_credit_for_chat_or_tutor_claims(self):
        self.sources(self.web(after="0",mode="smart"))
        rows=[self.msg(0),self.msg(1,"今天去散步了"),self.msg(2,"明天练习向量加法"),
              self.msg(3,"给我一道矩阵乘法练习"),self.msg(4,"还没练习向量加法"),
              dict(id="t",role="assistant",text="恭喜你学完了前两章，测验全部答对，得分100分。"),
              self.msg(5,"C"),self.msg(6,"我今天学完了向量加法。")]
        atomic(self.notes / "web.json",encode(rows))
        self.assertEqual(auto_sync.run_sync(self.root)["added"],1)
        self.assertEqual(stream(self.root,self.pid)[-1]["kind"],"finish")

    def test_private_or_negated_and_third_party_reports(self):
        self.sources(self.web(mode="smart", after="0"))
        rows = [self.msg(0), self.msg(1, "我还没看完向量加法"),
                self.msg(2, "今天不想练习矩阵乘法"), self.msg(3, "同学已经学完向量加法"),
                self.msg(4, "【学习小结】练习了向量加法，不要同步")]
        atomic(self.notes / "web.json", encode(rows))
        self.assertEqual(auto_sync.run_sync(self.root)["added"], 0)

    def test_prior_marked_binding_stays_marked(self):
        self.sources(self.web(after="0",mode="marked"))
        atomic(self.notes / "web.json",encode([self.msg(0), self.msg(1,"学完了向量加法")]))
        self.assertEqual(auto_sync.run_sync(self.root)["added"],0)


if __name__ == "__main__":
    unittest.main()
