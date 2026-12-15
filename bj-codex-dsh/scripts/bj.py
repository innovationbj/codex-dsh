"""bj-codex-dsh. No live dispatch unless explicitly enabled for a personal checkout."""
import argparse
import contextlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import time
import uuid

import monitor
import quota
import worker
from worker import require

POLICY = Path(__file__).resolve().parents[1] / "policy.json"
HOME = Path.home() / ".local" / "state" / "bj-codex-dsh"
ISSUES = ("scope", "requirements", "quality", "environment", "cost", "timeout", "other")
RESULTS = ("accepted", "fixed", "takeover", "rejected", "unverified")


def emit(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def project(cfg, name):
    require(cfg.get("enabled") is True, "草稿未启用，无外部调用")
    require(re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", name), "项目代号不合法")
    raw = cfg["projects"].get(name)
    require(isinstance(raw, str) and raw and Path(raw).is_absolute(), "未授权的个人项目")
    root = Path(raw).resolve(strict=True)
    require(root.is_dir() and root == Path.cwd().resolve() and root != root.parent
            and root != Path.home().resolve(), "请在已授权的个人项目根目录操作")
    return root


def check_limits(cfg):
    require(cfg["model"] == "deepseek-flash", "仅支持 deepseek-flash 的计价")
    require(isinstance(cfg["codex_roots"], list) and
            all(isinstance(p, str) for p in cfg["codex_roots"]), "请配置个人日志目录列表")
    for key in ("monthly_cny", "per_run_cny", "task_cny", "max_attempts", "max_seconds",
                "max_steps", "input_bytes", "fresh_minutes", "reset_grace_minutes"):
        val = cfg[key]
        require(type(val) in (int, float) and math.isfinite(val) and val > 0, "预算与运行限制须为正数")
        if not key.endswith("cny"):
            require(type(val) is int, "时间、步数和字节限制须为整数")
    for period in ("peak", "off_peak"):
        rate = cfg["cny_per_million"][period]
        for name in ("cache", "input", "output"):
            require(0 < rate[name] < math.inf, "单价无效")


def new_task(db, name, purpose, route, reason, size=None):
    key = uuid.uuid4().hex[:16]
    db.execute("INSERT INTO tasks(id,created,project,purpose,route,reason,size) VALUES (?,?,?,?,?,?,?)",
               (key, monitor.now(), name, purpose, route, reason, worker.size_label(size)))
    return key


def reserve(db, cfg, job, retry):
    stamp = monitor.now()
    with db:
        db.execute("BEGIN IMMEDIATE")
        require(not db.execute("SELECT 1 FROM attempts WHERE cny IS NULL").fetchone(),
                "有运行中或费用待核的任务，暂停新委派")
        spent = monitor.month_spend(db, stamp[:7])["known_cny"]
        remaining = cfg["task_cny"]
        if retry:
            key = retry
            t = monitor.task(db, key)
            history = monitor.attempts(db, key)
            require(t["project"] == job["project"] and t["purpose"] == job["purpose"]
                    and t["size"] == job.get("size") and t["route"] == "dsh" and not t["result"] and history,
                    "只能续做同项目同用途同规模的未结任务")
            last = history[-1]
            require(len(history) < cfg["max_attempts"], "已达到任务尝试上限")
            require(last["status"] not in ("stalled", "invalid_output")
                    and not last["metrics"].get("unchanged"), "未取得进展或候选越界，请接管")
            require(last["status"] == "done" or last["metrics"].get("checkpoint"),
                    "未留下可验证的候选，请接管，避免从头付费")
            if len(history) > 1:
                previous = {r["metrics"].get("checkpoint") for r in history[:-1]}
                require(last["metrics"].get("checkpoint")
                        and last["metrics"]["checkpoint"] not in previous, "多次执行没有新成果，请接管")
            remaining -= sum(r["cny"] for r in history)
            n = len(history) + 1
        else:
            key = new_task(db, job["project"], job["purpose"], "dsh", job["reason"], job.get("size"))
            n = 1
        require(remaining > 1e-9, "任务累计费用已达到上限")
        monthly = cfg["monthly_cny"] - spent
        require(monthly >= min(remaining, cfg["per_run_cny"]) - 1e-9 and monthly > 1e-9,
                "本月可用预算不足以预留本次费用")
        db.execute("INSERT INTO attempts(task,n,started,model,effort,status,metrics) VALUES(?,?,?,?,?,?,?)",
                   (key, n, stamp, cfg["model"], job.get("effort", "low"), "running",
                    json.dumps({"ceiling_cny": round(min(monthly, remaining), 9)})))
    return key, n


def dispatch(db, cfg, job, files, retry, binary, secret, decision=None):
    decision = decision or quota.routing(cfg)
    require(decision["allow"], "未满足付费委派条件，请由 Codex 处理")
    source_hash = worker.fingerprint(files)
    scope_hash = worker.fingerprint({name: b"w" if name in job["write"] else b"r" for name in files})
    resume = None
    if retry:
        require(re.fullmatch("[0-9a-f]{16}", retry), "任务编号不合法")
        runs = monitor.attempts(db, retry)
        require(runs and all(r["cny"] is not None for r in runs), "请先核对任务与费用")
        last = runs[-1]
        prior = last["metrics"]
        require(prior.get("base_hash") == source_hash and prior.get("scope_hash") == scope_hash,
                "读写范围或源文件已变化，请接管")
        if prior.get("checkpoint"):
            folder = HOME / "proposals" / f"{retry}-{last['n']}" / "files"
            resume = worker.restore(folder, job, files, prior["checkpoint"], cfg["input_bytes"] * 2)
    key, n = reserve(db, cfg, job, retry)
    out = HOME / "proposals" / f"{key}-{n}"
    started = time.monotonic()
    m = monitor.attempts(db, key)[-1]["metrics"]
    m.update(started=0, tools=0, tool_errors=0, steps=[], files=0, price_date=cfg["price_date"],
             route=decision, base_hash=source_hash, scope_hash=scope_hash, resumed=resume is not None)
    status, answer = "interrupted", ""
    try:
        status, answer = worker.launch(job, cfg, files, out, binary, secret, m, resume)
    except OSError:
        status = "environment_error"
    finally:
        seconds = round(time.monotonic() - started, 2)
        complete = bool(m["steps"]) and all(m["steps"]) and len(m["steps"]) == m["started"]
        cny = round(sum(s["cny"] for s in m["steps"]), 9) if complete and status in (
            "done", "invalid_output") else None
        with db:
            db.execute("""UPDATE attempts SET status=?,seconds=?,metrics=?,cny=?
                          WHERE task=? AND n=? AND status='running'""",
                       (status, seconds, json.dumps(m), cny, key, n))
    emit(dict(task=key, attempt=n, status=status, verification="pending", seconds=seconds,
              estimated_cny=cny, steps=m["started"], tools=m["tools"],
              proposal=str(out) if status == "done" and m["files"] else None,
              checkpoint=bool(m.get("checkpoint")), resumed=m["resumed"],
              allocation=decision["reason"], answer=answer))
    return 0 if status == "done" else 2


def arguments():
    cli = argparse.ArgumentParser(description="个人项目分工、验收与用量账本")
    cmd = cli.add_subparsers(dest="action", required=True)
    for name in ("status", "preview", "run"):
        p = cmd.add_parser(name)
        p.add_argument("--mode", choices=quota.MODES)
        p.add_argument("--minutes", type=int, help="本次预计还要工作多少分钟")
        if name == "run":
            p.add_argument("--retry", metavar="TASK")
    local = cmd.add_parser("local", help="登记由 Codex 直接完成的对照任务")
    local.add_argument("project")
    local.add_argument("--size", type=worker.size_label)
    local.add_argument("purpose", choices=worker.PURPOSES)
    local.add_argument("reason", choices=("tiny", "risk", "unclear", "baseline", "blocked", "user"))
    end = cmd.add_parser("close")
    end.add_argument("id")
    end.add_argument("result", choices=RESULTS)
    end.add_argument("--issue", choices=ISSUES)
    end.add_argument("--seconds", type=int)
    settle = cmd.add_parser("settle", help="核实后补录单次实际费用")
    settle.add_argument("id")
    settle.add_argument("n", type=int)
    settle.add_argument("cny", type=float)
    settle.add_argument("--confirmed-stopped", action="store_true")
    add = cmd.add_parser("attach", help="为一个任务关联一次已完成的个人 Codex 主轮次")
    add.add_argument("id")
    add.add_argument("turn")
    add.add_argument("logs", nargs="+")
    show = cmd.add_parser("report")
    show.add_argument("--since")
    show.add_argument("--project")
    show.add_argument("--size", type=worker.size_label)
    show.add_argument("--json", action="store_true")
    show.add_argument("--details", action="store_true")
    cmd.add_parser("detail").add_argument("id")
    return cli.parse_args()


def main():
    args = arguments()
    action = args.action
    cfg = json.loads(POLICY.read_text(encoding="utf-8"))
    if action in ("status", "preview", "run"):
        check_limits(cfg)
        decision = quota.routing(cfg, args.mode, args.minutes)
        if action == "status":
            emit(dict(enabled=cfg["enabled"], **decision))
            return 0
        job = json.load(sys.stdin)
        names = worker.validate(job)
        if action == "preview":
            emit(dict(enabled=cfg["enabled"], registered=job["project"] in cfg["projects"],
                      purpose=job["purpose"], mode="workspace-write" if job["write"] else "read-only",
                      files=len(names), writes=len(job["write"]), effort=job.get("effort", "low"),
                      reservation_cny=cfg["per_run_cny"], routing=decision, sent=False))
            return 0
        root = project(cfg, job["project"])
        if not decision["allow"]:
            emit(dict(status="codex", reason=decision["reason"], sent=False))
            return 0
        binary = shutil.which("dsh")
        secret = os.getenv("BJ_DSH_PERSONAL_KEY", "").strip()
        require(sys.platform == "linux" and binary and secret, "需要 Linux/WSL、dsh 和个人专用密钥环境")
        files = worker.snapshot(root, job, cfg["input_bytes"])
    readonly = action in ("report", "detail")
    if not readonly:
        require(cfg.get("enabled") is True, "草稿未启用，账本未改动")
    if action == "local":
        project(cfg, args.project)
    with contextlib.closing(monitor.connect(HOME, readonly)) as db:
        if action == "run":
            return dispatch(db, cfg, job, files, args.retry, binary, secret, decision)
        if action == "report":
            data = monitor.report(db, args.since, args.project, args.details, args.size)
            if args.json or args.details:
                emit(data)
            else:
                monitor.display(data)
            return 0
        if action == "detail":
            emit(monitor.record(db, args.id))
            return 0
        with db:
            db.execute("BEGIN IMMEDIATE")
            if action == "local":
                emit({"task": new_task(db, args.project, args.purpose, "codex", args.reason, args.size)})
                return 0
            t = monitor.task(db, args.id)
            project(cfg, t["project"])
            runs = monitor.attempts(db, args.id)
            if action == "close":
                require(not t["result"], "该任务已经结案")
                require(args.seconds is None or args.seconds >= 0, "耗时不能为负值")
                require(args.result == "accepted" or args.issue, "请用 --issue 记录原因")
                if runs:
                    require(runs[-1]["status"] != "running", "请先确认运行状态")
                    if args.result in ("accepted", "fixed"):
                        require(runs[-1]["status"] == "done", "执行未完成，不能记录为验收通过")
                db.execute("UPDATE tasks SET result=?,issue=?,total_s=? WHERE id=?",
                           (args.result, args.issue, args.seconds, args.id))
            elif action == "settle":
                require(math.isfinite(args.cny) and args.cny >= 0 and 1 <= args.n <= len(runs),
                        "请核实金额及运行序号")
                r = runs[args.n - 1]
                require(r["status"] != "running" or args.confirmed_stopped, "需要先核实进程已停止")
                db.execute("""UPDATE attempts SET cny=?,adjusted=1,
                            status=CASE WHEN status='running' THEN 'interrupted' ELSE status END
                            WHERE task=? AND n=?""", (args.cny, args.id, args.n))
            elif action == "attach":
                require(t["result"], "请先结案")
                totals = monitor.codex_usage(args.turn, args.logs)
                db.execute("INSERT INTO linked_turns(turn,task,usage) VALUES(?,?,?)",
                           (args.turn, args.id, json.dumps(totals)))
        emit({"task": args.id, "recorded": action})
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except sqlite3.IntegrityError:
        sys.exit("重复记录，已取消。请检查主轮次是否已归属于另一任务。")
    except (OSError, sqlite3.Error, KeyError, TypeError):
        sys.exit("环境、日志或配置异常。未确认的运行请先核对账本。")
    except ValueError as exc:
        sys.exit(str(exc))
