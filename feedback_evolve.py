#!/usr/bin/env python3
"""AI-driven reader feedback loop: collect -> diagnose -> revise chapters -> evolve master skills."""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bookhouse_cli as cli
import cloud_auto_write as cw
import publishing_guard as pg

ROOT = Path(__file__).resolve().parent
BJT = timezone(timedelta(hours=8))


def now_bjt_compact() -> str:
    return datetime.now(BJT).strftime("%Y%m%d_%H%M%S")


def pad_stamp(ts: object) -> str:
    s = str(ts or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$", s):
        return s + ":00"
    return s


def sync_remote_curation(root: Path, base_url: str) -> bool:
    """Pull newer shelf curation from main site (/api/curation) into repo curation.json before cloud writing."""
    if not base_url:
        return False
    origin = re.sub(r"/api/.*$", "", base_url.rstrip("/").split("?")[0])
    if not origin:
        return False
    url = f"{origin}/api/curation"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "wenjun-curation-sync/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"[WARN] Remote curation check skipped ({url}): {exc}")
        return False
    remote_cur = data.get("curation") if isinstance(data, dict) else None
    if not isinstance(remote_cur, dict) or not remote_cur.get("updated_at"):
        return False
    cur_file = root / "curation.json"
    local_ts = ""
    if cur_file.exists():
        try:
            local_raw = json.loads(cur_file.read_text(encoding="utf-8-sig"))
            if isinstance(local_raw, dict):
                local_ts = str(local_raw.get("updated_at") or "")
        except (OSError, ValueError):
            local_ts = ""
    if pad_stamp(remote_cur.get("updated_at")) <= pad_stamp(local_ts):
        return False
    cur_file.write_text(json.dumps(remote_cur, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[CURATION] Synced newer remote shelf curation ({local_ts or 'none'} -> {remote_cur['updated_at']}).")
    return True


def fetch_remote_feedback(base_url: str, token: str) -> list[dict]:
    if not base_url or not token:
        return []
    url = base_url.rstrip("/")
    if not url.endswith("/export"):
        url += "/api/feedback/export?pending=1" if "/api/feedback" not in url else "/export?pending=1"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "User-Agent": "wenjun-feedback-evolve/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data.get("items", []) if isinstance(data, dict) else []


def ack_remote_feedback(base_url: str, token: str, ids: list[int]) -> None:
    if not base_url or not token or not ids:
        return
    url = base_url.rstrip("/").split("?")[0]
    url = re.sub(r"/export$", "/ack", url)
    if not url.endswith("/ack"):
        url = url + ("/ack" if url.endswith("/api/feedback") else "/api/feedback/ack")
    body = json.dumps({"ids": ids}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        resp.read()


def merge_remote_into_local(fb_file: Path, remote_items: list[dict]) -> list[dict]:
    local = json.loads(fb_file.read_text(encoding="utf-8")) if fb_file.exists() else []
    seen = {(x.get("remote_id") or x.get("id"), x.get("work_id"), x.get("time"), x.get("comment")) for x in local}
    added = 0
    for item in remote_items:
        key = (item.get("id"), item.get("work_id"), item.get("time"), item.get("comment"))
        if key in seen:
            continue
        seen.add(key)
        entry = {**item, "remote_id": item.get("id"), "processed": False}
        local.insert(0, entry)
        added += 1
    if added:
        fb_file.write_text(json.dumps(local, ensure_ascii=False, indent=2), encoding="utf-8")
    return local


def extract_json_object(raw: str) -> dict:
    txt = cw.strip_fences(raw).strip()
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        raise ValueError("LLM did not return a JSON object")
    obj = json.loads(m.group(0))
    if not isinstance(obj, dict):
        raise ValueError("Expected JSON object")
    return obj


def find_work_dir(root: Path, work_id: str) -> Path | None:
    for d in sorted((root / "works").iterdir()):
        if d.is_dir() and (d.name == work_id or d.name.startswith(f"{work_id}_")):
            return d
    return None


def list_chapters(work_dir: Path) -> list[Path]:
    ch_dir = work_dir / "chapters"
    if not ch_dir.is_dir():
        return []
    return sorted(ch_dir.glob("*.md"), key=lambda p: (int(p.stem) if p.stem.isdigit() else 999999, p.name))


def diagnose_feedback_group(
    work_meta: dict,
    chapter_text: str,
    fb_items: list[dict],
    providers: list[dict],
) -> dict:
    fb_lines = []
    for f in fb_items:
        tags = "、".join(f.get("tags") or [])
        it = f"[{f['issue_type']}] " if f.get("issue_type") else ""
        fb_lines.append(f"- 评分 {f.get('rating', 8)}/10 | {it}标签: {tags or '无'} | 留言: {f.get('comment', '')}")

    sys_prompt = (
        "你是文隽书屋主编。请根据读者针对具体章节的反馈，给出冷静、可执行的文本诊断与作家技能提炼。"
        "只输出合法 JSON，不要输出多余解释。"
    )
    user_prompt = (
        f"作品：《{work_meta.get('title', '')}》（{work_meta.get('genre', '')}，作者：{work_meta.get('author_display', '')}）\n\n"
        f"【读者反馈（共 {len(fb_items)} 条）】\n" + "\n".join(fb_lines) + "\n\n"
        f"【当前章节正文（节选前2500字）】\n{chapter_text[:2500]}\n\n"
        "请输出严格 JSON，字段如下：\n"
        "{\n"
        '  "needs_revision": true/false,  // 仅当存在明确细节硬伤、逻辑漏洞、明显拖沓或低分(<=6)具体批评时为 true\n'
        '  "revision_focus": ["具体要改的细节/逻辑/台词点1", "..."],  // 若无需修改则 []\n'
        '  "positive_techniques": ["值得沉淀到作家基因库的具体写法1", "..."],  // 可为 []\n'
        '  "negative_pitfalls": ["需记入避坑图谱的写作禁忌1", "..."],  // 可为 []\n'
        '  "master_rule": "若暴露出长期共性短板，提炼1条写入作家MASTER_SOUL.md的简练铁律；否则空字符串"\n'
        "}"
    )
    raw, _ = cw.generate(user_prompt, sys_prompt, providers)
    return extract_json_object(raw)


def revise_chapter_text(
    work_dir: Path,
    work_meta: dict,
    chapter_path: Path,
    diagnosis: dict,
    master_soul: str,
    providers: list[dict],
) -> tuple[str, str]:
    orig = chapter_path.read_text(encoding="utf-8")
    ledger_path = work_dir / "LEDGER.md"
    ledger = ledger_path.read_text(encoding="utf-8")[:1500] if ledger_path.exists() else ""
    focus = "\n".join(f"- {x}" for x in diagnosis.get("revision_focus", []))
    sys_prompt = (
        f"你是{work_meta.get('author_display', '驻馆作家')}。\n"
        "【个人文风与铁律】\n" + master_soul[:1800] + "\n\n"
        "【硬性约束】\n"
        "1. 保留原章第一行 `# 标题` 及主线情节与前后章衔接，只针对诊断指出的细节、逻辑、台词或节奏做局部精修；\n"
        "2. 2024–2026 三年不碰（故事年代保持 2023 年及以前）；\n"
        "3. 严禁 AI 腔套话（如“那一刻”“突然明白了”“不仅……而且……”等）；\n"
        "4. 直接输出修订后的完整章节 Markdown 正文，不要加任何前言或解释。"
        + pg.editorial_prompt_guardrail(work_meta)
    )
    user_prompt = (
        f"【作品四账本/设定（不得违背）】\n{ledger}\n\n"
        f"【本次需重点修正的问题】\n{focus}\n\n"
        f"【原章正文】\n{orig}"
    )
    raw, model_tag = cw.generate(user_prompt, sys_prompt, providers)
    return cw.strip_fences(raw).strip() + "\n", model_tag


def validate_revision(orig: str, revised: str, meta: dict | None = None) -> tuple[bool, str]:
    orig_words = len(re.sub(r"\s+", "", orig))
    rev_words = len(re.sub(r"\s+", "", revised))
    if rev_words < max(200, int(orig_words * 0.70)) or rev_words > int(orig_words * 1.40) + 120:
        return False, f"字数波动过大（原 {orig_words} -> 改后 {rev_words}）"
    first_line = revised.lstrip().splitlines()[0] if revised.strip() else ""
    if not first_line.startswith("# "):
        return False, "缺少章节一级标题（# 标题）"
    orig_scan = cli.scan_text(orig)
    rev_scan = cli.scan_text(revised)
    cap = min(1.8, max(1.5, orig_scan["tells_per_1k"] + 0.3))
    if rev_scan["tells_per_1k"] > cap or rev_scan["tells_per_1k"] > 2.0:
        return False, f"AI腔超标（{rev_scan['tells_per_1k']}/千字 > {cap:.1f}）"
    rep = pg.audit_draft(revised, meta=meta, max_ai_tells=cap, scan_fn=cli.scan_text)
    if not rep["ok"]:
        return False, f"总编审「衡文」复审拦截：{rep['reason']}"
    return True, f"通过总编审「衡文」复审（{rev_words}字，AI腔 {rev_scan['tells_per_1k']}/千字）"


def append_unique_bullets(path: Path, header: str, items: list[str]) -> int:
    clean_items = [x.strip() for x in items if isinstance(x, str) and x.strip()]
    if not clean_items:
        return 0
    existing = path.read_text(encoding="utf-8") if path.exists() else f"# {path.stem}\n"
    added = []
    for item in clean_items:
        if item not in existing:
            added.append(f"- {item}")
    if not added:
        return 0
    if header and header not in existing:
        existing = existing.rstrip() + f"\n\n{header}\n"
    else:
        existing = existing.rstrip() + "\n"
    path.write_text(existing + "\n".join(added) + "\n", encoding="utf-8")
    return len(added)


def evolve_master_skills(root: Path, master_id: str, diagnosis: dict) -> dict:
    mdir = root / "masters" / master_id
    if not mdir.is_dir():
        return {"gene": 0, "pain": 0, "soul": 0}
    day = datetime.now(BJT).strftime("%Y-%m-%d")
    gene_n = append_unique_bullets(mdir / "gene_bank.md", f"## 读者高赞技法沉淀（{day}）", diagnosis.get("positive_techniques", []))
    pain_n = append_unique_bullets(mdir / "pain_map.md", f"## 读者反馈避坑规则（{day}）", diagnosis.get("negative_pitfalls", []))
    rule = (diagnosis.get("master_rule") or "").strip()
    soul_n = append_unique_bullets(mdir / "MASTER_SOUL.md", "## 读者反馈迭代铁律", [rule] if rule else [])
    return {"gene": gene_n, "pain": pain_n, "soul": soul_n}


def run_feedback_evolution(
    root: Path = ROOT,
    mode: str = "apply",
    remote_url: str = "",
    admin_token: str = "",
    dry_run: bool = False,
) -> dict:
    curation_synced = sync_remote_curation(root, remote_url) if (remote_url and not dry_run) else False
    fb_file = root / "feedback.json"
    remote_items = fetch_remote_feedback(remote_url, admin_token) if (remote_url and admin_token) else []
    all_fb = merge_remote_into_local(fb_file, remote_items) if remote_items else (
        json.loads(fb_file.read_text(encoding="utf-8")) if fb_file.exists() else []
    )
    pending = [x for x in all_fb if not x.get("processed")]
    if not pending:
        print("No pending reader feedback to evolve.")
        return {"groups": 0, "revised": 0, "skills_updated": 0, "curation_synced": curation_synced}

    providers = cw.build_providers()
    if not providers:
        print("LLM_API_KEY / LLM_FALLBACK_API_KEY not set; skipping AI feedback evolution.")
        return {"groups": 0, "revised": 0, "skills_updated": 0, "curation_synced": curation_synced}

    grouped: dict[tuple[str, int], list[dict]] = {}
    for item in pending:
        wid = str(item.get("work_id", "")).strip()
        if not wid:
            continue
        ch_idx = int(item.get("chapter_idx") or 1)
        grouped.setdefault((wid, ch_idx), []).append(item)

    revised_count = 0
    skills_count = 0
    acked_remote_ids: list[int] = []

    for (wid, ch_idx), items in grouped.items():
        wdir = find_work_dir(root, wid)
        if not wdir or not (wdir / "meta.json").exists():
            continue
        meta = json.loads((wdir / "meta.json").read_text(encoding="utf-8"))
        chapters = list_chapters(wdir)
        ch_path = chapters[ch_idx - 1] if 1 <= ch_idx <= len(chapters) else (chapters[0] if chapters else None)
        if not ch_path:
            continue

        orig_text = ch_path.read_text(encoding="utf-8")
        master_id = meta.get("master_id", "luyao-fiction")
        soul_path = root / "masters" / master_id / "MASTER_SOUL.md"
        master_soul = soul_path.read_text(encoding="utf-8") if soul_path.exists() else ""

        diag = diagnose_feedback_group(meta, orig_text, items, providers)
        if dry_run:
            print(f"[DRY-RUN] {wid} ch{ch_idx}: needs_revision={diag.get('needs_revision')} focus={diag.get('revision_focus')}")
            continue

        sk = evolve_master_skills(root, master_id, diag)
        skills_count += sk["gene"] + sk["pain"] + sk["soul"]

        if diag.get("needs_revision") and diag.get("revision_focus"):
            rev_text, model_tag = revise_chapter_text(wdir, meta, ch_path, diag, master_soul, providers)
            ok, msg = validate_revision(orig_text, rev_text, meta=meta)
            if ok:
                ts = now_bjt_compact()
                if mode == "apply":
                    hist_dir = wdir / "history"
                    hist_dir.mkdir(parents=True, exist_ok=True)
                    (hist_dir / f"{ch_path.stem}_{ts}.md").write_text(orig_text, encoding="utf-8")
                    ch_path.write_text(rev_text, encoding="utf-8")
                    rev_log = wdir / "REVISION_LOG.md"
                    focus_str = "；".join(diag.get("revision_focus", []))
                    entry = f"- **{datetime.now(BJT).strftime('%Y-%m-%d %H:%M')}** | `{ch_path.name}` | {msg} | 模型 `{model_tag}` | 依据 {len(items)} 条反馈：{focus_str}\n"
                    prev_log = rev_log.read_text(encoding="utf-8") if rev_log.exists() else f"# 《{meta.get('title', wid)}》章节精修日志\n\n"
                    rev_log.write_text(prev_log + entry, encoding="utf-8")
                    revised_count += 1
                    print(f"[REVISED] {wid}/{ch_path.name}: {msg}")
                else:
                    draft_dir = wdir / "drafts"
                    draft_dir.mkdir(parents=True, exist_ok=True)
                    (draft_dir / f"{ch_path.stem}_rev_{ts}.md").write_text(rev_text, encoding="utf-8")
                    print(f"[DRAFTED] {wid}/drafts/{ch_path.stem}_rev_{ts}.md: {msg}")
            else:
                print(f"[BLOCKED] {wid}/{ch_path.name} revision rejected: {msg}")

        for it in items:
            it["processed"] = True
            if it.get("remote_id"):
                acked_remote_ids.append(int(it["remote_id"]))

    if not dry_run:
        fb_file.write_text(json.dumps(all_fb, ensure_ascii=False, indent=2), encoding="utf-8")
        if acked_remote_ids and remote_url and admin_token:
            ack_remote_feedback(remote_url, admin_token, acked_remote_ids)
    return {"groups": len(grouped), "revised": revised_count, "skills_updated": skills_count, "curation_synced": curation_synced}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Evolve chapters and master skills from reader feedback")
    ap.add_argument("--mode", choices=["apply", "draft"], default=os.environ.get("AUTO_REVISE_MODE", "apply"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    res = run_feedback_evolution(
        root=ROOT,
        mode=args.mode,
        remote_url=os.environ.get("FEEDBACK_REMOTE_URL", "").strip(),
        admin_token=os.environ.get("FEEDBACK_ADMIN_TOKEN", "").strip(),
        dry_run=args.dry_run,
    )
    print(f"Feedback evolution summary: {res}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
