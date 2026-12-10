"""Tests for cloud_auto_write.py: validation, daily limit, error handling (no real API calls)."""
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
GOOD = "# 第五章 冷库的账\n\n" + "周明远把三百块钱塞进信封，骑车去了冷库。\n" * 160
CLEAN_ENV = {k: "" for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_FALLBACK_API_KEY", "LLM_FALLBACK_BASE_URL",
                              "LLM_FALLBACK_MODEL", "LLM_DAILY_LIMIT", "LLM_MIN_CHARS", "LLM_MAX_CHARS", "SENSITIVE_WORDS")}


class SandboxCase(unittest.TestCase):
    """Run against a temp copy of the master + book so the real repo is never touched."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(REPO / "masters" / "luyao-fiction", self.tmp / "masters" / "luyao-fiction")
        self.book = self.tmp / "works" / "W-001_beipo-lights"
        shutil.copytree(REPO / "works" / "W-001_beipo-lights", self.book)
        self.p_root = mock.patch.object(cw, "ROOT", self.tmp)
        self.p_root.start()
        self.p_env = mock.patch.dict(os.environ, CLEAN_ENV)
        self.p_env.start()
        self.base = self.chapters()

    def tearDown(self) -> None:
        self.p_env.stop()
        self.p_root.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def chapters(self) -> int:
        return len(list((self.book / "chapters").glob("*.md")))


class ValidateTest(unittest.TestCase):
    def test_good_draft_passes(self) -> None:
        ok, reason, _ = cw.validate_draft(GOOD, 2500, 5000, [])
        self.assertTrue(ok, reason)

    def test_too_short_blocked(self) -> None:
        ok, reason, _ = cw.validate_draft("# 第五章\n\n太短了。", 2500, 5000, [])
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


class FlowTest(SandboxCase):
    def test_no_key_skips(self) -> None:
        self.assertEqual(cw.main([]), 0)
        self.assertEqual(self.chapters(), self.base)

    def test_publish_then_daily_limit(self) -> None:
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "test-key", "LLM_DAILY_LIMIT": "1"}), \
             mock.patch.object(cw, "call_llm", return_value=GOOD) as llm:
            self.assertEqual(cw.main([]), 0)
            self.assertEqual(self.chapters(), self.base + 1)
            self.assertEqual(cw.load_log()[0]["result"], "published")
            cw.main([])  # second run same day: limit 1 reached
            self.assertEqual(self.chapters(), self.base + 1)
            self.assertEqual(llm.call_count, 1)

    def test_default_daily_cap_is_five(self) -> None:
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "test-key"}), \
             mock.patch.object(cw, "call_llm", return_value=GOOD) as llm:
            for _ in range(7):
                cw.main([])
        self.assertEqual(self.chapters(), self.base + 5)
        self.assertEqual(llm.call_count, 5)

    def test_one_chapter_per_run(self) -> None:
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "test-key"}), \
             mock.patch.object(cw, "call_llm", return_value=GOOD):
            cw.main([])
        self.assertEqual(self.chapters(), self.base + 1)

    def test_blocked_then_retry_publishes(self) -> None:
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "test-key"}), \
             mock.patch.object(cw, "call_llm", side_effect=["# 第五章\n\n太短。", GOOD]):
            cw.main([])
        self.assertEqual(self.chapters(), self.base + 1)
        log = cw.load_log()
        self.assertEqual([e["result"] for e in log], ["published", "blocked"])
        self.assertEqual(log[0]["attempt"], 2)

    def test_blocked_draft_not_written(self) -> None:
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "test-key"}), \
             mock.patch.object(cw, "call_llm", return_value="# 第五章\n\n太短。") as llm:
            cw.main([])
        self.assertEqual(self.chapters(), self.base)
        self.assertEqual(llm.call_count, 2)  # default 2 attempts
        self.assertEqual(cw.load_log()[0]["result"], "blocked")
        self.assertIn("云端生成被拦截", (self.tmp / "masters" / "luyao-fiction" / "SHAME_LOG.md").read_text(encoding="utf-8"))

    def test_api_error_does_not_raise(self) -> None:
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "test-key"}), \
             mock.patch.object(cw, "call_llm", side_effect=OSError("network down")):
            self.assertEqual(cw.main([]), 0)
        self.assertEqual(self.chapters(), self.base)


FALLBACK_ENV = {"LLM_API_KEY": "primary-key", "LLM_BASE_URL": "https://primary.example", "LLM_MODEL": "m-primary",
                "LLM_FALLBACK_API_KEY": "backup-key", "LLM_FALLBACK_BASE_URL": "https://backup.example",
                "LLM_FALLBACK_MODEL": "m-backup"}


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
        self.assertEqual(self.chapters(), self.base + 1)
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
        self.assertEqual(self.chapters(), self.base)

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
        self.assertEqual(self.chapters(), self.base)
        self.assertEqual(cw.load_log(), [])

    def test_check_not_configured(self) -> None:
        self.assertEqual(cw.main(["--check", "fallback"]), 1)


if __name__ == "__main__":
    unittest.main()
