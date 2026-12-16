#!/usr/bin/env python3
"""Senior Literary Connoisseur & In-Process Righting Engine for Wenjun Bookhouse (枕书 · literary-connoisseur).

Two-stage editorial stewardship (standard library only):
1. Pre-Creation Framework Appraisal (框架预审与动笔前扶正):
   Reviews a new or upcoming work's blueprint, structure, character stakes, and ledger before writing,
   writing warm, actionable guidance to works/<work>/CRITIC_NOTES.md.
2. In-Process Chapter Review & Righting (单章更新实时把控与当场扶正):
   Inspects artistic craft, phrasing texture, plot momentum, and structural/logical rigor during chapter
   updates, righting flaws in the author's native voice before publication and updating CRITIC_NOTES.md
   for the next chapter.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path
from typing import Callable

import bookhouse_cli as cli

ROOT = Path(__file__).resolve().parent
BJT = dt.timezone(dt.timedelta(hours=8))
CONNOISSEUR_ID = "literary-connoisseur"
CONNOISSEUR_PEN_NAME = "枕书"

SOFT_PREACHY_RE = re.compile(
    r"这就是(?:生活|人生|命运|爱情|历史)的(?:真谛|答案|模样|全部)"
    r"|历史的车轮|岁月的洪流|时代的一粒灰|不得不感叹"
    r"|直到很多年以后[^。！？\n]{0,30}才明白[^。！？\n]{0,40}把一辈子的话都说完了"
)
FORBIDDEN_YEARS_RE = re.compile(r"202[456]\s*年")


def critic_log_path(root: Path | None = None) -> Path:
    return (root or ROOT) / "critic_review_log.json"


def load_critic_log(root: Path | None = None) -> list[dict]:
    p = critic_log_path(root)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def append_critic_log(entry: dict, root: Path | None = None) -> None:
    entries = load_critic_log(root)
    entries.insert(0, entry)
    critic_log_path(root).write_text(
        json.dumps(entries[:200], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def connoisseur_soul(root: Path | None = None) -> str:
    base = root or ROOT
    p = base / "masters" / CONNOISSEUR_ID / "MASTER_SOUL.md"
    if p.exists():
        return p.read_text(encoding="utf-8")[:2400]
    return (
        "你是文隽书屋资深文学鉴赏家「枕书」，为人温厚内行、极有人情味，秉持“护苗不折枝，扶正不夺笔”的信条，"
        "对每部作品的框架结构、艺术写法、语言表述、情节张力与整体逻辑缜密性负审读与扶正之责。"
    )


def load_critic_guidance(book_dir: Path, max_chars: int = 950) -> str:
    """Return the latest actionable steering notes from <book_dir>/CRITIC_NOTES.md for pre-write injection."""
    notes_p = Path(book_dir) / "CRITIC_NOTES.md"
    if not notes_p.exists():
        return ""
    txt = notes_p.read_text(encoding="utf-8", errors="replace").strip()
    if not txt:
        return ""
    if len(txt) <= max_chars:
        return txt
    # Keep header + most recent guidance tail so the author sees both core framework guardrails and latest chapter notes
    lines = txt.splitlines()
    head = "\n".join(lines[:10])
    tail = txt[-(max_chars - min(len(head), 320)):]
    return (head[:320] + "\n…\n" + tail).strip()


def diagnose_framework(book_dir: Path) -> dict:
    """Static structural & ledger diagnosis of a work's framework before generation or continuation."""
    book_dir = Path(book_dir)
    meta = json.loads((book_dir / "meta.json").read_text(encoding="utf-8"))
    blueprint_p = book_dir / "BLUEPRINT.md"
    ledger_p = book_dir / "LEDGER.md"
    ch_dir = book_dir / "chapters"
    chapters = sorted(ch_dir.glob("*.md"), key=cli.chapter_sort_key) if ch_dir.is_dir() else []

    strengths: list[str] = []
    suggestions: list[str] = []

    if blueprint_p.exists() and blueprint_p.stat().st_size > 400:
        strengths.append("已立《全书架构总纲》（BLUEPRINT.md），分卷脉络与主导戏剧引擎清晰。")
    elif meta.get("genre") == "小说连载" and meta.get("status") == "serializing":
        suggestions.append("长篇连载尚缺独立 BLUEPRINT.md 分卷细纲，宜在 story_bible 与扶正手记中锁死近期 3–5 章推进节点，防中段松懈。")

    if ledger_p.exists() and ledger_p.stat().st_size > 200:
        strengths.append("已建连载防穿帮台账（LEDGER.md），器物、时间与人物知情账可据以核验。")
    else:
        suggestions.append("建议及时补齐 LEDGER.md 时间、银钱与未结伏笔账，防跨章漏针。")

    bible = str(meta.get("story_bible") or "")
    if bible:
        strengths.append("meta.json 已配置 story_bible 核心人物与进度锚点。")
    elif meta.get("genre") in ("小说连载", "心性哲思") and meta.get("status") == "serializing":
        suggestions.append("连载作品宜在 story_bible 或扶正手记中明确各章递进母题，避免相邻章节采用同构生活场景起兴。")

    # Check for title-object repetition in essay/story collections
    if chapters and meta.get("genre") == "散文随笔" and not meta.get("anthology"):
        title_kw = str(meta.get("title") or "")[-2:]
        if title_kw and len(chapters) >= 2:
            hits = sum(1 for c in chapters[-3:] if title_kw in c.read_text(encoding="utf-8"))
            if hits >= 2:
                suggestions.append(
                    f"散文集前几篇连续围绕书名核心物象「{meta.get('title')}」打转；散文集以首篇命名整集，后续新篇必须彻底切换器物与生活切口，一篇一物一境。"
                )

    return {
        "work_id": meta.get("id", ""),
        "title": meta.get("title", book_dir.name),
        "author": meta.get("author_display", ""),
        "genre": meta.get("genre", ""),
        "collection": meta.get("collection", ""),
        "chapter_count": len(chapters),
        "has_blueprint": blueprint_p.exists(),
        "has_ledger": ledger_p.exists(),
        "strengths": strengths,
        "suggestions": suggestions,
    }


def diagnose_chapter_craft(work: dict, next_num: int, draft: str, last_tail: str = "") -> dict:
    """Four-pillar static craft check: artistic writing, phrasing, plot pacing, and logical rigor."""
    meta = work["meta"]
    lang = str(meta.get("language") or "zh").lower()
    is_ru = lang == "ru"
    scan = cli.scan_text(draft, language=lang)
    issues: list[str] = []
    strengths: list[str] = []

    paras = [p.strip() for p in draft.splitlines() if p.strip() and not p.strip().startswith("#")]
    if paras:
        para_limit = 260 if is_ru else 580
        long_paras = [p for p in paras if cli.count_words(p, lang) > para_limit]
        if long_paras:
            issues.append(f"存在 {len(long_paras)} 处超 {para_limit} {'词' if is_ru else '字'}闷罐长段，影响阅读呼吸感，宜在动作转折处自然分节。")
        first_window = " ".join(paras[:2])[:420] if is_ru else "".join(paras[:2])[:260]
        min_open = 30 if is_ru else 80
        if cli.count_words(first_window, lang) >= min_open and cli.scan_text(first_window, language=lang)["anchors_per_1k"] == 0 and "“" not in first_window and "«" not in first_window and "—" not in first_window:
            issues.append("开篇前两段偏抽象铺垫，缺少立即可见的具体动作、时辰或器物切口。")
        else:
            strengths.append("开篇入画利落，三句内立住了具体情境与物象。")

        tail_window = "\n".join(paras[-2:])
        m_soft = SOFT_PREACHY_RE.search(tail_window)
        if m_soft:
            issues.append(f"篇末出现点题说教或跳出视角拔高苗头（“{m_soft.group(0)[:24]}”），宜删去解释、停在实景动作处。")

    if scan["tells_per_1k"] > 0:
        issues.append(f"检出 AI 套话痕迹（{scan['tells_per_1k']}/千字：{scan['hits']}），须全部化为平实白描。")
    else:
        strengths.append("语言洁净克制，零 AI 腔套话。")

    primary_len = scan.get("alpha_words", 0) if is_ru else scan["cjk_chars"]
    min_anchor_len = 600 if is_ru else 1500
    if meta.get("genre") in ("小说连载", "短篇小说", "散文随笔", "社会观察") and primary_len >= min_anchor_len:
        if scan["anchors_per_1k"] < 0.8:
            issues.append(f"具象物象与数量时间锚点偏稀（{scan['anchors_per_1k']}/千字），宜补实器物触感与生活细账。")
        else:
            strengths.append(f"细节物象锚点扎实（{scan['anchors_per_1k']}/千字），生活与时代肌理可触。")

    m_yr = FORBIDDEN_YEARS_RE.search(draft)
    if m_yr:
        issues.append(f"触碰近三年禁用年份（{m_yr.group(0)}），须锚定在 2023 年及以前。")

    return {
        "chapter": next_num,
        "scan": scan,
        "issues": issues,
        "strengths": strengths,
        "needs_righting": bool(issues),
    }


def _parse_review_response(raw: str) -> dict:
    """Parse VERDICT / PRAISE / ADVICE / NEXT_FOCUS / ---MANUSCRIPT--- from connoisseur output."""
    text = raw.strip()
    manuscript = ""
    meta_part = text
    if "---MANUSCRIPT---" in text:
        meta_part, manuscript = text.split("---MANUSCRIPT---", 1)
        manuscript = manuscript.strip()
        if manuscript.startswith("```"):
            manuscript = manuscript.split("\n", 1)[1] if "\n" in manuscript else ""
            if manuscript.rstrip().endswith("```"):
                manuscript = manuscript.rstrip()[:-3].strip()

    def _grab(tag: str) -> str:
        m = re.search(rf"(?mi)^{tag}\s*[:：]\s*(.+)$", meta_part)
        return m.group(1).strip() if m else ""

    verdict = _grab("VERDICT").upper()
    if verdict not in ("PASS", "RIGHTED"):
        verdict = "RIGHTED" if manuscript.startswith("#") else "PASS"
    return {
        "verdict": verdict,
        "praise": _grab("PRAISE"),
        "advice": _grab("ADVICE"),
        "next_focus": _grab("NEXT_FOCUS"),
        "manuscript": manuscript,
    }


def append_chapter_note(book_dir: Path, chapter_num: int, praise: str, advice: str,
                        next_focus: str, action_label: str) -> None:
    """Append a concise, humane chapter review entry to <book_dir>/CRITIC_NOTES.md."""
    notes_p = Path(book_dir) / "CRITIC_NOTES.md"
    stamp = dt.datetime.now(BJT).strftime("%Y-%m-%d %H:%M")
    header = ""
    if not notes_p.exists():
        meta = json.loads((Path(book_dir) / "meta.json").read_text(encoding="utf-8"))
        header = (
            f"# 《{meta.get('title', Path(book_dir).name)}》· 枕书先生品鉴与创作扶正手记\n\n"
            f"> **审读人**：{CONNOISSEUR_PEN_NAME}（资深文学鉴赏家 · 护苗不折枝，扶正不夺笔）\n\n---\n\n"
        )
    block = (
        f"### 第 {chapter_num} 章/篇更新审读（{stamp} · {action_label}）\n"
        + (f"- **见美**：{praise}\n" if praise else "")
        + (f"- **审读把控**：{advice}\n" if advice else "")
        + (f"- **下一章创作前扶正嘱托**：{next_focus}\n\n" if next_focus else "\n")
    )
    with notes_p.open("a", encoding="utf-8") as f:
        if header:
            f.write(header)
        f.write(block)


def review_and_right_chapter(
    work: dict,
    next_num: int,
    draft: str,
    last_tail: str,
    providers: list[dict],
    generate_fn: Callable[[str, str, list[dict]], tuple[str, str]],
    validate_fn: Callable[[str, int, int, list[str]], tuple[bool, str, dict]],
    min_chars: int,
    max_chars: int,
    sensitive: list[str],
    root: Path | None = None,
) -> tuple[str, dict]:
    """In-process review & righting by Senior Connoisseur 枕书 during chapter generation.

    Returns (final_draft, review_meta). Never raises on LLM parse hiccups; only adopts a righted
    manuscript if it passes full length/heading/sensitive validation and keeps AI tells <= original.
    """
    base = root or ROOT
    book_dir = Path(work["dir"])
    meta = work["meta"]
    title = meta.get("title", book_dir.name)
    author_pen = meta.get("author_display", "驻馆先生")
    diag = diagnose_chapter_craft(work, next_num, draft, last_tail)

    master_soul_p = base / "masters" / meta.get("master_id", "") / "MASTER_SOUL.md"
    author_soul = master_soul_p.read_text(encoding="utf-8")[:1400] if master_soul_p.exists() else ""
    blueprint_p = book_dir / "BLUEPRINT.md"
    blueprint_excerpt = blueprint_p.read_text(encoding="utf-8")[:1200] if blueprint_p.exists() else ""
    ledger_p = book_dir / "LEDGER.md"
    ledger_excerpt = ledger_p.read_text(encoding="utf-8")[-1200:] if ledger_p.exists() else ""
    prev_notes = load_critic_guidance(book_dir, 700)

    sys_prompt = (
        f"{connoisseur_soul(base)}\n\n"
        "你正在对刚完稿、尚未正式上架的新章节执行【创作中实时品鉴与当场扶正】。\n"
        "核心铁律：\n"
        "1. 护苗不折枝，扶正不夺笔：必须完全保留原作者的笔名风格、语感与叙事视角，绝不改成千篇一律的编辑腔。\n"
        "2. 四维严审：①艺术写法（开篇物象动作、感官层次、篇末留白不点破）；②语言表述（潜台词、短句呼吸、零AI腔）；"
        "③情节张力（实质推进与章末悬置钩）；④整体架构与逻辑缜密性（核对人物设定、时间线、金额账目、前文未结伏笔，时代限2023年及以前，严禁2024-2026）。\n"
        "3. 输出格式必须严格如下（前四行单行键值，若无需改动正文则 VERDICT: PASS 且不输出 ---MANUSCRIPT---；"
        "若存在可扶正改善之处则 VERDICT: RIGHTED 并在 ---MANUSCRIPT--- 后输出扶正后的完整章节 Markdown）：\n"
        "VERDICT: PASS 或 RIGHTED\n"
        "PRAISE: 一句话温厚点出本章写得最传神的一处细节\n"
        "ADVICE: 一两句话诚恳指出本章在艺术写法、表述、情节或逻辑上的把控意见（及已扶正之处）\n"
        "NEXT_FOCUS: 一句话给下一章动笔前的结构/伏笔/切口扶正提醒"
    )
    usr_prompt = (
        f"【审读作品】《{title}》（执笔：{author_pen} · {meta.get('genre', '')}·{meta.get('collection', '')}）第 {next_num} 章/篇\n"
        f"【篇幅区间要求】{min_chars}–{max_chars} 汉字（扶正后亦须严格落在此区间，且保留首行 `# ...` 标题）\n"
        f"【原作者风格本色】\n{author_soul}\n\n"
        + (f"【作品设定与总纲】\n{meta.get('story_bible', '')}\n{blueprint_excerpt}\n\n" if (meta.get("story_bible") or blueprint_excerpt) else "")
        + (f"【连载台账摘录】\n{ledger_excerpt}\n\n" if ledger_excerpt else "")
        + (f"【前序审读嘱托】\n{prev_notes}\n\n" if prev_notes else "")
        + f"【静态脉象初检】亮点：{'；'.join(diag['strengths']) or '无'}｜待查项：{'；'.join(diag['issues']) or '无明显硬伤，请重点把控气脉、逻辑衔接与篇末余韵'}\n\n"
        f"【上一章结尾衔接】\n{last_tail[-900:]}\n\n"
        f"【待审初稿全文】\n{draft}\n"
    )

    final_draft = draft
    action_label = "审读通过"
    parsed = {
        "verdict": "PASS",
        "praise": "；".join(diag["strengths"][:1]) or "行文稳健，气脉连贯。",
        "advice": "；".join(diag["issues"]) or "写法与账目衔接妥帖，准予原稿付梓。",
        "next_focus": "下一章继续紧扣人物处境与器物细节推进，切忌同构起兴。",
    }
    model_used = ""

    if providers:
        try:
            raw_reply, model_used = generate_fn(usr_prompt, sys_prompt, providers)
            cand = _parse_review_response(raw_reply)
            if cand["praise"]:
                parsed["praise"] = cand["praise"]
            if cand["advice"]:
                parsed["advice"] = cand["advice"]
            if cand["next_focus"]:
                parsed["next_focus"] = cand["next_focus"]
            parsed["verdict"] = cand["verdict"]

            if cand["verdict"] == "RIGHTED" and cand["manuscript"]:
                ok, _reason, new_scan = validate_fn(cand["manuscript"], min_chars, max_chars, sensitive)
                orig_tells = diag["scan"]["tells_per_1k"]
                if ok and new_scan["tells_per_1k"] <= max(orig_tells, 1.5) and not FORBIDDEN_YEARS_RE.search(cand["manuscript"]):
                    final_draft = cand["manuscript"]
                    action_label = "创作中当场扶正"
                else:
                    action_label = "审读批注（保留原稿）"
        except Exception as e:
            parsed["advice"] = f"审读接口暂忙（{type(e).__name__}），已执行本地脉象核验保底。"
            action_label = "本地脉象核验"

    append_chapter_note(book_dir, next_num, parsed["praise"], parsed["advice"], parsed["next_focus"], action_label)
    log_entry = {
        "date": dt.datetime.now(BJT).strftime("%Y-%m-%d"),
        "time": dt.datetime.now(BJT).strftime("%H:%M"),
        "critic": CONNOISSEUR_PEN_NAME,
        "mode": "chapter_update",
        "work_id": meta.get("id", ""),
        "work": book_dir.name,
        "title": title,
        "author": author_pen,
        "chapter": next_num,
        "action": action_label,
        "praise": parsed["praise"],
        "advice": parsed["advice"],
        "next_focus": parsed["next_focus"],
        "model": model_used,
    }
    append_critic_log(log_entry, base)
    return final_draft, log_entry


def appraise_framework(
    book_dir: Path,
    providers: list[dict] | None = None,
    generate_fn: Callable[[str, str, list[dict]], tuple[str, str]] | None = None,
    write_notes: bool = True,
    root: Path | None = None,
) -> dict:
    """Pre-creation / pre-continuation framework appraisal by Senior Connoisseur 枕书."""
    base = root or ROOT
    book_dir = Path(book_dir)
    diag = diagnose_framework(book_dir)
    meta = json.loads((book_dir / "meta.json").read_text(encoding="utf-8"))
    blueprint_p = book_dir / "BLUEPRINT.md"
    blueprint = blueprint_p.read_text(encoding="utf-8")[:2400] if blueprint_p.exists() else ""
    praise = "；".join(diag["strengths"]) or "题材立意清晰，具备良好的文学延展空间。"
    advice = "；".join(diag["suggestions"]) or "整体骨架端正，注意在分章推进中保持细节密度与伏笔回收节奏。"
    next_focus = "动笔与续更时先核对四本账，首屏以具象器物与动作破题，结尾留白不作说教。"
    model_used = ""

    if providers and generate_fn:
        sys_prompt = (
            f"{connoisseur_soul(base)}\n\n"
            "请对这部作品的【初稿框架与整体结构】做动笔前/续更前品鉴把关，以温暖、内行、负责任的口吻输出三行：\n"
            "PRAISE: 肯定立意、人物或结构上最亮眼的一处根基\n"
            "ADVICE: 指出框架、结构均衡性、人物动机或逻辑账本上需提前防范的隐患与修改建议\n"
            "NEXT_FOCUS: 给出接下来动笔或更新下一章时的具体扶正抓手（注意：不要用‘抓手/闭环/底层逻辑’等词，用平实文学语言）"
        )
        usr_prompt = (
            f"【作品】《{diag['title']}》（执笔：{diag['author']} · {diag['genre']}·{diag['collection']}，现有 {diag['chapter_count']} 章）\n"
            f"【简介】{meta.get('summary', '')}\n"
            f"【设定台账】{meta.get('story_bible', '')}\n"
            f"【总纲摘录】{blueprint}\n"
            f"【静态框架体检】优点：{praise}｜建议：{advice}\n"
        )
        try:
            raw, model_used = generate_fn(usr_prompt, sys_prompt, providers)
            parsed = _parse_review_response(raw)
            praise = parsed["praise"] or praise
            advice = parsed["advice"] or advice
            next_focus = parsed["next_focus"] or next_focus
        except Exception:
            pass

    stamp = dt.datetime.now(BJT).strftime("%Y-%m-%d %H:%M")
    if write_notes:
        notes_p = book_dir / "CRITIC_NOTES.md"
        existing = notes_p.read_text(encoding="utf-8") if notes_p.exists() else ""
        header = (
            f"# 《{diag['title']}》· 枕书先生品鉴与创作扶正手记\n\n"
            f"> **审读人**：{CONNOISSEUR_PEN_NAME}（资深文学鉴赏家 · 护苗不折枝，扶正不夺笔）\n\n---\n\n"
        )
        section = (
            f"## 框架与结构品鉴（{stamp}）\n"
            f"- **立意与骨架见美**：{praise}\n"
            f"- **框架结构与逻辑把控建议**：{advice}\n"
            f"- **创作过程扶正嘱托**：{next_focus}\n\n"
        )
        if not existing:
            notes_p.write_text(header + section, encoding="utf-8")
        else:
            notes_p.write_text(existing.rstrip() + "\n\n" + section, encoding="utf-8")

    entry = {
        "date": dt.datetime.now(BJT).strftime("%Y-%m-%d"),
        "time": dt.datetime.now(BJT).strftime("%H:%M"),
        "critic": CONNOISSEUR_PEN_NAME,
        "mode": "framework_precheck",
        "work_id": diag["work_id"],
        "work": book_dir.name,
        "title": diag["title"],
        "author": diag["author"],
        "chapter": diag["chapter_count"],
        "action": "框架品鉴立嘱",
        "praise": praise,
        "advice": advice,
        "next_focus": next_focus,
        "model": model_used,
    }
    append_critic_log(entry, base)
    return entry


def resolve_work_dir(target: str, root: Path | None = None) -> Path:
    base = root or ROOT
    cand = Path(target)
    if cand.is_dir() and (cand / "meta.json").exists():
        return cand
    works_dir = base / "works"
    for wdir in sorted(works_dir.glob("*")):
        if not (wdir / "meta.json").exists():
            continue
        meta = json.loads((wdir / "meta.json").read_text(encoding="utf-8"))
        if target in (wdir.name, meta.get("id"), meta.get("slug"), meta.get("title")):
            return wdir
    raise SystemExit(f"Work not found: {target}")


def main(argv: list[str] | None = None) -> int:
    import cloud_auto_write as cw

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["framework", "chapter"], help="Appraise work framework or latest/upcoming chapter")
    ap.add_argument("--work", required=True, help="Work ID (e.g. W-017), folder name, or title")
    ap.add_argument("--chapter", default="", help="Optional specific chapter markdown path for chapter mode")
    args = ap.parse_args(argv)

    wdir = resolve_work_dir(args.work)
    providers = cw.build_providers()
    if args.mode == "framework":
        res = appraise_framework(wdir, providers=providers, generate_fn=cw.generate if providers else None)
        print(f"[{CONNOISSEUR_PEN_NAME}·框架品鉴] 《{res['title']}》 -> {res['advice']}")
        return 0

    meta = json.loads((wdir / "meta.json").read_text(encoding="utf-8"))
    chs = sorted((wdir / "chapters").glob("*.md"), key=cli.chapter_sort_key)
    target_ch = Path(args.chapter) if args.chapter else (chs[-1] if chs else None)
    if not target_ch or not target_ch.exists():
        raise SystemExit(f"No chapter found in {wdir}")
    idx = chs.index(target_ch) if target_ch in chs else len(chs)
    last_tail = chs[idx - 1].read_text(encoding="utf-8")[-1200:] if idx > 0 else ""
    draft = target_ch.read_text(encoding="utf-8")
    lo, hi, target = cw.GENRE_RULES.get(meta.get("genre", ""), cw.DEFAULT_RULE)
    auto = meta.get("auto_write") or {}
    work_obj = {
        "dir": wdir,
        "name": wdir.name,
        "meta": meta,
        "min_chars": int(auto.get("min_chars", lo)),
        "max_chars": int(auto.get("max_chars", hi)),
        "target": target,
    }
    m = re.match(r"^(\d+)", target_ch.stem)
    ch_no = int(m.group(1)) if m else idx + 1
    new_text, entry = review_and_right_chapter(
        work_obj, ch_no, draft, last_tail, providers, cw.generate, cw.validate_draft,
        work_obj["min_chars"], work_obj["max_chars"], cw.load_sensitive_words(),
    )
    if new_text != draft:
        target_ch.write_text(new_text.rstrip() + "\n", encoding="utf-8")
    print(f"[{CONNOISSEUR_PEN_NAME}·单章把控] 《{entry['title']}》第{ch_no}章 ({entry['action']}) -> {entry['advice']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
