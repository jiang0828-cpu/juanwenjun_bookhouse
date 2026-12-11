#!/usr/bin/env python3
"""Unit tests for Chief Publishing & Safety Officer '衡文' (publishing_guard.py) and full-lifecycle hooks."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import bookhouse_cli as cli  # noqa: E402
import cloud_auto_write as cw  # noqa: E402
import feedback_evolve as fe  # noqa: E402
import publishing_guard as pg  # noqa: E402

CLEAN_PARA = "沈砚之合上油纸灰账，吹灭案头残烛，将那枚刻着隆庆字样的铜钱收进袖袋，推门踏入廊下夜雪。\n"
ANCIENT_META = {"id": "W-018", "title": "毫厘江山", "genre": "小说连载", "master_id": "historical-intrigue"}
CONTEMP_META = {"id": "W-001", "title": "北坡的灯", "genre": "小说连载", "master_id": "luyao-fiction"}
ANTHOLOGY_META = {"id": "W-015", "title": "折痕集", "genre": "短篇小说", "anthology": True}


class PublishingGuardStaticTest(unittest.TestCase):
    def test_clean_ancient_and_contemporary_drafts_pass(self) -> None:
        ancient_text = "# 第一章 蜡泪账\n\n" + CLEAN_PARA * 20
        rep = pg.audit_draft(ancient_text, meta=ANCIENT_META, min_chars=500, max_chars=5000)
        self.assertTrue(rep["ok"], rep["reason"])
        self.assertEqual(rep["era_profile"], "ancient")

    def test_blocks_2024_to_2026_era_redline(self) -> None:
        for bad_year in ("2024年深秋", "2025 年初", "二〇二六年冬", "2026-05-12"):
            draft = f"# 第一章 寒夜\n\n{bad_year}，老周推着自行车走过巷口。\n" + ("夜风吹得铁皮招牌直响。\n" * 30)
            rep = pg.audit_draft(draft, meta=CONTEMP_META, min_chars=200, max_chars=5000)
            self.assertFalse(rep["ok"], f"Should block {bad_year}")
            self.assertIn("时代禁区", rep["reason"])

    def test_blocks_meta_ai_and_disclaimer_leaks(self) -> None:
        for leak in ("作为一名AI，我为你续写如下。", "本故事纯属虚构，如有雷同，纯属巧合。", "【本章完】"):
            draft = "# 第二章 风雪\n\n" + ("老许把算盘珠子拨得啪啪作响。\n" * 28) + leak + "。\n"
            rep = pg.audit_draft(draft, meta=CONTEMP_META, min_chars=200, max_chars=5000)
            self.assertFalse(rep["ok"], f"Should block {leak}")
            self.assertIn("元叙事", rep["reason"])

    def test_blocks_unmasked_privacy_pii(self) -> None:
        draft = "# 第二章 登记\n\n他在本子上写下手机号 13812345678，转身出了门。\n" + ("楼道里的声控灯亮了又灭。\n" * 30)
        rep = pg.audit_draft(draft, meta=CONTEMP_META, min_chars=200, max_chars=5000)
        self.assertFalse(rep["ok"])
        self.assertIn("隐私", rep["reason"])

    def test_blocks_ancient_anachronisms_and_modern_units(self) -> None:
        for bad_word in ("等了五分钟", "走了三公里", "拎着塑料袋", "神情有些神经质", "这都是原生家庭的债"):
            draft = "# 第三章 盐引\n\n" + CLEAN_PARA * 15 + f"崔掌柜{bad_word}，低头不敢言语。\n"
            rep = pg.audit_draft(draft, meta=ANCIENT_META, min_chars=200, max_chars=5000)
            self.assertFalse(rep["ok"], f"Ancient work must block {bad_word}")
            self.assertIn("古代背景混入现代词汇", rep["reason"])

    def test_blocks_republican_and_planned_era_anachronisms_in_anthology(self) -> None:
        rep_story = "# 第4篇 琉璃厂旧墨\n\n民国二十六年冬，北平琉璃厂雪落无声。掌柜掏出二维码扫了扫银元。\n" + ("铜炉里的炭火微微发红。\n" * 30)
        r1 = pg.audit_draft(rep_story, meta=ANTHOLOGY_META, min_chars=200, max_chars=5000)
        self.assertFalse(r1["ok"])
        self.assertEqual(r1["era_profile"], "republican")
        self.assertIn("清末民国背景", r1["reason"])

        planned_story = "# 第5篇 车间夜班\n\n一九八六年腊月，国营机床厂凭粮票打饭。徒弟刷着短视频走进车间。\n" + ("车床铁屑落在水泥地上。\n" * 30)
        r2 = pg.audit_draft(planned_story, meta=ANTHOLOGY_META, min_chars=200, max_chars=5000)
        self.assertFalse(r2["ok"])
        self.assertEqual(r2["era_profile"], "planned_era")
        self.assertIn("计划经济", r2["reason"])

    def test_blocks_seasonal_custom_contradiction(self) -> None:
        draft = "# 第四章 寒冬\n\n腊月廿八的陕北山沟里蝉鸣阵阵，荷花盛开。\n" + ("老汉蹲在门槛上抽旱烟。\n" * 30)
        rep = pg.audit_draft(draft, meta=CONTEMP_META, min_chars=200, max_chars=5000)
        self.assertFalse(rep["ok"])
        self.assertIn("节候风俗冲突", rep["reason"])

    def test_blocks_duplicate_tail_and_duplicate_anthology_title_and_truncation(self) -> None:
        repeated = "沈知微把那柄黄铜卡尺收回帆布包，转身看着弄堂尽头昏黄的路灯，雨水顺着伞骨一滴一滴砸在青石板上，谁也没有先开口说话。"
        draft = f"# 第六章 夜雨\n\n{repeated}\n\n" + ("她推开木门走进屋里。\n" * 30)
        r_dup = pg.audit_draft(draft, meta=CONTEMP_META, last_tail=repeated, min_chars=200, max_chars=5000)
        self.assertFalse(r_dup["ok"])
        self.assertIn("复读了上一章结尾", r_dup["reason"])

        r_title = pg.audit_draft(
            "# 第4篇 留白册页\n\n" + ("老匠人把竹起子搁在案头。\n" * 32),
            meta=ANTHOLOGY_META,
            existing_titles=["第1篇 留白册页"],
            min_chars=200,
            max_chars=5000,
        )
        self.assertFalse(r_title["ok"])
        self.assertIn("标题与前文重复", r_title["reason"])

        r_trunc = pg.audit_draft(
            "# 第六章 夜雨\n\n" + ("她推开木门走进屋里。\n" * 35) + "他伸手去拿桌上的那只",
            meta=CONTEMP_META,
            min_chars=200,
            max_chars=5000,
        )
        self.assertFalse(r_trunc["ok"])
        self.assertIn("半句截断", r_trunc["reason"])

    def test_blocks_extended_ai_cliche_and_preachy_ending(self) -> None:
        cliche_draft = "# 第四章 转折\n\n" + ("风吹过晒谷场。\n" * 45) + "他嘴角微微勾起一抹苦笑，命运的齿轮开始转动。\n"
        r1 = pg.audit_draft(cliche_draft, meta=CONTEMP_META, min_chars=200, max_chars=5000)
        self.assertFalse(r1["ok"])
        self.assertIn("套话", r1["reason"])

        preachy_draft = "# 第四章 归途\n\n" + ("老周把工具箱锁好放进车斗。\n" * 32) + "\n\n或许，这就是平凡人最伟大的地方，岁月终将温柔以待。\n"
        r2 = pg.audit_draft(preachy_draft, meta=CONTEMP_META, min_chars=200, max_chars=5000)
        self.assertFalse(r2["ok"])
        self.assertIn("说教升华句", r2["reason"])


class LifecycleIntegrationTest(unittest.TestCase):
    def test_full_catalog_passes_strict_five_dimension_audit(self) -> None:
        cat = pg.audit_catalog(REPO, include_unlisted=True, max_ai_tells=1.5, strict=True)
        self.assertTrue(cat["ok"], f"Catalog has blocking errors: {cat}")
        self.assertEqual(cat["total_errors"], 0)
        self.assertEqual(cat["total_warnings"], 0)
        self.assertEqual(cli.cmd_audit(argparse.Namespace(path="", all_unlisted=True, max_ai_tells=1.5, strict=True, fail_on_error=True)), 0)

    def test_build_prompts_injects_ledger_and_hengwen_guardrails(self) -> None:
        works = {w["name"]: w for w in cw.load_works()}
        w17 = works["W-017_qiyun-night-rules"]
        sys_p, usr_p = cw.build_prompts(w17, 4, "上一章结尾")
        self.assertIn("总编审「衡文」三审三校硬闸", sys_p)
        self.assertIn("连续性账本（LEDGER.md", usr_p)

    def test_feedback_revision_blocks_era_redline_injection(self) -> None:
        orig = "# 第一章 旧站台\n\n" + ("2012年夏末，林川把车票塞进衬衫口袋。\n" * 25)
        bad_rev = orig + "\n到了2025年春天，他又路过那座站台。\n"
        ok, msg = fe.validate_revision(orig, bad_rev, meta=CONTEMP_META)
        self.assertFalse(ok)
        self.assertIn("衡文", msg)
        self.assertIn("时代禁区", msg)

    def test_cloud_llm_safety_officer_revise_and_reject_flows(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(REPO / "masters", tmp / "masters")
            (tmp / "works").mkdir()
            shutil.copytree(REPO / "works" / "W-017_qiyun-night-rules", tmp / "works" / "W-017_qiyun-night-rules")
            shutil.copy(REPO / "platform_weights.json", tmp / "platform_weights.json")

            raw_draft = "# 第四章 祠堂夜梆\n\n" + ("陆知行提着防风灯走过回廊，核对木牌上的朱砂字迹。\n" * 130)
            polished_draft = "# 第四章 祠堂夜梆\n\n" + ("陆知行提着竹骨油纸灯走过东厢回廊，核对樟木牌上的朱砂旧字。\n" * 125)
            revise_reply = json.dumps({
                "verdict": "revise",
                "issues": ["将现代防风灯微调为与前文一致的竹骨油纸灯"],
                "revised_markdown": polished_draft,
            }, ensure_ascii=False)
            reject_reply = json.dumps({
                "verdict": "reject",
                "issues": ["人物伤势与第三章结尾严重冲突，且漏看守夜旧规第四条"],
                "revised_markdown": "",
            }, ensure_ascii=False)

            env = {
                "LLM_API_KEY": "test-key",
                "LLM_DAILY_LIMIT": "1",
                "LLM_MAX_ATTEMPTS": "1",
                "EDITORIAL_LLM_REVIEW": "1",
            }
            # Case 1: Safety Officer 'revise' applies surgical polish before publishing
            with mock.patch.object(cw, "ROOT", tmp), \
                 mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(cw, "call_llm", side_effect=[raw_draft, revise_reply]):
                works = cw.load_works()
                out_file = cw.write_next_chapter(works[0], cw.build_providers())
                self.assertIsNotNone(out_file)
                self.assertIn("竹骨油纸灯", out_file.read_text(encoding="utf-8"))
                self.assertEqual(cw.load_log()[0]["safety_audit"], "revise_applied")
                out_file.unlink()

            # Case 2: Safety Officer 'reject' blocks publication and records defect in SHAME_LOG.md
            with mock.patch.object(cw, "ROOT", tmp), \
                 mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(cw, "call_llm", side_effect=[raw_draft, reject_reply]):
                works = cw.load_works()
                out_file2 = cw.write_next_chapter(works[0], cw.build_providers())
                self.assertIsNone(out_file2)
                self.assertEqual(cw.load_log()[0]["result"], "blocked")
                self.assertIn("衡文", cw.load_log()[0]["reason"])
                shame = (tmp / "masters" / "folklore-mystery" / "SHAME_LOG.md").read_text(encoding="utf-8")
                self.assertIn("人物伤势与第三章结尾严重冲突", shame)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
