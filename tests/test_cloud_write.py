"""Tests for cloud_auto_write.py: scheduling, validation, fallback, error handling (no real API calls)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cloud_auto_write as cw  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
GOOD = "# 第五章 冷库的账\n\n" + "周明远把三百块钱塞进信封，骑车去了冷库。\n" * 160  # ~2900 CJK chars
SHORT = "# 第五章\n\n太短。"
CLEAN_ENV = {k: "" for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_FALLBACK_API_KEY", "LLM_FALLBACK_BASE_URL",
                              "LLM_FALLBACK_MODEL", "LLM_DAILY_LIMIT", "LLM_WORK_DAILY_MAX", "LLM_MAX_ATTEMPTS",
                              "SENSITIVE_WORDS", "EDITORIAL_LLM_REVIEW")}
KEY = {"LLM_API_KEY": "test-key"}


class SandboxCase(unittest.TestCase):
    """Run against a temp copy of works/masters/weights so the real repo is never touched."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(REPO / "masters", self.tmp / "masters")
        # 杂志（有 magazine.json）按栏目篇幅校验，通用草稿 GOOD 不适用，另见 MagazineTest
        shutil.copytree(REPO / "works", self.tmp / "works", ignore=shutil.ignore_patterns("W-009_jiejiao"))
        shutil.copy(REPO / "platform_weights.json", self.tmp / "platform_weights.json")
        self.p_root = mock.patch.object(cw, "ROOT", self.tmp)
        self.p_root.start()
        self.p_env = mock.patch.dict(os.environ, CLEAN_ENV)
        self.p_env.start()
        self.n_works = len(cw.load_works())
        self.base = self.total()

    def tearDown(self) -> None:
        self.p_env.stop()
        self.p_root.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def total(self) -> int:
        return len(list((self.tmp / "works").glob("*/chapters/*.md")))

    def published(self) -> list[dict]:
        return [e for e in cw.load_log() if e["result"] == "published"]


class ValidateTest(unittest.TestCase):
    def test_good_draft_passes(self) -> None:
        ok, reason, _ = cw.validate_draft(GOOD, 2500, 5000, [])
        self.assertTrue(ok, reason)

    def test_too_short_blocked(self) -> None:
        ok, reason, _ = cw.validate_draft(SHORT, 2500, 5000, [])
        self.assertFalse(ok)
        self.assertIn("字数", reason)

    def test_missing_heading_blocked(self) -> None:
        ok, reason, _ = cw.validate_draft(GOOD.replace("# ", "", 1), 2500, 5000, [])
        self.assertFalse(ok)
        self.assertIn("标题", reason)

    def test_sensitive_word_blocked(self) -> None:
        ok, reason, _ = cw.validate_draft(GOOD, 2500, 5000, ["冷库"])
        self.assertFalse(ok)
        self.assertIn("敏感词", reason)

    def test_strip_fences(self) -> None:
        self.assertEqual(cw.strip_fences("```markdown\n# 标题\n正文\n```"), "# 标题\n正文")


class ScheduleTest(SandboxCase):
    def test_works_loaded_with_genre_rules(self) -> None:
        works = {w["name"]: w for w in cw.load_works()}
        self.assertGreaterEqual(len(works), 8)
        self.assertEqual(works["W-001_beipo-lights"]["min_chars"], 2500)
        self.assertLess(works["W-006_frost-night-poems"]["min_chars"], 500)  # poems may be short

    def test_auto_write_disabled_excluded(self) -> None:
        meta_file = self.tmp / "works" / "W-002_night-boat-ticket" / "meta.json"
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        meta["auto_write"] = {"enabled": False}
        meta_file.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        self.assertNotIn("W-002_night-boat-ticket", [w["name"] for w in cw.load_works()])

    def test_plan_prioritises_works_without_chapter_today(self) -> None:
        works = cw.load_works()
        log = [{"date": "D", "result": "published", "work": "W-001_beipo-lights"}]
        plan = cw.plan_run(works, log, "D", max(10, len(works) + 1), 2)
        self.assertEqual(len(plan), len(works))
        self.assertEqual(plan[-1]["name"], "W-001_beipo-lights")  # already has one today -> last

    def test_priority_works_go_first_even_after_one_today(self) -> None:
        works = cw.load_works()
        log = [{"date": "D", "result": "published", "work": "W-001_beipo-lights"}]
        plan = cw.plan_run(works, log, "D", 3, 2, ["W-001", "W-008"])  # room = 3 - 1 = 2
        self.assertEqual([w["name"] for w in plan], ["W-001_beipo-lights", "W-008_waiting-for-the-bus"])

    def test_new_work_beats_priority(self) -> None:
        works = cw.load_works()
        new = next(w for w in works if w["meta"]["id"] == "W-003")
        for f in (Path(new["dir"]) / "chapters").glob("*.md"):
            f.unlink()  # sandbox copy: W-003 now looks like a brand-new work
        plan = cw.plan_run(works, [], "D", 1, 2, ["W-001", "W-008"])
        self.assertEqual(plan[0]["meta"]["id"], "W-003")

    def test_priority_file_missing_or_bad(self) -> None:
        self.assertEqual(cw.load_priority(self.tmp / "nope.json"), [])
        bad = self.tmp / "bad.json"
        bad.write_text("{oops", encoding="utf-8")
        self.assertEqual(cw.load_priority(bad), [])
        bad.write_text('{"priority": ["W-001", 3, ""]}', encoding="utf-8")
        self.assertEqual(cw.load_priority(bad), ["W-001"])

    def test_plan_respects_caps(self) -> None:
        works = cw.load_works()
        full = [{"date": "D", "result": "published", "work": w["name"]} for w in works for _ in range(2)]
        self.assertEqual(cw.plan_run(works, full, "D", 99, 2), [])          # every work at 2
        self.assertEqual(cw.plan_run(works, full[:10], "D", 10, 2), [])     # site cap reached
        self.assertEqual(len(cw.plan_run(works, [], "D", 3, 2)), 3)          # cap limits one run


class FlowTest(SandboxCase):
    def test_no_key_skips(self) -> None:
        self.assertEqual(cw.main([]), 0)
        self.assertEqual(self.total(), self.base)

    def test_morning_evening_then_cap(self) -> None:
        with mock.patch.dict(os.environ, KEY), mock.patch.object(cw, "call_llm", return_value=GOOD):
            cw.main([])  # morning: one chapter for every work
            self.assertEqual(self.total(), self.base + self.n_works)
            cw.main([])  # evening: fill up to the site cap of 20
            self.assertEqual(len(self.published()), 20)
            cw.main([])  # cap reached: nothing more
            self.assertEqual(len(self.published()), 20)
        per_work = {}
        for e in self.published():
            per_work[e["work"]] = per_work.get(e["work"], 0) + 1
        self.assertTrue(all(1 <= n <= 2 for n in per_work.values()))
        self.assertEqual(len(per_work), self.n_works)

    def test_anthology_prompt_enforces_fresh_standalone_story(self) -> None:
        works = {w["name"]: w for w in cw.load_works()}
        self.assertIn("W-014_chunshuiji", works)
        w14 = works["W-014_chunshuiji"]
        sys_p, usr_p = cw.build_prompts(w14, 4, "上一篇结尾")
        self.assertIn("晚舟", sys_p)
        self.assertIn("全新独立短篇小说", usr_p)
        self.assertIn("绝不沿用前篇人物", usr_p)

        self.assertIn("W-015_zhehenji", works)
        w15 = works["W-015_zhehenji"]
        sys_p15, usr_p15 = cw.build_prompts(w15, 4, "上一篇结尾")
        self.assertIn("怀砚", sys_p15)
        self.assertIn("往事旧闻与历史见闻独立短篇小说集《折痕集》", usr_p15)
        self.assertIn("四大旧事维度", usr_p15)
        self.assertIn("绝不沿用前篇人物", usr_p15)

        self.assertIn("W-017_qiyun-night-rules", works)
        w17 = works["W-017_qiyun-night-rules"]
        sys_p17, usr_p17 = cw.build_prompts(w17, 4, "上一章结尾")
        self.assertIn("青灯客", sys_p17)
        self.assertIn("请继续创作长篇连载《栖云镇守夜规条》第四章", usr_p17)
        self.assertIn("陆知行", usr_p17)
        self.assertIn("沈青禾", usr_p17)

    def test_per_work_max_two(self) -> None:
        with mock.patch.dict(os.environ, {**KEY, "LLM_DAILY_LIMIT": "99"}), \
             mock.patch.object(cw, "call_llm", return_value=GOOD):
            for _ in range(4):
                cw.main([])
        self.assertEqual(len(self.published()), self.n_works * 2)

    def test_blocked_then_retry_publishes(self) -> None:
        with mock.patch.dict(os.environ, {**KEY, "LLM_DAILY_LIMIT": "1"}), \
             mock.patch.object(cw, "call_llm", side_effect=[SHORT, GOOD]):
            cw.main([])
        log = cw.load_log()
        self.assertEqual([e["result"] for e in log], ["published", "blocked"])
        self.assertEqual(log[0]["attempt"], 2)

    def test_blocked_draft_not_written(self) -> None:
        with mock.patch.dict(os.environ, {**KEY, "LLM_DAILY_LIMIT": "1"}), \
             mock.patch.object(cw, "call_llm", return_value=SHORT) as llm:
            cw.main([])
        self.assertEqual(self.total(), self.base)
        self.assertEqual(llm.call_count, 2)  # default 2 attempts
        work = cw.load_log()[0]["work"]
        master = json.loads((self.tmp / "works" / work / "meta.json").read_text(encoding="utf-8"))["master_id"]
        self.assertIn("云端生成被拦截", (self.tmp / "masters" / master / "SHAME_LOG.md").read_text(encoding="utf-8"))

    def test_one_work_error_does_not_stop_others(self) -> None:
        def llm(prompt, *a, **k):
            if "半瓶止咳糖浆" in prompt:
                raise OSError("boom")
            return GOOD
        with mock.patch.dict(os.environ, KEY), mock.patch.object(cw, "call_llm", side_effect=llm):
            self.assertEqual(cw.main([]), 0)
        self.assertEqual(self.total(), self.base + self.n_works - 1)

    def test_dry_run_writes_nothing(self) -> None:
        with mock.patch.dict(os.environ, KEY), mock.patch.object(cw, "call_llm") as llm:
            cw.main(["--dry-run"])
        self.assertEqual(self.total(), self.base)
        llm.assert_not_called()


MAG = "W-009_jiejiao"
MAG_GOOD = "# 世相人间｜第七个路口\n\n" + "王师傅把三块钱的豆浆放在车筐里，等第七个路口的红灯。\n" * 45  # ~1100 CJK chars


class MagazineTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(REPO / "masters", self.tmp / "masters")
        (self.tmp / "works").mkdir()
        shutil.copytree(REPO / "works" / MAG, self.tmp / "works" / MAG)
        for p in (self.tmp / "works" / MAG / "chapters").glob("*.md"):
            if p.stem.isdigit() and int(p.stem) > 18:
                p.unlink()  # 固定以第2期编后记(18.md)为基准测试轮换，不受线上后续自动日更影响
        self.p_root = mock.patch.object(cw, "ROOT", self.tmp)
        self.p_root.start()
        self.p_env = mock.patch.dict(os.environ, {**CLEAN_ENV, **KEY})
        self.p_env.start()
        self.dir = self.tmp / "works" / MAG

    def tearDown(self) -> None:
        self.p_env.stop()
        self.p_root.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def chapters(self) -> list:
        return sorted((self.dir / "chapters").glob("*.md"))

    def test_first_issue_present_and_master_registered(self) -> None:
        self.assertGreaterEqual(len(self.chapters()), 9)
        self.assertIn("digest-editor", __import__("bookhouse_cli").MASTERS_SPEC)
        self.assertEqual(json.loads((self.dir / "meta.json").read_text(encoding="utf-8"))["master_id"], "digest-editor")

    def test_rotation_restarts_after_editorial_note(self) -> None:
        col = cw.magazine_column(self.dir, self.chapters())  # last piece is 编后记 -> first column
        self.assertEqual(col["name"], "世相人间")
        self.assertLess(col["min"], 1100)
        self.assertGreater(col["max"], 2000)

    def test_rotation_follows_last_column(self) -> None:
        (self.dir / "chapters" / "19.md").write_text("# 人间博物｜x\n\n正文", encoding="utf-8")
        self.assertEqual(cw.magazine_column(self.dir, self.chapters())["name"], "破壁札记")
        (self.dir / "chapters" / "20.md").write_text("# 荒诞一幕｜x\n\n正文", encoding="utf-8")
        self.assertEqual(cw.magazine_column(self.dir, self.chapters())["name"], "世相人间")  # wraps around

    def test_not_a_magazine(self) -> None:
        self.assertIsNone(cw.magazine_column(REPO / "works" / "W-001_beipo-lights", []))

    def test_magazine_prompt_and_publish(self) -> None:
        seen = {}

        def llm(prompt, system_prompt, *a, **k):
            seen["prompt"], seen["system"] = prompt, system_prompt
            return MAG_GOOD
        with mock.patch.object(cw, "call_llm", side_effect=llm):
            cw.main([])
        self.assertIn("「世相人间」栏目", seen["prompt"])
        self.assertIn("市声斋主", seen["system"])
        self.assertTrue((self.dir / "chapters" / "19.md").exists())
        self.assertEqual(cw.load_log()[0]["result"], "published")

    def test_magazine_too_long_blocked(self) -> None:
        with mock.patch.object(cw, "call_llm", return_value=GOOD):  # ~2900 chars > 世相人间 cap
            cw.main([])
        self.assertFalse((self.dir / "chapters" / "19.md").exists())
        self.assertIn("字数", cw.load_log()[0]["reason"])


FALLBACK_ENV = {"LLM_API_KEY": "primary-key", "LLM_BASE_URL": "https://primary.example", "LLM_MODEL": "m-primary",
                "LLM_FALLBACK_API_KEY": "backup-key", "LLM_FALLBACK_BASE_URL": "https://backup.example",
                "LLM_FALLBACK_MODEL": "m-backup", "LLM_DAILY_LIMIT": "1"}


def fake_llm(primary_ok: bool, backup_ok: bool):
    def _call(prompt, system_prompt, base_url, api_key, model):
        ok = primary_ok if "primary" in base_url else backup_ok
        if not ok:
            raise OSError(f"{model} down")
        return GOOD
    return _call


class FallbackTest(SandboxCase):
    def test_fallback_used_when_primary_fails(self) -> None:
        with mock.patch.dict(os.environ, FALLBACK_ENV), \
             mock.patch.object(cw, "call_llm", side_effect=fake_llm(False, True)):
            cw.main([])
        self.assertEqual(self.total(), self.base + 1)
        self.assertEqual(cw.load_log()[0]["model"], "m-backup")

    def test_primary_preferred(self) -> None:
        with mock.patch.dict(os.environ, FALLBACK_ENV), \
             mock.patch.object(cw, "call_llm", side_effect=fake_llm(True, True)) as llm:
            cw.main([])
        self.assertEqual(cw.load_log()[0]["model"], "m-primary")
        self.assertEqual(llm.call_count, 1)

    def test_both_fail_no_chapter(self) -> None:
        with mock.patch.dict(os.environ, FALLBACK_ENV), \
             mock.patch.object(cw, "call_llm", side_effect=fake_llm(False, False)):
            self.assertEqual(cw.main([]), 0)
        self.assertEqual(self.total(), self.base)

    def test_fallback_only(self) -> None:
        env = {k: v for k, v in FALLBACK_ENV.items() if k.startswith("LLM_FALLBACK")}
        with mock.patch.dict(os.environ, env):
            providers = cw.build_providers()
        self.assertEqual([p["label"] for p in providers], ["fallback"])

    def test_error_message_hides_keys(self) -> None:
        with mock.patch.object(cw, "call_llm", side_effect=fake_llm(False, False)):
            with mock.patch.dict(os.environ, FALLBACK_ENV):
                providers = cw.build_providers()
            with self.assertRaises(RuntimeError) as ctx:
                cw.generate("p", "s", providers)
        self.assertNotIn("primary-key", str(ctx.exception))
        self.assertNotIn("backup-key", str(ctx.exception))


class CheckTest(SandboxCase):
    def test_check_ok_and_fail_write_nothing(self) -> None:
        with mock.patch.dict(os.environ, FALLBACK_ENV), \
             mock.patch.object(cw, "call_llm", side_effect=fake_llm(True, False)):
            self.assertEqual(cw.main(["--check", "primary"]), 0)
            self.assertEqual(cw.main(["--check", "fallback"]), 1)
        self.assertEqual(self.total(), self.base)
        self.assertEqual(cw.load_log(), [])

    def test_check_not_configured(self) -> None:
        self.assertEqual(cw.main(["--check", "fallback"]), 1)


if __name__ == "__main__":
    unittest.main()
