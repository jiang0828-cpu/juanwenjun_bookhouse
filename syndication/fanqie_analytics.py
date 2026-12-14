#!/usr/bin/env python3
"""Reader retention analytics, drop-off cliff diagnosis, and Master Guild evolution loop.

Bridges Fanqie Writer Workspace reader retention / comment data back into Wenjun Bookhouse's
``feedback.json`` and ``bookhouse_cli.py evolve``, turning real reader curves into actionable
guidance inside ``masters/<id>/pleasure_map.md`` and ``pain_map.md``.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bookhouse_cli as cli  # noqa: E402

PAIN_KEYWORDS = ("慢热", "看不懂", "太长", "拖沓", "水字数", "断章难受", "专业词太多", "虐", "逻辑")
PLEASURE_KEYWORDS = ("高级", "过瘾", "文笔好", "智商在线", "好磕", "烟火气", "考据牛", "阳春面", "阳谋", "一口气看完")


def init_analytics_tables(conn: sqlite3.Connection) -> None:
    """Create daily book metrics and per-chapter retention tables if missing."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS metrics_daily (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            work_id TEXT NOT NULL,
            metric_date TEXT NOT NULL,
            exposure INTEGER DEFAULT 0,
            book_clicks INTEGER DEFAULT 0,
            ctr_pct REAL DEFAULT 0.0,
            active_readers INTEGER DEFAULT 0,
            overall_completion_pct REAL DEFAULT 0.0,
            follow_read_pct REAL DEFAULT 0.0,
            comments_json TEXT DEFAULT '[]',
            UNIQUE(work_id, metric_date)
        );
        CREATE TABLE IF NOT EXISTS chapter_retention (
            work_id TEXT NOT NULL,
            seq_no INTEGER NOT NULL,
            metric_date TEXT NOT NULL,
            readers INTEGER DEFAULT 0,
            retention_pct REAL DEFAULT 0.0,
            comment_count INTEGER DEFAULT 0,
            PRIMARY KEY (work_id, seq_no, metric_date)
        );
        """
    )
    conn.commit()


def record_metrics_snapshot(
    conn: sqlite3.Connection,
    work_id: str,
    metric_date: str,
    *,
    exposure: int = 0,
    book_clicks: int = 0,
    active_readers: int = 0,
    overall_completion_pct: float = 0.0,
    follow_read_pct: float = 0.0,
    chapter_curves: list[dict[str, Any]] | None = None,
    comments: list[str] | None = None,
) -> dict[str, Any]:
    """Store one day's Fanqie backend metrics snapshot into local SQLite."""
    init_analytics_tables(conn)
    ctr_pct = round((book_clicks / exposure) * 100.0, 2) if exposure > 0 else 0.0
    conn.execute(
        """
        INSERT INTO metrics_daily
            (work_id, metric_date, exposure, book_clicks, ctr_pct, active_readers,
             overall_completion_pct, follow_read_pct, comments_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(work_id, metric_date) DO UPDATE SET
            exposure=excluded.exposure,
            book_clicks=excluded.book_clicks,
            ctr_pct=excluded.ctr_pct,
            active_readers=excluded.active_readers,
            overall_completion_pct=excluded.overall_completion_pct,
            follow_read_pct=excluded.follow_read_pct,
            comments_json=excluded.comments_json
        """,
        (
            work_id,
            metric_date,
            int(exposure),
            int(book_clicks),
            ctr_pct,
            int(active_readers),
            float(overall_completion_pct),
            float(follow_read_pct),
            json.dumps(comments or [], ensure_ascii=False),
        ),
    )
    for ch in chapter_curves or []:
        conn.execute(
            """
            INSERT INTO chapter_retention (work_id, seq_no, metric_date, readers, retention_pct, comment_count)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(work_id, seq_no, metric_date) DO UPDATE SET
                readers=excluded.readers,
                retention_pct=excluded.retention_pct,
                comment_count=excluded.comment_count
            """,
            (
                work_id,
                int(ch["seq_no"]),
                metric_date,
                int(ch.get("readers", 0)),
                float(ch.get("retention_pct", 0.0)),
                int(ch.get("comment_count", 0)),
            ),
        )
    conn.commit()
    return {"work_id": work_id, "metric_date": metric_date, "ctr_pct": ctr_pct}


def diagnose_retention_and_ctr(
    conn: sqlite3.Connection,
    work_id: str,
    *,
    min_healthy_ctr_pct: float = 4.5,
    cliff_drop_pct: float = 8.0,
) -> dict[str, Any]:
    """Analyze CTR and chapter retention curves to recommend title/hook optimizations."""
    init_analytics_tables(conn)
    row = conn.execute(
        """
        SELECT metric_date, exposure, book_clicks, ctr_pct, active_readers,
               overall_completion_pct, follow_read_pct, comments_json
        FROM metrics_daily WHERE work_id = ? ORDER BY metric_date DESC LIMIT 1
        """,
        (work_id,),
    ).fetchone()
    if not row:
        return {"work_id": work_id, "has_data": False, "recommendations": [], "cliffs": []}

    m_date, exposure, clicks, ctr, readers, comp_pct, follow_pct, comments_raw = row
    comments: list[str] = json.loads(comments_raw or "[]")
    curves = conn.execute(
        """
        SELECT seq_no, readers, retention_pct, comment_count
        FROM chapter_retention WHERE work_id = ? AND metric_date = ?
        ORDER BY seq_no ASC
        """,
        (work_id, m_date),
    ).fetchall()

    recommendations: list[str] = []
    cliffs: list[dict[str, Any]] = []

    if exposure >= 500 and ctr < min_healthy_ctr_pct:
        recommendations.append(
            f"书城/书荒曝光 {exposure:,} 次但点击率仅 {ctr}%（低于 {min_healthy_ctr_pct}% 基准）：建议切换 fanqie_package.json 中的备选测试书名 B 与前三行强冲突简介。"
        )

    prev_ret = None
    for seq_no, ch_readers, ret_pct, c_cnt in curves:
        if prev_ret is not None and (prev_ret - ret_pct) >= cliff_drop_pct:
            drop = round(prev_ret - ret_pct, 2)
            cliffs.append({"seq_no": seq_no, "drop_pct": drop, "retention_pct": ret_pct})
            recommendations.append(
                f"第 {seq_no} 章出现留存断崖（单章留存由 {prev_ret}% 跌至 {ret_pct}%，流失 {drop}%）：若后续章节尚未锁定，建议强化章末具象悬念钩。"
            )
        prev_ret = ret_pct

    if follow_pct >= 55.0 and readers >= 100:
        recommendations.append(
            f"追读率达 {follow_pct}%（表现优异）：若处于 8–10 万字首秀期，建议将每日定时发布由 2 章提速至 3 章（~6,400 字/日）吃满推荐池。"
        )

    pain_hits = [kw for kw in PAIN_KEYWORDS if any(kw in c for c in comments)]
    pleasure_hits = [kw for kw in PLEASURE_KEYWORDS if any(kw in c for c in comments)]

    return {
        "work_id": work_id,
        "has_data": True,
        "metric_date": m_date,
        "ctr_pct": ctr,
        "overall_completion_pct": comp_pct,
        "follow_read_pct": follow_pct,
        "cliffs": cliffs,
        "pain_hits": pain_hits,
        "pleasure_hits": pleasure_hits,
        "recommendations": recommendations,
    }


def sync_insights_to_bookhouse(
    conn: sqlite3.Connection,
    work_id: str,
    *,
    root: Path = ROOT,
) -> dict[str, Any]:
    """Convert Fanqie retention & reader comment signals into Wenjun Bookhouse Master evolution entries."""
    diag = diagnose_retention_and_ctr(conn, work_id)
    if not diag.get("has_data"):
        return {"synced": False, "reason": "no_metrics_data"}

    fb_path = Path(root) / "feedback.json"
    feedback: list[dict[str, Any]] = json.loads(fb_path.read_text(encoding="utf-8")) if fb_path.exists() else []
    dedup_reader = f"番茄读者群像({diag['metric_date']})"
    if any(item.get("work_id") == work_id and item.get("reader") == dedup_reader for item in feedback):
        return {"synced": False, "reason": "already_synced_for_date"}

    comp = float(diag["overall_completion_pct"])
    has_cliffs = len(diag["cliffs"]) > 0
    if comp >= 45.0 and not has_cliffs:
        rating = 9
        tags = ["番茄高完读", *(diag["pleasure_hits"][:3] or ["细节扎实"])]
    elif comp < 25.0 or len(diag["cliffs"]) >= 2:
        rating = 6
        tags = ["节奏拖沓", *(diag["pain_hits"][:3] or ["开头慢热"])]
    else:
        rating = 8
        tags = ["番茄留存稳健", *(diag["pleasure_hits"][:2] or ["追读稳定"])]

    summary_parts = [
        f"番茄后台回流（完读率 {comp}%，追读率 {diag['follow_read_pct']}%，CTR {diag['ctr_pct']}%）"
    ]
    if diag["recommendations"]:
        summary_parts.append(diag["recommendations"][0])

    entry = {
        "work_id": work_id,
        "reader": dedup_reader,
        "rating": rating,
        "tags": tags,
        "comment": "；".join(summary_parts),
        "time": f"{diag['metric_date']} 21:00",
        "processed": False,
    }
    feedback.insert(0, entry)
    fb_path.write_text(json.dumps(feedback, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    evo_res = {"processed_feedback": 0}
    if Path(root).resolve() == ROOT.resolve():
        evo_res = cli.evolve_from_feedback()
    return {"synced": True, "rating": rating, "entry": entry, "evolution": evo_res}
