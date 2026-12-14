#!/usr/bin/env python3
"""SQLite state machine, 14-day sliding-window scheduler, and Playwright persistent browser station.

Safety & compliance principles:
- Never hardcodes passwords or cracks internal request signatures; reuses a dedicated local
  persistent browser profile (``.fanqie_profile/``) authenticated once via QR code by the author.
- Strict security circuit-breaker: if Fanqie redirects to login or presents ANY CAPTCHA / slider /
  verification prompt, execution halts immediately without touching the challenge and dispatches
  a desktop/webhook alert for human takeover.
- Dual publishing modes:
  1. ``completion_sign`` (Lv.0 / Lv.1 newbie full-book signing): uploads chapters in safe daily
     batches (e.g. 28 chapters/day) and notifies the author to submit full-book signing in the APP.
  2. ``serialized_schedule`` (Lv.2+ serialized debut): pre-fills Fanqie's native cloud scheduled
     publishing queue 14 days ahead (default ``07:30`` and ``19:30`` BJT daily), refilling whenever
     queued chapters drop below ``min_buffer_chapters`` (default 20).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from syndication import fanqie_analytics as fa  # noqa: E402
from syndication import fanqie_notifier as fn  # noqa: E402

BJT = dt.timezone(dt.timedelta(hours=8))
FANQIE_WRITER_HOME = "https://fanqienovel.com/main/writer/"

SECURITY_CHALLENGE_PATTERNS = re.compile(
    r"(?:验证码|滑动验证|拖动滑块|安全验证|人机验证|请完成验证|账号登录|扫码登录|短信登录|captcha|secsdk|verifycenter)",
    re.IGNORECASE,
)


class SecurityChallengeHalt(RuntimeError):
    """Raised when login expiration or an anti-bot verification gate is detected (never bypassed)."""


def init_state_db(db_path: Path) -> sqlite3.Connection:
    """Open and initialize ``fanqie_state.sqlite`` tables."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS books (
            work_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            fanqie_book_id TEXT DEFAULT '',
            mode TEXT NOT NULL DEFAULT 'completion_sign',
            status TEXT NOT NULL DEFAULT 'ready',
            package_dir TEXT NOT NULL,
            total_chapters INTEGER NOT NULL DEFAULT 0,
            total_cjk INTEGER NOT NULL DEFAULT 0,
            daily_chapters INTEGER NOT NULL DEFAULT 2,
            schedule_times_json TEXT NOT NULL DEFAULT '["07:30", "19:30"]',
            sign_notified INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS chapters (
            work_id TEXT NOT NULL,
            seq_no INTEGER NOT NULL,
            fanqie_title TEXT NOT NULL,
            txt_file TEXT NOT NULL,
            cjk_chars INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            scheduled_at TEXT DEFAULT '',
            uploaded_at TEXT DEFAULT '',
            PRIMARY KEY (work_id, seq_no)
        );
        CREATE TABLE IF NOT EXISTS patrol_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_at TEXT NOT NULL,
            work_id TEXT NOT NULL,
            action TEXT NOT NULL,
            uploaded_count INTEGER NOT NULL DEFAULT 0,
            buffer_chapters INTEGER NOT NULL DEFAULT 0,
            detail TEXT DEFAULT ''
        );
        """
    )
    fa.init_analytics_tables(conn)
    conn.commit()
    return conn


def import_package_to_db(
    conn: sqlite3.Connection,
    pkg_dir: Path,
    *,
    mode: str | None = None,
    fanqie_book_id: str = "",
    daily_chapters: int = 2,
    schedule_times: list[str] | None = None,
) -> dict[str, Any]:
    """Register or refresh an adapted Fanqie package inside ``fanqie_state.sqlite``."""
    pkg_dir = Path(pkg_dir).resolve()
    manifest_p = pkg_dir / "fanqie_package.json"
    if not manifest_p.exists():
        raise FileNotFoundError(f"Missing fanqie_package.json in {pkg_dir}")

    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    wid = str(manifest["work_id"])
    rec_mode = str(manifest.get("recommended_mode") or "completion_sign")
    eff_mode = mode or ("serialized_schedule" if "serialized" in rec_mode else "completion_sign")
    if eff_mode not in ("completion_sign", "serialized_schedule"):
        raise ValueError(f"Invalid publishing mode: {eff_mode}")

    times = schedule_times or ["07:30", "19:30"]
    now_s = dt.datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S")

    existing_book = conn.execute("SELECT fanqie_book_id FROM books WHERE work_id = ?", (wid,)).fetchone()
    keep_bid = fanqie_book_id or (existing_book[0] if existing_book else "")

    conn.execute(
        """
        INSERT INTO books (work_id, title, fanqie_book_id, mode, status, package_dir,
                           total_chapters, total_cjk, daily_chapters, schedule_times_json, updated_at)
        VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?)
        ON CONFLICT(work_id) DO UPDATE SET
            title=excluded.title,
            fanqie_book_id=CASE WHEN excluded.fanqie_book_id != '' THEN excluded.fanqie_book_id ELSE books.fanqie_book_id END,
            mode=excluded.mode,
            package_dir=excluded.package_dir,
            total_chapters=excluded.total_chapters,
            total_cjk=excluded.total_cjk,
            daily_chapters=excluded.daily_chapters,
            schedule_times_json=excluded.schedule_times_json,
            updated_at=excluded.updated_at
        """,
        (
            wid,
            str(manifest["selected_title"]),
            keep_bid,
            eff_mode,
            str(pkg_dir),
            int(manifest["fanqie_chapter_count"]),
            int(manifest["total_cjk_chars"]),
            int(daily_chapters),
            json.dumps(times, ensure_ascii=False),
            now_s,
        ),
    )

    inserted = 0
    for ch in manifest.get("chapters", []):
        txt_p = pkg_dir / "chapters_txt" / ch["file"]
        sha = hashlib.sha256(txt_p.read_bytes()).hexdigest()
        cur = conn.execute(
            "SELECT status FROM chapters WHERE work_id = ? AND seq_no = ?",
            (wid, int(ch["seq"])),
        ).fetchone()
        if cur is None:
            conn.execute(
                """
                INSERT INTO chapters (work_id, seq_no, fanqie_title, txt_file, cjk_chars, sha256, status)
                VALUES (?, ?, ?, ?, ?, ?, 'pending')
                """,
                (wid, int(ch["seq"]), ch["fanqie_title"], ch["file"], int(ch["cjk_chars"]), sha),
            )
            inserted += 1
        elif cur[0] == "pending":
            conn.execute(
                """
                UPDATE chapters SET fanqie_title=?, txt_file=?, cjk_chars=?, sha256=?
                WHERE work_id=? AND seq_no=?
                """,
                (ch["fanqie_title"], ch["file"], int(ch["cjk_chars"]), sha, wid, int(ch["seq"])),
            )
    conn.commit()
    return {
        "work_id": wid,
        "title": manifest["selected_title"],
        "mode": eff_mode,
        "total_chapters": int(manifest["fanqie_chapter_count"]),
        "total_cjk": int(manifest["total_cjk_chars"]),
        "newly_indexed": inserted,
    }


def reconcile_due_schedules(conn: sqlite3.Connection, now_bjt: dt.datetime | None = None) -> int:
    """Mark cloud ``scheduled`` chapters whose scheduled time has passed as ``published``."""
    now_str = (now_bjt or dt.datetime.now(BJT)).strftime("%Y-%m-%d %H:%M")
    cur = conn.execute(
        """
        UPDATE chapters SET status = 'published'
        WHERE status = 'scheduled' AND scheduled_at != '' AND scheduled_at <= ?
        """,
        (now_str,),
    )
    conn.commit()
    return cur.rowcount


def plan_upload_batch(
    conn: sqlite3.Connection,
    work_id: str,
    *,
    now_bjt: dt.datetime | None = None,
    window_days: int = 14,
    min_buffer_chapters: int = 20,
    completion_batch_max: int = 28,
    initial_burst: int = 5,
) -> list[dict[str, Any]]:
    """Compute the exact list of chapters and target timestamps to upload in this patrol cycle."""
    now_dt = now_bjt or dt.datetime.now(BJT)
    reconcile_due_schedules(conn, now_dt)

    book = conn.execute(
        "SELECT mode, package_dir, daily_chapters, schedule_times_json FROM books WHERE work_id = ?",
        (work_id,),
    ).fetchone()
    if not book:
        raise KeyError(f"Work not registered in state DB: {work_id}")

    mode, pkg_dir, daily_ch, times_raw = book
    slot_times: list[str] = json.loads(times_raw or '["07:30", "19:30"]')[: max(1, daily_ch)]
    pending_rows = conn.execute(
        """
        SELECT seq_no, fanqie_title, txt_file, cjk_chars
        FROM chapters WHERE work_id = ? AND status = 'pending'
        ORDER BY seq_no ASC
        """,
        (work_id,),
    ).fetchall()
    if not pending_rows:
        return []

    if mode == "completion_sign":
        # Upload up to completion_batch_max immediate chapters per run (safe human batching for Lv.0/1 full-book sign)
        plan: list[dict[str, Any]] = []
        for seq_no, fq_title, txt_file, cjk in pending_rows[:completion_batch_max]:
            plan.append({
                "seq_no": seq_no,
                "fanqie_title": fq_title,
                "txt_path": str(Path(pkg_dir) / "chapters_txt" / txt_file),
                "cjk_chars": cjk,
                "publish_action": "immediate",
                "scheduled_at": "",
            })
        return plan

    # Serialized 14-day sliding window mode
    pub_cnt = conn.execute(
        "SELECT COUNT(*) FROM chapters WHERE work_id = ? AND status = 'published'",
        (work_id,),
    ).fetchone()[0]
    sched_rows = conn.execute(
        "SELECT scheduled_at FROM chapters WHERE work_id = ? AND status = 'scheduled' ORDER BY scheduled_at ASC",
        (work_id,),
    ).fetchall()

    if len(sched_rows) >= min_buffer_chapters:
        return []  # Cloud buffer is healthy (>= 10 days); zero browser operation needed today!

    target_buffer = window_days * len(slot_times)
    need_scheduled = max(0, target_buffer - len(sched_rows))
    plan = []
    cursor_idx = 0

    # Day-1 opening burst if zero chapters have been published yet
    if pub_cnt == 0 and len(sched_rows) == 0:
        for seq_no, fq_title, txt_file, cjk in pending_rows[:initial_burst]:
            plan.append({
                "seq_no": seq_no,
                "fanqie_title": fq_title,
                "txt_path": str(Path(pkg_dir) / "chapters_txt" / txt_file),
                "cjk_chars": cjk,
                "publish_action": "immediate",
                "scheduled_at": "",
            })
            cursor_idx += 1

    # Determine next available slot after the latest scheduled timestamp (or tomorrow morning)
    if sched_rows and sched_rows[-1][0]:
        last_dt = dt.datetime.strptime(sched_rows[-1][0], "%Y-%m-%d %H:%M").replace(tzinfo=BJT)
    else:
        last_dt = now_dt

    candidate_day = last_dt.date()
    generated_slots: list[str] = []
    while len(generated_slots) < need_scheduled:
        for hm in slot_times:
            hh, mm = [int(x) for x in hm.split(":")]
            slot_dt = dt.datetime(candidate_day.year, candidate_day.month, candidate_day.day, hh, mm, tzinfo=BJT)
            if slot_dt > last_dt + dt.timedelta(minutes=20) and slot_dt > now_dt + dt.timedelta(minutes=30):
                generated_slots.append(slot_dt.strftime("%Y-%m-%d %H:%M"))
                if len(generated_slots) >= need_scheduled:
                    break
        candidate_day += dt.timedelta(days=1)

    for slot_str, row in zip(generated_slots, pending_rows[cursor_idx : cursor_idx + need_scheduled]):
        seq_no, fq_title, txt_file, cjk = row
        plan.append({
            "seq_no": seq_no,
            "fanqie_title": fq_title,
            "txt_path": str(Path(pkg_dir) / "chapters_txt" / txt_file),
            "cjk_chars": cjk,
            "publish_action": "scheduled",
            "scheduled_at": slot_str,
        })
    return plan


def detect_security_challenge(current_url: str, visible_text: str) -> str | None:
    """Return a non-empty blocking reason if login redirect or CAPTCHA/verification appears.

    Never attempts to bypass, click, or wait through any challenge.
    """
    url_low = (current_url or "").lower()
    if any(tok in url_low for tok in ("/login", "passport.", "verify", "captcha", "secsdk")):
        return f"检测到登录跳转或安全校验页面（URL: {current_url}），已自动安全熔断，请人工扫码或确认。"
    m = SECURITY_CHALLENGE_PATTERNS.search(visible_text or "")
    if m and ("新建章节" not in (visible_text or "")):
        return f"检测到页面出现『{m.group(0)}』校验提示，严格遵守安全规范立即暂停，请人工处理。"
    return None


class FanqieBrowserStation:
    """Playwright persistent-profile driver for Fanqie Writer Workspace."""

    def __init__(self, profile_dir: Path | None = None, *, headless: bool = False) -> None:
        self.profile_dir = Path(profile_dir) if profile_dir else (ROOT / ".fanqie_profile")
        self.headless = headless

    def interactive_login(self, wait_seconds: int = 180) -> dict[str, Any]:
        """Launch a visible persistent browser window for one-time author QR login."""
        from playwright.sync_api import sync_playwright

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                headless=False,
                viewport={"width": 1366, "height": 860},
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(FANQIE_WRITER_HOME, wait_until="domcontentloaded", timeout=45000)
            deadline = time.time() + max(30, wait_seconds)
            logged_in = False
            while time.time() < deadline:
                body_txt = page.inner_text("body") if page.locator("body").count() else ""
                if ("作品管理" in body_txt or "创建作品" in body_txt) and "扫码登录" not in body_txt:
                    logged_in = True
                    break
                time.sleep(2)
            ctx.close()
        return {"logged_in": logged_in, "profile_dir": str(self.profile_dir)}

    def upload_planned_chapters(
        self,
        fanqie_book_id: str,
        plan: list[dict[str, Any]],
        *,
        dry_run: bool = False,
        min_delay_sec: float = 12.0,
        max_delay_sec: float = 24.0,
    ) -> list[dict[str, Any]]:
        """Upload planned chapters into Fanqie's editor (or simulate cleanly when ``dry_run=True``)."""
        if not plan:
            return []
        if dry_run:
            now_s = dt.datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S")
            return [
                {
                    "seq_no": item["seq_no"],
                    "status": "scheduled" if item["publish_action"] == "scheduled" else "published",
                    "scheduled_at": item["scheduled_at"],
                    "uploaded_at": now_s,
                    "dry_run": True,
                }
                for item in plan
            ]

        if not fanqie_book_id:
            raise ValueError("fanqie_book_id is required for live upload (create the book once in Fanqie Workspace first)")

        from playwright.sync_api import sync_playwright

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        results: list[dict[str, Any]] = []
        publish_url = f"https://fanqienovel.com/main/writer/{fanqie_book_id}/publish/"

        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir),
                headless=self.headless,
                viewport={"width": 1366, "height": 860},
            )
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                for idx, item in enumerate(plan):
                    page.goto(publish_url, wait_until="domcontentloaded", timeout=45000)
                    time.sleep(2.0)
                    vis_text = page.inner_text("body") if page.locator("body").count() else ""
                    halt_reason = detect_security_challenge(page.url, vis_text)
                    if halt_reason:
                        raise SecurityChallengeHalt(halt_reason)

                    title_text = item["fanqie_title"]
                    m_split = re.match(r"^第\s*(\d+)\s*章\s+(.+)$", title_text)
                    short_sub = m_split.group(2).strip() if m_split else title_text
                    body_text = Path(item["txt_path"]).read_text(encoding="utf-8").strip()

                    # Fill chapter title input (compatible with Fanqie Writer Workspace editor layout)
                    title_input = page.locator(
                        "input[placeholder*='标题'], input[placeholder*='章节'], .serial-editor-title input"
                    ).first
                    title_input.click(timeout=15000)
                    title_input.fill(short_sub if "第" in vis_text[:400] else title_text)

                    editor_box = page.locator("[contenteditable='true'], .ProseMirror, textarea[placeholder*='正文']").first
                    editor_box.click(timeout=15000)
                    editor_box.fill(body_text)
                    time.sleep(1.2)

                    if item["publish_action"] == "scheduled" and item["scheduled_at"]:
                        next_btn = page.locator("button:has-text('下一步'), button:has-text('定时发布'), button:has-text('发表')").first
                        next_btn.click(timeout=15000)
                        time.sleep(1.0)
                        sched_toggle = page.locator("label:has-text('定时发布'), span:has-text('定时发布')").first
                        if sched_toggle.count():
                            sched_toggle.click()
                        dt_input = page.locator("input[placeholder*='时间'], input[placeholder*='日期']").first
                        if dt_input.count():
                            dt_input.fill(item["scheduled_at"])
                        confirm_btn = page.locator("button:has-text('确认发布'), button:has-text('确定')").first
                        confirm_btn.click(timeout=15000)
                        final_status = "scheduled"
                    else:
                        pub_btn = page.locator("button:has-text('下一步'), button:has-text('立即发布'), button:has-text('发表')").first
                        pub_btn.click(timeout=15000)
                        time.sleep(1.0)
                        confirm_btn = page.locator("button:has-text('确认发布'), button:has-text('确定')").first
                        if confirm_btn.count():
                            confirm_btn.click(timeout=10000)
                        final_status = "published"

                    results.append({
                        "seq_no": item["seq_no"],
                        "status": final_status,
                        "scheduled_at": item["scheduled_at"],
                        "uploaded_at": dt.datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S"),
                        "dry_run": False,
                    })
                    if idx < len(plan) - 1:
                        time.sleep(random.uniform(min_delay_sec, max_delay_sec))
            finally:
                ctx.close()
        return results


def render_status_dashboard(conn: sqlite3.Connection, out_path: Path | None = None) -> str:
    """Render a live Markdown operational dashboard of all managed Fanqie books."""
    books = conn.execute(
        """
        SELECT work_id, title, fanqie_book_id, mode, status, total_chapters, total_cjk, updated_at
        FROM books ORDER BY work_id ASC
        """
    ).fetchall()

    lines = [
        "# 文隽书屋 · 番茄作家工作台自动化运行看板",
        "",
        f"> **刷新时间**：`{dt.datetime.now(BJT).strftime('%Y-%m-%d %H:%M:%S')} (BJT)`",
        "",
        "| 作品编号 | 番茄书名 | 番茄 Book ID | 运营模式 | 已发布 | 云端定时队列 | 本地待传 | 全书总字数 | 状态 |",
        "| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for wid, title, bid, mode, st, tot_ch, tot_cjk, _ in books:
        counts = dict(
            conn.execute(
                "SELECT status, COUNT(*) FROM chapters WHERE work_id = ? GROUP BY status",
                (wid,),
            ).fetchall()
        )
        pub_n = counts.get("published", 0)
        sch_n = counts.get("scheduled", 0)
        pen_n = counts.get("pending", 0)
        lines.append(
            f"| `{wid}` | 《{title}》 | `{bid or '待填建书ID'}` | `{mode}` | {pub_n}/{tot_ch} 章 | "
            f"{sch_n} 章 | {pen_n} 章 | {tot_cjk:,} 字 | `{st}` |"
        )

    recent_runs = conn.execute(
        "SELECT run_at, work_id, action, uploaded_count, buffer_chapters, detail FROM patrol_runs ORDER BY id DESC LIMIT 12"
    ).fetchall()
    lines.extend(["", "## 最近巡检与排期流水", ""])
    if not recent_runs:
        lines.append("- 暂无巡检流水记录。")
    else:
        for run_at, wid, act, up_n, buf_n, det in recent_runs:
            lines.append(f"- **[{run_at}]** `{wid}` · `{act}`：本次入库/排期 **{up_n}** 章，云端定时缓冲 **{buf_n}** 章｜{det}")

    md = "\n".join(lines) + "\n"
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(md, encoding="utf-8")
    return md


def run_daily_patrol(
    conn: sqlite3.Connection,
    *,
    work_id: str = "",
    dry_run: bool = False,
    allow_desktop_notify: bool = True,
    station: FanqieBrowserStation | None = None,
    runtime_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute one autonomous daily patrol cycle across active registered books."""
    rt_dir = Path(runtime_dir) if runtime_dir else (Path(__file__).resolve().parent / "runtime")
    reconcile_due_schedules(conn)
    query = "SELECT work_id, title, fanqie_book_id, mode, sign_notified FROM books WHERE status = 'active'"
    params: tuple[Any, ...] = ()
    if work_id:
        query += " AND work_id = ?"
        params = (work_id,)
    books = conn.execute(query, params).fetchall()

    browser = station or FanqieBrowserStation()
    patrol_summaries: list[dict[str, Any]] = []
    now_s = dt.datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S")

    for wid, title, bid, mode, sign_notified in books:
        plan = plan_upload_batch(conn, wid)
        uploaded_cnt = 0
        action = "noop_healthy"
        detail = "云端定时缓冲充足，今日无需操作"

        if plan and not bid and not dry_run:
            action = "awaiting_book_id"
            detail = f"待上传 {len(plan)} 章，请先在番茄工作台建书并绑定 --fanqie-book-id"
            fn.notify_alert(
                f"《{title}》待绑定番茄书籍ID",
                f"本地已备好拆章包，请按速查卡建书后执行 bind-book 绑定 ID。",
                level="warn",
                runtime_dir=rt_dir,
                allow_desktop=allow_desktop_notify,
            )
        elif plan:
            try:
                res = browser.upload_planned_chapters(bid, plan, dry_run=dry_run)
                for item in res:
                    conn.execute(
                        """
                        UPDATE chapters SET status=?, scheduled_at=?, uploaded_at=?
                        WHERE work_id=? AND seq_no=?
                        """,
                        (item["status"], item["scheduled_at"], item["uploaded_at"], wid, item["seq_no"]),
                    )
                conn.commit()
                uploaded_cnt = len(res)
                action = "dry_run_refill" if dry_run else "refill_success"
                detail = f"成功排期/上传 {uploaded_cnt} 章"
            except SecurityChallengeHalt as halt_exc:
                action = "halted_security_gate"
                detail = str(halt_exc)
                fn.notify_alert(
                    f"《{title}》需人工扫码/验证接管",
                    detail,
                    level="warn",
                    runtime_dir=rt_dir,
                    allow_desktop=allow_desktop_notify,
                )

        sched_left = conn.execute(
            "SELECT COUNT(*) FROM chapters WHERE work_id = ? AND status = 'scheduled'",
            (wid,),
        ).fetchone()[0]
        pub_cjk = conn.execute(
            "SELECT COALESCE(SUM(cjk_chars), 0) FROM chapters WHERE work_id = ? AND status = 'published'",
            (wid,),
        ).fetchone()[0]
        pending_left = conn.execute(
            "SELECT COUNT(*) FROM chapters WHERE work_id = ? AND status = 'pending'",
            (wid,),
        ).fetchone()[0]

        # Check signing milestone notification
        if not sign_notified:
            if mode == "completion_sign" and pending_left == 0 and sched_left == 0 and pub_cjk >= 150_000:
                fn.notify_alert(
                    f"《{title}》全本上传完毕，可申请完本签约！",
                    f"全书已发布 {pub_cjk:,} 纯汉字，请打开『番茄作家助手 APP』完成人脸核验并提交完本签约。",
                    level="info",
                    runtime_dir=rt_dir,
                    allow_desktop=allow_desktop_notify,
                )
                if not dry_run:
                    conn.execute("UPDATE books SET sign_notified = 1 WHERE work_id = ?", (wid,))
            elif mode == "serialized_schedule" and pub_cjk >= 20_000:
                fn.notify_alert(
                    f"《{title}》已满2万字，可申请连载签约！",
                    f"当前已公开发表 {pub_cjk:,} 字，请在『番茄作家助手 APP』提交连载签约。",
                    level="info",
                    runtime_dir=rt_dir,
                    allow_desktop=allow_desktop_notify,
                )
                if not dry_run:
                    conn.execute("UPDATE books SET sign_notified = 1 WHERE work_id = ?", (wid,))

        conn.execute(
            """
            INSERT INTO patrol_runs (run_at, work_id, action, uploaded_count, buffer_chapters, detail)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (now_s, wid, action, uploaded_cnt, sched_left, detail),
        )
        conn.commit()
        patrol_summaries.append({
            "work_id": wid,
            "title": title,
            "action": action,
            "uploaded_count": uploaded_cnt,
            "scheduled_buffer": sched_left,
            "published_cjk": pub_cjk,
            "pending_left": pending_left,
            "detail": detail,
        })

    dash_path = rt_dir / "STATUS_DASHBOARD.md"
    render_status_dashboard(conn, dash_path)
    return {"dashboard_path": str(dash_path), "runs": patrol_summaries}
