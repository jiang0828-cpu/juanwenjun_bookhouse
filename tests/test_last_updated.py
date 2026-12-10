"""作品按最近更新排序：更新时间取自云端续写记录，不用文件修改时间。"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import bookhouse_cli as cli  # noqa: E402

LOG = [
    {"date": "2026-12-10", "time": "11:14", "work": "W-001_beipo", "result": "published"},
    {"date": "2026-12-10", "time": "20:05", "work": "W-001_beipo", "result": "blocked"},
    {"date": "2026-12-09", "time": "20:02", "work": "W-002_boat", "result": "published"},
    "坏记录",
]


class LastUpdatedTest(unittest.TestCase):
    def test_uses_latest_published_entry(self):
        works = cli.set_last_updated([{"id": "W-001", "published_at": "2026-12-01"},
                                      {"id": "W-002", "published_at": "2026-12-04"}], LOG)
        self.assertEqual(works[0]["last_updated"], "2026-12-10 11:14")  # blocked 记录不算
        self.assertEqual(works[1]["last_updated"], "2026-12-09 20:02")

    def test_falls_back_to_manual_then_published_date(self):
        works = cli.set_last_updated([{"id": "W-009", "published_at": "2026-12-10", "updated_at": "2026-12-10 12:20"},
                                      {"id": "W-010", "published_at": "2026-12-08"}], [])
        self.assertEqual(works[0]["last_updated"], "2026-12-10 12:20")
        self.assertEqual(works[1]["last_updated"], "2026-12-08 00:00")

    def test_bad_log_is_ignored(self):
        works = cli.set_last_updated([{"id": "W-001"}], None)
        self.assertEqual(works[0]["last_updated"], "")

    def test_build_data_has_last_updated_and_default_sort(self):
        data = cli.load_all_data()
        self.assertTrue(all(w.get("last_updated") for w in data["works"]))
        html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
        self.assertIn('let sortBy = "updated";', html)
        self.assertIn('<option value="updated">按最近更新</option>', html)


class PromptRuleTest(unittest.TestCase):
    def test_cn_num(self):
        import cloud_auto_write as cw
        self.assertEqual([cw.cn_num(n) for n in (1, 7, 10, 12, 20, 25)], ["一", "七", "十", "十二", "二十", "二十五"])
        self.assertEqual(cw.cn_num(100), "100")

    def test_serial_prompt_uses_story_bible_and_cn_heading(self):
        import cloud_auto_write as cw
        work = {"meta": {"title": "测试", "genre": "小说连载", "master_id": "luyao-fiction",
                         "story_bible": "母亲健在"}, "target": "2500-5000", "dir": ROOT}
        system, user = cw.build_prompts(work, 7, "上一章结尾")
        self.assertIn("# 第七章", user)
        self.assertIn("母亲健在", user)
        self.assertIn("2024、2025、2026 这三年太近，一概不碰", system)


if __name__ == "__main__":
    unittest.main()
