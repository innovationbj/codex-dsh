"""Local Codex quota and routing. No credentials, network, or writes."""
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
import json
import math
from pathlib import Path
import time

MODES = ("auto", "codex-only", "eco")
WINDOWS = {300: "five", 10080: "week"}
SUFFIXES = (".jsonl", ".jsonl.zst", ".jsonl.zstd")


def stamp(value):
    if isinstance(value, str):
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("missing timezone")
        return dt.timestamp()
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError("invalid time")
    return value / 1000 if value > 1e11 else value


def logs(roots, warnings):
    seen = set()
    for raw in roots:
        path = Path(raw).expanduser()
        if not path.is_absolute() or not path.exists() or path.is_symlink():
            warnings.add("日志目录不可用")
            continue
        try:
            for p in [path] if path.is_file() else path.rglob("*"):
                if (not p.name.endswith(SUFFIXES) or p.is_symlink()
                        or not p.is_file() or p in seen):
                    continue
                meta = p.stat()
                seen.add(p)
                yield p, meta.st_mtime_ns, meta.st_size, meta.st_ino
        except OSError:
            warnings.add("部分日志无法访问")


@contextmanager
def stream(path):
    if path.suffix not in (".zst", ".zstd"):
        with path.open("rb") as f:
            yield f
        return
    try:
        from compression import zstd
    except ImportError:
        raise ValueError("压缩日志需要 Python 3.14 和 compression.zstd") from None
    try:
        with zstd.open(path, "rb") as f:
            yield f
    except zstd.ZstdError as exc:
        raise ValueError("压缩日志无效") from exc


def snapshot(rec):
    # Adapted from Token Watcher codexQuota.js (see THIRD_PARTY_NOTICES.md).
    payload = rec.get("payload") or {}
    if payload.get("type") != "token_count":
        return None
    limits = payload.get("rate_limits")
    if limits is None or limits.get("limit_id") not in (None, "codex"):
        return None
    # A newer incomplete main snapshot must supersede an older low quota.
    windows = {}
    result = {"time": stamp(rec["timestamp"]), "windows": windows}
    if limits.get("plan_type") not in (None, "plus", "pro", "prolite", "free", "go"):
        return result
    for key in ("primary", "secondary"):
        try:
            w = limits.get(key) or {}
            tag = WINDOWS.get(w.get("window_minutes"))
            used = w.get("used_percent")
            if tag and type(used) in (int, float) and 0 <= used <= 100:
                reset = stamp(w.get("resets_at"))
                if 0 < reset - result["time"] <= w["window_minutes"] * 60 + 60:
                    windows[tag] = {"left": round(100 - used, 3), "reset": reset}
        except (ValueError, TypeError, AttributeError, OverflowError):
            continue
    return result


@lru_cache(maxsize=64)
def _latest(path, mtime, size, inode):
    # Only retain sanitized measurements. No session text in the cache.
    best = None
    with stream(path) as src:
        for line in src:
            if b'"rate_limits"' not in line:
                continue
            try:
                row = snapshot(json.loads(line))
                if row and (best is None or row["time"] >= best["time"]):
                    best = row
            except (KeyError, ValueError, AttributeError, TypeError, OverflowError):
                continue
    return best


def latest(roots, warnings, now):
    # Old snapshots cannot authorize spending. Avoid opening years of archives.
    files = sorted(logs(roots, warnings), key=lambda x: x[1], reverse=True)
    best = None
    for item in files:
        if item[1] / 1e9 < max(now - 7 * 86400, best["time"] if best else 0) - 1:
            break
        try:
            row = _latest(*item)
            if row and (best is None or row["time"] > best["time"]):
                best = row
        except (OSError, EOFError, ValueError, RuntimeError) as e:
            warnings.add("部分额度日志无法读取" if not isinstance(e, ValueError) else "请检查压缩日志支持")
    return best


def decide(cfg, sample, now, mode=None, minutes=None):
    """Only a fresh, complete two-window snapshot can trigger auto delegation."""
    selected = mode or cfg["mode"]
    if selected not in MODES or cfg["mode"] not in MODES:
        raise ValueError("未知分工模式")
    if cfg["mode"] == "codex-only":
        selected = "codex-only"
    plan = cfg["planned_minutes"] if minutes is None else minutes
    if type(plan) is not int or not 0 <= plan <= 1440:
        raise ValueError("计划时长应为 0 到 1440 分钟")
    valid = bool(sample and 0 <= now - sample["time"] <= cfg["fresh_minutes"] * 60)
    win = sample["windows"] if sample else {}
    valid = valid and all(name in win and 0 < win[name]["reset"] - now <= size * 60 + 60
                          for size, name in WINDOWS.items())
    reason = "sufficient"
    if selected == "codex-only" or not plan:
        reason = "codex-only"
    elif selected == "eco":
        reason = "eco"
    elif not valid:
        reason = "unknown"
    else:
        for period, name in WINDOWS.items():
            remaining = (win[name]["reset"] - now) / 60
            if remaining <= cfg["reset_grace_minutes"]:
                continue
            # Five-hour demand follows the work ahead. For the week also
            # preserve headroom for future days, scaled down for short sessions.
            demand = min(remaining, plan) if name == "five" else remaining * min(1, plan / 120)
            # Pace alone should never trigger a paid job while plenty remains.
            threshold = min(30 if name == "five" else 25, 80 * demand / period)
            if win[name]["left"] < threshold:
                reason = name
                break
    return dict(mode=selected, reason=reason, valid=valid, minutes=plan, sample=sample,
                allow=cfg["enabled"] is True and reason in ("eco", "five", "week"))


def routing(cfg, mode=None, minutes=None, *, panel=False):
    now = time.time()
    warnings = set()
    sample = latest(cfg["codex_roots"], warnings, now) if panel or cfg["enabled"] is True else None
    decision = decide(cfg, sample, now, mode, minutes)
    if warnings and decision["mode"] == "auto":
        decision.update(allow=False, reason="unknown", valid=False)
    return {**decision, "warnings": sorted(warnings)}
