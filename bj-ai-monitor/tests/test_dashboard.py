"""Offline integration tests. All logs, ledgers and HTTP responses are synthetic."""
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server
import usage
from usage import monitor


class Dashboard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.policy = ROOT.parent / "bj-codex-dsh" / "policy.json"
        self.dsh = self.home / "sessions" / "test-session"
        self.dsh.mkdir(parents=True)
        self.path = self.dsh / "session.v3.jsonl"
        self.source = usage.Local(self.policy, self.home, [self.dsh])

    def write_records(self, path, events):
        path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")

    def session(self, model="deepseek-flash", output=20):
        d = dict(turn=1, step=0)
        counts = dict(inputTokens=1000, outputTokens=output, cacheReadTokens=250)
        return [
            dict(type="session", cwd="/NOT-FOR-LOG/atlas", sessionId="test-session"),
            dict(type="request/header", data=dict(**d, header=dict(config=dict(model=model)))),
            dict(type="assistant/chunk", time=1797321600000, data=dict(
                **d, chunk=dict(type="usage", usage=dict(counts, outputTokens=1)))),
            dict(type="assistant/message", time=1797321600000, data=dict(**d, usage=counts,
                 message=dict(text="NOT-FOR-LOG", source=dict(model=model))))]

    def create_ledger(self):
        with closing(monitor.connect(self.home)) as db, db:
            db.execute("""INSERT INTO tasks(id,created,project,purpose,route,reason,result)
                       VALUES('task','2026-11-30','demo','test','dsh','batch','fixed')""")
            for n, stamp, cny in [(1, "2026-11-30T23:59:00+08:00", .03),
                                  (2, "2026-12-01T00:01:00+08:00", .05),
                                  (3, "2026-12-01T00:02:00+08:00", None)]:
                m = dict(session_hash=usage.digest("test-session"), steps=[],
                         text="NOT-FOR-LOG", route={"reason":"five"})
                db.execute("""INSERT INTO attempts(task,n,started,model,status,metrics,cny,adjusted)
                           VALUES('task',?,?,'deepseek-flash','done',?,?,?)""",
                           (n,stamp,json.dumps(m),cny,int(n == 2)))

    def test_empty_is_read_only(self):
        data = self.source.read()
        self.assertEqual(data["records"], [])
        self.assertFalse(data["ledger"])
        self.assertFalse((self.home / "ledger.sqlite").exists())

    def test_cross_month_pending_privacy_and_dedup(self):
        self.create_ledger()
        self.write_records(self.path, self.session())
        payload = self.source.read()
        self.assertNotIn("NOT-FOR-LOG", json.dumps(payload))
        rows = sorted(payload["records"], key=lambda row:row["ts"])
        self.assertEqual([r["cny"] for r in rows], [.03,.05,None])
        self.assertEqual([r["result"] for r in rows], ["retried","retried","fixed"])
        self.assertTrue(rows[1]["adjusted"])
        self.assertEqual(rows[0]["allocation"], "five")
        self.assertEqual([usage.datetime.fromtimestamp(r["ts"], usage.worker.TZ).month
                          for r in rows], [11,12,12])

    def test_session_upgrades_and_replacements(self):
        self.write_records(self.path,self.session())
        old = self.dsh / "session.jsonl"
        self.write_records(old,self.session(output=12))
        with patch.object(usage,"session_events",wraps=usage.session_events) as scan:
            for _ in range(2):
                data = self.source.read()
                self.assertNotIn("NOT-FOR-LOG",json.dumps(data))
                self.assertEqual(len(data["records"]),1)
                row = data["records"][0]
                self.assertEqual(row["tokens"]["output"],20)
                self.assertEqual(row["project"],"atlas")
                self.assertGreater(row["cny"],0)
            self.assertEqual(scan.call_count,2)
            self.write_records(self.path,self.session(output=1500))
            self.assertGreater(self.source.read()["records"][0]["cny"],row["cny"])
            self.assertEqual(scan.call_count,3)
            self.path.unlink()
            self.assertEqual(self.source.read()["records"][0]["tokens"]["output"],12)

    def test_unpriced_and_non_deepseek(self):
        self.write_records(self.path,self.session("deepseek-unknown"))
        self.assertIsNone(self.source.read()["records"][0]["cny"])
        self.write_records(self.path,self.session("deepseek-v4-pro"))
        self.assertGreater(self.source.read()["records"][0]["cny"],0)
        events = self.session()
        events[1]["data"]["header"]["config"]["provider"]="local-codex"
        self.write_records(self.path,events)
        self.assertEqual(self.source.read()["records"],[])

    @unittest.skipUnless(sys.version_info >= (3,14), "requires zstd")
    def test_multiframe_and_corruption(self):
        from compression import zstd
        p = self.path.with_suffix(".jsonl.zstd")
        p.write_bytes(b"".join(zstd.compress((json.dumps(row)+"\n").encode()) for row in self.session()))
        self.assertEqual(self.source.read()["records"][0]["tokens"]["output"],20)
        p.write_bytes(b"broken")
        data = self.source.read()
        self.assertTrue(data["warnings"])
        self.assertEqual(data["records"],[])

    def test_http_readonly(self):
        self.create_ledger()
        with server.make_server(self.source,0) as srv:
            thread = threading.Thread(target=srv.serve_forever,daemon=True)
            thread.start()
            try:
                def fetch(path,headers=None):
                    with closing(HTTPConnection(*srv.server_address,timeout=4)) as client:
                        client.request("GET",path,headers=headers or {})
                        r = client.getresponse()
                        return r.status,r.read()
                for file in server.ASSETS:
                    self.assertEqual(fetch(file)[0],200)
                status, payload = fetch("/api/usage")
                self.assertEqual(status,200)
                self.assertEqual(json.loads(payload)["lifetime"]["skill"]["count"],3)
                self.assertNotIn(b"NOT-FOR-LOG",payload)
                self.assertEqual(fetch("/api/usage",{"Host":"foreign.example"})[0],403)
                self.assertEqual(fetch("/api/usage",{"Origin":"https://foreign.example"})[0],403)
                self.assertEqual(fetch("/../policy.json")[0],404)
            finally:
                srv.shutdown()
                thread.join()

    def test_summary_excludes_records(self):
        self.create_ledger()
        data = usage.report(self.source, summary=True)
        self.assertNotIn("records", data)
        self.assertEqual(data["lifetime"]["skill"], dict(count=3, pending=1, estimated=.03, settled=.05))

    def test_demo_does_not_read_files(self):
        with patch.object(Path, "open", side_effect=AssertionError("file access")):
            self.assertTrue(server.Demo().read()["demo"])
