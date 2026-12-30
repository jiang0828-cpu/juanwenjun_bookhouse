import json
import unittest
from pathlib import Path

import bookhouse_cli as cli


class FastBootChunkingTest(unittest.TestCase):
    def test_split_chapters_removes_inline_content_and_builds_chunks(self) -> None:
        sample_works = [
            {
                "id": "W-999",
                "title": "测试书",
                "chapters": [
                    {"id": f"{i:02d}", "title": f"第{i}章", "words": 5000, "updated": "2026-12-27", "content": f"正文内容-{i}" * 100}
                    for i in range(1, 26)
                ],
            }
        ]
        slim_works, chunks = cli._split_chapters_to_chunks(sample_works, chunk_size=20)
        self.assertEqual(len(slim_works[0]["chapters"]), 25)
        self.assertNotIn("content", slim_works[0]["chapters"][0])
        self.assertEqual(slim_works[0]["chapters"][0]["chunk"], "chapters/W-999/c0.json")
        self.assertEqual(slim_works[0]["chapters"][20]["chunk"], "chapters/W-999/c1.json")
        self.assertIn("chapters/W-999/c0.json", chunks)
        self.assertIn("chapters/W-999/c1.json", chunks)
        c0 = json.loads(chunks["chapters/W-999/c0.json"])
        c1 = json.loads(chunks["chapters/W-999/c1.json"])
        self.assertEqual(len(c0["contents"]), 20)
        self.assertEqual(len(c1["contents"]), 5)
        self.assertTrue(c1["contents"]["25"].startswith("正文内容-25"))

    def test_dist_index_stays_lightweight_after_build(self) -> None:
        root = Path(__file__).resolve().parent.parent
        dist_html = root / "dist" / "index.html"
        dist_data = root / "dist" / "data.json"
        if not dist_html.exists():
            self.skipTest("dist/index.html not built yet")
        self.assertLess(dist_html.stat().st_size, 500_000, "dist/index.html must stay under 500 KB for fast mobile boot")
        self.assertLess(dist_data.stat().st_size, 450_000, "dist/data.json manifest must stay under 450 KB")
        data = json.loads(dist_data.read_text(encoding="utf-8"))
        w31 = next(w for w in data["works"] if w["id"] == "W-031")
        self.assertNotIn("content", w31["chapters"][0])
        chunk_path = root / "dist" / w31["chapters"][0]["chunk"]
        self.assertTrue(chunk_path.exists())
        chunk_payload = json.loads(chunk_path.read_text(encoding="utf-8"))
        self.assertIn("01", chunk_payload["contents"])

    def test_frontend_uses_versioned_chunk_fetches(self) -> None:
        root = Path(__file__).resolve().parent.parent
        html = (root / "public" / "index.html").read_text(encoding="utf-8")
        self.assertIn("withVersionQuery(", html)
        self.assertIn('cache: "reload"', html)
        self.assertIn("w.cover_hash", html)


if __name__ == "__main__":
    unittest.main()
