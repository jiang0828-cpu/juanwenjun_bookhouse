#!/usr/bin/env python3
"""Wenjun Bookhouse live server: serves reading UI, direct shelf curation save, and real-time feedback evolution."""
from __future__ import annotations

import argparse
import hmac
import json
import mimetypes
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "deploy"))

import bookhouse_cli as cli  # noqa: E402
import feedback_server as fs  # noqa: E402

PUBLIC_DIR = ROOT / "public"
WRITE_LOCK = threading.Lock()
LOCAL_SESSION_SECRET = secrets.token_hex(32)


class BookhouseHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def send_json(self, data: dict, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def read_json_body(self, max_bytes: int = 131072) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(min(max(length, 0), max_bytes)).decode("utf-8"))
            return payload if isinstance(payload, dict) else None
        except (ValueError, UnicodeDecodeError):
            return None

    def is_admin(self) -> bool:
        auth = self.headers.get("Authorization", "")
        tok = auth[7:].strip() if auth.startswith("Bearer ") else self.headers.get("X-Admin-Token", "").strip()
        if tok:
            if fs.ADMIN_TOKEN and hmac.compare_digest(tok, fs.ADMIN_TOKEN):
                return True
            if fs.verify_session_token(tok, LOCAL_SESSION_SECRET):
                return True
        u_hdr = self.headers.get("X-Admin-User", "")
        p_hdr = self.headers.get("X-Admin-Pass", "")
        if u_hdr and p_hdr and fs.verify_admin_credentials(u_hdr, p_hdr):
            return True
        digest_hdr = self.headers.get("X-Admin-Digest", "").strip().lower()
        if fs.ADMIN_USER_SHA256 and fs.ADMIN_PASS_SHA256 and digest_hdr:
            expected_digest = f"{fs.ADMIN_USER_SHA256.lower()}:{fs.ADMIN_PASS_SHA256.lower()}"
            if hmac.compare_digest(digest_hdr, expected_digest):
                return True
        return False

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/bookhouse":
            self.send_json(cli.load_all_data())
            return
        if parsed.path == "/api/curation":
            cur = cli.load_curation()
            if cli.CURATION_FILE.exists():
                try:
                    raw = json.loads(cli.CURATION_FILE.read_text(encoding="utf-8-sig"))
                    if isinstance(raw, dict) and raw.get("updated_at"):
                        cur["updated_at"] = str(raw["updated_at"])
                except (OSError, ValueError):
                    pass
            self.send_json({"ok": True, "curation": cur})
            return
        if parsed.path == "/api/feedback":
            qs = parse_qs(parsed.query)
            wid = (qs.get("work_id") or [""])[0].strip()
            fb = json.loads(cli.FEEDBACK_FILE.read_text(encoding="utf-8")) if cli.FEEDBACK_FILE.exists() else []
            if wid and wid != "ALL":
                fb = [x for x in fb if x.get("work_id") == wid]
            self.send_json({"ok": True, "items": fb[:100]})
            return
        rel = parsed.path.lstrip("/") or "index.html"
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
        parsed = urlparse(self.path)
        if parsed.path == "/api/admin/login":
            body = self.read_json_body(4096)
            if not body:
                self.send_json({"error": "Invalid JSON"}, status=400)
                return
            if not fs.verify_admin_credentials(str(body.get("username") or ""), str(body.get("password") or "")):
                self.send_json({"error": "账号或口令有误"}, status=401)
                return
            self.send_json({"ok": True, "token": fs.issue_session_token(LOCAL_SESSION_SECRET)})
            return

        if parsed.path == "/api/curation":
            if not self.is_admin():
                self.send_json({"error": "馆长凭证已过期或未授权，请验证一次馆长口令"}, status=401)
                return
            body = self.read_json_body(131072)
            raw_cur = body.get("curation") if isinstance(body, dict) and isinstance(body.get("curation"), dict) else body
            clean_cur = fs.sanitize_curation(raw_cur)
            if not clean_cur:
                self.send_json({"error": "无效的书架配置格式"}, status=400)
                return
            with WRITE_LOCK:
                cli.CURATION_FILE.write_text(json.dumps(clean_cur, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                cli.cmd_sync_docs(argparse.Namespace(note=""))
                cli.cmd_build_static(argparse.Namespace())
            self.send_json({"ok": True, "curation": clean_cur, "github_sync": "local_file"})
            return

        if not parsed.path.startswith("/api/feedback"):
            self.send_json({"error": "Not found"}, status=404)
            return
        payload = self.read_json_body(65536)
        if not payload:
            self.send_json({"error": "Invalid JSON"}, status=400)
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
