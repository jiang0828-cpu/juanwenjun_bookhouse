"""Tests for Senior Literary Connoisseur「枕书」(literary_critic.py & cloud_auto_write.py integration)."""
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
import literary_critic as lc  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
DRAFT_RAW = (
    "# 第四章 滚水胡椒汤\n\n"
    + "陆知行端起粗瓷碗喝了一口滚烫的白胡椒猪肚汤，摸了摸怀里装着一八九年半张木排船票的蜡封竹筒。\n" * 70
    + "\n这就是人生的真谛。\n"
)
DRAFT_RIGHTED = (
    "# 第四章 滚水胡椒汤\n\n"
    + "陆知行端起粗瓷碗喝了一口滚烫的白胡椒猪肚汤，指腹隔着棉布按了按怀里那只装着半张木排船票的蜡封竹筒。\n" * 70
    + "\n门缝外头的石板路上，方德海的皮鞋声停在了第三块排门板前。\n"
)


class LiteraryConnoisseurTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(REPO / "masters", self.tmp / "masters")
        (self.tmp / "works").mkdir()
        shutil.copytree(REPO / "works" / "W-017_qiyun-night-rules", self.tmp / "works" / "W-017_qiyun-night-rules")
        shutil.copy(REPO / "platform_weights.json", self.tmp / "platform_weights.json")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_zhenshu_master_registered_and_active_works_have_critic_notes(self) -> None:
        specs = cli.load_masters_spec()
        self.assertIn("literary-connoisseur", specs)
        self.assertEqual(specs["literary-connoisseur"]["pen_name"], "枕书")
        for wid in ("W-017_qiyun-night-rules", "W-016_dusk-crosses-river", "W-015_zhehenji",
                    "W-014_chunshuiji", "W-012_zhuangzi-night-talks", "W-003_cough-syrup", "W-001_beipo-lights"):
            notes_p = REPO / "works" / wid / "CRITIC_NOTES.md"
            self.assertTrue(notes_p.is_file(), f"Missing CRITIC_NOTES.md in {wid}")
            txt = notes_p.read_text(encoding="utf-8")
            self.assertIn("枕书", txt)
            self.assertEqual(cli.scan_text(txt)["tells_per_1k"], 0.0)

    def test_prewrite_prompt_injects_zhenshu_guidance(self) -> None:
        wdir = self.tmp / "works" / "W-017_qiyun-night-rules"
        meta = json.loads((wdir / "meta.json").read_text(encoding="utf-8"))
        work = {"dir": wdir, "name": wdir.name, "meta": meta, "min_chars": 2600, "max_chars": 5600, "target": "3000–3800"}
        with mock.patch.object(cw, "ROOT", self.tmp):
            _sys_p, usr_p = cw.build_prompts(work, 4, "上一章结尾")
        self.assertIn("驻馆资深文学鉴赏家「枕书」创作前扶正嘱托", usr_p)
        self.assertIn("胡椒", usr_p)

    def test_framework_appraisal_writes_notes_and_log(self) -> None:
        wdir = self.tmp / "works" / "W-017_qiyun-night-rules"
        (wdir / "CRITIC_NOTES.md").unlink(missing_ok=True)
        entry = lc.appraise_framework(wdir, providers=None, write_notes=True, root=self.tmp)
        self.assertEqual(entry["critic"], "枕书")
        self.assertEqual(entry["mode"], "framework_precheck")
        self.assertTrue((wdir / "CRITIC_NOTES.md").is_file())
        logs = lc.load_critic_log(self.tmp)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["work_id"], "W-017")

    def test_chapter_craft_diagnosis_catches_soft_preachy_and_forbidden_years(self) -> None:
        wdir = self.tmp / "works" / "W-017_qiyun-night-rules"
        meta = json.loads((wdir / "meta.json").read_text(encoding="utf-8"))
        work = {"dir": wdir, "name": wdir.name, "meta": meta}
        diag = lc.diagnose_chapter_craft(work, 4, DRAFT_RAW + "\n2025年秋。\n")
        self.assertTrue(diag["needs_righting"])
        joined = " | ".join(diag["issues"])
        self.assertIn("篇末出现点题说教", joined)
        self.assertIn("2025年", joined)

    def test_in_process_chapter_righting_during_cloud_auto_write(self) -> None:
        critic_reply = (
            "VERDICT: RIGHTED\n"
            "PRAISE: 白胡椒猪肚汤的热气与怀中蜡封竹筒触感呼应自然。\n"
            "ADVICE: 原稿末句跳出人物说教‘这就是人生的真谛’，已顺着青灯客冷峻笔致扶正为门外方德海驻足听响的实景悬置。\n"
            "NEXT_FOCUS: 第五章回百工祠正殿验看水陆神像封条时注意核对生漆干燥天数。\n"
            "---MANUSCRIPT---\n"
            f"{DRAFT_RIGHTED}"
        )
        calls = []

        def fake_call(prompt, system_prompt, *a, **k):
            calls.append((system_prompt, prompt))
            if "创作中实时品鉴与当场扶正" in system_prompt:
                return critic_reply
            return DRAFT_RAW

        env = {"LLM_API_KEY": "k", "LLM_DAILY_LIMIT": "1", "LLM_CRITIC_REVIEW": "1"}
        with mock.patch.object(cw, "ROOT", self.tmp), \
             mock.patch.dict(os.environ, env, clear=False), \
             mock.patch.object(cw, "call_llm", side_effect=fake_call):
            self.assertEqual(cw.main([]), 0)
            wlog = cw.load_log()

        ch04 = self.tmp / "works" / "W-017_qiyun-night-rules" / "chapters" / "04.md"
        self.assertTrue(ch04.is_file())
        saved = ch04.read_text(encoding="utf-8")
        self.assertNotIn("这就是人生的真谛", saved)
        self.assertIn("第三块排门板前", saved)

        self.assertEqual(wlog[0]["result"], "published")
        self.assertEqual(wlog[0]["critic"], "创作中当场扶正")

        clog = lc.load_critic_log(self.tmp)
        self.assertEqual(clog[0]["action"], "创作中当场扶正")
        notes = (self.tmp / "works" / "W-017_qiyun-night-rules" / "CRITIC_NOTES.md").read_text(encoding="utf-8")
        self.assertIn("第五章回百工祠正殿验看水陆神像封条", notes)

    def test_bad_righting_safely_falls_back_to_valid_original(self) -> None:
        bad_critic_reply = (
            "VERDICT: RIGHTED\n"
            "PRAISE: 好。\n"
            "ADVICE: 删短了。\n"
            "NEXT_FOCUS: 继续。\n"
            "---MANUSCRIPT---\n"
            "# 第四章 太短草稿\n\n只有十几个字。"
        )
        wdir = self.tmp / "works" / "W-017_qiyun-night-rules"
        meta = json.loads((wdir / "meta.json").read_text(encoding="utf-8"))
        work = {"dir": wdir, "name": wdir.name, "meta": meta}
        final_text, entry = lc.review_and_right_chapter(
            work, 4, DRAFT_RIGHTED, "上章尾", [{"label": "p", "api_key": "k", "base_url": "u", "model": "m"}],
            lambda u, s, p: (bad_critic_reply, "m"), cw.validate_draft, 2600, 5600, [], root=self.tmp,
        )
        self.assertEqual(final_text, DRAFT_RIGHTED)
        self.assertEqual(entry["action"], "审读批注（保留原稿）")


if __name__ == "__main__":
    unittest.main()
