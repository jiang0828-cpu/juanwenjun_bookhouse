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
  LLM_DAILY_LIMIT   Optional, max chapters published per Beijing-time day (default: 5)
  LLM_MAX_ATTEMPTS  Optional, drafts tried per run when a draft is blocked (default: 2)
  LLM_MIN_CHARS     Optional, min CJK chars of a chapter (default: 2500)
  LLM_MAX_CHARS     Optional, max CJK chars of a chapter (default: 5000)
  SENSITIVE_WORDS   Optional, extra blocked words separated by commas / newlines
                    (also read from sensitive_words.txt next to this script if present)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import urllib.request
from pathlib import Path

import bookhouse_cli as cli

ROOT = Path(__file__).resolve().parent
BJT = dt.timezone(dt.timedelta(hours=8))
MAX_AI_TELLS = 2.5  # per 1k chars, hard block
REWRITE_AI_TELLS = 1.5  # per 1k chars, triggers one rewrite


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


def validate_draft(text: str, min_chars: int, max_chars: int, sensitive: list[str]) -> tuple[bool, str, dict]:
    """Check a draft before publishing.

    Returns (ok, reason, scan). Blocks on: missing chapter heading, length outside
    [min_chars, max_chars], AI tells above MAX_AI_TELLS, or any sensitive word hit.
    """
    scan = cli.scan_text(text)
    if not text.lstrip().startswith("#"):
        return False, "缺少章节标题（应以 # 开头）", scan
    n = scan["cjk_chars"]
    if n < min_chars or n > max_chars:
        return False, f"字数 {n} 不在 {min_chars}–{max_chars} 范围内", scan
    if scan["tells_per_1k"] > MAX_AI_TELLS:
        return False, f"AI腔 {scan['tells_per_1k']}/千字 超标", scan
    hits = [w for w in sensitive if w in text]
    if hits:
        return False, f"命中敏感词 {len(hits)} 个", scan
    return True, "ok", scan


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


def next_serial_chapter(book_dir: Path, providers: list[dict], dry_run: bool = False) -> Path | None:
    ch_dir = book_dir / "chapters"
    existing = sorted(ch_dir.glob("*.md"))
    next_num = len(existing) + 1
    next_file = ch_dir / f"{next_num:02d}.md"
    min_chars = env_int("LLM_MIN_CHARS", 2500)
    max_chars = env_int("LLM_MAX_CHARS", 5000)

    master_dir = ROOT / "masters" / "luyao-fiction"
    soul = (master_dir / "MASTER_SOUL.md").read_text(encoding="utf-8")
    shame = (master_dir / "SHAME_LOG.md").read_text(encoding="utf-8")
    pain = (master_dir / "pain_map.md").read_text(encoding="utf-8")
    pleasure = (master_dir / "pleasure_map.md").read_text(encoding="utf-8")
    last_tail = existing[-1].read_text(encoding="utf-8")[-1600:] if existing else ""

    system_prompt = (
        "你是驻馆作家「原上石」，继承路遥现实主义内核（大时代与小人物命运咬合、金钱与劳动肌理、尊严与悲悯），"
        "同时具备2026年当代读者的强节奏可读性。严禁说教升华尾句、严禁‘不是…而是…’高频排比、严禁‘眸中闪过/五味杂陈’等AI腔。"
    )
    user_prompt = (
        f"请继续创作长篇连载《北坡的灯》第 {next_num} 章。\n"
        f"字数要求：3000–3800 汉字，以 `# 第X章 章节名` 开头，正文分段清晰，包含具体时间、金额、物象细节与自然对话。\n"
        f"只输出章节正文 Markdown，不要任何解释。\n\n"
        f"【作家灵魂与铁律】\n{soul}\n\n"
        f"【耻辱录（绝不可重犯）】\n{shame[-800:]}\n\n"
        f"【读者痛点与爽点】\n{pain[-600:]}\n{pleasure[-600:]}\n\n"
        f"【上一章结尾衔接】\n{last_tail}\n"
    )

    if dry_run:
        chain = " -> ".join(f"{p['label']}:{p['model']}" for p in providers) or "(no provider configured)"
        print(f"[DRY-RUN] Would generate {next_file.name} via {chain} (chars {min_chars}-{max_chars})")
        return None

    attempts = env_int("LLM_MAX_ATTEMPTS", 2)
    sensitive = load_sensitive_words()
    for attempt in range(1, attempts + 1):
        raw, model = generate(user_prompt, system_prompt, providers)
        draft = strip_fences(raw)
        scan = cli.scan_text(draft)
        if scan["tells_per_1k"] > REWRITE_AI_TELLS:
            fix_prompt = (
                f"以下初稿被检测出 AI 腔 ({scan['tells_per_1k']}/千字)，命中：{json.dumps(scan['hits'], ensure_ascii=False)}。\n"
                f"请在不改变人物与情节的前提下，彻底重写去掉这些 AI 腔和说教感，直接输出修改后的完整 Markdown：\n\n{draft}"
            )
            raw, model = generate(fix_prompt, system_prompt, providers)
            draft = strip_fences(raw)

        ok, reason, scan = validate_draft(draft, min_chars, max_chars, sensitive)
        entry = {"date": today_bjt(), "time": dt.datetime.now(BJT).strftime("%H:%M"), "work": book_dir.name,
                 "chapter": next_num, "attempt": attempt, "model": model,
                 "chars": scan["cjk_chars"], "ai_tells": scan["tells_per_1k"]}
        if ok:
            next_file.write_text(draft + "\n", encoding="utf-8")
            append_log({**entry, "result": "published"})
            print(f"Generated & passed checks ({scan['cjk_chars']} chars, AI tells={scan['tells_per_1k']}/1k, "
                  f"attempt {attempt}/{attempts}): {next_file.name}")
            return next_file
        with (master_dir / "SHAME_LOG.md").open("a", encoding="utf-8") as f:
            f.write(f"| {entry['date']} | 《北坡的灯》第{next_num}章草稿 | 云端生成被拦截：{reason} | 已拦截未发布，需强化具体细节重写 |\n")
        append_log({**entry, "result": "blocked", "reason": reason})
        print(f"[BLOCKED] attempt {attempt}/{attempts}: {reason}")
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

    limit = env_int("LLM_DAILY_LIMIT", 5)
    done = published_today(load_log(), today_bjt())
    if done >= limit and not args.dry_run:
        print(f"Daily limit reached ({done}/{limit}); skipping.")
        return 0

    book_dir = ROOT / "works" / "W-001_beipo-lights"
    if not book_dir.is_dir():
        print(f"Book dir missing: {book_dir.name}; skipping.")
        return 0
    try:
        next_serial_chapter(book_dir, providers, dry_run=args.dry_run)
    except Exception as e:  # network / API / parse errors must not break the build
        print(f"[ERROR] cloud draft failed: {type(e).__name__}: {str(e)[:200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
