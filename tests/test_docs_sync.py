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

    def test_auto_detects_sentence_and_summary_edits_without_manual_note(self):
        import argparse
        import json
        import shutil
        import tempfile
        from unittest import mock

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
                # 1. Baseline sync creates .doc_sync_state.json & fills AUTO_CATALOG
                cli.cmd_sync_docs(argparse.Namespace(note=""))
                self.assertTrue((tmp / ".doc_sync_state.json").exists())
                hb1 = (tmp / "PROJECT_HANDBOOK.md").read_text(encoding="utf-8")
                self.assertIn("《世间觉：重走两千五百年的思想之路》", hb1)

                # 2. Simulate user manually editing sentences in a chapter & summary in meta.json
                ch1 = tmp / "works" / "W-011_awakening-in-the-world" / "chapters" / "01.md"
                ch1.write_text(ch1.read_text(encoding="utf-8") + "\n加一句深夜自省的话。\n", encoding="utf-8")
                meta_p = tmp / "works" / "W-011_awakening-in-the-world" / "meta.json"
                meta = json.loads(meta_p.read_text(encoding="utf-8"))
                meta["summary"] = "修改后更简净的一句按语。"
                meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

                # 3. Run sync-docs with NO manual --note -> must auto-detect and log both edits!
                with mock.patch.object(cli, "now_str", return_value="2026-12-11 12:00"):
                    cli.cmd_sync_docs(argparse.Namespace(note=""))
                hb2 = (tmp / "PROJECT_HANDBOOK.md").read_text(encoding="utf-8")
                self.assertIn("自动同步语句与内容变更：", hb2)
                self.assertIn("精修《世间觉：重走两千五百年的思想之路》藏书按语", hb2)
                self.assertIn("语句修订：《世间觉：重走两千五百年的思想之路》", hb2)

                # 4. Subsequent run with no further edits is strictly idempotent
                with mock.patch.object(cli, "now_str", return_value="2026-12-11 13:00"):
                    cli.cmd_sync_docs(argparse.Namespace(note=""))
                self.assertEqual(hb2, (tmp / "PROJECT_HANDBOOK.md").read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
