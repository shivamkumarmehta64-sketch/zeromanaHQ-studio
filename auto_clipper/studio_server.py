"""Local Studio Control Center server for ZeroManaHQ (serves docs/ + /api/run)."""

from __future__ import annotations

import argparse
import http.server
import json
import os
import socketserver
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
BRAIN_CLI = Path(__file__).resolve().parent / "brain_cli.py"
JOB_LOCK = threading.Lock()
CURRENT_JOB: dict[str, str | bool] = {"running": False, "log": "", "status": "idle"}


def _run_job(cmd: list[str]) -> None:
    with JOB_LOCK:
        CURRENT_JOB["running"] = True
        CURRENT_JOB["status"] = "running"
        CURRENT_JOB["log"] = f"$ {' '.join(cmd)}\n"
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(Path(__file__).resolve().parent),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            with JOB_LOCK:
                CURRENT_JOB["log"] = str(CURRENT_JOB["log"])[-12000:] + line
        rc = proc.wait()
        with JOB_LOCK:
            CURRENT_JOB["running"] = False
            CURRENT_JOB["status"] = "done" if rc == 0 else f"failed (exit {rc})"
    except Exception as exc:
        with JOB_LOCK:
            CURRENT_JOB["running"] = False
            CURRENT_JOB["status"] = f"error: {exc}"


class StudioHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DOCS_DIR), **kwargs)

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.startswith("/api/job"):
            with JOB_LOCK:
                self._send_json(200, dict(CURRENT_JOB))
            return
        super().do_GET()

    def do_POST(self) -> None:
        if self.path != "/api/run":
            self._send_json(404, {"error": "Not found"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        data = json.loads(raw or "{}")

        with JOB_LOCK:
            if CURRENT_JOB["running"]:
                self._send_json(409, {"error": "A job is already running."})
                return

        url = str(data.get("url", "")).strip()
        anime = str(data.get("anime", "Black Clover")).strip() or "Black Clover"
        topic = str(data.get("topic", "")).strip()
        privacy = str(data.get("privacy", "private")).strip()
        upload = bool(data.get("upload", False))

        cmd = [sys.executable, str(BRAIN_CLI), "--anime", anime, "--privacy", privacy]
        if url:
            cmd.extend(["--url", url])
        else:
            cmd.extend(["--sources-file", str(REPO_ROOT / "sources.txt")])
        if topic:
            cmd.extend(["--topic", topic])
        if upload:
            cmd.append("--upload")

        threading.Thread(target=_run_job, args=(cmd,), daemon=True).start()
        self._send_json(202, {"started": True, "cmd": " ".join(cmd)})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()

    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", args.port), StudioHandler) as httpd:
        url = f"http://127.0.0.1:{args.port}/"
        print(f"ZeroManaHQ Studio running at {url}", flush=True)
        if args.open:
            webbrowser.open(url)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
