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
CLEAN_ENV = {k: "" for k in ("LLM_API_KEY", "LLM_DAILY_LIMIT", "LLM_MIN_CHARS", "LLM_MAX_CHARS", "SENSITIVE_WORDS")}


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
        self.assertEqual(self.chapters(), 4)

    def test_publish_then_daily_limit(self) -> None:
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "test-key"}), \
             mock.patch.object(cw, "call_llm", return_value=GOOD) as llm:
            self.assertEqual(cw.main([]), 0)
            self.assertEqual(self.chapters(), 5)
            self.assertEqual(cw.load_log()[0]["result"], "published")
            cw.main([])  # second run same day: limit 1 reached
            self.assertEqual(self.chapters(), 5)
            self.assertEqual(llm.call_count, 1)

    def test_blocked_draft_not_written(self) -> None:
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "test-key"}), \
             mock.patch.object(cw, "call_llm", return_value="# 第五章\n\n太短。"):
            cw.main([])
        self.assertEqual(self.chapters(), 4)
        self.assertEqual(cw.load_log()[0]["result"], "blocked")
        self.assertIn("云端生成被拦截", (self.tmp / "masters" / "luyao-fiction" / "SHAME_LOG.md").read_text(encoding="utf-8"))

    def test_api_error_does_not_raise(self) -> None:
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "test-key"}), \
             mock.patch.object(cw, "call_llm", side_effect=OSError("network down")):
            self.assertEqual(cw.main([]), 0)
        self.assertEqual(self.chapters(), 4)


if __name__ == "__main__":
    unittest.main()
