"""Join local usage sources without retaining prompts, replies or credentials."""
from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "bj-codex-dsh" / "scripts"))
import monitor
import quota
import worker

FLASH = {"deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp"}


def ledger_rows(home):
    """One row per attempt, never one charge per task plus another per attempt."""
    rows, delegated = [], set()
    with closing(monitor.connect(home, readonly=True)) as db:
        db.execute("BEGIN")
        for r in db.execute("""
                SELECT a.*, t.project,t.purpose,t.reason,t.result,t.issue,
                       (SELECT max(n) FROM attempts WHERE task=a.task) AS last
                FROM attempts a JOIN tasks t ON t.id=a.task"""):
            m = json.loads(r["metrics"] or "{}")
            if m.get("session_hash"):
                delegated.add(m["session_hash"])
            steps = [s for s in m.get("steps", []) if s]
            tokens = {k: sum(s.get(k, 0) for s in steps) for k in ("input", "cache", "output")}
            rows.append(dict(
                id=f"{r['task']}/{r['n']}", source="skill", ts=quota.stamp(r["started"]),
                project=r["project"], purpose=r["purpose"], reason=r["reason"],
                model=r["model"], cny=r["cny"], adjusted=bool(r["adjusted"]),
                attempt=r["n"], seconds=r["seconds"], state=r["status"],
                result=r["result"] if r["n"] == r["last"] else "retried",
                issue=r["issue"] if r["n"] == r["last"] else None,
                allocation=m.get("route", {}).get("reason"), effort=r["effort"],
                tools=m.get("tools"), errors=m.get("tool_errors"), steps=m.get("started"),
                resumed=m.get("resumed"), tokens=tokens if steps else None))
    return rows, delegated


def digest(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


def session_events(path):
    """Adapted from Token Watcher dsh.js. Match legacy chunks to v3 messages."""
    prefix = path.name.split(".jsonl")[0].removesuffix(".v3")
    session = path.parent.name if prefix == "session" else prefix
    project, model, header = "未标记", None, {}
    events = []
    malformed = False
    with quota.stream(path) as src:
        for i, line in enumerate(src):
            if not any(k in line for k in (b'"session"', b'"request/header"', b'"usage"')):
                continue
            try:
                rec = json.loads(line)
                kind, d = rec.get("type"), rec.get("data") or {}
                if kind == "session":
                    session = rec.get("sessionId") or d.get("sessionId") or rec.get("id") or session
                    cwd = rec.get("cwd") or d.get("cwd")
                    if cwd:
                        project = Path(cwd.replace("\\", "/")).name[:64] or project
                    continue
                if kind == "request/header":
                    config = d.get("header", {}).get("config", {})
                    header = dict(turn=d.get("turn"), step=d.get("step"), provider=config.get("provider"))
                    model = config.get("model") or model
                    continue
                if kind not in ("assistant/message", "assistant/chunk"):
                    continue
                msg = kind == "assistant/message"
                part = d.get("message" if msg else "chunk") or {}
                u = d.get("usage") if msg else part.get("usage")
                if not u or (not msg and part.get("type") != "usage"):
                    continue
                turn, step = d.get("turn"), d.get("step")
                source = part.get("source") or {}
                provider = source.get("provider")
                if not provider and (turn, step) == (header.get("turn"), header.get("step")):
                    provider = header.get("provider")
                if provider and provider not in ("deepseek", "deepseek-official"):
                    continue
                name = source.get("model") or model or "unknown"
                if not isinstance(name, str) or (name != "unknown" and not name.startswith("deepseek-")):
                    continue
                ts = quota.stamp(rec["time"])
                datetime.fromtimestamp(ts, worker.TZ)
                keys = ("inputTokens", "cacheReadTokens", "cacheWriteTokens", "outputTokens")
                vals = [u.get(k, 0) for k in keys]
                if not all(type(x) is int and x >= 0 for x in vals):
                    raise ValueError("invalid counts")
                if all(type(x) is int and x >= 0 for x in (turn, step)):
                    identity = [turn, step, *vals[:3]]
                else:
                    identity = ["legacy", rec.get("seq", i), *vals[:3]]
                key = digest(json.dumps([session, *identity]))
                rank = (vals[3], msg, name != "unknown")
                events.append((key, rank, ts, name, dict(zip(keys, vals)), project, digest(session)))
            except (ValueError, OverflowError, TypeError, AttributeError, KeyError):
                malformed = True
    return events, malformed


class Sessions:
    def __init__(self):
        self.cache = {}

    def rows(self, roots, cfg, delegated, warnings):
        # DSH files are replaceable snapshots. Re-read only changed snapshots,
        # evict removed files and never store the original events on disk.
        current = {}
        best = {}
        for identity in quota.logs(roots, warnings):
            try:
                if identity not in self.cache:
                    current[identity] = session_events(identity[0])
                else:
                    current[identity] = self.cache[identity]
                events, malformed = current[identity]
                if malformed:
                    warnings.add("有无法解析的独立会话记录")
                for event in events:
                    key, rank = event[:2]
                    if event[-1] not in delegated and (key not in best or best[key][1] < rank):
                        best[key] = event
            except (ValueError, OSError, EOFError):
                warnings.add("部分独立会话未读取，请检查路径和压缩支持")
        self.cache = current
        records = []
        for key, _, ts, model, u, project, _ in best.values():
            prices = cfg["cny_per_million"] if model in FLASH else (
                cfg.get("independent_pro_cny_per_million") if model == "deepseek-v4-pro" else None)
            cost = worker.step_cost(u, {**cfg, "cny_per_million": prices},
                                    datetime.fromtimestamp(ts, worker.TZ)) if prices else None
            records.append(dict(
                id=key[:16], source="direct", ts=ts, model=model, project=project,
                purpose="direct", state="usage", cny=cost["cny"] if cost else None,
                tokens=dict(input=u["inputTokens"], cache=u["cacheReadTokens"], output=u["outputTokens"])))
        return records


class Local:
    def __init__(self, policy, home, roots):
        self.policy, self.home, self.roots = policy, home, roots
        self.sessions = Sessions()

    def read(self):
        cfg = json.loads(self.policy.read_text(encoding="utf-8"))
        decision = quota.routing(cfg, panel=True)
        warnings = set(decision.pop("warnings"))
        records, delegated = [], set()
        ledger = (self.home / "ledger.sqlite").is_file()
        if ledger:
            try:
                records, delegated = ledger_rows(self.home)
            except (sqlite3.Error, ValueError, TypeError, KeyError, AttributeError, OSError):
                warnings.add("委派账本读取异常")
                ledger = False
        roots = self.roots or cfg.get("independent_dsh_roots", [])
        records.extend(self.sessions.rows(roots, cfg, delegated, warnings))
        return dict(demo=False, enabled=cfg["enabled"], budget=cfg["monthly_cny"],
                    ledger=ledger, independent=bool(roots), codex=bool(cfg["codex_roots"]),
                    quota=decision, warnings=sorted(warnings), records=records)

def totals(records):
    def group(rows):
        known = [r for r in rows if r.get("cny") is not None]
        return dict(count=len(rows), pending=len(rows)-len(known),
                    estimated=round(sum(r["cny"] for r in known if not r.get("adjusted")), 9),
                    settled=round(sum(r["cny"] for r in known if r.get("adjusted")), 9))
    return {source: group([r for r in records if r["source"] == source])
            for source in ("skill", "direct")}


def report(source, summary=False):
    data = source.read()
    now = datetime.now(worker.TZ)
    data["now"] = now.timestamp()
    rows = data.pop("records")
    data["lifetime"] = totals(rows)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if summary:
        since = midnight.replace(day=1).timestamp()
        data["month"] = totals([r for r in rows if since <= r["ts"] <= data["now"]])
    else:
        # Only the last 30 days and the current calendar month go to the browser.
        since = min(midnight.timestamp() - 29*86400, midnight.replace(day=1).timestamp())
        data["records"] = [r for r in rows if since <= r["ts"] <= data["now"]]
    return data
