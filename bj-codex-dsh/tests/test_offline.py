"""Offline regression tests. Uses fake events and isolated temp files, never the real dsh."""
import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import bj
import monitor
import worker

SAMPLE = dict(project="demo", purpose="test", reason="batch", read=["base.txt"],
              write=["answer.txt"], goal="example", checks="check output")
USAGE = {"inputTokens": 1000, "cacheReadTokens": 3000, "outputTokens": 100}


class Offline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cfg = json.loads(bj.POLICY.read_text(encoding="utf-8"))
        self.project = self.root / "demo"
        self.project.mkdir()
        (self.project / "base.txt").write_text("private source", encoding="utf-8")
        self.home = self.root / "stats"
        self.db = monitor.connect(self.home)
        self.addCleanup(self.db.close)
        self.policy = self.root / "fake-policy.json"
        self.cfg.update(enabled=True, mode="eco", projects={"demo": str(self.project)})
        self.policy.write_text(json.dumps(self.cfg), encoding="utf-8")
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(bj, "HOME", self.home))
        self.stack.enter_context(patch.object(bj, "POLICY", self.policy))
        self.stack.enter_context(patch.object(bj.shutil, "which", return_value=None))
        self.stack.enter_context(patch.dict(os.environ, {"BJ_DSH_PERSONAL_KEY": ""}))
        self.stack.enter_context(patch("os.getcwd", return_value=str(self.project)))

    def cli(self, *args, stdin=SAMPLE):
        buf = io.StringIO()
        with patch.object(sys, "argv", ["bj.py", *args]), patch.object(
                sys, "stdin", io.StringIO(json.dumps(stdin))), contextlib.redirect_stdout(buf):
            code = bj.main()
        self.assertEqual(code, 0)
        return json.loads(buf.getvalue())

    def test_disabled_never_dispatches(self):
        self.policy.write_text(json.dumps(dict(self.cfg, enabled=False)), encoding="utf-8")
        with patch.object(worker, "launch") as start:
            self.assertFalse(self.cli("preview")["sent"])
            with self.assertRaisesRegex(ValueError, "草稿"):
                self.cli("run")
            start.assert_not_called()
        self.assertEqual(monitor.report(self.db)["total"]["tasks"], 0)

    def test_only_registered_checkout(self):
        with self.assertRaises(ValueError):
            bj.project(self.cfg, "company")
        with self.assertRaises(ValueError):
            bj.project(dict(self.cfg, projects={"demo": str(self.root)}), "demo")

    def test_auto_never_sends_without_quota(self):
        cfg = dict(self.cfg, mode="auto")
        self.policy.write_text(json.dumps(cfg), encoding="utf-8")
        with patch.object(worker, "launch") as start:
            self.assertFalse(self.cli("status")["allow"])
            self.assertEqual(self.cli("run")["status"], "codex")
            start.assert_not_called()
        self.assertEqual(monitor.report(self.db)["total"]["tasks"], 0)

    def test_task_cumulative_budget(self):
        key, _ = bj.reserve(self.db, self.cfg, SAMPLE, None)
        with self.db:
            self.db.execute("UPDATE attempts SET status='done' WHERE task=?", (key,))
        self.cli("settle", key, "1", "1.60")
        bj.reserve(self.db, self.cfg, SAMPLE, key)
        latest = monitor.attempts(self.db, key)[-1]
        self.assertAlmostEqual(latest["metrics"]["ceiling_cny"], .4)
        self.cli("settle", key, "2", "0.40", "--confirmed-stopped")
        with self.db:
            self.db.execute("UPDATE attempts SET metrics=? WHERE n=2",
                            (json.dumps({"checkpoint": "new"}),))
        with self.assertRaisesRegex(ValueError, "累计"):
            bj.reserve(self.db, self.cfg, SAMPLE, key)

    def test_sensitive_names_and_readonly(self):
        for name in ("/tmp/test", "../a", "dir/../a", ".env.local", "x/.git/config",
                     "x\\secret", "a.key", "auth.json", "base.txt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                worker.validate(dict(SAMPLE, write=[name]))
        with self.assertRaises(ValueError):
            worker.validate(dict(SAMPLE, purpose="review"))

    def test_detect_unexpected_edits(self):
        snap = worker.snapshot(self.project, SAMPLE, 128)
        path = self.project / "base.txt"
        path.write_text("different", encoding="utf-8")
        with self.assertRaises(ValueError):
            worker.collect(self.project, SAMPLE, snap, self.root / "out", 128)
        self.assertFalse((self.root / "out").exists())

    def test_pricing(self):
        mon = datetime(2026, 12, 14, 11, tzinfo=worker.TZ)
        self.assertAlmostEqual(worker.step_cost(USAGE, self.cfg, mon)["cny"], 0.00292)
        self.assertAlmostEqual(worker.step_cost(USAGE, self.cfg, mon.replace(hour=18))["cny"], 0.00146)
        self.assertEqual(worker.step_cost(USAGE, self.cfg, mon.replace(day=13))["period"], "off_peak")
        self.cfg["off_peak_dates"] = ["2026-12-14"]
        self.assertEqual(worker.step_cost(USAGE, self.cfg, mon)["period"], "off_peak")
        self.assertIsNone(worker.step_cost({}, self.cfg, mon))

    def test_reserve_and_pending_cost(self):
        key, _ = bj.reserve(self.db, self.cfg, SAMPLE, None)
        with self.assertRaises(ValueError):
            bj.reserve(self.db, self.cfg, SAMPLE, None)
        with self.assertRaises(ValueError):
            self.cli("settle", key, "1", "0.32")
        self.cli("settle", key, "1", "0.32", "--confirmed-stopped")
        with self.assertRaisesRegex(ValueError, "预算"):
            bj.reserve(self.db, dict(self.cfg, monthly_cny=1.1), SAMPLE, None)
        with self.assertRaises(ValueError):
            self.cli("close", key, "accepted")
        with self.assertRaisesRegex(ValueError, "从头付费"):
            bj.reserve(self.db, self.cfg, SAMPLE, key)
        with self.db:
            self.db.execute("UPDATE attempts SET status='done' WHERE task=?", (key,))
        self.assertEqual(bj.reserve(self.db, self.cfg, SAMPLE, key), (key, 2))
        self.cli("settle", key, "2", "0.2", "--confirmed-stopped")
        with self.assertRaises(ValueError):
            bj.reserve(self.db, self.cfg, SAMPLE, key)
        self.cli("close", key, "takeover", "--issue", "timeout")
        total = self.cli("report", "--json")["total"]
        self.assertEqual((total["retries"], total["first_pass"], total["known_cny"]), (1, 0, 0.52))

    def test_codex_baseline_dedup_and_unknown(self):
        a = self.cli("local", "demo", "test", "baseline")["task"]
        self.cli("close", a, "accepted", "--seconds", "10")
        b = self.cli("local", "demo", "test", "tiny")["task"]
        self.cli("close", b, "unverified", "--issue", "environment")
        log = self.root / "sample.jsonl"
        def item(rid, turn="t", model="example"):
            return json.dumps({"type": "token_usage_record", "payload": {
                "response_id": rid, "root_turn_id": turn, "model": model,
                "usage": {"input_tokens": 20, "cached_input_tokens": 16,
                          "output_tokens": 5, "reasoning_output_tokens": 2}}})
        log.write_text("\n".join([item("a"), item("a"), item("b", model="codex-auto-review"),
                                  item("c", "another"), item("d")]), encoding="utf-8")
        before = self.cli("report", "--json")["total"]
        self.assertIsNone(before["codex_observed"]["calls"])
        self.cli("attach", a, "t", str(log), str(log))
        with self.assertRaises(sqlite3.IntegrityError):
            self.cli("attach", b, "t", str(log))
        out = self.cli("report", "--json")["total"]
        self.assertEqual(out["codex_observed"], dict(input=8, cache=32, output=10, reasoning=4, calls=2))
        self.assertEqual((out["codex_samples"], out["first_pass"], out["verified"]), (1, 1, 1))
        with self.assertRaises(ValueError):
            self.cli("close", a, "accepted")

    def test_calendar_and_task_cohorts(self):
        key, _ = bj.reserve(self.db, self.cfg, SAMPLE, None)
        with self.db:
            self.db.execute("UPDATE tasks SET created='2026-11-30' WHERE id=?", (key,))
            self.db.execute("UPDATE attempts SET started='2026-11-30',cny=0.12,status='done'")
            self.db.execute("INSERT INTO attempts(task,n,started,cny,status) VALUES(?,2,'2026-12-01',0.45,'done')", (key,))
        self.cli("close", key, "fixed", "--issue", "quality")
        result = self.cli("report", "--since", "2026-12-01", "--json")
        self.assertEqual(result["total"]["tasks"], 0)
        self.assertEqual(result["budget_months_all_projects"][1]["known_cny"], 0.45)
        self.assertEqual(monitor.report(self.db)["total"]["all_dsh_cny_per_usable"], 0.57)

    def test_comparable_sizes_rework_and_multiple_turns(self):
        a = self.cli("local", "demo", "test", "baseline", "--size", "8:cases")["task"]
        b = self.cli("local", "demo", "test", "baseline", "--size", "1:cases")["task"]
        self.cli("close", a, "fixed", "--issue", "quality")
        self.cli("close", b, "rejected", "--issue", "scope")
        log = self.root / "turns.jsonl"
        log.write_text("\n".join(json.dumps({"type": "token_usage_record", "payload": {
            "root_turn_id": t, "response_id": t, "usage": {"input_tokens": 30, "output_tokens": 5}}})
            for t in ("t1", "t2", "t3")), encoding="utf-8")
        self.cli("attach", b, "t1", str(log))
        g = self.cli("report", "--json")["total"]
        self.assertEqual((g["usable"], g["fixed_rate"], g["retries"]), (1, 1, 0))
        self.assertIsNone(g["usable_codex_mean"]["calls"])
        self.cli("attach", a, "t2", str(log))
        self.cli("attach", a, "t3", str(log))
        selected = self.cli("report", "--size", "8:cases", "--json")["total"]
        self.assertEqual((selected["tasks"], selected["usable_codex_mean"]["calls"]), (1, 2))
        self.assertEqual(self.cli("detail", a)["logged_turns"], 2)
        with self.assertRaises(ValueError):
            worker.validate(dict(SAMPLE, size="/private-path"))

    @unittest.skipUnless(sys.version_info >= (3, 14), "needs zstd")
    def test_compressed_log(self):
        from compression import zstd
        log = self.root / "sample.jsonl.zst"
        log.write_bytes(zstd.compress(b'{"type":"token_usage_record","payload":{"turn_id":"one",'
                                      b'"response_id":"r","usage":{"input_tokens":30,"output_tokens":1}}}\n'))
        self.assertEqual(monitor.codex_usage("one", [log])["input"], 30)

    @unittest.skipUnless(sys.platform == "linux", "Linux / WSL subprocess checks")
    def test_symbolic_link(self):
        (self.project / "answer.txt").symlink_to(self.project / "base.txt")
        with self.assertRaises(ValueError):
            worker.snapshot(self.project, SAMPLE, 128)

    def mock_dispatch(self, mode, **limits):
        fake = self.root / "fake-worker"
        fake.write_text(f"#!{sys.executable} -B\n" + STUB, encoding="utf-8")
        fake.chmod(0o700)
        job = dict(SAMPLE, goal=mode)
        files = worker.snapshot(self.project, job, 128)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = bj.dispatch(self.db, dict(self.cfg, **limits), job, files, None, str(fake), "dummy")
        data = json.loads(buf.getvalue())
        self.assertEqual(code == 0, data["status"] == "done")
        return data

    @unittest.skipUnless(sys.platform == "linux", "Linux / WSL subprocess checks")
    def test_real_entrypoint_with_standin(self):
        fake = self.root / "standin"
        fake.write_text(f"#!{sys.executable} -B\n" + STUB, encoding="utf-8")
        fake.chmod(0o700)
        with patch.dict(os.environ, {"BJ_DSH_PERSONAL_KEY": "dummy"}), patch.object(
                bj.shutil, "which", return_value=str(fake)):
            r = self.cli("run", stdin=dict(SAMPLE, size="8:cases"))
        self.assertEqual(r["status"], "done")
        self.assertEqual(self.cli("detail", r["task"])["size"], "8:cases")
        self.assertEqual(self.cli("report", "--json")["total"]["verified"], 0)
        self.assertFalse((self.project / "answer.txt").exists())

    @unittest.skipUnless(sys.platform == "linux", "Linux / WSL subprocess checks")
    def test_separate_output_and_validation(self):
        r = self.mock_dispatch("normal")
        self.assertEqual(r["status"], "done")
        self.assertFalse((self.project / "answer.txt").exists())
        self.assertEqual((Path(r["proposal"]) / "files/answer.txt").read_text(), "42")
        self.assertEqual(monitor.report(self.db)["total"]["verified"], 0)
        self.cli("close", r["task"], "accepted", "--seconds", "30")
        report = self.cli("report", "--details")
        self.assertEqual(report["total"]["first_pass"], 1)
        self.assertEqual(report["total"]["dsh_tools"], 1)
        for forbidden in ("private source", "dummy", "NOT-FOR-LOG", "answer.txt"):
            self.assertNotIn(forbidden, json.dumps(report))

    @unittest.skipUnless(sys.platform == "linux", "Linux / WSL subprocess checks")
    def test_checkpoint_retry_and_stall(self):
        first = self.mock_dispatch("normal")
        self.assertTrue(first["checkpoint"])
        binary = str(self.root / "fake-worker")

        def again(mode):
            job = dict(SAMPLE, goal=mode)
            files = worker.snapshot(self.project, job, 128)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                bj.dispatch(self.db, self.cfg, job, files, first["task"], binary, "dummy")
            return json.loads(buf.getvalue())

        expanded = dict(SAMPLE, read=[], write=["base.txt", "answer.txt"])
        with self.assertRaisesRegex(ValueError, "读写范围"):
            bj.dispatch(self.db, self.cfg, expanded, worker.snapshot(self.project, expanded, 128),
                        first["task"], binary, "dummy")
        stored = Path(first["proposal"]) / "files/answer.txt"
        stored.write_text("tamper")
        with self.assertRaisesRegex(ValueError, "候选已变化"):
            again("resume")
        stored.write_text("42")
        second = again("resume")
        self.assertTrue(second["resumed"])
        self.assertEqual((Path(second["proposal"]) / "files/answer.txt").read_text(), "43")
        third = again("resume")
        self.assertEqual(third["attempt"], 3)
        with self.assertRaisesRegex(ValueError, "进展"):
            again("resume")
        self.assertFalse((self.project / "answer.txt").exists())

    @unittest.skipUnless(sys.platform == "linux", "Linux / WSL subprocess checks")
    def test_soft_limit_and_partial_result(self):
        self.assertEqual(self.mock_dispatch("progress", per_run_cny=.0001)["status"], "done")
        result = self.mock_dispatch("partial", per_run_cny=.0001, task_cny=.0002)
        self.assertEqual(result["status"], "cost_limit")
        self.assertTrue(result["checkpoint"])
        self.assertIsNone(result["proposal"])
        self.assertIsNone(result["estimated_cny"])
        with self.assertRaisesRegex(ValueError, "待核"):
            bj.reserve(self.db, self.cfg, SAMPLE, None)

    @unittest.skipUnless(sys.platform == "linux", "Linux / WSL subprocess checks")
    def test_worker_failures(self):
        for mode, status, config in [
            ("bare_success", "cost_limit", {"per_run_cny": .0001}),
            ("errors", "stalled", {}), ("bad", "invalid_output", {}), ("empty", "bad_stream", {}),
            ("missing", "missing_usage", {}), ("stuck", "timeout", {"max_seconds": 1}),
            ("too_many", "step_limit", {"max_steps": 1}),
            ("spend", "cost_limit", {"per_run_cny": 0.0001}),
        ]:
            with self.subTest(mode=mode):
                r = self.mock_dispatch(mode, **config)
                self.assertEqual(r["status"], status)
                self.assertIsNone(r["proposal"])
                if status != "invalid_output":
                    self.assertIsNone(r["estimated_cny"])
                    self.cli("settle", r["task"], "1", "0.02")


STUB = '''
import json, sys, os, time
from pathlib import Path
assert sys.argv[1:3] == ["--profile","headless"] and sys.argv[-2:] == ["--json","-"]
assert os.environ.get("DEEPSEEK_API_KEY") == "dummy"
assert "BJ_DSH_PERSONAL_KEY" not in os.environ
assert Path("base.txt").read_text() == "private source"
prompt = sys.stdin.read()
def send(**kwargs):
    print(json.dumps(kwargs), flush=True)
if "stuck" in prompt: time.sleep(8)
send(type="session", sessionId="synthetic")
send(type="status", phase="step_start")
send(type="thinking", text="NOT-FOR-LOG")
send(type="tool_call", tool="test", input="NOT-FOR-LOG")
if "too_many" in prompt: send(type="status", phase="step_start")
if "bare_success" in prompt: send(type="tool_result", status="success")
if "errors" in prompt:
    for _ in range(3): send(type="tool_result", status="error")
if "partial" in prompt: Path("answer.txt").write_text("42")
if "progress" in prompt:
    Path("answer.txt").write_text("42")
    send(type="tool_result", status="success")
send(type="status", phase="step_end", usage=None if "missing" in prompt else
     dict(inputTokens=1000,cacheReadTokens=3000,outputTokens=100))
if "bare_success" in prompt or "spend" in prompt:
    send(type="final", text="no files")
    sys.exit(0)
if "resume" in prompt:
    assert Path("answer.txt").read_text() in ("42", "43")
    Path("answer.txt").write_text("43")
else:
    Path("answer.txt").write_text("42")
if "bad" in prompt: Path("unapproved.txt").write_text("extra")
if "empty" not in prompt: send(type="final", text="summary")
'''

if __name__ == "__main__":
    unittest.main(verbosity=2)
