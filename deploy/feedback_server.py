#!/usr/bin/env python3
"""Lightweight standalone SQLite feedback collector for Wenjun Bookhouse public site."""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BJT = timezone(timedelta(hours=8))
DEFAULT_DB = Path(os.environ.get("WENJUN_FEEDBACK_DB", "/var/lib/wenjun_bookhouse/feedback.db"))
ADMIN_TOKEN = os.environ.get("FEEDBACK_ADMIN_TOKEN", "").strip()
RATE_WINDOW_SEC = 60
RATE_MAX_REQ = 6
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, list[float]] = {}
_DB_LOCK = threading.Lock()


def now_bjt() -> str:
    return datetime.now(BJT).strftime("%Y-%m-%d %H:%M")


def init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            work_id TEXT NOT NULL,
            chapter_idx INTEGER DEFAULT 0,
            chapter_title TEXT DEFAULT '',
            issue_type TEXT DEFAULT '',
            reader TEXT DEFAULT '书屋常客',
            rating INTEGER DEFAULT 8,
            tags TEXT DEFAULT '[]',
            comment TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            client_ip TEXT DEFAULT '',
            processed INTEGER DEFAULT 0
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_fb_work ON feedback(work_id, id DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_fb_proc ON feedback(processed, id ASC)")
    conn.commit()
    return conn


def clean_text(val: object, max_len: int) -> str:
    s = str(val or "").strip()
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
    s = html.escape(s, quote=False)
    return s[:max_len]


def check_rate_limit(ip: str, now_ts: float | None = None) -> bool:
    t = now_ts if now_ts is not None else time.monotonic()
    with _RATE_LOCK:
        hits = [x for x in _RATE_BUCKETS.get(ip, []) if t - x < RATE_WINDOW_SEC]
        if len(hits) >= RATE_MAX_REQ:
            _RATE_BUCKETS[ip] = hits
            return False
        hits.append(t)
        _RATE_BUCKETS[ip] = hits
        return True


def make_handler(conn: sqlite3.Connection, admin_token: str = ""):
    class FeedbackHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            return

        def send_json(self, data: dict | list, status: int = 200) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(raw)

        def is_admin(self) -> bool:
            if not admin_token:
                return False
            auth = self.headers.get("Authorization", "")
            tok = auth[7:].strip() if auth.startswith("Bearer ") else self.headers.get("X-Admin-Token", "").strip()
            return bool(tok) and tok == admin_token

        def read_json_body(self) -> dict | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(min(max(length, 0), 32768)).decode("utf-8")
                obj = json.loads(raw)
                return obj if isinstance(obj, dict) else None
            except (ValueError, UnicodeDecodeError):
                return None

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Admin-Token")
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            if parsed.path == "/api/health":
                self.send_json({"ok": True})
                return
            if parsed.path == "/api/feedback":
                work_id = clean_text((qs.get("work_id") or [""])[0], 32)
                with _DB_LOCK:
                    if not work_id or work_id == "ALL":
                        rows = conn.execute(
                            "SELECT id, work_id, chapter_idx, chapter_title, issue_type, reader, rating, tags, comment, created_at, processed "
                            "FROM feedback ORDER BY id DESC LIMIT 100"
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            "SELECT id, work_id, chapter_idx, chapter_title, issue_type, reader, rating, tags, comment, created_at, processed "
                            "FROM feedback WHERE work_id = ? ORDER BY id DESC LIMIT 30",
                            (work_id,),
                        ).fetchall()
                items = [
                    {
                        "id": r["id"],
                        "work_id": r["work_id"],
                        "chapter_idx": r["chapter_idx"],
                        "chapter_title": r["chapter_title"],
                        "issue_type": r["issue_type"],
                        "reader": r["reader"],
                        "rating": r["rating"],
                        "tags": json.loads(r["tags"] or "[]"),
                        "comment": r["comment"],
                        "time": r["created_at"],
                        "processed": bool(r["processed"]),
                    }
                    for r in rows
                ]
                self.send_json({"ok": True, "items": items})
                return
            if parsed.path == "/api/feedback/export":
                if not self.is_admin():
                    self.send_json({"error": "Unauthorized"}, 401)
                    return
                only_pending = (qs.get("pending") or ["1"])[0] != "0"
                sql = (
                    "SELECT id, work_id, chapter_idx, chapter_title, issue_type, reader, rating, tags, comment, created_at, processed "
                    "FROM feedback " + ("WHERE processed = 0 " if only_pending else "") + "ORDER BY id ASC LIMIT 500"
                )
                with _DB_LOCK:
                    rows = conn.execute(sql).fetchall()
                items = [
                    {
                        "id": r["id"],
                        "work_id": r["work_id"],
                        "chapter_idx": r["chapter_idx"],
                        "chapter_title": r["chapter_title"],
                        "issue_type": r["issue_type"],
                        "reader": r["reader"],
                        "rating": r["rating"],
                        "tags": json.loads(r["tags"] or "[]"),
                        "comment": r["comment"],
                        "time": r["created_at"],
                        "processed": bool(r["processed"]),
                    }
                    for r in rows
                ]
                self.send_json({"ok": True, "items": items})
                return
            self.send_json({"error": "Not found"}, 404)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/feedback/ack":
                if not self.is_admin():
                    self.send_json({"error": "Unauthorized"}, 401)
                    return
                body = self.read_json_body()
                if not body or not isinstance(body.get("ids"), list):
                    self.send_json({"error": "Expected ids list"}, 400)
                    return
                ids = [int(x) for x in body["ids"] if isinstance(x, int) or str(x).isdigit()]
                if ids:
                    placeholders = ",".join("?" for _ in ids)
                    with _DB_LOCK:
                        conn.execute(f"UPDATE feedback SET processed = 1 WHERE id IN ({placeholders})", ids)
                        conn.commit()
                self.send_json({"ok": True, "acked": len(ids)})
                return

            if parsed.path != "/api/feedback":
                self.send_json({"error": "Not found"}, 404)
                return

            ip = (self.headers.get("X-Forwarded-For", "").split(",")[0].strip() or self.client_address[0])
            if not check_rate_limit(ip):
                self.send_json({"error": "提交太频繁，请稍后再试"}, 429)
                return

            body = self.read_json_body()
            if not body:
                self.send_json({"error": "Invalid JSON"}, 400)
                return

            work_id = clean_text(body.get("work_id"), 32)
            if not re.match(r"^W-\d{3,4}$", work_id):
                self.send_json({"error": "Invalid work_id"}, 400)
                return
            try:
                ch_idx = max(0, int(body.get("chapter_idx", 0)))
            except (TypeError, ValueError):
                ch_idx = 0
            ch_title = clean_text(body.get("chapter_title"), 80)
            issue_type = clean_text(body.get("issue_type"), 24)
            reader = clean_text(body.get("reader"), 32) or "书屋常客"
            try:
                rating = min(10, max(1, int(body.get("rating", 8))))
            except (TypeError, ValueError):
                rating = 8
            raw_tags = body.get("tags") if isinstance(body.get("tags"), list) else []
            tags = [clean_text(t, 20) for t in raw_tags[:8] if clean_text(t, 20)]
            comment = clean_text(body.get("comment"), 1000)
            if not comment and not tags:
                self.send_json({"error": "请至少选择标签或填写手记"}, 400)
                return

            created = now_bjt()
            with _DB_LOCK:
                cur = conn.execute(
                    "INSERT INTO feedback (work_id, chapter_idx, chapter_title, issue_type, reader, rating, tags, comment, created_at, client_ip, processed) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                    (work_id, ch_idx, ch_title, issue_type, reader, rating, json.dumps(tags, ensure_ascii=False), comment, created, ip[:64]),
                )
                conn.commit()
                row_id = cur.lastrowid
            self.send_json({"ok": True, "id": row_id, "time": created})

    return FeedbackHandler


def main() -> None:
    ap = argparse.ArgumentParser(description="Wenjun Bookhouse public feedback collector")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8781)
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = ap.parse_args()
    conn = init_db(args.db)
    ThreadingHTTPServer((args.host, args.port), make_handler(conn, ADMIN_TOKEN)).serve_forever()


if __name__ == "__main__":
    main()
