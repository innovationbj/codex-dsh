"""Read-only, loopback-only dashboard. Demo uses only generated rows."""
import argparse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import subprocess
import threading
import webbrowser

from usage import ROOT, Local, quota, worker, report

ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/mark.svg": ("mark.svg", "image/svg+xml")}


class Demo:
    def read(self):
        now = datetime.now(worker.TZ)
        ts = now.timestamp()
        records = []
        cents = [36, 74, 23, 128, 48, 0, 86, 51, 27, 66, 89, 7, 0, 31, 38, 65, 14,
                 92, 31, 35, 48, 109, 55, 32, 82, 0, 77, 22, 8, 128, 13]
        examples = [("Atlas", "test", "batch"), ("Paper", "docs", "bounded"),
                    ("Orbit", "implement", "bounded"), ("Atlas", "direct", None),
                    ("Paper", "review", "second_opinion"), ("Orbit", "refactor", "batch")]
        for d, total in enumerate(cents):
            if not total:
                continue
            count = 4 if d == 0 else (2 + d % 4)
            for i in range(count):
                idx = d * 4 + i
                project, purpose, why = examples[idx % len(examples)]
                direct = purpose == "direct"
                at = (now - timedelta(days=d)).replace(hour=20, minute=42, second=6)
                if not d:
                    at = now
                at -= timedelta(seconds=min(i * 1684, at.hour * 3600 + at.minute * 60))
                price = [8, 3, 16, 9][i] if not d else total / count
                records.append(dict(
                    id=f"demo-{d}-{i}", ts=at.timestamp(), project=project, purpose=purpose,
                    source="direct" if direct else "skill", model="deepseek-flash",
                    cny=price / 100, adjusted=not direct and idx % 5 == 1,
                    state="usage" if direct else "done", seconds=None if direct else 42 + idx * 11 % 140,
                    result=None if direct else ("fixed" if idx % 7 == 2 else "accepted"),
                    attempt=2 if not direct and idx % 7 == 2 else 1,
                    reason=why, allocation=None if direct else "week",
                    tokens=dict(input=12752 + idx, output=4432 + idx, cache=5209 + idx),
                    tools=None if direct else 7, steps=None if direct else 4))
        sample = dict(time=ts - 112, windows={"five": dict(left=68, reset=ts + 8380),
                                            "week": dict(left=43, reset=ts + 293640)})
        cfg = dict(enabled=False, mode="auto", planned_minutes=120, fresh_minutes=45,
                   reset_grace_minutes=15)
        return dict(demo=True, enabled=False, ledger=True, independent=True, codex=True,
                    budget=50, quota=quota.decide(cfg, sample, ts), warnings=[], records=records)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_body(self, kind, body, status=200):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        port = self.server.server_port
        allowed = (f"127.0.0.1:{port}", f"localhost:{port}")
        if (self.headers.get("Host") not in allowed or
                self.headers.get("Origin") not in (None, *("http://" + h for h in allowed))):
            return self.send_body("text/plain", b"Forbidden", 403)
        if self.path in ASSETS:
            name, kind = ASSETS[self.path]
            return self.send_body(kind, (ROOT / "web" / name).read_bytes())
        if self.path != "/api/usage":
            return self.send_body("text/plain", b"Not found", 404)
        try:
            with self.server.lock:
                data = report(self.server.source)
                body = json.dumps(data, ensure_ascii=False, allow_nan=False,
                                  separators=(",", ":")).encode()
        except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError):
            return self.send_body("application/json", b'{"error":"configuration"}', 503)
        self.send_body("application/json", body)


def make_server(source, port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.source, server.lock = source, threading.Lock()
    return server


def main():
    cli = argparse.ArgumentParser(description="BJ Monitor · 本地费用与额度")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="只展示模拟数据")
    mode.add_argument("--local", action="store_true", help="只读个人账本和已指定的目录")
    cli.add_argument("--port", type=int, default=18760)
    cli.add_argument("--policy", type=Path)
    cli.add_argument("--summary", action="store_true", help="只输出本月及累计汇总，不启动服务")
    cli.add_argument("--ledger-dir", type=Path, default=Path.home() / ".local/state/bj-codex-dsh")
    cli.add_argument("--dsh-dir", type=Path, action="append", default=[])
    cli.add_argument("--open", action="store_true", help="打开系统浏览器")
    args = cli.parse_args()
    if args.demo:
        source = Demo()
    else:
        personal = Path.home() / ".codex/skills/bj-codex-dsh/policy.json"
        default = personal if personal.is_file() else ROOT.parent / "bj-codex-dsh" / "policy.json"
        source = Local((args.policy or default).expanduser(), args.ledger_dir.expanduser(),
                       [p.expanduser().absolute() for p in args.dsh_dir])
    if args.summary:
        print(json.dumps(report(source, summary=True), ensure_ascii=False, indent=2))
        return
    try:
        server = make_server(source, args.port)
    except OSError:
        cli.error("无法绑定本机端口，请更换 --port")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(("模拟数据" if args.demo else "本地只读") + f" · {url} · Ctrl+C 退出", flush=True)
        if args.open:
            if shutil.which("explorer.exe"):
                subprocess.Popen(["explorer.exe", url])
            else:
                webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
