#!/usr/bin/env python3
"""Headless 24/7 Cloud Auto-Writer for Wenjun Bookhouse (standard library only).

Runs in GitHub Actions or any Linux cron when LLM_API_KEY is configured.
If LLM_API_KEY is missing, exits 0 cleanly without modifying any files.

Environment variables:
  LLM_API_KEY   Required for generation (OpenAI-compatible Bearer token)
  LLM_BASE_URL  Optional (default: https://api.openai.com/v1)
  LLM_MODEL     Optional (default: gpt-4o)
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

ROOT = Path(__file__).resolve().parent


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


def next_serial_chapter(book_dir: Path, api_key: str, base_url: str, model: str, dry_run: bool = False) -> Path | None:
    ch_dir = book_dir / "chapters"
    existing = sorted(ch_dir.glob("*.md"))
    next_num = len(existing) + 1
    next_file = ch_dir / f"{next_num:02d}.md"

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
        f"字数要求：3000–3800 汉字，以 `# 第X章 章节名` 开头，正文分段清晰，包含具体时间、金额、物象细节与自然对话。\n\n"
        f"【作家灵魂与铁律】\n{soul}\n\n"
        f"【耻辱录（绝不可重犯）】\n{shame[-800:]}\n\n"
        f"【读者痛点与爽点】\n{pain[-600:]}\n{pleasure[-600:]}\n\n"
        f"【上一章结尾衔接】\n{last_tail}\n"
    )

    if dry_run:
        print(f"[DRY-RUN] Would generate {next_file} using model={model} via {base_url}")
        return None

    draft = call_llm(user_prompt, system_prompt, base_url, api_key, model)
    scan = cli.scan_text(draft)
    if scan["tells_per_1k"] > 1.5:
        fix_prompt = (
            f"以下初稿被检测出 AI 腔 ({scan['tells_per_1k']}/千字)，命中：{json.dumps(scan['hits'], ensure_ascii=False)}。\n"
            f"请在不改变人物与情节的前提下，彻底重写去掉这些 AI 腔和说教感，直接输出修改后的完整 Markdown：\n\n{draft}"
        )
        draft = call_llm(fix_prompt, system_prompt, base_url, api_key, model)
        scan = cli.scan_text(draft)

    if scan["tells_per_1k"] > 2.5:
        today = dt.datetime.now().strftime("%Y-%m-%d")
        with (master_dir / "SHAME_LOG.md").open("a", encoding="utf-8") as f:
            f.write(f"| {today} | 《北坡的灯》第{next_num}章草稿 | 云端生成 AI腔={scan['tells_per_1k']}/千字 超标拦截 | 已拦截未发布，需强化具体细节重写 |\n")
        print(f"[BLOCKED] Draft rejected due to AI tells={scan['tells_per_1k']}/1k")
        return None

    next_file.write_text(draft + "\n", encoding="utf-8")
    print(f"Generated & passed scan ({scan['cjk_chars']} chars, AI tells={scan['tells_per_1k']}/1k): {next_file}")
    return next_file


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    api_key = os.environ.get("LLM_API_KEY", "").strip()
    base_url = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").strip()
    model = os.environ.get("LLM_MODEL", "gpt-4o").strip()

    if not api_key and not args.dry_run:
        print("LLM_API_KEY not set; skipping cloud draft (existing works remain untouched).")
        return 0

    book_dir = ROOT / "works" / "W-001_beipo-lights"
    if book_dir.is_dir():
        next_serial_chapter(book_dir, api_key, base_url, model, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
