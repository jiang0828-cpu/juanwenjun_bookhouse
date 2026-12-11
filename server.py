#!/usr/bin/env python3
"""Wenjun Bookhouse live server: serves reading UI and runs real-time evolution on feedback."""
from __future__ import annotations

import argparse
import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import bookhouse_cli as cli

ROOT = Path(__file__).resolve().parent
PUBLIC_DIR = ROOT / "public"
WRITE_LOCK = threading.Lock()


class BookhouseHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def send_json(self, data: dict, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path.startswith("/api/bookhouse"):
            self.send_json(cli.load_all_data())
            return
        if self.path.startswith("/api/feedback"):
            qs = parse_qs(urlparse(self.path).query)
            wid = (qs.get("work_id") or [""])[0].strip()
            fb = json.loads(cli.FEEDBACK_FILE.read_text(encoding="utf-8")) if cli.FEEDBACK_FILE.exists() else []
            if wid and wid != "ALL":
                fb = [x for x in fb if x.get("work_id") == wid]
            self.send_json({"ok": True, "items": fb[:100]})
            return
        rel = self.path.split("?")[0].lstrip("/") or "index.html"
        target = (PUBLIC_DIR / rel).resolve()
        if not str(target).startswith(str(PUBLIC_DIR.resolve())) or not target.is_file():
            target = PUBLIC_DIR / "index.html"
        raw = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "text/html; charset=utf-8"
        if ctype.startswith("text/") and "charset" not in ctype:
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self) -> None:
        if not self.path.startswith("/api/feedback"):
            self.send_json({"error": "Not found"}, status=404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(min(max(length, 0), 65536)).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self.send_json({"error": "Invalid JSON"}, status=400)
            return
        if not isinstance(payload, dict):
            self.send_json({"error": "Expected JSON object"}, status=400)
            return
        with WRITE_LOCK:
            fb = json.loads(cli.FEEDBACK_FILE.read_text(encoding="utf-8")) if cli.FEEDBACK_FILE.exists() else []
            payload["processed"] = False
            payload.setdefault("time", cli.now_str())
            fb.insert(0, payload)
            cli.FEEDBACK_FILE.write_text(json.dumps(fb, ensure_ascii=False, indent=2), encoding="utf-8")
            evo = cli.evolve_from_feedback()
            cli.cmd_sync_docs(argparse.Namespace(note=""))
            cli.cmd_build_static(argparse.Namespace())
        self.send_json({"ok": True, "evolution": evo})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8780)
    args = ap.parse_args()
    ThreadingHTTPServer(("0.0.0.0", args.port), BookhouseHandler).serve_forever()


if __name__ == "__main__":
    main()
