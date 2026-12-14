"""Comprehensive unit tests for Fanqie Writer Workspace syndication, adaptation, scheduling & analytics."""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "deploy") not in sys.path:
    sys.path.insert(0, str(ROOT / "deploy"))

import bookhouse_cli as cli  # noqa: E402
import feedback_server as fs  # noqa: E402
from syndication import fanqie_adapter as adp  # noqa: E402
from syndication import fanqie_analytics as fa  # noqa: E402
from syndication import fanqie_guard as fg  # noqa: E402
from syndication import fanqie_publisher as fp  # noqa: E402
from syndication import vault_manager as vm  # noqa: E402


def _make_paragraph(seed: str, repeat: int = 8) -> str:
    base = f"{seed}巷口青砖覆着薄霜，黄铜折尺压在蓝晒图纸边缘，壶里桂花红茶冒着微热白气。"
    return base * repeat


class FanqieGuardAndSplitterTest(unittest.TestCase):
    def test_strip_markdown_removes_all_formatting_and_extracts_title(self) -> None:
        md = (
            "# 第一章 七十二小时清场令\n\n"
            "### 一\n\n"
            "> **【清场通知】** 限三日内搬离。\n\n"
            "沈知微握着**德国黄铜折尺**，看了一眼`0.4毫米`裂缝。\n\n"
            "![插图](assets/cover_w016.jpg)\n\n"
            "---\n\n"
            "周叙白撑开黑伞，站在天井青砖上。"
        )
        title, body = fg.strip_markdown_to_fanqie_text(md)
        self.assertEqual(title, "第一章 七十二小时清场令")
        self.assertNotIn("#", body)
        self.assertNotIn("**", body)
        self.assertNotIn("![", body)
        self.assertNotIn("---", body)
        self.assertNotIn("`", body)
        self.assertIn("【清场通知】 限三日内搬离。", body)
        self.assertIn("德国黄铜折尺", body)

    def test_strip_markdown_raises_on_empty_input(self) -> None:
        with self.assertRaises(ValueError):
            fg.strip_markdown_to_fanqie_text("   ")
        with self.assertRaises(ValueError):
            fg.strip_markdown_to_fanqie_text("# 只有标题没有正文\n\n---\n")

    def test_validate_chapter_catches_markdown_era_and_diversion_words(self) -> None:
        good_body = "\n\n".join(_make_paragraph(f"第{i}段", 8) for i in range(9))
        rep_ok = fg.validate_fanqie_chapter("第1章 七十二小时清场令", good_body)
        self.assertTrue(rep_ok["ok"], rep_ok["errors"])

        bad_body = good_body + "\n\n2025年春天，欢迎大家加群领番外，**未清理加粗**。"
        rep_bad = fg.validate_fanqie_chapter("第1章 违规测试", bad_body)
        self.assertFalse(rep_bad["ok"])
        joined = " | ".join(rep_bad["errors"])
        self.assertIn("Markdown", joined)
        self.assertIn("禁词", joined)
        self.assertIn("2024–2026", joined)

    def test_smart_splitter_splits_at_cliffhanger_and_rejects_bad_target(self) -> None:
        with self.assertRaises(ValueError):
            adp.split_chapter_smart("第一章 测试", "短文", target_chars=500)

        paras = [_make_paragraph(f"前段{i}", 8) for i in range(8)]
        paras.append("就在这时，楼下铁门忽然传来一阵急促的撬锁声：“谁在二楼？！”")
        paras.extend([_make_paragraph(f"后段{i}", 8) for i in range(8)])
        long_body = "\n\n".join(paras)

        segs = adp.split_chapter_smart("第二章 消失的三十八公分", long_body, target_chars=2100)
        self.assertEqual(len(segs), 2)
        self.assertTrue(all(1600 <= s["cjk_chars"] <= 2800 for s in segs))
        self.assertNotEqual(segs[0]["subtitle"], segs[1]["subtitle"])
        self.assertIn("谁在二楼", segs[0]["body"])

        # Ensure splitter never cuts right after a dialogue lead-in colon '：'
        colon_paras = [_make_paragraph(f"甲段{i}", 8) for i in range(8)]
        colon_paras.append("沈砚之指尖落在墨迹上，声音低沉而冷隽：")
        colon_paras.append("“这一笔七十八万石空粮，大人打算拿什么填？”")
        colon_paras.extend([_make_paragraph(f"乙段{i}", 8) for i in range(7)])
        colon_segs = adp.split_chapter_smart("第三章 试探", "\n\n".join(colon_paras), target_chars=2100)
        self.assertFalse(colon_segs[0]["body"].endswith("："))


class VaultPreviewAndAdapterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        wdir = self.tmp / "works" / "W-901_demo-novel"
        (wdir / "chapters").mkdir(parents=True)
        (self.tmp / "public" / "assets").mkdir(parents=True)

        meta = {
            "id": "W-901",
            "slug": "demo-novel",
            "title": "江岸筑梦录",
            "genre": "小说连载",
            "collection": "都市言情",
            "master_id": "urban-romance",
            "author_display": "阑珊",
            "summary": "古建修缮与投行并购的双向奔赴。",
            "status": "completed",
        }
        (wdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

        for idx in range(1, 6):
            p_list = [_make_paragraph(f"章{idx}节{k}", 9) for k in range(16)]
            ch_md = f"# 第{idx}章 旧楼灯火第{idx}夜\n\n" + "\n\n".join(p_list) + "\n"
            (wdir / "chapters" / f"{idx:02d}.md").write_text(ch_md, encoding="utf-8")

        essay_dir = self.tmp / "works" / "W-902_short-essay"
        (essay_dir / "chapters").mkdir(parents=True)
        (essay_dir / "meta.json").write_text(
            json.dumps({"id": "W-902", "title": "短札", "genre": "心性哲思", "collection": "古典哲思"}, ensure_ascii=False),
            encoding="utf-8",
        )
        (essay_dir / "chapters" / "01.md").write_text("# 序\n\n清风明月一盏茶。\n", encoding="utf-8")
        (self.tmp / "curation.json").write_text(json.dumps({"works": {}}, ensure_ascii=False), encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_vault_isolation_preview_truncation_and_full_adaptation(self) -> None:
        with self.assertRaises(FileNotFoundError):
            vm.resolve_work_dir("W-999", root=self.tmp)
        with self.assertRaises(ValueError):
            vm.set_syndication_preview("W-901", enabled=True, preview_chapters=0, root=self.tmp)
        with self.assertRaises(ValueError):
            adp.adapt_work_to_fanqie("W-902", root=self.tmp)

        # Enable 3-chapter public preview AND move chapters 04-05 out of public works/
        tog = vm.set_syndication_preview(
            "W-901",
            enabled=True,
            preview_chapters=3,
            external_url="https://fanqienovel.com/page/123",
            move_public_files=True,
            root=self.tmp,
        )
        self.assertTrue(tog["enabled"])
        self.assertEqual(tog["moved_or_restored_files"], ["04.md", "05.md"])
        pub_files = sorted(p.name for p in (self.tmp / "works" / "W-901_demo-novel" / "chapters").glob("*.md"))
        self.assertEqual(pub_files, ["01.md", "02.md", "03.md"])

        # bookhouse_cli.apply_curation truncates even if chapters were still in memory
        cur = cli.load_curation(self.tmp / "curation.json")
        sample_work = {
            "id": "W-901",
            "title": "江岸筑梦录",
            "chapters": [{"id": f"{i:02d}", "words": 1000, "content": f"正文{i}"} for i in range(1, 6)],
            "total_words": 5000,
        }
        curated = cli.apply_curation([sample_work], cur)[0]
        self.assertEqual(len(curated["chapters"]), 3)
        self.assertEqual(curated["total_words"], 3000)
        self.assertEqual(curated["syndication"]["full_chapter_count"], 5)

        # sanitize_curation preserves syndication while stripping unsafe javascript: URLs
        sanitized = fs.sanitize_curation({
            "works": {
                "W-901": {
                    "listed": True,
                    "auto_write": False,
                    "badge": "完结",
                    "syndication": {"enabled": True, "platform": "番茄小说", "preview_chapters": 3, "external_url": "javascript:alert(1)"},
                }
            }
        })
        self.assertTrue(sanitized["works"]["W-901"]["syndication"]["enabled"])
        self.assertNotIn("external_url", sanitized["works"]["W-901"]["syndication"])

        # Adapter automatically reads all 5 full chapters from vault/ even while public folder only has 3!
        pkg_res = adp.adapt_work_to_fanqie("W-901", author_level="lv2", root=self.tmp)
        self.assertEqual(pkg_res["manifest"]["source_chapter_count"], 5)
        self.assertEqual(pkg_res["manifest"]["fanqie_chapter_count"], 10)
        self.assertTrue(pkg_res["audit"]["ok"], pkg_res["audit"]["errors"])
        self.assertEqual(pkg_res["audit"]["cover_size"], (600, 800))

        # Disable preview restores 04.md and 05.md back to works/
        restored = vm.set_syndication_preview("W-901", enabled=False, root=self.tmp)
        self.assertEqual(restored["moved_or_restored_files"], ["04.md", "05.md"])
        self.assertEqual(len(list((self.tmp / "works" / "W-901_demo-novel" / "chapters").glob("*.md"))), 5)


class PublisherSchedulerAndAnalyticsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.pkg_dir = self.tmp / "pkg"
        (self.pkg_dir / "chapters_txt").mkdir(parents=True)
        chapters = []
        for seq in range(1, 36):
            fname = f"{seq:03d}.txt"
            body = "\n\n".join(_make_paragraph(f"第{seq}章段{k}", 8) for k in range(9))
            (self.pkg_dir / "chapters_txt" / fname).write_text(body, encoding="utf-8")
            chapters.append({
                "seq": seq,
                "fanqie_title": f"第{seq}章 江声灯影{seq}",
                "subtitle": f"江声灯影{seq}",
                "file": fname,
                "cjk_chars": cli.count_cjk(body),
            })
        manifest = {
            "work_id": "W-901",
            "selected_title": "江岸筑梦录",
            "recommended_mode": "serialized_schedule",
            "fanqie_chapter_count": len(chapters),
            "total_cjk_chars": sum(c["cjk_chars"] for c in chapters),
            "chapters": chapters,
        }
        (self.pkg_dir / "fanqie_package.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        self.conn = fp.init_state_db(self.tmp / "state.sqlite")

    def tearDown(self) -> None:
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sliding_window_schedule_and_security_halt(self) -> None:
        fp.import_package_to_db(self.conn, self.pkg_dir, mode="serialized_schedule", fanqie_book_id="739001")
        t0 = dt.datetime(2026, 12, 14, 10, 0, tzinfo=fp.BJT)

        # First plan: 5 immediate burst chapters + 28 scheduled chapters (14 days * 2/day) = 33 chapters
        plan1 = fp.plan_upload_batch(self.conn, "W-901", now_bjt=t0, window_days=14, initial_burst=5)
        self.assertEqual(len(plan1), 33)
        self.assertEqual(sum(1 for x in plan1 if x["publish_action"] == "immediate"), 5)
        self.assertEqual(sum(1 for x in plan1 if x["publish_action"] == "scheduled"), 28)

        # Execute dry-run patrol -> fills cloud buffer to 28, next check returns empty plan (healthy!)
        patrol1 = fp.run_daily_patrol(self.conn, dry_run=True, allow_desktop_notify=False, runtime_dir=self.tmp / "rt")
        self.assertEqual(patrol1["runs"][0]["scheduled_buffer"], 28)
        self.assertEqual(fp.plan_upload_batch(self.conn, "W-901", now_bjt=t0), [])

        # Security challenge detector strictly halts on login redirect or CAPTCHA prompt
        self.assertIsNotNone(fp.detect_security_challenge("https://fanqienovel.com/login", ""))
        self.assertIsNotNone(fp.detect_security_challenge("https://fanqienovel.com/main/writer/", "请拖动滑块完成安全验证"))
        self.assertIsNone(fp.detect_security_challenge("https://fanqienovel.com/main/writer/739001/publish/", "新建章节 正文编辑"))

    def test_completion_sign_batch_and_analytics_feedback_loop(self) -> None:
        fp.import_package_to_db(self.conn, self.pkg_dir, mode="completion_sign", fanqie_book_id="739002")
        plan_comp = fp.plan_upload_batch(self.conn, "W-901", completion_batch_max=28)
        self.assertEqual(len(plan_comp), 28)
        self.assertTrue(all(x["publish_action"] == "immediate" for x in plan_comp))

        # Record metrics with low CTR + retention cliff at chapter 4
        fa.record_metrics_snapshot(
            self.conn,
            "W-901",
            "2026-12-14",
            exposure=2000,
            book_clicks=50,  # 2.5% CTR < 4.5%
            active_readers=300,
            overall_completion_pct=48.5,
            follow_read_pct=58.0,
            chapter_curves=[
                {"seq_no": 1, "readers": 300, "retention_pct": 88.0},
                {"seq_no": 2, "readers": 260, "retention_pct": 85.0},
                {"seq_no": 3, "readers": 245, "retention_pct": 83.0},
                {"seq_no": 4, "readers": 180, "retention_pct": 71.0},  # -12% cliff
            ],
            comments=["文笔好，智商在线，阳春面那段太有烟火气了！"],
        )
        diag = fa.diagnose_retention_and_ctr(self.conn, "W-901")
        self.assertEqual(len(diag["cliffs"]), 1)
        self.assertEqual(diag["cliffs"][0]["seq_no"], 4)
        self.assertGreaterEqual(len(diag["recommendations"]), 3)

        sync1 = fa.sync_insights_to_bookhouse(self.conn, "W-901", root=self.tmp)
        self.assertTrue(sync1["synced"])
        sync2 = fa.sync_insights_to_bookhouse(self.conn, "W-901", root=self.tmp)
        self.assertFalse(sync2["synced"])  # Deduplicated for same date


if __name__ == "__main__":
    unittest.main()
