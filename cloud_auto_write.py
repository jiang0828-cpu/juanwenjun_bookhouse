#!/usr/bin/env python3
"""Headless Cloud Auto-Writer for Wenjun Bookhouse (standard library only).

Runs in GitHub Actions (scheduled / manual) or any Linux cron when LLM_API_KEY is set.
If LLM_API_KEY is missing, exits 0 cleanly without modifying any files.
Any API / network error is logged and the script still exits 0, so the build continues.

Environment variables:
  LLM_API_KEY       Required for generation (OpenAI-compatible Bearer token). Never logged.
  LLM_BASE_URL      Optional (default: https://api.openai.com/v1)
  LLM_MODEL         Optional (default: gpt-4o)
  LLM_FALLBACK_API_KEY / LLM_FALLBACK_BASE_URL / LLM_FALLBACK_MODEL
                    Optional backup provider, used only when the primary call fails
  LLM_DAILY_LIMIT   Optional, max chapters published site-wide per Beijing-time day (default: 10)
  LLM_WORK_DAILY_MAX Optional, max chapters per work per day (default: 2)
  LLM_MAX_ATTEMPTS  Optional, drafts tried per work per run when a draft is blocked (default: 2)

Each run updates every eligible work by one chapter: works with no chapter today first
(so each work gets >= 1 per day), then by master weight, until the site-wide cap.
Length limits come from GENRE_RULES (overridable per work via meta.json "auto_write").
  SENSITIVE_WORDS   Optional, extra blocked words separated by commas / newlines
                    (also read from sensitive_words.txt next to this script if present)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import urllib.request
from pathlib import Path

import bookhouse_cli as cli
import publishing_guard as pg
import literary_critic as lc

ROOT = Path(__file__).resolve().parent
BJT = dt.timezone(dt.timedelta(hours=8))
MAX_AI_TELLS = 1.5  # per 1k chars, hard block (tightened by Chief Safety Officer 衡文)
REWRITE_AI_TELLS = 0.5  # per 1k chars, triggers anti-AI surgical rewrite


def env_int(name: str, default: int) -> int:
    """Read a positive int from the environment, falling back to default on bad input."""
    try:
        val = int(os.environ.get(name, "").strip() or default)
        return val if val > 0 else default
    except ValueError:
        return default


def log_path() -> Path:
    """Path of the generation log (committed with the repo, used for the daily limit)."""
    return ROOT / "cloud_write_log.json"


def load_log() -> list[dict]:
    """Load generation log entries; a missing or corrupt file counts as empty."""
    p = log_path()
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def today_bjt() -> str:
    return dt.datetime.now(BJT).strftime("%Y-%m-%d")


def published_today(entries: list[dict], day: str) -> int:
    """Count chapters already published on the given Beijing-time day."""
    return sum(1 for e in entries if e.get("date") == day and e.get("result") == "published")


def is_monday_bjt(now: dt.datetime | None = None) -> bool:
    """Return True when Beijing time is Monday (weekday == 0)."""
    return (now or dt.datetime.now(BJT)).weekday() == 0


def slot_published_count(entries: list[dict], day: str, hour_bjt: int) -> int:
    """Count chapters already published in the current half-day (AM < 15, PM >= 15)."""
    is_pm = hour_bjt >= 15
    cnt = 0
    for e in entries:
        if e.get("date") != day or e.get("result") != "published":
            continue
        t = str(e.get("time") or "")
        try:
            eh = int(t.split(":")[0])
        except (ValueError, IndexError):
            continue
        if (eh >= 15) == is_pm:
            cnt += 1
    return cnt


def slot_already_published(entries: list[dict], day: str, hour_bjt: int, min_chapters: int = 1) -> bool:
    """Return True if at least min_chapters were already published in the current half-day (AM < 15, PM >= 15)."""
    return slot_published_count(entries, day, hour_bjt) >= max(1, min_chapters)


def append_log(entry: dict) -> None:
    entries = load_log()
    entries.insert(0, entry)
    log_path().write_text(json.dumps(entries[:200], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_sensitive_words() -> list[str]:
    """Collect blocked words from SENSITIVE_WORDS env and optional sensitive_words.txt."""
    raw = os.environ.get("SENSITIVE_WORDS", "")
    f = ROOT / "sensitive_words.txt"
    if f.exists():
        raw += "\n" + f.read_text(encoding="utf-8")
    words = []
    for part in raw.replace(",", "\n").replace("，", "\n").splitlines():
        w = part.strip()
        if w and not w.startswith("#"):
            words.append(w)
    return words


def validate_draft(
    text: str,
    min_chars: int,
    max_chars: int,
    sensitive: list[str],
    *,
    meta: dict | None = None,
    last_tail: str = "",
    existing_titles: list[str] | None = None,
) -> tuple[bool, str, dict]:
    """Check a draft through Chief Publishing & Safety Officer '衡文' five-dimension static gate.

    Returns (ok, reason, scan). Blocks on: missing chapter heading, length outside
    [min_chars, max_chars], 2024-2026 era redlines, meta-AI/disclaimer leaks, privacy leaks,
    period/custom anachronisms, verbatim tail repetition, truncation, preachy endings,
    AI tells above MAX_AI_TELLS, or any sensitive word hit.
    """
    rep = pg.audit_draft(
        text,
        meta=meta,
        min_chars=min_chars,
        max_chars=max_chars,
        sensitive=sensitive,
        last_tail=last_tail,
        existing_titles=existing_titles,
        max_ai_tells=MAX_AI_TELLS,
        scan_fn=cli.scan_text,
    )
    return rep["ok"], rep["reason"], rep["scan"]


def call_llm(prompt: str, system_prompt: str, base_url: str, api_key: str, model: str) -> str:
    url = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.78,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def build_providers() -> list[dict]:
    """Primary provider from LLM_*, plus an optional fallback from LLM_FALLBACK_* (key required)."""
    providers = []
    for prefix, label in (("LLM_", "primary"), ("LLM_FALLBACK_", "fallback")):
        key = os.environ.get(prefix + "API_KEY", "").strip()
        if not key:
            continue
        providers.append({
            "label": label,
            "api_key": key,
            "base_url": os.environ.get(prefix + "BASE_URL", "").strip() or "https://api.openai.com/v1",
            "model": os.environ.get(prefix + "MODEL", "").strip() or "gpt-4o",
        })
    return providers


def generate(prompt: str, system_prompt: str, providers: list[dict]) -> tuple[str, str]:
    """Try each provider in order; return (text, model) from the first that succeeds.

    Raises RuntimeError naming each provider's error type if all of them fail (keys are never included).
    """
    errors = []
    for p in providers:
        try:
            text = call_llm(prompt, system_prompt, p["base_url"], p["api_key"], p["model"])
            if text.strip():
                return text, p["model"]
            errors.append(f"{p['label']}: empty response")
        except Exception as e:  # try the next provider
            errors.append(f"{p['label']}: {type(e).__name__}: {str(e)[:120]}")
            print(f"[WARN] {p['label']} provider failed ({type(e).__name__}); trying next")
    raise RuntimeError("all providers failed -> " + " | ".join(errors))


def strip_fences(text: str) -> str:
    """Remove a wrapping ```markdown fence that some models add."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        if t.rstrip().endswith("```"):
            t = t.rstrip()[:-3]
    return t.strip()


# Default length (CJK chars) and prompt target per genre; a work's meta.json may override with
# "auto_write": {"enabled": false} or {"min_chars": .., "max_chars": ..}.
GENRE_RULES = {
    "小说连载": (2500, 5600, "3800–4500"),
    "短篇小说": (2000, 5400, "3600–4400"),
    "散文随笔": (1000, 4200, "2200–3000"),
    "心性哲思": (1400, 4600, "2600–3400"),
    "社会观察": (1800, 5000, "2800–3800"),
    "历史特稿": (1000, 4000, "1500–2800"),
    "社会学": (1000, 4000, "1500–2800"),
    "戏剧剧本": (2500, 6200, "4200–5200"),
    "诗词戏剧": (100, 4000, "诗词 3–5 首共 200–600 字；或独幕剧 1500–3000 字"),
    "文摘杂志": (250, 2500, "按栏目篇幅"),  # 具体篇幅由 magazine.json 的栏目决定
}
DEFAULT_RULE = (1000, 5000, "1500–3500")


def magazine_column(book_dir: Path, existing: list[Path]) -> dict | None:
    """For a magazine work (has magazine.json), pick the next column in rotation.

    Rotation follows magazine.json "columns": the column after the one used by the latest
    piece (headings look like "# 栏目｜标题"); pieces outside the rotation (卷首/编后记) restart it.
    Returns the column dict with int "min"/"max" (CJK chars, with slack) or None if not a magazine.
    """
    cfg_file = book_dir / "magazine.json"
    if not cfg_file.exists():
        return None
    cols = (json.loads(cfg_file.read_text(encoding="utf-8")).get("columns") or [])
    if not cols:
        return None
    names = [c["name"] for c in cols]
    nxt = 0
    for f in reversed(existing):
        head = f.read_text(encoding="utf-8").lstrip().split("\n", 1)[0].lstrip("# ").strip()
        col = head.split("｜", 1)[0].strip()
        if col in names:
            nxt = (names.index(col) + 1) % len(cols)
            break
    c = dict(cols[nxt])
    try:
        lo, hi = (int(x) for x in str(c.get("length", "")).replace("-", "–").split("–"))
    except ValueError:
        lo, hi = 300, 2000
    c["min"], c["max"] = max(150, int(lo * 0.8)), int(hi * 1.3)
    return c


def load_works() -> list[dict]:
    """Load every work under works/ with its meta, chapter count and length rule."""
    works = []
    flags = cli.load_curation(ROOT / "curation.json")["works"]  # 书屋管理：下架或停更的作品不续写
    for meta_file in sorted((ROOT / "works").glob("*/meta.json")):
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        auto = meta.get("auto_write") or {}
        f = flags.get(meta.get("id")) or {}
        if auto.get("enabled") is False or f.get("deleted") is True or f.get("listed") is False or f.get("auto_write") is False:
            continue
        lo, hi, target = GENRE_RULES.get(meta.get("genre", ""), DEFAULT_RULE)
        works.append({
            "dir": meta_file.parent,
            "name": meta_file.parent.name,
            "meta": meta,
            "min_chars": int(auto.get("min_chars", lo)),
            "max_chars": int(auto.get("max_chars", hi)),
            "target": target,
        })
    return works


def master_weight(master_id: str) -> float:
    try:
        w = json.loads((ROOT / "platform_weights.json").read_text(encoding="utf-8"))
        return float(w["masters"][master_id]["weight"])
    except (OSError, KeyError, ValueError, TypeError):
        return 1.0


NEW_WORK_CHAPTERS = 2  # 已写章节少于这个数的作品算「新增作品」，续写时排在最前


def load_priority(path: Path | None = None) -> list[str]:
    """Work ids the curator wants updated first (write_priority.json -> "priority").

    Missing or malformed file -> no priority (falls back to the default fair rotation).
    """
    p = path or ROOT / "write_priority.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    ids = data.get("priority") if isinstance(data, dict) else None
    return [x for x in ids if isinstance(x, str) and x] if isinstance(ids, list) else []


def chapter_count(work: dict) -> int:
    """Number of chapter files already written for a work (0 if it has no chapters dir)."""
    return len(list((Path(work["dir"]) / "chapters").glob("*.md")))


def plan_run(works: list[dict], log: list[dict], day: str, site_cap: int, work_max: int,
             priority: list[str] | None = None) -> list[dict]:
    """Pick the works to update in this run: at most one chapter each.

    Order: new works (fewer than NEW_WORK_CHAPTERS chapters) first; then the curator's
    priority works (write_priority.json, in listed order); then everything else. Within a
    group, works with fewer chapters today come first, then higher master weight.
    Stops at the site-wide daily cap; no work exceeds work_max chapters per day.
    """
    published = [e for e in log if e.get("date") == day and e.get("result") == "published"]
    room = site_cap - len(published)
    if room <= 0:
        return []
    prio = priority or []
    count = {w["name"]: sum(1 for e in published if e.get("work") == w["name"]) for w in works}
    eligible = [w for w in works if count[w["name"]] < work_max]

    def rank(w: dict) -> tuple:
        wid = w["meta"].get("id", "")
        group = 0 if chapter_count(w) < NEW_WORK_CHAPTERS else (1 if wid in prio else 2)
        return (group, prio.index(wid) if group == 1 else 0, count[w["name"]],
                -master_weight(w["meta"].get("master_id", "")), w["name"])

    eligible.sort(key=rank)
    return eligible[:room]


def cn_num(n: int) -> str:
    """Chinese numeral for chapter numbers 1–99 (e.g. 7 -> 七, 12 -> 十二, 20 -> 二十); falls back to str(n)."""
    d = "零一二三四五六七八九"
    if not 0 < n < 100:
        return str(n)
    if n < 10:
        return d[n]
    tens, ones = divmod(n, 10)
    return ("" if tens == 1 else d[tens]) + "十" + (d[ones] if ones else "")


def build_prompts(work: dict, next_num: int, last_tail: str, column: dict | None = None) -> tuple[str, str]:
    """System + user prompt for the next chapter / piece of a work, using its master's brain files.

    column: for magazine works, the magazine.json column to write (see magazine_column).
    """
    meta = work["meta"]
    master_dir = ROOT / "masters" / meta.get("master_id", "")
    read = lambda n, k: (master_dir / n).read_text(encoding="utf-8")[-k:] if (master_dir / n).exists() else ""
    soul_file = master_dir / "MASTER_SOUL.md"
    soul = soul_file.read_text(encoding="utf-8")[:3500] if soul_file.exists() else ""  # 完整风格档案
    pen = meta.get("author_display") or "驻馆作家"
    genre, title, coll = meta.get("genre", ""), meta.get("title", ""), meta.get("collection", "")
    system_prompt = (
        f"你是文隽书屋驻馆作家「{pen}」，以笔名创作。以下是你的风格档案，按它写：\n{soul}\n"
        "严禁说教升华尾句、严禁‘不是…而是…’高频排比、严禁‘眸中闪过/五味杂陈’等AI腔；用具体时间、金额、物象与动作说话。"
        "正文里不写“纯属虚构”“如有雷同”之类的声明，不提及 AI、模型或写作过程。"
        "真实是底色：扎根作品所写的那个时代，写只有那个时代才有的生活细节，从细微处看见生命和生活；不写放在哪个年代都成立的空泛故事。"
        "时代场景放在 2023 年及以前；2024、2025、2026 这三年太近，一概不碰：不写这三年的年份，不写这三年的时事、新闻、政策和价格调整。"
        "逻辑要缜密：动笔前先核对上一章的时间线、金额、人物关系与因果，前后一致，不出常识错误，转折要有铺垫。"
        + pg.editorial_prompt_guardrail(meta)
    )
    target = work["target"]
    if column:
        task = (f"你是《{title}》杂志主编，请为「{column['name']}」栏目写一篇全新的原创稿件。栏目要求：{column.get('brief', '')}\n"
                f"以 `# {column['name']}｜标题` 开头（标题要具体，不要煽情）。题材不要与上一篇重复；"
                "人物情节自拟，不用真实人名与单位，不声称真人真事；不碰时政，不喊口号，不搬运任何报刊作品。"
                "故事发生在 2023 年及以前几年的中国城市或县城，至少写出两处那几年才有的日常细节"
                "（如扫码与收款音箱、外卖与快递驿站、充电桩、社区团购、反诈、线上挂号、裁员降薪与房贷），"
                "时代感只从人物的处境和手里的东西里来，不评论时事，不碰 2024 年以后的年份、新闻、政策或涨价降价。")
        target = column.get("length", target)
    elif genre == "心性哲思" and meta.get("status") == "serializing":
        cn = cn_num(next_num)
        task = (f"请按《{title}》全书思想大纲继续撰写第{cn}章，以 `# 第{cn}章 核心概念——副标题` 开头（章号用中文数字）。"
                "严格遵循你的五步成章法：①开头以 `>` 引用一则真实可查的原典短句/偈语并注明出处；②切入现代人深夜或日常的切肤处境，以平视的“你/我”促膝对谈；"
                "③用大白话和生活比喻把本章核心哲学概念层层剥壳；④诚实剖白自己的卡点，不装通透、不说教；⑤章末用 `---` 分隔后附上寄语（引一句原典短句 + 两三句温和余韵白话），不要列“本章核心”要点清单。")
    elif meta.get("anthology"):
        existing_titles = []
        ch_dir = Path(work["dir"]) / "chapters"
        if ch_dir.is_dir():
            for f in sorted(ch_dir.glob("*.md"), key=cli.chapter_sort_key)[-12:]:
                first_line = f.read_text(encoding="utf-8").lstrip().split("\n", 1)[0].lstrip("# ").strip()
                if first_line:
                    existing_titles.append(first_line)
        prev_list = "、".join(f"〈{t}〉" for t in existing_titles) or "无"
        anth_style = meta.get("anthology_style") or f"{coll or genre}独立短篇小说集"
        anth_dims = meta.get("anthology_dimensions") or "作品设定中的四大主题维度"
        task = (
            f"请为{anth_style}《{title}》创作第 {next_num} 篇全新独立短篇小说，以 `# 第{next_num}篇 具体质朴或诗意标题` 开头（阿拉伯数字篇号）。\n"
            f"已收录篇目：{prev_list}。本篇必须切换**全新的主题维度**（在{anth_dims}中轮换）、"
            "全新的时代年份（2023年及以前）、全新的地域风物与行当背景、全新的人物姓名与核心旧物/信物，绝不沿用前篇人物或重复前篇题材！"
        )
    elif meta.get("status") == "serializing" or genre == "小说连载":
        cn = cn_num(next_num)
        task = (f"请继续创作长篇连载《{title}》第{cn}章，紧接上一章情节推进。以 `# 第{cn}章 章节名` 开头（章号用中文数字）。"
                "人物身份、家庭状况、地点与前文保持一致，不得改写已交代的设定。")
    else:
        task = (f"请为《{title}》（{genre}·{coll}）写第 {next_num} 篇续作：沿用同一题材、气质与人物/主题脉络，"
                f"可独立成篇、不重复前文。以 `# 第{next_num}篇 标题` 开头。")
    ledger_file = Path(work["dir"]) / "LEDGER.md"
    ledger_excerpt = ledger_file.read_text(encoding="utf-8")[:1400] if ledger_file.exists() else ""
    critic_notes = lc.load_critic_guidance(Path(work["dir"]), 950)
    user_prompt = (
        f"{task}\n篇幅：{target}（汉字）。只输出正文 Markdown，不要任何解释。\n\n"
        f"【作品简介】\n{meta.get('summary', '')}\n\n"
        + (f"【人物与设定（必须遵守，不得改写）】\n{meta['story_bible']}\n\n" if meta.get("story_bible") else "")
        + (f"【连续性账本（LEDGER.md，前后场景/器物/时间不得冲突）】\n{ledger_excerpt}\n\n" if ledger_excerpt else "")
        + (f"【驻馆资深文学鉴赏家「枕书」创作前扶正嘱托（动笔必遵）】\n{critic_notes}\n\n" if critic_notes else "")
        + f""
        f"【耻辱录（绝不可重犯）】\n{read('SHAME_LOG.md', 800)}\n\n"
        f"【创作基因库（高赞技法）】\n{read('gene_bank.md', 700)}\n\n"
        f"【读者痛点与爽点】\n{read('pain_map.md', 600)}\n{read('pleasure_map.md', 600)}\n\n"
        f"【上一篇/章结尾】\n{last_tail}\n"
    )
    return system_prompt, user_prompt


def write_next_chapter(work: dict, providers: list[dict], dry_run: bool = False) -> Path | None:
    """Generate, validate and save the next chapter of one work; returns the file or None if blocked."""
    book_dir = work["dir"]
    ch_dir = book_dir / "chapters"
    ch_dir.mkdir(exist_ok=True)
    existing = sorted(ch_dir.glob("*.md"), key=cli.chapter_sort_key)
    max_num = max((int(m.group(1)) for f in existing if (m := re.match(r"^(\d+)", f.stem))), default=0)
    next_num = max(max_num, len(existing)) + 1
    next_file = ch_dir / f"{next_num:02d}.md"
    min_chars, max_chars = work["min_chars"], work["max_chars"]
    master_dir = ROOT / "masters" / work["meta"].get("master_id", "")
    title = work["meta"].get("title", book_dir.name)
    last_tail = existing[-1].read_text(encoding="utf-8")[-1600:] if existing else ""
    column = magazine_column(book_dir, existing)
    if column:  # 杂志：按栏目篇幅校验
        min_chars, max_chars = column["min"], column["max"]
    system_prompt, user_prompt = build_prompts(work, next_num, last_tail, column)

    if dry_run:
        chain = " -> ".join(f"{p['label']}:{p['model']}" for p in providers) or "(no provider configured)"
        print(f"[DRY-RUN] {book_dir.name}: would generate {next_file.name} via {chain} (chars {min_chars}-{max_chars})")
        return None

    attempts = env_int("LLM_MAX_ATTEMPTS", 2)
    sensitive = load_sensitive_words()
    llm_editorial = os.environ.get("EDITORIAL_LLM_REVIEW", "").strip() == "1"
    existing_titles = [
        f.read_text(encoding="utf-8").lstrip().split("\n", 1)[0].lstrip("# ").strip()
        for f in existing
    ] if work["meta"].get("anthology") else None
    for attempt in range(1, attempts + 1):
        raw, model = generate(user_prompt, system_prompt, providers)
        draft = strip_fences(raw)
        scan = cli.scan_text(draft)
        if scan["tells_per_1k"] > REWRITE_AI_TELLS:
            fix_prompt = (
                f"总编审兼作品安全官「衡文」初检发现以下稿件存在 AI 腔 ({scan['tells_per_1k']}/千字)，命中：{json.dumps(scan['hits'], ensure_ascii=False)}。\n"
                f"请在不改变人物设定、前后场景衔接与时代风俗的前提下，彻底动刀剔除这些 AI 腔与篇末说教升华句，直接输出修改后的完整 Markdown：\n\n{draft}"
            )
            raw, model = generate(fix_prompt, system_prompt, providers)
            draft = strip_fences(raw)

        def _validate_with_ctx(txt: str, lo: int, hi: int, sens: list[str]):
            return validate_draft(
                txt,
                lo,
                hi,
                sens,
                meta=work["meta"],
                last_tail=last_tail,
                existing_titles=existing_titles,
            )

        ok, reason, scan = _validate_with_ctx(draft, min_chars, max_chars, sensitive)
        critic_action = ""
        if ok and os.environ.get("LLM_CRITIC_REVIEW", "").strip() == "1":
            draft, critic_entry = lc.review_and_right_chapter(
                work, next_num, draft, last_tail, providers, generate, _validate_with_ctx,
                min_chars, max_chars, sensitive, root=ROOT,
            )
            scan = cli.scan_text(draft)
            critic_action = critic_entry.get("action", "")

        officer_verdict = "static_pass" if ok else "static_blocked"
        if ok and llm_editorial:
            ok, draft, rev_info = pg.run_llm_safety_review(
                book_dir,
                work["meta"],
                draft,
                last_tail=last_tail,
                min_chars=min_chars,
                max_chars=max_chars,
                sensitive=sensitive,
                existing_titles=existing_titles,
                max_ai_tells=MAX_AI_TELLS,
                generate_fn=lambda p, s: generate(p, s, providers),
                strip_fences_fn=strip_fences,
            )
            officer_verdict = rev_info.get("verdict", "pass")
            if not ok:
                reason = rev_info.get("reason", "总编审「衡文」二审未通过")
            else:
                scan = cli.scan_text(draft)

        entry = {"date": today_bjt(), "time": dt.datetime.now(BJT).strftime("%H:%M"), "work": book_dir.name,
                 "chapter": next_num, "attempt": attempt, "model": model,
                 "chars": scan["cjk_chars"], "ai_tells": scan["tells_per_1k"],
                 "safety_audit": officer_verdict,
                 **({"critic": critic_action} if critic_action else {})}
        if ok:
            next_file.write_text(draft + "\n", encoding="utf-8")
            append_log({**entry, "result": "published"})
            critic_tag = f", 枕书审读={critic_action}" if critic_action else ""
            print(f"{book_dir.name}: published {next_file.name} ({scan['cjk_chars']} chars, "
                  f"AI tells={scan['tells_per_1k']}/1k, safety={officer_verdict}{critic_tag}, attempt {attempt}/{attempts})")
            return next_file
        if master_dir.is_dir():
            with (master_dir / "SHAME_LOG.md").open("a", encoding="utf-8") as f:
                f.write(f"| {entry['date']} | 《{title}》第{next_num}篇/章草稿 | 云端生成被拦截（总编审「衡文」退稿）：{reason} | 已拦截未发布，须核对五维规范重写 |\n")
        append_log({**entry, "result": "blocked", "reason": reason})
        print(f"[BLOCKED] {book_dir.name} attempt {attempt}/{attempts}: {reason}")
    return None


def check_provider(label: str) -> int:
    """Send one tiny request to the named provider ("primary" / "fallback").

    Returns 0 on a non-empty reply, 1 if the provider is not configured or the call fails.
    Never prints the key; writes nothing to the repo.
    """
    import time
    p = next((x for x in build_providers() if x["label"] == label), None)
    if p is None:
        print(f"[CHECK] {label}: NOT CONFIGURED (API key secret is empty)")
        return 1
    t0 = time.time()
    try:
        reply = call_llm("只回复两个字：收到", "你是连通性测试助手。", p["base_url"], p["api_key"], p["model"])
    except Exception as e:
        print(f"[CHECK] {label}: FAIL model={p['model']} -> {type(e).__name__}: {str(e)[:160]}")
        return 1
    ok = bool(reply.strip())
    print(f"[CHECK] {label}: {'OK' if ok else 'EMPTY'} model={p['model']} "
          f"{time.time() - t0:.1f}s reply={reply.strip()[:20]!r}")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", choices=["primary", "fallback"], help="Connectivity check only; no chapter is written")
    args = ap.parse_args(argv)

    if args.check:
        return check_provider(args.check)

    providers = build_providers()
    if not providers and not args.dry_run:
        print("LLM_API_KEY / LLM_FALLBACK_API_KEY not set; skipping cloud draft (existing works remain untouched).")
        return 0

    site_cap = env_int("LLM_DAILY_LIMIT", 20)
    work_max = env_int("LLM_WORK_DAILY_MAX", 2)
    now_bjt = dt.datetime.now(BJT)
    day = now_bjt.strftime("%Y-%m-%d")
    if os.environ.get("LLM_SKIP_MONDAY") == "1" and is_monday_bjt(now_bjt):
        print(f"Today {day} is Monday (BJT); skipping scheduled update (周一休刊).")
        return 0
    log = load_log()
    works = load_works()
    if os.environ.get("LLM_SLOT_DEDUP") == "1":
        cur_hour = now_bjt.hour
        slot_min = min(env_int("LLM_SLOT_MIN_CHAPTERS", 5), max(1, len(works)))
        done_in_slot = slot_published_count(log, day, cur_hour)
        if done_in_slot >= slot_min:
            slot_name = "晚更(15:00-23:59)" if cur_hour >= 15 else "早更(00:00-14:59)"
            print(f"Today {day}: {slot_name} already published {done_in_slot} chapter(s) (>= {slot_min}); skipping backup trigger.")
            return 0
    plan = plan_run(works, log, day, site_cap, work_max, load_priority())
    print(f"Today {day}: {published_today(log, day)}/{site_cap} published site-wide; "
          f"this run will update {len(plan)} work(s): {', '.join(w['name'] for w in plan) or '-'}")
    for work in plan:
        try:
            write_next_chapter(work, providers, dry_run=args.dry_run)
        except Exception as e:  # network / API / parse errors must not stop other works or the build
            print(f"[ERROR] {work['name']}: cloud draft failed: {type(e).__name__}: {str(e)[:200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
