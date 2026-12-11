#!/usr/bin/env python3
"""Unit tests for public feedback collector and AI feedback evolution loop."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "deploy"))

import feedback_evolve as fe  # noqa: E402
import feedback_server as fs  # noqa: E402


class FeedbackServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.conn = fs.init_db(self.tmp / "fb.db")
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), fs.make_handler(self.conn, admin_token="secret-tok"))
        self.port = self.srv.server_address[1]
        self.t = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.t.start()

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def req(self, path: str, method: str = "GET", body: dict | None = None, token: str = "") -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method, headers=headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(r, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_submit_list_export_and_ack(self) -> None:
        st, res = self.req("/api/feedback", "POST", {
            "work_id": "W-010",
            "chapter_idx": 2,
            "chapter_title": "第二章 站台上的红豆沙",
            "issue_type": "细节硬伤",
            "reader": "南湖书友",
            "rating": 6,
            "tags": ["细节稍悬"],
            "comment": "2013年武昌站站台票其实已经停售了，建议改成送进候车室或检票口。",
        })
        self.assertEqual(st, 200)
        self.assertTrue(res["ok"])

        st2, pub = self.req("/api/feedback?work_id=W-010")
        self.assertEqual(st2, 200)
        self.assertEqual(len(pub["items"]), 1)
        self.assertEqual(pub["items"][0]["issue_type"], "细节硬伤")
        self.assertFalse(pub["items"][0]["processed"])

        st_all, pub_all = self.req("/api/feedback?work_id=ALL")
        self.assertEqual(st_all, 200)
        self.assertEqual(len(pub_all["items"]), 1)

        st3, _ = self.req("/api/feedback/export")
        self.assertEqual(st3, 401)

        st4, exp = self.req("/api/feedback/export?pending=1", token="secret-tok")
        self.assertEqual(st4, 200)
        self.assertEqual(len(exp["items"]), 1)
        fid = exp["items"][0]["id"]

        st5, ack = self.req("/api/feedback/ack", "POST", {"ids": [fid]}, token="secret-tok")
        self.assertEqual(st5, 200)
        self.assertEqual(ack["acked"], 1)

        _, exp2 = self.req("/api/feedback/export?pending=1", token="secret-tok")
        self.assertEqual(len(exp2["items"]), 0)


class FeedbackEvolveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(REPO / "masters", self.tmp / "masters")
        (self.tmp / "works").mkdir()
        shutil.copytree(REPO / "works" / "W-010_last-summer-train", self.tmp / "works" / "W-010_last-summer-train")
        (self.tmp / "feedback.json").write_text(json.dumps([
            {
                "work_id": "W-010",
                "chapter_idx": 2,
                "chapter_title": "第二章 站台上的红豆沙",
                "issue_type": "细节硬伤",
                "reader": "老列车迷",
                "rating": 5,
                "tags": ["细节稍悬"],
                "comment": "2013年武昌站普通站台票已停售，建议改为凭照顾老弱或检票口告别。",
                "time": "2026-12-10 23:00",
                "processed": False,
            }
        ], ensure_ascii=False), encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_diagnose_revise_and_evolve_skills(self) -> None:
        ch2_path = self.tmp / "works" / "W-010_last-summer-train" / "chapters" / "02.md"
        orig = ch2_path.read_text(encoding="utf-8")
        revised_body = orig.replace("买了一张两块钱的站台票", "隔着检票口玻璃栏杆送她")

        diag_json = json.dumps({
            "needs_revision": True,
            "revision_focus": ["将2013年买两块钱站台票的细节调整为检票口告别"],
            "positive_techniques": ["用一杯化掉的红豆沙和旧耳机留白，克制收尾"],
            "negative_pitfalls": ["涉及具体年份的铁路票务规则须核实年代事实"],
            "master_rule": "涉及特定年代的票据与公共规则时，先核对当年是否已停办。",
        }, ensure_ascii=False)

        calls = {"n": 0}

        def fake_gen(prompt, sys_prompt, providers):
            calls["n"] += 1
            if calls["n"] == 1:
                return diag_json, "mock-diag"
            return revised_body, "mock-rev"

        with mock.patch.object(fe.cw, "build_providers", return_value=[{"label": "primary", "model": "mock"}]), \
             mock.patch.object(fe.cw, "generate", side_effect=fake_gen):
            res = fe.run_feedback_evolution(root=self.tmp, mode="apply")

        self.assertEqual(res["revised"], 1)
        self.assertGreaterEqual(res["skills_updated"], 3)
        self.assertIn("隔着检票口玻璃栏杆送她", ch2_path.read_text(encoding="utf-8"))
        hist_files = list((self.tmp / "works" / "W-010_last-summer-train" / "history").glob("02_*.md"))
        self.assertEqual(len(hist_files), 1)
        self.assertIn("将2013年买两块钱站台票", (self.tmp / "works" / "W-010_last-summer-train" / "REVISION_LOG.md").read_text(encoding="utf-8"))
        self.assertIn("用一杯化掉的红豆沙", (self.tmp / "masters" / "luyao-fiction" / "gene_bank.md").read_text(encoding="utf-8"))
        self.assertIn("核对当年是否已停办", (self.tmp / "masters" / "luyao-fiction" / "MASTER_SOUL.md").read_text(encoding="utf-8"))
        fb_after = json.loads((self.tmp / "feedback.json").read_text(encoding="utf-8"))
        self.assertTrue(fb_after[0]["processed"])

    def test_ai_tell_gate_blocks_bad_revision(self) -> None:
        ch2_path = self.tmp / "works" / "W-010_last-summer-train" / "chapters" / "02.md"
        orig = ch2_path.read_text(encoding="utf-8")
        bad_rev = "# 第二章 站台上的红豆沙\n\n" + "那一刻他突然明白了，这不是离别，而是宿命，他眸中闪过五味杂陈。\n" * 35

        diag_json = json.dumps({
            "needs_revision": True,
            "revision_focus": ["测试熔断"],
            "positive_techniques": [],
            "negative_pitfalls": [],
            "master_rule": "",
        }, ensure_ascii=False)

        calls = {"n": 0}

        def fake_gen(prompt, sys_prompt, providers):
            calls["n"] += 1
            return (diag_json if calls["n"] == 1 else bad_rev), "mock"

        with mock.patch.object(fe.cw, "build_providers", return_value=[{"label": "primary", "model": "mock"}]), \
             mock.patch.object(fe.cw, "generate", side_effect=fake_gen):
            res = fe.run_feedback_evolution(root=self.tmp, mode="apply")

        self.assertEqual(res["revised"], 0)
        self.assertEqual(ch2_path.read_text(encoding="utf-8"), orig)


class ScheduleHardeningTest(unittest.TestCase):
    def test_staggered_cron_and_slot_dedup(self) -> None:
        from datetime import datetime
        import cloud_auto_write as cw
        wf = (REPO / ".github" / "workflows" / "auto-publish.yml").read_text(encoding="utf-8")
        self.assertNotIn('"0 12,21 * * *"', wf)
        # Morning BJT 05:00-06:00 Tue-Sun => UTC 21:xx Mon-Sat (1-6)
        for c in ('"11 21 * * 1-6"', '"31 21 * * 1-6"', '"49 21 * * 1-6"'):
            self.assertIn(c, wf)
        # Evening BJT 19:00-20:00 (7-8 PM) Tue-Sun => UTC 11:xx Sun,Tue-Sat (0,2-6)
        for c in ('"11 11 * * 0,2-6"', '"31 11 * * 0,2-6"', '"49 11 * * 0,2-6"'):
            self.assertIn(c, wf)
        self.assertIn("LLM_SLOT_DEDUP", wf)
        self.assertIn("LLM_SLOT_MIN_CHAPTERS", wf)
        self.assertIn("LLM_SKIP_MONDAY", wf)

        entries = [{"date": "2026-12-11", "time": "05:12", "result": "published"}]
        self.assertTrue(cw.slot_already_published(entries, "2026-12-11", 8))
        self.assertFalse(cw.slot_already_published(entries, "2026-12-11", 8, min_chapters=5))
        self.assertFalse(cw.slot_already_published(entries, "2026-12-11", 20))

        # Monday check in BJT (2026-12-14 is Monday)
        self.assertTrue(cw.is_monday_bjt(datetime(2026, 12, 14, 5, 30, tzinfo=cw.BJT)))
        self.assertFalse(cw.is_monday_bjt(datetime(2026, 12, 15, 5, 30, tzinfo=cw.BJT)))

    def test_monday_skipped_by_auto_writer_and_watchdog(self) -> None:
        import os
        from datetime import datetime, timezone
        import cloud_auto_write as cw
        import trigger_auto_publish as tap

        # 2026-12-13 21:30 UTC == 2026-12-14 05:30 BJT (Monday morning in Beijing!)
        mon_utc = datetime(2026, 12, 13, 21, 30, tzinfo=timezone.utc)
        r_mon = tap.check_and_trigger(token="ghp_test", now_utc=mon_utc)
        self.assertFalse(r_mon["triggered"])
        self.assertEqual(r_mon["reason"], "monday_off")
        # Manual --force still allowed on Monday
        with mock.patch.object(tap, "api_json", return_value=(204, {})):
            r_force = tap.check_and_trigger(token="ghp_test", force=True, now_utc=mon_utc)
        self.assertTrue(r_force["triggered"])

        # cloud_auto_write skips when LLM_SKIP_MONDAY=1 on Monday BJT without calling LLM
        mon_bjt = datetime(2026, 12, 14, 19, 15, tzinfo=cw.BJT)
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "k", "LLM_SKIP_MONDAY": "1"}), \
             mock.patch.object(cw, "is_monday_bjt", return_value=True), \
             mock.patch.object(cw, "call_llm") as m_llm:
            self.assertEqual(cw.main([]), 0)
            m_llm.assert_not_called()

    def test_watchdog_skips_when_recent_and_dispatches_when_missed(self) -> None:
        from datetime import datetime, timezone
        import trigger_auto_publish as tap

        now = datetime(2026, 12, 11, 21, 25, tzinfo=timezone.utc)
        recent_runs = {"workflow_runs": [
            {"id": 101, "event": "schedule", "conclusion": "success", "created_at": "2026-12-11T21:08:00Z"}
        ]}
        with mock.patch.object(tap, "api_json", return_value=(200, recent_runs)) as m_api:
            r1 = tap.check_and_trigger(token="ghp_test", now_utc=now)
        self.assertFalse(r1["triggered"])
        self.assertEqual(r1["reason"], "already_ran")
        self.assertEqual(m_api.call_count, 1)

        stale_runs = {"workflow_runs": [
            {"id": 99, "event": "schedule", "conclusion": "success", "created_at": "2026-12-11T12:08:00Z"}
        ]}
        with mock.patch.object(tap, "api_json", side_effect=[(200, stale_runs), (204, {})]) as m_api2:
            r2 = tap.check_and_trigger(token="ghp_test", now_utc=now)
        self.assertTrue(r2["triggered"])
        self.assertEqual(m_api2.call_count, 2)

    def test_admin_feedback_inbox_ui_present(self) -> None:
        html = (REPO / "public" / "index.html").read_text(encoding="utf-8")
        self.assertIn("renderAdminFeedbackCard", html)
        self.assertIn("读者反馈信箱", html)
        self.assertIn('data-mg="fb-filter-work"', html)
        self.assertIn('data-mg="fb-filter-status"', html)
        self.assertIn('data-mg="fb-csv"', html)


if __name__ == "__main__":
    unittest.main()
