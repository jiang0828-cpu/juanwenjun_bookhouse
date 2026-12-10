"""书屋手记同步：迭代时间线由 CHANGELOG 自动生成，手记页同时显示日志全文。"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import bookhouse_cli as cli  # noqa: E402

LOG = "# 日志\n\n### [v3.2 · 2026-12-10] 第二版｜带竖线\n- a\n\n### [v3.1 · 2026-12-09] 第一版\n- b\n"
HB = "# 手册\n\n<!-- TIMELINE_START -->\n旧内容\n<!-- TIMELINE_END -->\n\n尾部\n"


class TimelineTest(unittest.TestCase):
    def test_generates_rows_in_changelog_order(self):
        out = cli.sync_timeline(HB, LOG)
        self.assertNotIn("旧内容", out)
        self.assertLess(out.index("v3.2"), out.index("v3.1"))
        self.assertIn("| **v3.2** | 2026-12-10 | 第二版｜带竖线 |", out)
        self.assertTrue(out.endswith("尾部\n"))

    def test_idempotent(self):
        once = cli.sync_timeline(HB, LOG)
        self.assertEqual(once, cli.sync_timeline(once, LOG))

    def test_missing_markers_or_empty_log_leaves_handbook(self):
        self.assertEqual(cli.sync_timeline("# 无标记\n", LOG), "# 无标记\n")
        self.assertEqual(cli.sync_timeline(HB, "没有版本标题"), HB)

    def test_repo_handbook_in_sync_with_changelog(self):
        hb = (ROOT / "PROJECT_HANDBOOK.md").read_text(encoding="utf-8")
        log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("<!-- TIMELINE_START -->", hb)
        first = cli.CHANGELOG_HEAD.search(log)
        self.assertIsNotNone(first)
        self.assertIn(f"**{first.group(1)}**", cli.sync_timeline(hb, log))

    def test_notes_view_renders_changelog(self):
        html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
        start = html.index("function renderDocs()")
        self.assertIn("DATA.changelog", html[start:start + 600])


if __name__ == "__main__":
    unittest.main()
