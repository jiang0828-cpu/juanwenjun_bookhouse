#!/usr/bin/env python3
"""Lightweight standalone SQLite feedback & shelf-curation service for Wenjun Bookhouse."""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BJT = timezone(timedelta(hours=8))
DEFAULT_DB = Path(os.environ.get("WENJUN_FEEDBACK_DB", "/var/lib/wenjun_bookhouse/feedback.db"))
ADMIN_TOKEN = os.environ.get("FEEDBACK_ADMIN_TOKEN", "").strip()
ADMIN_USER_SHA256 = os.environ.get(
    "ADMIN_USER_SHA256",
    "73d1b1b1bc1dabfb97f216d897b7968e44b06457920f00f2dc6c1ed3be25ad4c",
).strip().lower()
ADMIN_PASS_SHA256 = os.environ.get(
    "ADMIN_PASS_SHA256",
    "6df8f5efcd20b43db013d7f8945e9c03f11b245177a021b90012010dbe80b6e6",
).strip().lower()
DEFAULT_GITHUB_REPO = os.environ.get("GITHUB_REPO", "jiang0828-cpu/juanwenjun_bookhouse").strip()
CUR_BADGES = ("", "新书", "推荐", "限时", "完结")
MAX_FEATURED = 3
SESSION_TTL_SEC = 30 * 86400
RATE_WINDOW_SEC = 60
RATE_MAX_REQ = 12
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, list[float]] = {}
_DB_LOCK = threading.Lock()


def now_bjt() -> str:
    return datetime.now(BJT).strftime("%Y-%m-%d %H:%M")


def now_bjt_sec() -> str:
    return datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S")


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS kv_store (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    row = conn.execute("SELECT value FROM kv_store WHERE key = 'session_secret'").fetchone()
    if not row or not row["value"]:
        conn.execute(
            "INSERT OR REPLACE INTO kv_store (key, value, updated_at) VALUES ('session_secret', ?, ?)",
            (secrets.token_hex(32), now_bjt_sec()),
        )
    conn.commit()
    return conn


def get_session_secret(conn: sqlite3.Connection) -> str:
    with _DB_LOCK:
        row = conn.execute("SELECT value FROM kv_store WHERE key = 'session_secret'").fetchone()
        if row and row["value"]:
            return str(row["value"])
        sec = secrets.token_hex(32)
        conn.execute(
            "INSERT OR REPLACE INTO kv_store (key, value, updated_at) VALUES ('session_secret', ?, ?)",
            (sec, now_bjt_sec()),
        )
        conn.commit()
        return sec


def issue_session_token(secret: str, now_ts: int | None = None) -> str:
    ts = str(int(now_ts if now_ts is not None else time.time()))
    sig = hmac.new(secret.encode("utf-8"), f"wenjun-admin:{ts}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"wj1.{ts}.{sig}"


def verify_session_token(token: str, secret: str, now_ts: int | None = None) -> bool:
    parts = (token or "").strip().split(".")
    if len(parts) != 3 or parts[0] != "wj1" or not parts[1].isdigit():
        return False
    ts = int(parts[1])
    now = int(now_ts if now_ts is not None else time.time())
    if ts > now + 300 or now - ts > SESSION_TTL_SEC:
        return False
    expected = hmac.new(secret.encode("utf-8"), f"wenjun-admin:{parts[1]}".encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(parts[2], expected)


def verify_admin_credentials(
    username: str,
    password: str,
    user_hash: str = ADMIN_USER_SHA256,
    pass_hash: str = ADMIN_PASS_SHA256,
) -> bool:
    if not user_hash or not pass_hash:
        return False
    u_ok = hmac.compare_digest(sha256_hex(username.strip()), user_hash.lower())
    p_ok = hmac.compare_digest(sha256_hex(password), pass_hash.lower())
    return u_ok and p_ok


def clean_text(val: object, max_len: int) -> str:
    s = str(val or "").strip()
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
    s = html.escape(s, quote=False)
    return s[:max_len]


def clean_plain(val: object, max_len: int) -> str:
    s = str(val or "").strip()
    s = re.sub(r"[\x00-\x1f]", "", s)
    return s[:max_len]


def sanitize_curation(raw: object, stamp: str | None = None) -> dict | None:
    if not isinstance(raw, dict):
        return None
    work_id_re = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
    color_re = re.compile(r"^#[0-9A-Fa-f]{3,8}$")

    raw_order = raw.get("order") if isinstance(raw.get("order"), list) else []
    order: list[str] = []
    for wid in raw_order[:200]:
        w = clean_plain(wid, 32)
        if w and work_id_re.match(w) and w not in order:
            order.append(w)

    raw_feat = raw.get("featured")
    if isinstance(raw_feat, str):
        raw_feat_list: list = [raw_feat]
    elif isinstance(raw_feat, list):
        raw_feat_list = raw_feat
    else:
        raw_feat_list = []
    featured: list[str] = []
    for wid in raw_feat_list:
        w = clean_plain(wid, 32)
        if w and work_id_re.match(w) and w not in featured:
            featured.append(w)
        if len(featured) >= MAX_FEATURED:
            break

    raw_shelves = raw.get("shelves") if isinstance(raw.get("shelves"), list) else []
    shelves: list[dict] = []
    seen_shelves: set[str] = set()
    for s in raw_shelves[:40]:
        if not isinstance(s, dict):
            continue
        name = clean_plain(s.get("name"), 12)
        if not name or name in ("全部", "全部合集") or name in seen_shelves:
            continue
        seen_shelves.add(name)
        cols: list[str] = []
        raw_cols = s.get("collections") if isinstance(s.get("collections"), list) else []
        for c in raw_cols[:40]:
            cn = clean_plain(c, 12)
            if cn and cn not in ("全部", "全部合集") and cn not in cols:
                cols.append(cn)
        entry: dict = {"name": name, "collections": cols}
        col_hex = clean_plain(s.get("color"), 12)
        if col_hex and color_re.match(col_hex):
            entry["color"] = col_hex
        shelves.append(entry)

    raw_works = raw.get("works") if isinstance(raw.get("works"), dict) else {}
    works: dict[str, dict] = {}
    for wid, cfg in list(raw_works.items())[:200]:
        w = clean_plain(wid, 32)
        if not w or not work_id_re.match(w) or not isinstance(cfg, dict):
            continue
        badge = clean_plain(cfg.get("badge"), 8)
        deleted = cfg.get("deleted") is True
        item: dict = {
            "listed": False if deleted else (cfg.get("listed", True) is not False),
            "auto_write": False if deleted else (cfg.get("auto_write", True) is not False),
            "badge": badge if badge in CUR_BADGES else "",
        }
        if deleted:
            item["deleted"] = True
        genre = clean_plain(cfg.get("genre"), 12)
        if genre:
            item["genre"] = genre
        if "collection" in cfg and isinstance(cfg.get("collection"), str):
            item["collection"] = clean_plain(cfg.get("collection"), 12)
        raw_syn = cfg.get("syndication")
        if isinstance(raw_syn, dict):
            ext_url = clean_plain(raw_syn.get("external_url"), 240)
            if ext_url and not ext_url.startswith(("https://", "http://")):
                ext_url = ""
            try:
                prev_n = max(1, min(50, int(raw_syn.get("preview_chapters") or 3)))
            except (TypeError, ValueError):
                prev_n = 3
            syn_clean: dict = {
                "enabled": raw_syn.get("enabled") is True,
                "platform": clean_plain(raw_syn.get("platform"), 24) or "番茄小说",
                "preview_chapters": prev_n,
            }
            if ext_url:
                syn_clean["external_url"] = ext_url
            for int_key in ("full_chapter_count", "full_total_words"):
                if raw_syn.get(int_key) is not None:
                    try:
                        syn_clean[int_key] = max(0, int(raw_syn[int_key]))
                    except (TypeError, ValueError):
                        pass
            item["syndication"] = syn_clean
        works[w] = item
        if w not in order:
            order.append(w)

    featured = [w for w in featured if not works.get(w, {}).get("deleted")][:MAX_FEATURED]
    return {
        "updated_at": stamp or now_bjt_sec(),
        "featured": featured,
        "order": order,
        "shelves": shelves,
        "works": works,
    }


def sync_curation_to_github(curation: dict, token: str, repo: str = DEFAULT_GITHUB_REPO) -> tuple[bool, str]:
    """Push curation.json to GitHub main via Contents API when a write-capable PAT is configured."""
    tok = (token or "").strip()
    if not tok or not repo:
        return False, "no_token"
    api_url = f"https://api.github.com/repos/{repo}/contents/curation.json"
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {tok}",
        "User-Agent": "wenjun-bookhouse-curation-sync/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    sha = ""
    try:
        req_get = urllib.request.Request(f"{api_url}?ref=main", headers=headers, method="GET")
        with urllib.request.urlopen(req_get, timeout=15) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
            sha = str(meta.get("sha") or "")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return False, f"get_http_{e.code}"
    except OSError:
        return False, "network_error"

    content_b64 = base64.b64encode((json.dumps(curation, ensure_ascii=False, indent=2) + "\n").encode("utf-8")).decode("ascii")
    payload: dict = {
        "message": "chore(curation): 馆长后台直接确认更新书架配置",
        "content": content_b64,
        "branch": "main",
    }
    if sha:
        payload["sha"] = sha
    try:
        req_put = urllib.request.Request(
            api_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={**headers, "Content-Type": "application/json"},
            method="PUT",
        )
        with urllib.request.urlopen(req_put, timeout=15) as resp:
            return (200 <= resp.status < 300), f"http_{resp.status}"
    except urllib.error.HTTPError as e:
        return False, f"put_http_{e.code}"
    except OSError:
        return False, "network_error"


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


def make_handler(
    conn: sqlite3.Connection,
    admin_token: str = "",
    admin_user_hash: str = ADMIN_USER_SHA256,
    admin_pass_hash: str = ADMIN_PASS_SHA256,
    github_sync_token: str | None = None,
):
    session_secret = get_session_secret(conn)
    gh_tok = (
        github_sync_token
        if github_sync_token is not None
        else (os.environ.get("GITHUB_CONTENT_TOKEN") or os.environ.get("GITHUB_TRIGGER_TOKEN") or "").strip()
    )

    class FeedbackHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            return

        def send_json(self, data: dict | list, status: int = 200) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(raw)

        def is_admin(self) -> bool:
            auth = self.headers.get("Authorization", "")
            tok = auth[7:].strip() if auth.startswith("Bearer ") else self.headers.get("X-Admin-Token", "").strip()
            if tok:
                if admin_token and hmac.compare_digest(tok, admin_token):
                    return True
                if verify_session_token(tok, session_secret):
                    return True
            u_hdr = self.headers.get("X-Admin-User", "")
            p_hdr = self.headers.get("X-Admin-Pass", "")
            if u_hdr and p_hdr and verify_admin_credentials(u_hdr, p_hdr, admin_user_hash, admin_pass_hash):
                return True
            digest_hdr = self.headers.get("X-Admin-Digest", "").strip().lower()
            if admin_user_hash and admin_pass_hash and digest_hdr:
                expected_digest = f"{admin_user_hash.lower()}:{admin_pass_hash.lower()}"
                if hmac.compare_digest(digest_hdr, expected_digest):
                    return True
            return False

        def read_json_body(self, max_bytes: int = 65536) -> dict | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(min(max(length, 0), max_bytes)).decode("utf-8")
                obj = json.loads(raw)
                return obj if isinstance(obj, dict) else None
            except (ValueError, UnicodeDecodeError):
                return None

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, Authorization, X-Admin-Token, X-Admin-User, X-Admin-Pass, X-Admin-Digest",
            )
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            qs = parse_qs(parsed.query)
            if parsed.path == "/api/health":
                self.send_json({"ok": True})
                return
            if parsed.path == "/api/curation":
                with _DB_LOCK:
                    row = conn.execute("SELECT value FROM kv_store WHERE key = 'curation'").fetchone()
                cur = None
                if row and row["value"]:
                    try:
                        cur = json.loads(row["value"])
                    except ValueError:
                        cur = None
                self.send_json({"ok": True, "curation": cur})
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
            ip = (self.headers.get("X-Forwarded-For", "").split(",")[0].strip() or self.client_address[0])

            if parsed.path == "/api/admin/login":
                if not check_rate_limit(f"login:{ip}"):
                    self.send_json({"error": "尝试过于频繁，请稍后再试"}, 429)
                    return
                body = self.read_json_body(4096)
                if not body:
                    self.send_json({"error": "Invalid JSON"}, 400)
                    return
                username = str(body.get("username") or "")
                password = str(body.get("password") or "")
                if not verify_admin_credentials(username, password, admin_user_hash, admin_pass_hash):
                    self.send_json({"error": "账号或口令有误"}, 401)
                    return
                tok = issue_session_token(session_secret)
                self.send_json({"ok": True, "token": tok})
                return

            if parsed.path == "/api/curation":
                if not self.is_admin():
                    self.send_json({"error": "馆长凭证已过期或未授权，请验证一次馆长口令"}, 401)
                    return
                body = self.read_json_body(131072)
                raw_cur = body.get("curation") if isinstance(body, dict) and isinstance(body.get("curation"), dict) else body
                clean_cur = sanitize_curation(raw_cur)
                if not clean_cur:
                    self.send_json({"error": "无效的书架配置格式"}, 400)
                    return
                raw_json = json.dumps(clean_cur, ensure_ascii=False, indent=2)
                with _DB_LOCK:
                    conn.execute(
                        "INSERT OR REPLACE INTO kv_store (key, value, updated_at) VALUES ('curation', ?, ?)",
                        (raw_json, clean_cur["updated_at"]),
                    )
                    conn.commit()
                if gh_tok:
                    threading.Thread(
                        target=sync_curation_to_github,
                        args=(clean_cur, gh_tok),
                        daemon=True,
                    ).start()
                self.send_json({
                    "ok": True,
                    "curation": clean_cur,
                    "github_sync": "queued" if gh_tok else "scheduled",
                })
                return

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

            if not check_rate_limit(ip):
                self.send_json({"error": "提交太频繁，请稍后再试"}, 429)
                return

            body = self.read_json_body()
            if not body:
                self.send_json({"error": "Invalid JSON"}, 400)
                return

            work_id = clean_text(body.get("work_id"), 32)
            if not re.match(r"^W-\d{3,4}$", work_id) and work_id != "BOOKHOUSE_LETTER":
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
    ap = argparse.ArgumentParser(description="Wenjun Bookhouse public feedback & curation service")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8781)
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = ap.parse_args()
    conn = init_db(args.db)
    ThreadingHTTPServer((args.host, args.port), make_handler(conn, ADMIN_TOKEN)).serve_forever()


if __name__ == "__main__":
    main()
