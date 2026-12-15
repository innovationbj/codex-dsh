"""Local usage ledger. Model text and source files never go into SQLite."""
import collections
import contextlib
from datetime import date, datetime
import json
from pathlib import Path
import sqlite3

from worker import TZ, require


def now():
    return datetime.now(TZ).isoformat(timespec="seconds")


def connect(home, readonly=False):
    dbfile = home / "ledger.sqlite"
    if readonly:
        require(dbfile.is_file(), "尚无账本")
        db = sqlite3.connect(dbfile.as_uri() + "?mode=ro", uri=True)
    else:
        home.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(dbfile, timeout=10)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks(
                id TEXT PRIMARY KEY, created TEXT, project TEXT, purpose TEXT,
                route TEXT, reason TEXT, result TEXT, issue TEXT, total_s INTEGER,
                size TEXT);
            CREATE TABLE IF NOT EXISTS linked_turns(
                turn TEXT PRIMARY KEY, task TEXT NOT NULL, usage TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS attempts(
                task TEXT, n INTEGER, started TEXT, model TEXT, effort TEXT,
                status TEXT, seconds REAL, metrics TEXT, cny REAL, adjusted INTEGER DEFAULT 0,
                PRIMARY KEY(task,n));
        """)
    db.row_factory = sqlite3.Row
    return db


def task(db, key):
    record = db.execute("SELECT * FROM tasks WHERE id=?", (key,)).fetchone()
    require(record is not None, "任务不存在")
    return dict(record)


def attempts(db, key):
    rows = db.execute("SELECT * FROM attempts WHERE task=? ORDER BY n", (key,))
    return [{**row, "metrics": json.loads(row["metrics"] or "{}")} for row in rows]


def codex_usage(turn, logs):
    """Aggregate exactly one root turn, including its supplied child logs."""
    seen, models = set(), collections.Counter()
    total = collections.Counter(calls=0, input=0, cache=0, output=0, reasoning=0)
    for file in logs:
        path = Path(file)
        require(path.name.endswith((".jsonl", ".jsonl.zst", ".jsonl.zstd")), "只支持本机 Codex JSONL 日志")
        with contextlib.ExitStack() as stack:
            if path.suffix in (".zst", ".zstd"):
                try:
                    from compression import zstd
                except ImportError:
                    raise ValueError("压缩日志需要带 compression.zstd 的 Python 3.14 或更新版本") from None
                stream = stack.enter_context(zstd.open(path, "rb"))
            else:
                stream = stack.enter_context(path.open("rb"))
            model = None
            for line in stream:
                if b'"token_usage_record"' not in line and b'"turn_context"' not in line:
                    continue
                item = json.loads(line)
                data = item.get("payload") or {}
                if item.get("type") == "turn_context":
                    model = data.get("model")
                    continue
                if item.get("type") != "token_usage_record":
                    continue
                if (data.get("root_turn_id") or data.get("turn_id")) != turn:
                    continue
                actual = data.get("model") or model or "unknown"
                rid = data.get("response_id")
                if actual == "codex-auto-review" or rid in seen:
                    continue
                require(rid, "用量记录缺少去重标识")
                seen.add(rid)
                u = data["usage"]
                cached = u.get("cached_input_tokens", 0)
                require(0 <= cached <= u["input_tokens"], "缓存统计异常")
                total.update(calls=1, cache=cached, input=u["input_tokens"] - cached,
                             output=u["output_tokens"], reasoning=u.get("reasoning_output_tokens", 0))
                models[actual] += 1
    require(total["calls"], "没有匹配的有效调用，保留未知状态")
    return {**total, "models": dict(models)}


def record(db, key):
    t = task(db, key)
    samples = [json.loads(r[0]) for r in db.execute("SELECT usage FROM linked_turns WHERE task=?", (key,))]
    t["logged_turns"] = len(samples)
    t["codex"] = None
    if samples:
        models = collections.Counter()
        for sample in samples:
            models.update(sample["models"])
        t["codex"] = {k: sum(s[k] for s in samples) for k in ("calls", "cache", "input", "output", "reasoning")}
        t["codex"]["models"] = dict(models)
    t["attempts"] = attempts(db, key)
    return t


def month_spend(db, month):
    rows = db.execute("SELECT cny FROM attempts WHERE substr(started,1,7)=?", (month,)).fetchall()
    return {"month": month, "runs": len(rows), "known_cny": round(sum(r[0] or 0 for r in rows), 9),
            "unknown_runs": sum(r[0] is None for r in rows)}


def summary(rows):
    runs = [r for t in rows for r in t["attempts"]]
    verified = [t for t in rows if t["result"] in ("accepted", "fixed", "takeover", "rejected")]
    usable = [t for t in verified if t["result"] in ("accepted", "fixed")]
    measured = [t["codex"] for t in usable if t["codex"]]
    fixed = sum(t["result"] == "fixed" for t in usable)
    costs = [r["cny"] for r in runs]
    durations = sorted(t["total_s"] for t in rows if t["total_s"] is not None)
    cx = [t["codex"] for t in rows if t["codex"]]
    steps = [s for a in runs for s in a["metrics"].get("steps", []) if s is not None]
    return {
        "tasks": len(rows), "runs": len(runs), "retries": sum(a["n"] > 1 for a in runs),
        "execution": dict(collections.Counter(a["status"] for a in runs)),
        "verified": len(verified), "first_pass": sum(
            t["result"] == "accepted" and len(t["attempts"]) <= 1 for t in verified),
        "usable": len(usable), "fixed": fixed,
        "fixed_rate": round(fixed / len(usable), 4) if usable else None,
        "usable_codex_samples": len(measured),
        "usable_codex_mean": {k: round(sum(c[k] for c in measured) / len(measured), 2) if measured else None
                              for k in ("calls", "input", "cache", "output")},
        "all_dsh_cny_per_usable": round(sum(costs) / len(usable), 6) if
            usable and len(verified) == len(rows) and None not in costs else None,
        "sizes": dict(collections.Counter(t["size"] or "unknown" for t in rows)),
        "outcomes": dict(collections.Counter(t["result"] or "open" for t in rows)),
        "issues": dict(collections.Counter(t["issue"] for t in rows if t["issue"])),
        "reasons": dict(collections.Counter(t["reason"] for t in rows)),
        "effort": dict(collections.Counter(a["effort"] for a in runs)),
        "total_s_samples": len(durations),
        "total_s_p90": durations[(len(durations) * 9 - 1) // 10] if durations else None,
        "worker_s": round(sum(a["seconds"] or 0 for a in runs), 2),
        "known_cny": round(sum(a["cny"] or 0 for a in runs), 6),
        "unknown_cny_runs": sum(a["cny"] is None for a in runs),
        "dsh_started": sum(a["metrics"].get("started", 0) for a in runs),
        "dsh_tools": sum(a["metrics"].get("tools", 0) for a in runs),
        "dsh_tool_errors": sum(a["metrics"].get("tool_errors", 0) for a in runs),
        "dsh_known_tokens": {k: sum(s[k] for s in steps) for k in ("input", "cache", "output")},
        "codex_samples": len(cx),
        "codex_observed": {k: sum(c[k] for c in cx) if cx else None
                           for k in ("calls", "input", "cache", "output", "reasoning")},
    }


def report(db, since=None, project=None, include_rows=False, size=None):
    if since:
        date.fromisoformat(since)
    data = []
    groups = collections.defaultdict(list)
    for row in db.execute("SELECT id FROM tasks WHERE created>=? ORDER BY created", (since or "",)):
        t = record(db, row["id"])
        if (project and project != t["project"]) or (size and t["size"] != size):
            continue
        data.append(t)
        groups[(t["project"], t["purpose"], t["route"])].append(t)
    # Budget follows attempt start date, including retries for earlier tasks.
    months = [r[0] for r in db.execute("SELECT DISTINCT substr(started,1,7) FROM attempts ORDER BY 1")]
    result = {"budget_months_all_projects": [month_spend(db, m) for m in months],
              "total": summary(data), "groups": [
        {"project": p, "purpose": k, "route": r, **summary(items)}
        for (p, k, r), items in sorted(groups.items())]}
    if include_rows:
        result["details"] = data
    return result


def display(result):
    for b in result["budget_months_all_projects"]:
        print(f"{b['month']} 全项目预算账，按运行月汇总  ¥{b['known_cny']:.4f}，待核 {b['unknown_runs']} 次")
    print("项目 / 用途 / 路线 | 任务 | DSH 运行/重试/步骤/工具 | 已知费用/待核次数 | 首过/已验 | 修正/可用 | 接管 | 可用件平均 Codex 调用(样本) | 总耗时 P90")
    for g in result["groups"] + [result["total"]]:
        title = " / ".join(g.get(k, "") for k in ("project", "purpose", "route")) if "project" in g else "合计"
        calls = g["usable_codex_mean"]["calls"]
        p90 = g["total_s_p90"]
        print(f"{title} | {g['tasks']} | {g['runs']}/{g['retries']}/{g['dsh_started']}/{g['dsh_tools']} | "
              f"¥{g['known_cny']:.4f}/{g['unknown_cny_runs']} | {g['first_pass']}/{g['verified']} | "
              f"{g['fixed']}/{g['usable']} | {g['outcomes'].get('takeover', 0)} | "
              f"{calls if calls is not None else '未知'}({g['usable_codex_samples']}) | "
              f"{str(p90)+'s' if p90 is not None else '未知'}")
    print("按任务创建日期统计。费用为本地估算或已对账金额。Codex 调用数不能换算成 Plus 余额。")
