import json
import unittest
from pathlib import Path

import bookhouse_cli as cli
import literary_critic as lc
import publishing_guard as pg


class RussianEpicSupportTest(unittest.TestCase):
    def test_count_words_distinguishes_ru_and_zh(self) -> None:
        ru_sample = "Тимурбек опустил кетмень в арык Улуг-Арык и измерил воду."
        zh_sample = "铁木尔别克把克特曼沉入乌鲁格大渠，量出水位刻度。"
        self.assertEqual(cli.count_words(ru_sample, "ru"), 9)
        self.assertEqual(cli.count_words(zh_sample, "zh"), 22)

    def test_audit_draft_ru_rules_and_era_gate(self) -> None:
        meta = {"id": "W-028", "title": "Снег тает, русло глубже", "language": "ru", "genre": "小说连载"}
        ok_text = (
            "# Том I · Глава 01｜Весенний паводок Яксарта\n\n"
            + ("Весной 1875 года мираб Тимурбек вышел к шлюзу с латунной рейкой и кетменём. " * 25)
        )
        rep = pg.audit_draft(ok_text, meta=meta, min_chars=150, max_chars=500, scan_fn=cli.scan_text, strict=True)
        self.assertTrue(rep["ok"], rep)
        self.assertGreater(rep["scan"]["alpha_words"], 200)

        bad_era = ok_text + "\n\nВ 2026 году шлюз перестроили."
        rep_era = pg.audit_draft(bad_era, meta=meta, min_chars=150, max_chars=500, scan_fn=cli.scan_text, strict=True)
        self.assertFalse(rep_era["ok"])
        self.assertTrue(any("时代禁区" in e["message"] for e in rep_era["errors"]))

        bad_cliche = ok_text + "\n\nВот в чём заключается истинный смысл их дороги."
        rep_cliche = pg.audit_draft(bad_cliche, meta=meta, min_chars=150, max_chars=500, scan_fn=cli.scan_text, strict=True)
        self.assertFalse(rep_cliche["ok"])

    def test_w027_and_w028_both_present_and_clean(self) -> None:
        root = Path(__file__).resolve().parent.parent
        w27_meta = json.loads((root / "works" / "W-027_snowmelt-deep-canal" / "meta.json").read_text(encoding="utf-8"))
        w28_meta = json.loads((root / "works" / "W-028_snowmelt-deep-canal-ru" / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(w27_meta["id"], "W-027")
        self.assertEqual(w28_meta["id"], "W-028")
        self.assertEqual(w28_meta["language"], "ru")
        self.assertEqual(len(list((root / "works" / "W-027_snowmelt-deep-canal" / "chapters").glob("*.md"))), 150)
        self.assertEqual(len(list((root / "works" / "W-028_snowmelt-deep-canal-ru" / "chapters").glob("*.md"))), 150)
        diag = lc.diagnose_chapter_craft(
            {"meta": w28_meta},
            1,
            (root / "works" / "W-028_snowmelt-deep-canal-ru" / "chapters" / "01.md").read_text(encoding="utf-8"),
        )
        self.assertFalse(diag["needs_righting"], diag)


if __name__ == "__main__":
    unittest.main()
