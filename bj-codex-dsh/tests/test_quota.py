"""Only synthetic Codex events. Never inspect a configured personal session."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import quota


class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.cfg = json.loads((ROOT / "policy.json").read_text(encoding="utf-8"))
        self.assertFalse(self.cfg["enabled"])
        self.assertFalse(self.cfg["projects"])
        self.assertFalse(self.cfg["codex_roots"])
        self.cfg["enabled"] = True
        self.now = int(time.time())

    def event(self, five=60, week=60, five_reset=160, week_reset=5700, age=5):
        # Deliberately put the weekly window first.
        limits = dict(primary=dict(window_minutes=10080, used_percent=100-week,
                                   resets_at=self.now+week_reset*60),
                      secondary=dict(window_minutes=300, used_percent=100-five,
                                     resets_at=self.now+five_reset*60),
                      plan_type="plus", limit_id="codex")
        return dict(timestamp=self.now-age, payload=dict(type="token_count", rate_limits=limits))

    def decision(self, **kwargs):
        return quota.decide(self.cfg, quota.snapshot(self.event(**kwargs)), self.now)

    def test_plan_and_reset(self):
        self.assertEqual(self.decision(five=12)["reason"], "five")
        self.assertTrue(self.decision(week=18)["allow"])
        self.assertFalse(self.decision(five=8, five_reset=10)["allow"])
        self.assertFalse(self.decision(week=79, week_reset=10000)["allow"])
        self.cfg["planned_minutes"] = 10
        self.assertFalse(self.decision(five=12, week=18)["allow"])

    def test_incomplete_newer_snapshot_replaces_old(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "session.jsonl"
            a, b = self.event(five=1, age=60), self.event(five=90)
            del b["payload"]["rate_limits"]["primary"]["resets_at"]
            p.write_text(json.dumps(a) + "\n", encoding="utf-8")
            self.cfg["codex_roots"] = [temp]
            self.assertTrue(quota.routing(self.cfg)["allow"])
            with p.open("a", encoding="utf-8") as f:
                f.write(json.dumps(b) + "\n")
            d = quota.routing(self.cfg)
            self.assertFalse(d["allow"])
            self.assertEqual(d["sample"]["windows"]["five"]["left"], 90)
            self.assertEqual(d["reason"], "unknown")

    def test_stale_missing_auxiliary_and_nonpersonal(self):
        self.assertFalse(self.decision(five=1, age=3000)["allow"])
        self.assertFalse(self.decision(five=1, age=-7200)["allow"])
        self.assertFalse(self.decision(five=1, week_reset=-1)["allow"])
        for key, value in (("limit_id", "codex_bengalfox"), ("plan_type", "team")):
            event = self.event(five=1)
            event["payload"]["rate_limits"][key] = value
            self.assertFalse(quota.decide(self.cfg, quota.snapshot(event), self.now)["allow"])

    def test_mode_precedence(self):
        self.assertTrue(quota.decide(self.cfg, None, self.now, "eco")["allow"])
        self.assertFalse(quota.decide(self.cfg, None, self.now, "eco", 0)["allow"])
        self.cfg["mode"] = "codex-only"
        self.assertFalse(quota.decide(self.cfg, None, self.now, "eco")["allow"])
        self.cfg.update(enabled=False, mode="eco", codex_roots=["/unused"])
        self.assertIsNone(quota.routing(self.cfg)["sample"])
        self.assertFalse(quota.routing(self.cfg)["allow"])
