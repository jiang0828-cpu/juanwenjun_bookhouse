"""Regression tests for v3.31 hardening fixes (P0/P1/P2)."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import bookhouse_cli as cli  # noqa: E402
import cloud_auto_write as cw  # noqa: E402


class HardeningTest(unittest.TestCase):
    def test_write_log_keeps_newest_300_entries(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            entries = [{"date": "2026-12-10", "time": f"{i:04d}", "work": "W-001", "chapter": i, "result": "published"}
                       for i in range(350)]
            log_file = tmp / "cloud_write_log.json"
            log_file.write_text(json.dumps(entries), encoding="utf-8")
            with mock.patch.object(cli, "WRITE_LOG_FILE", log_file):
                data = cli.load_all_data()
            self.assertEqual(len(data["write_log"]), 300)
            self.assertEqual(data["write_log"][0]["chapter"], 0)     # newest preserved
            self.assertEqual(data["write_log"][-1]["chapter"], 299)  # oldest dropped
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_pain_tags_cover_frontend_negative_tags(self) -> None:
        html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
        for tag in ("节奏略缓", "细节稍悬", "说教感重"):
            self.assertIn(tag, html)
            self.assertIn(tag, cli.PAIN_TAGS)

    def test_evolve_records_frontend_pain_tag(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            mdir = tmp / "masters" / "luyao-fiction"
            mdir.mkdir(parents=True)
            for fn in ("MASTER_SOUL.md", "pain_map.md", "pleasure_map.md", "SHAME_LOG.md"):
                (mdir / fn).write_text("", encoding="utf-8")
            wdir = tmp / "works" / "W-001_test"
            (wdir / "chapters").mkdir(parents=True)
            (wdir / "meta.json").write_text(json.dumps({
                "id": "W-001", "title": "测试书", "master_id": "luyao-fiction", "genre": "小说连载", "published_at": "2026-12-01"
            }), encoding="utf-8")
            (wdir / "chapters" / "01.md").write_text("# 第一章\n正文测试。", encoding="utf-8")
            fb_file = tmp / "feedback.json"
            fb_file.write_text(json.dumps([{
                "work_id": "W-001", "reader": "读者甲", "rating": 7, "tags": ["节奏略缓"], "comment": "中段稍拖", "processed": False
            }], ensure_ascii=False), encoding="utf-8")
            weights_file = tmp / "platform_weights.json"
            with mock.patch.multiple(
                cli,
                ROOT=tmp,
                MASTERS_DIR=tmp / "masters",
                WORKS_DIR=tmp / "works",
                ISSUES_DIR=tmp / "issues",
                FEEDBACK_FILE=fb_file,
                WEIGHTS_FILE=weights_file,
                CURATION_FILE=tmp / "curation.json",
                WRITE_LOG_FILE=tmp / "cloud_write_log.json",
            ):
                res = cli.evolve_from_feedback()
            self.assertEqual(res["processed_feedback"], 1)
            self.assertIn("节奏略缓", (mdir / "pain_map.md").read_text(encoding="utf-8"))
            self.assertIn("中段稍拖", (mdir / "SHAME_LOG.md").read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_build_static_separates_assets_and_single_file_embeds_once(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(ROOT / "public", tmp / "public")
            with mock.patch.multiple(cli, DIST_DIR=tmp / "dist", PUBLIC_DIR=tmp / "public"):
                cli.cmd_build_static(argparse.Namespace(safe=False, single_file=False))
                web_html = (tmp / "dist" / "index.html").read_text(encoding="utf-8")
                self.assertTrue((tmp / "dist" / "assets" / "wenjun_storefront.jpg").is_file())
                self.assertIn(f'<meta property="og:image" content="{cli.SITE_URL}/assets/wenjun_storefront.jpg" />', web_html)
                self.assertNotIn("data:image/jpeg;base64,", web_html)

                cli.cmd_build_static(argparse.Namespace(safe=False, single_file=True))
                sf_html = (tmp / "dist" / "index.html").read_text(encoding="utf-8")
                self.assertEqual(sf_html.count("data:image/jpeg;base64,"), 1)
                self.assertIn(f'<meta property="og:image" content="{cli.SITE_URL}/assets/wenjun_storefront.jpg" />', sf_html)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_auto_cycle_is_idempotent_when_nothing_changed(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            for item in ("masters", "works", "issues", "public"):
                shutil.copytree(ROOT / item, tmp / item)
            for fn in ("curation.json", "feedback.json", "platform_weights.json",
                       "cloud_write_log.json", "PROJECT_HANDBOOK.md", "CHANGELOG.md"):
                shutil.copy2(ROOT / fn, tmp / fn)

            with mock.patch.multiple(
                cli,
                ROOT=tmp,
                MASTERS_DIR=tmp / "masters",
                WORKS_DIR=tmp / "works",
                ISSUES_DIR=tmp / "issues",
                PUBLIC_DIR=tmp / "public",
                DIST_DIR=tmp / "dist",
                FEEDBACK_FILE=tmp / "feedback.json",
                WEIGHTS_FILE=tmp / "platform_weights.json",
                CURATION_FILE=tmp / "curation.json",
                WRITE_LOG_FILE=tmp / "cloud_write_log.json",
            ):
                with mock.patch.object(cli, "now_str", return_value="2026-12-10 15:00"):
                    cli.cmd_auto_cycle(argparse.Namespace(note="GitHub Actions 定时自动更新", safe=False, single_file=False))
                snap1 = {
                    p: (tmp / p).read_bytes()
                    for p in ("platform_weights.json", "PROJECT_HANDBOOK.md", "dist/data.json", "dist/index.html")
                }
                # Advance clock by 2 hours with zero content changes -> every output must stay identical
                with mock.patch.object(cli, "now_str", return_value="2026-12-10 17:00"):
                    cli.cmd_auto_cycle(argparse.Namespace(note="GitHub Actions 定时自动更新", safe=False, single_file=False))
                snap2 = {
                    p: (tmp / p).read_bytes()
                    for p in ("platform_weights.json", "PROJECT_HANDBOOK.md", "dist/data.json", "dist/index.html")
                }
            self.assertEqual(snap1, snap2)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_numeric_chapter_sort_and_next_num_handles_gaps_and_100(self) -> None:
        names = [Path("100.md"), Path("02.md"), Path("10.md"), Path("01.md"), Path("99.md")]
        ordered = [p.name for p in sorted(names, key=cli.chapter_sort_key)]
        self.assertEqual(ordered, ["01.md", "02.md", "10.md", "99.md", "100.md"])

        tmp = Path(tempfile.mkdtemp())
        try:
            wdir = tmp / "works" / "W-099_long"
            ch_dir = wdir / "chapters"
            ch_dir.mkdir(parents=True)
            for n in (1, 2, 4, 99, 100):
                (ch_dir / f"{n:02d}.md").write_text(f"# 第{n}章\n内容{n}", encoding="utf-8")
            work = {
                "dir": wdir, "name": wdir.name,
                "meta": {"id": "W-099", "title": "长卷", "genre": "小说连载", "master_id": "luyao-fiction"},
                "min_chars": 10, "max_chars": 5000, "target": "100-500",
            }
            captured = {}

            def fake_generate(user_prompt, system_prompt, providers):
                captured["user_prompt"] = user_prompt
                return "# 第101章 新篇\n" + "石阶上的露水把鞋帮打湿了。" * 5, "mock-model"

            with mock.patch.object(cw, "ROOT", tmp), mock.patch.object(cw, "generate", side_effect=fake_generate):
                out = cw.write_next_chapter(work, [{"label": "primary", "model": "mock"}], dry_run=False)
            self.assertIsNotNone(out)
            self.assertEqual(out.name, "101.md")
            self.assertIn("内容100", captured["user_prompt"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_dynamic_new_master_is_auto_loaded(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            with mock.patch.object(cli, "MASTERS_DIR", tmp / "masters"):
                cli.cmd_new_master(argparse.Namespace(
                    id="sci-essay", pen_name="观星客", school="博物随笔",
                    genre="博物", tagline="仰观星斗俯察草木", craft="实测记录，不编造数据", force=False
                ))
                specs = cli.load_masters_spec()
            self.assertIn("sci-essay", specs)
            self.assertEqual(specs["sci-essay"]["pen_name"], "观星客")
            self.assertEqual(specs["sci-essay"]["genre"], "博物")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_frontend_and_workflow_hygiene(self) -> None:
        html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("guestPass", html)
        self.assertIn("log.slice(0, 30)", html)
        self.assertNotIn("log.slice(-30)", html)
        self.assertIn("${esc(mgNotice)}", html)
        self.assertIn("const isDynamicHost = !DATA;", html)
        self.assertIn("clearInterval(pollTimer)", html)
        self.assertIn("w.last_updated ||", html)

        wf = (ROOT / ".github" / "workflows" / "auto-publish.yml").read_text(encoding="utf-8")
        self.assertNotIn("-X theirs", wf)
        self.assertIn("git stash push --include-untracked", wf)

    def test_reader_ux_enhancements(self) -> None:
        html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
        self.assertIn("wenjun_reader_prefs", html)
        self.assertIn("applyReaderPrefs", html)
        self.assertIn("分钟读完", html)
        self.assertIn('e.key === "ArrowLeft"', html)
        self.assertIn('e.key === "ArrowRight"', html)
        self.assertIn('b.startsWith("### ")', html)
        self.assertIn("function drawWrapped(", html)

    def test_dual_mode_share_and_top_placement(self) -> None:
        html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-share-mode="book"', html)
        self.assertIn('data-share-mode="chapter"', html)
        self.assertIn('id="btnCopyLinkOnly"', html)
        self.assertIn('id="btnShareChapterBottom"', html)
        self.assertIn('document.execCommand("copy")', html)
        self.assertIn("function encodeQrMatrix(", html)
        self.assertIn("async function renderSharePoster(", html)
        self.assertIn("生成分享海报 (PNG)", html)
        # Share banner must sit near top right under readerToolbar (before readerFrontispiece)
        self.assertLess(html.index('id="shareBanner"'), html.index('id="readerFrontispiece"'))

    def test_philosophy_works_clean_endings_and_preface_title(self) -> None:
        w011 = ROOT / "works" / "W-011_awakening-in-the-world" / "chapters"
        preface_first = (w011 / "01.md").read_text(encoding="utf-8").splitlines()[0].strip()
        self.assertEqual(preface_first, "# 序：为何重走这条路？")
        for idx in range(2, 10):
            txt = (w011 / f"{idx:02d}.md").read_text(encoding="utf-8")
            ch_no = idx - 1
            img_rel = f"assets/w011_zen_{ch_no:02d}.jpg"
            self.assertIn("**佛学寄语：**", txt, f"W-011 {idx:02d}.md missing 佛学寄语")
            self.assertNotIn("本章核心", txt, f"W-011 {idx:02d}.md still has 本章核心")
            self.assertIn(f"({img_rel})", txt, f"W-011 {idx:02d}.md missing {img_rel}")
            self.assertTrue((ROOT / "public" / img_rel).is_file(), f"Missing public/{img_rel}")
        for non_illust in ("01.md", "10.md"):
            self.assertNotIn("assets/w011_zen_", (w011 / non_illust).read_text(encoding="utf-8"))
        self.assertEqual(cli.count_cjk("正文四字\n\n![佛学寄语插画](assets/w011_zen_01.jpg)"), 4)
        for md in sorted((ROOT / "works" / "W-012_zhuangzi-night-talks" / "chapters").glob("*.md")):
            self.assertNotIn("本章核心", md.read_text(encoding="utf-8"), f"W-012 {md.name} still has 本章核心")

    def test_lvchen_master_series_charter_and_w013_six_bone_structure(self) -> None:
        specs = cli.load_masters_spec()
        self.assertIn("social-practice", specs)
        self.assertEqual(specs["social-practice"]["pen_name"], "履尘")
        charter = (ROOT / "masters" / "social-practice" / "SERIES_CHARTER.md").read_text(encoding="utf-8")
        for book_title in ("他们这样活着", "馕与国境线", "看不见的结构", "我怎么看人", "时间经过他们"):
            self.assertIn(book_title, charter)

        w013 = ROOT / "works" / "W-013_how-they-live"
        meta = json.loads((w013 / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["author_display"], "履尘")
        self.assertEqual(meta["genre"], "社会观察")
        self.assertEqual(meta["status"], "completed")
        self.assertFalse(meta["auto_write"]["enabled"])
        self.assertTrue((ROOT / "public" / meta["cover_image"]).is_file())

        chapters = sorted((w013 / "chapters").glob("*.md"), key=cli.chapter_sort_key)
        self.assertEqual(len(chapters), 50)
        stiff_labels = ("## 一、土地", "## 二、历史", "## 三、社会", "## 四、三代人", "## 五、信仰", "## 六、人")
        country_totals = {c: 0 for c in ("冰岛", "日本", "印度", "阿根廷", "肯尼亚", "德国")}
        country_counts = {c: 0 for c in country_totals}
        for ch_path in chapters:
            txt = ch_path.read_text(encoding="utf-8")
            scan = cli.scan_text(txt)
            self.assertLessEqual(scan["tells_per_1k"], 0.5, f"{ch_path.name} AI腔超标: {scan}")
            for yr in ("2024年", "2025年", "2026年"):
                self.assertNotIn(yr, txt, f"{ch_path.name} contains forbidden year {yr}")
            for lbl in stiff_labels:
                self.assertNotIn(lbl, txt, f"{ch_path.name} still uses stiff textbook heading {lbl}")
            head = txt.lstrip().splitlines()[0].lstrip("# ").strip()
            for cname in country_totals:
                if head.startswith(f"{cname}·"):
                    country_totals[cname] += scan["cjk_chars"]
                    country_counts[cname] += 1
        for cname, total in country_totals.items():
            self.assertEqual(country_counts[cname], 8, f"{cname} should have 8 chapters")
            self.assertGreaterEqual(total, 40000, f"{cname} total words {total} < 40,000")
            self.assertLessEqual(total, 52000, f"{cname} total words {total} > 52,000")

    def test_wanzhou_romantic_master_and_chunshuiji_anthology(self) -> None:
        specs = cli.load_masters_spec()
        self.assertIn("romantic-fiction", specs)
        self.assertEqual(specs["romantic-fiction"]["pen_name"], "晚舟")

        w014 = ROOT / "works" / "W-014_chunshuiji"
        meta = json.loads((w014 / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["title"], "春水集")
        self.assertEqual(meta["author_display"], "晚舟")
        self.assertEqual(meta["collection"], "春水集")
        self.assertTrue(meta["anthology"])
        self.assertTrue(meta["auto_write"]["enabled"])
        self.assertTrue((ROOT / "public" / meta["cover_image"]).is_file())

        prio = cw.load_priority(ROOT / "write_priority.json")
        self.assertIn("W-014", prio)

        chapters = sorted((w014 / "chapters").glob("*.md"), key=cli.chapter_sort_key)
        self.assertGreaterEqual(len(chapters), 3)
        for ch_path in chapters[:3]:
            txt = ch_path.read_text(encoding="utf-8")
            self.assertGreaterEqual(cli.count_cjk(txt), 3200, f"{ch_path.name} too short")
            scan = cli.scan_text(txt)
            self.assertEqual(scan["tells_per_1k"], 0.0, f"{ch_path.name} has AI tells: {scan}")
            for yr in ("2024年", "2025年", "2026年"):
                self.assertNotIn(yr, txt)

    def test_huaiyan_oldtimes_master_and_zhehenji_anthology(self) -> None:
        specs = cli.load_masters_spec()
        self.assertIn("oldtimes-fiction", specs)
        self.assertEqual(specs["oldtimes-fiction"]["pen_name"], "怀砚")

        w015 = ROOT / "works" / "W-015_zhehenji"
        meta = json.loads((w015 / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["title"], "折痕集")
        self.assertEqual(meta["author_display"], "怀砚")
        self.assertEqual(meta["collection"], "折痕集")
        self.assertTrue(meta["anthology"])
        self.assertTrue(meta["auto_write"]["enabled"])
        self.assertTrue((ROOT / "public" / meta["cover_image"]).is_file())

        prio = cw.load_priority(ROOT / "write_priority.json")
        self.assertIn("W-015", prio)

        chapters = sorted((w015 / "chapters").glob("*.md"), key=cli.chapter_sort_key)
        self.assertGreaterEqual(len(chapters), 3)
        for ch_path in chapters[:3]:
            txt = ch_path.read_text(encoding="utf-8")
            self.assertGreaterEqual(cli.count_cjk(txt), 3200, f"{ch_path.name} too short")
            scan = cli.scan_text(txt)
            self.assertEqual(scan["tells_per_1k"], 0.0, f"{ch_path.name} has AI tells: {scan}")
            for yr in ("2024年", "2025年", "2026年"):
                self.assertNotIn(yr, txt)

    def test_lanshan_urban_romance_master_and_w016_trial_chapters(self) -> None:
        specs = cli.load_masters_spec()
        self.assertIn("urban-romance", specs)
        self.assertEqual(specs["urban-romance"]["pen_name"], "阑珊")

        w016 = ROOT / "works" / "W-016_dusk-crosses-river"
        self.assertTrue((w016 / "BLUEPRINT.md").is_file())
        self.assertTrue((w016 / "LEDGER.md").is_file())
        meta = json.loads((w016 / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["title"], "暮色过江")
        self.assertEqual(meta["author_display"], "阑珊")
        self.assertEqual(meta["genre"], "小说连载")
        self.assertEqual(meta["collection"], "都市言情")
        self.assertEqual(meta["status"], "completed")
        self.assertFalse(meta["auto_write"]["enabled"])
        self.assertTrue((ROOT / "public" / meta["cover_image"]).is_file())

        chapters = sorted((w016 / "chapters").glob("*.md"), key=cli.chapter_sort_key)
        self.assertEqual(len(chapters), 36)
        total_cjk = 0
        for ch_path in chapters:
            txt = ch_path.read_text(encoding="utf-8")
            n = cli.count_cjk(txt)
            total_cjk += n
            self.assertGreaterEqual(n, 3400, f"{ch_path.name} too short")
            scan = cli.scan_text(txt)
            self.assertEqual(scan["tells_per_1k"], 0.0, f"{ch_path.name} has AI tells: {scan}")
            for yr in ("2024年", "2025年", "2026年"):
                self.assertNotIn(yr, txt)
        self.assertGreaterEqual(total_cjk, 135000)

    def test_qingdengke_folklore_master_and_qiyun_serial(self) -> None:
        specs = cli.load_masters_spec()
        self.assertIn("folklore-mystery", specs)
        self.assertEqual(specs["folklore-mystery"]["pen_name"], "青灯客")

        w017 = ROOT / "works" / "W-017_qiyun-night-rules"
        meta = json.loads((w017 / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["id"], "W-017")
        self.assertEqual(meta["title"], "栖云镇守夜规条")
        self.assertEqual(meta["author_display"], "青灯客")
        self.assertEqual(meta["genre"], "小说连载")
        self.assertEqual(meta["collection"], "民俗悬疑")
        self.assertEqual(meta["status"], "serializing")
        self.assertTrue(meta["auto_write"]["enabled"])
        self.assertTrue((ROOT / "public" / meta["cover_image"]).is_file())
        self.assertTrue((w017 / "BLUEPRINT.md").is_file())
        self.assertTrue((w017 / "LEDGER.md").is_file())

        prio = cw.load_priority(ROOT / "write_priority.json")
        self.assertIn("W-017", prio)

        chapters = sorted((w017 / "chapters").glob("*.md"), key=cli.chapter_sort_key)
        self.assertGreaterEqual(len(chapters), 3)
        for ch_path in chapters[:3]:
            txt = ch_path.read_text(encoding="utf-8")
            self.assertGreaterEqual(cli.count_cjk(txt), 3200, f"{ch_path.name} too short")
            scan = cli.scan_text(txt)
            self.assertEqual(scan["tells_per_1k"], 0.0, f"{ch_path.name} has AI tells: {scan}")
            for yr in ("2024年", "2025年", "2026年"):
                self.assertNotIn(yr, txt)

    def test_short_stories_shelf_only_keeps_chunshuiji_and_zhehenji(self) -> None:
        cur = cli.load_curation(ROOT / "curation.json")
        ss_shelf = next(s for s in cur["shelves"] if s["name"] == "短篇小说")
        self.assertEqual(ss_shelf["collections"], ["春水集", "折痕集"])

        data = cli.load_all_data()
        listed_short_stories = [w for w in data["works"] if w.get("listed") and w.get("genre") == "短篇小说"]
        self.assertEqual({w["id"] for w in listed_short_stories}, {"W-014", "W-015"})
        self.assertEqual({w["title"] for w in listed_short_stories}, {"春水集", "折痕集"})

        for removed_id in ("W-002", "W-008", "W-010"):
            w_obj = next(w for w in data["works"] if w["id"] == removed_id)
            self.assertTrue(w_obj["deleted"])
            self.assertFalse(w_obj["listed"])
            self.assertFalse(w_obj["auto_write"])

        # Production daily schedule plan check: morning (7+ works) + evening (7+ works) >= 14 chapters (>= 10 target)
        prod_works = cw.load_works()
        self.assertGreaterEqual(len(prod_works), 7)
        morning_plan = cw.plan_run(prod_works, [], "2026-12-12", 15, 2, cw.load_priority(ROOT / "write_priority.json"))
        morning_log = [{"date": "2026-12-12", "time": "05:15", "result": "published", "work": w["name"]} for w in morning_plan]
        evening_plan = cw.plan_run(prod_works, morning_log, "2026-12-12", 15, 2, cw.load_priority(ROOT / "write_priority.json"))
        self.assertGreaterEqual(len(morning_plan) + len(evening_plan), 14)

    def test_yiwei_historical_intrigue_master_and_w018_novel(self) -> None:
        specs = cli.load_masters_spec()
        self.assertIn("historical-intrigue", specs)
        self.assertEqual(specs["historical-intrigue"]["pen_name"], "弈微")

        w018 = ROOT / "works" / "W-018_haoli-jiangshan"
        self.assertTrue((w018 / "BLUEPRINT.md").is_file())
        self.assertTrue((w018 / "LEDGER.md").is_file())
        meta = json.loads((w018 / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["title"], "毫厘江山")
        self.assertEqual(meta["author_display"], "弈微")
        self.assertEqual(meta["genre"], "小说连载")
        self.assertEqual(meta["collection"], "历史权谋")
        self.assertEqual(meta["status"], "completed")
        self.assertFalse(meta["auto_write"]["enabled"])
        self.assertTrue((ROOT / "public" / meta["cover_image"]).is_file())

        chapters = sorted((w018 / "chapters").glob("*.md"), key=cli.chapter_sort_key)
        self.assertEqual(len(chapters), 50)
        total_cjk = 0
        for ch_path in chapters:
            txt = ch_path.read_text(encoding="utf-8")
            self.assertTrue(txt.lstrip().startswith("# "), f"{ch_path.name} missing H1 heading")
            cjk = cli.count_cjk(txt)
            self.assertGreaterEqual(cjk, 4000, f"{ch_path.name} too short: {cjk}")
            total_cjk += cjk
            scan = cli.scan_text(txt)
            self.assertEqual(scan["tells_per_1k"], 0.0, f"{ch_path.name} has AI tells: {scan}")
            for yr in ("2024年", "2025年", "2026年"):
                self.assertNotIn(yr, txt, f"{ch_path.name} contains modern year {yr}")
        self.assertGreaterEqual(total_cjk, 200000, f"W-018 total CJK words {total_cjk} < 200,000")



if __name__ == "__main__":
    unittest.main()
