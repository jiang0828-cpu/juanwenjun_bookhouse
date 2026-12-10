"""Tests for 书屋管理 curation: ordering, featured, listing, badges, public build and auto-writer filtering."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bookhouse_cli as cli  # noqa: E402
import cloud_auto_write as cw  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def works(*ids):
    return [{"id": i, "title": i} for i in ids]


class ApplyCurationTest(unittest.TestCase):
    def test_empty_curation_keeps_order_and_features_first(self) -> None:
        out = cli.apply_curation(works("A", "B", "C"), {"featured": "", "order": [], "works": {}})
        self.assertEqual([w["id"] for w in out], ["A", "B", "C"])
        self.assertTrue(out[0]["featured"])
        self.assertTrue(all(w["listed"] and w["auto_write"] for w in out))

    def test_order_featured_badge(self) -> None:
        cur = {"featured": "C", "order": ["C", "A"], "works": {"A": {"badge": "新书"}, "B": {"badge": "乱填"}}}
        out = cli.apply_curation(works("A", "B", "C"), cur)
        self.assertEqual([w["id"] for w in out], ["C", "A", "B"])  # unnamed B goes last
        self.assertTrue(next(w for w in out if w["id"] == "C")["featured"])
        self.assertEqual(next(w for w in out if w["id"] == "A")["badge"], "新书")
        self.assertEqual(next(w for w in out if w["id"] == "B")["badge"], "")  # invalid badge dropped

    def test_unlisted_featured_falls_back(self) -> None:
        cur = {"featured": "A", "order": [], "works": {"A": {"listed": False}}}
        out = cli.apply_curation(works("A", "B"), cur)
        self.assertFalse(out[0]["listed"])
        self.assertEqual([w["id"] for w in out if w["featured"]], ["B"])

    def test_multiple_featured_capped_at_three_in_display_order(self) -> None:
        cur = {"featured": ["D", "B", "A", "C"], "order": ["A", "B", "C", "D"], "works": {}}
        out = cli.apply_curation(works("A", "B", "C", "D"), cur)
        feat = sorted((w for w in out if w["featured"]), key=lambda w: w["featured_rank"])
        self.assertEqual([w["id"] for w in feat], ["A", "B", "C"])  # 最多 3 部，按陈列顺序
        self.assertEqual([w["featured_rank"] for w in feat], [1, 2, 3])
        self.assertFalse(next(w for w in out if w["id"] == "D")["featured"])

    def test_two_featured_skip_unlisted(self) -> None:
        cur = {"featured": ["A", "B", "C"], "order": [], "works": {"B": {"listed": False}}}
        out = cli.apply_curation(works("A", "B", "C"), cur)
        self.assertEqual([w["id"] for w in out if w["featured"]], ["A", "C"])

    def test_bad_file_gives_empty_curation(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "c.json").write_text("{not json", encoding="utf-8")
            self.assertEqual(cli.load_curation(tmp / "c.json"), {"featured": [], "order": [], "works": {}, "shelves": []})
            self.assertEqual(cli.load_curation(tmp / "missing.json")["works"], {})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_genre_collection_override(self) -> None:
        ws = [{"id": "A", "genre": "社会学", "collection": "田野切片"}, {"id": "B", "genre": "散文随笔", "collection": "灯下随笔"}]
        cur = {"works": {"A": {"genre": "科普", "collection": "生活科学"}, "B": {"genre": "  ", "collection": ""}}}
        out = {w["id"]: w for w in cli.apply_curation(ws, cur)}
        self.assertEqual((out["A"]["genre"], out["A"]["collection"]), ("科普", "生活科学"))
        self.assertEqual((out["B"]["genre"], out["B"]["collection"]), ("散文随笔", ""))  # blank genre ignored

    def test_shelves_cleaned(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "c.json").write_text(json.dumps({"shelves": [
                {"name": " 科普 ", "collections": ["生活科学", "", 3]}, {"name": ""}, "bad"]}, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(cli.load_curation(tmp / "c.json")["shelves"], [{"name": "科普", "collections": ["生活科学"]}])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_bom_file_accepted(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "c.json").write_text('{"featured": "A"}', encoding="utf-8-sig")
            self.assertEqual(cli.load_curation(tmp / "c.json")["featured"], ["A"])  # 旧版字符串转为列表
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_repo_curation_valid(self) -> None:
        cur = cli.load_curation(REPO / "curation.json")
        self.assertGreaterEqual(len(cur["shelves"]), 1)
        names = {s["name"] for s in cur["shelves"]}
        for w in cli.load_all_data()["works"]:
            if w.get("listed", True):  # 上架作品的分类必须已登记，下架作品不复活已删除的分类
                self.assertIn(w["genre"], names, w["id"])
        self.assertTrue(cur["featured"])

    def test_public_data_drops_unlisted_and_logs(self) -> None:
        data = {"masters": [], "works": [{"id": "A", "listed": True}, {"id": "B", "listed": False}],
                "write_log": [{"x": 1}], "curation": {"featured": "A"}}
        out = cli.public_data(data)
        self.assertEqual([w["id"] for w in out["works"]], ["A"])
        self.assertEqual(out["write_log"], [])
        self.assertEqual(out["curation"], {})


class AutoWriterRespectsCurationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(REPO / "works", self.tmp / "works")
        self.p = mock.patch.object(cw, "ROOT", self.tmp)
        self.p.start()

    def tearDown(self) -> None:
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def names(self) -> set:
        return {w["meta"]["id"] for w in cw.load_works()}

    def test_unlisted_and_paused_skipped(self) -> None:
        before = self.names()
        (self.tmp / "curation.json").write_text(json.dumps({"works": {
            "W-002": {"listed": False}, "W-003": {"auto_write": False}, "W-004": {"listed": True}}}), encoding="utf-8")
        after = self.names()
        self.assertEqual(before - after, {"W-002", "W-003"})

    def test_no_curation_file_writes_all(self) -> None:
        self.assertGreaterEqual(len(self.names()), 8)


class TemplateTest(unittest.TestCase):
    def test_manage_tab_between_masters_and_docs(self) -> None:
        html = (REPO / "public" / "index.html").read_text(encoding="utf-8")
        i_m, i_g, i_d = html.index('data-view="masters"'), html.index('data-view="manage"'), html.index('data-view="docs"')
        self.assertTrue(i_m < i_g < i_d)
        self.assertIn('id="view-manage"', html)


if __name__ == "__main__":
    unittest.main()
