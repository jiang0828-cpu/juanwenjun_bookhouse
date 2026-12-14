#!/usr/bin/env python3
"""Format purification and five-dimension compliance pre-check gate for Fanqie Novel.

Ensures every adapted chapter uploaded to Fanqie Writer Workspace is:
1. 100% pure plain text (zero Markdown `#`, `**`, `>`, `---`, `![...]`, or HTML residue);
2. Properly segmented for mobile reading and TTS audio slicing (no giant >550-char wall paragraphs);
3. Within the Fanqie gold chapter length window (default 1,800–3,200 CJK chars, target ~2,050–2,350);
4. Compliant with Wenjun Bookhouse's Chief Safety Officer '衡文' five-dimension redlines.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bookhouse_cli as cli  # noqa: E402
import publishing_guard as pg  # noqa: E402

MARKDOWN_RESIDUE_RE = re.compile(
    r"(?m)(?:^\s*#{1,6}\s+"
    r"|^\s*>\s+"
    r"|^\s*[-*_]{3,}\s*$"
    r"|\*\*[^*\n]+\*\*"
    r"|!\[[^\]]*\]\([^)]+\)"
    r"|\[[^\]]+\]\(https?://[^)]+\)"
    r"|`[^`\n]+`"
    r"|<script\b|</?[a-zA-Z][^>\n]*>)"
)

FANQIE_EXTRA_SENSITIVE = (
    "加群",
    "QQ群",
    "V信",
    "微信号",
    "公众号搜索",
    "打赏加更",
    "求月票",
    "起点中文",
    "晋江文学",
)


def strip_markdown_to_fanqie_text(markdown_text: str) -> tuple[str, str]:
    """Convert a Wenjun Bookhouse Markdown chapter into ``(clean_title, plain_body)``.

    Strips top-level ``#`` headings, section ``###`` markers, bold/italic markers,
    blockquotes, horizontal dividers, inline code, links, and embedded image tags.
    Raises ValueError if the input is empty or yields no body text.
    """
    if not isinstance(markdown_text, str) or not markdown_text.strip():
        raise ValueError("markdown_text must be a non-empty string")

    text = markdown_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    title = ""
    lines = text.splitlines()
    body_start = 0
    for idx, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            title = re.sub(r"^#+\s*", "", s).strip()
            body_start = idx + 1
        break

    raw_body = "\n".join(lines[body_start:]).strip()
    # Drop image blocks and horizontal rules
    raw_body = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", raw_body)
    raw_body = re.sub(r"(?m)^\s*[-*_]{3,}\s*$", "", raw_body)
    # Drop subheadings like '### 一' or '## 第二节' cleanly (or keep descriptive text without #)
    def _clean_subhead(match: re.Match[str]) -> str:
        sub = match.group(1).strip()
        if re.fullmatch(r"[一二三四五六七八九十百零\d]+", sub) or re.fullmatch(r"第[一二三四五六七八九十\d]+[节部分幕]", sub):
            return ""
        return sub

    raw_body = re.sub(r"(?m)^\s*#{2,6}\s+(.+)$", _clean_subhead, raw_body)
    # Strip blockquote markers while keeping quoted text (e.g. notice boards / rules in W-017)
    raw_body = re.sub(r"(?m)^\s*>\s?", "", raw_body)
    # Strip bold, italic, inline code, markdown links, HTML tags
    raw_body = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", raw_body)
    raw_body = re.sub(r"__([^_\n]+)__", r"\1", raw_body)
    raw_body = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", raw_body)
    raw_body = re.sub(r"`([^`\n]+)`", r"\1", raw_body)
    raw_body = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", raw_body)
    raw_body = re.sub(r"</?[a-zA-Z][^>\n]*>", "", raw_body)

    paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", raw_body):
        for ln in block.splitlines():
            clean_ln = re.sub(r"^[\u3000\t ]+", "", ln).strip()
            clean_ln = re.sub(r"^\s*[-*]\s+", "", clean_ln)
            if clean_ln:
                paragraphs.append(clean_ln)

    plain_body = "\n\n".join(paragraphs).strip()
    if not plain_body:
        raise ValueError("Markdown chapter produced an empty body after stripping formatting")
    return title, plain_body


def split_long_paragraphs_for_mobile(plain_body: str, max_para_cjk: int = 420) -> str:
    """Break overly dense paragraphs (> ``max_para_cjk`` CJK chars) at natural sentence boundaries."""
    out: list[str] = []
    for para in [p.strip() for p in plain_body.split("\n\n") if p.strip()]:
        if cli.count_cjk(para) <= max_para_cjk:
            out.append(para)
            continue
        sentences = re.split(r"(?<=[。！？…”’])", para)
        buf = ""
        target = max(180, max_para_cjk // 2)
        for sent in sentences:
            if not sent:
                continue
            buf += sent
            # Avoid splitting when quotes are unclosed
            open_q = buf.count("“") - buf.count("”")
            if cli.count_cjk(buf) >= target and open_q <= 0:
                out.append(buf.strip())
                buf = ""
        if buf.strip():
            if out and cli.count_cjk(buf) < 60:
                out[-1] = out[-1] + buf.strip()
            else:
                out.append(buf.strip())
    return "\n\n".join(out)


def validate_fanqie_chapter(
    title: str,
    plain_body: str,
    *,
    min_chars: int = 1650,
    max_chars: int = 3300,
    meta: dict[str, Any] | None = None,
    max_ai_tells: float = 1.0,
) -> dict[str, Any]:
    """Validate a single Fanqie-ready plain-text chapter across formatting, length, and safety."""
    errors: list[str] = []
    warnings: list[str] = []

    clean_title = (title or "").strip()
    if not clean_title:
        errors.append("缺少章节标题")
    elif not re.match(r"^第\s*\d+\s*章\s+\S+", clean_title):
        warnings.append(f"章节标题建议使用『第N章 标题』标准格式（当前：{clean_title}）")

    residue = [m.group(0).strip() for m in MARKDOWN_RESIDUE_RE.finditer(plain_body)]
    if residue:
        errors.append(f"正文残留 Markdown/HTML 标记：{residue[0][:40]}")

    cjk = cli.count_cjk(plain_body)
    if cjk < min_chars:
        errors.append(f"单章纯汉字 {cjk} 低于番茄推荐下限 {min_chars}")
    elif cjk > max_chars:
        errors.append(f"单章纯汉字 {cjk} 超出番茄推荐上限 {max_chars}")

    for kw in FANQIE_EXTRA_SENSITIVE:
        if kw in plain_body:
            errors.append(f"命中网文平台外链/导流禁词：{kw}")

    synthetic_md = f"# {clean_title or '第1章 待检'}\n\n{plain_body}"
    guard_rep = pg.audit_draft(
        synthetic_md,
        meta=meta or {"genre": "小说连载"},
        min_chars=0,
        max_chars=999999,
        max_ai_tells=max_ai_tells,
        scan_fn=cli.scan_text,
        strict=True,
    )
    for err in guard_rep["errors"]:
        errors.append(f"[{err['dimension']}] {err['message']}")
    for warn in guard_rep["warnings"]:
        warnings.append(f"[{warn['dimension']}] {warn['message']}")

    paras = [p.strip() for p in plain_body.split("\n\n") if p.strip()]
    over_long = sum(1 for p in paras if cli.count_cjk(p) > 550)
    if over_long:
        warnings.append(f"存在 {over_long} 个超 550 字大段，影响手机阅读与听书切分")

    return {
        "ok": len(errors) == 0,
        "title": clean_title,
        "cjk_chars": cjk,
        "non_ws_chars": len(re.sub(r"\s+", "", plain_body)),
        "paragraph_count": len(paras),
        "tells_per_1k": guard_rep["scan"]["tells_per_1k"],
        "errors": errors,
        "warnings": warnings,
    }


def audit_fanqie_package(pkg_dir: Path) -> dict[str, Any]:
    """Audit a complete exported Fanqie submission package directory."""
    pkg_dir = Path(pkg_dir)
    pkg_file = pkg_dir / "fanqie_package.json"
    if not pkg_file.exists():
        raise FileNotFoundError(f"Package manifest not found: {pkg_file}")

    manifest = json.loads(pkg_file.read_text(encoding="utf-8"))
    ch_dir = pkg_dir / "chapters_txt"
    errors: list[str] = []
    warnings: list[str] = []
    chapter_reports: list[dict[str, Any]] = []
    total_cjk = 0

    for item in manifest.get("chapters", []):
        txt_path = ch_dir / item["file"]
        if not txt_path.exists():
            errors.append(f"缺少章节文本文件：{item['file']}")
            continue
        body = txt_path.read_text(encoding="utf-8")
        rep = validate_fanqie_chapter(
            item["fanqie_title"],
            body,
            min_chars=int(manifest.get("min_chapter_chars", 1600)),
            max_chars=int(manifest.get("max_chapter_chars", 3300)),
            meta=manifest.get("source_meta"),
        )
        total_cjk += rep["cjk_chars"]
        for e in rep["errors"]:
            errors.append(f"{item['file']}: {e}")
        for w in rep["warnings"]:
            warnings.append(f"{item['file']}: {w}")
        chapter_reports.append({"seq": item["seq"], "file": item["file"], **rep})

    cover_rel = manifest.get("cover_file", "cover_600x800.jpg")
    cover_path = pkg_dir / cover_rel
    cover_ok = False
    cover_size = (0, 0)
    if not cover_path.exists():
        warnings.append(f"未找到 600x800 竖版封面文件：{cover_rel}")
    else:
        try:
            from PIL import Image

            with Image.open(cover_path) as im:
                cover_size = im.size
            if cover_size != (600, 800):
                errors.append(f"封面尺寸不符番茄规范：期望 (600, 800)，实际 {cover_size}")
            elif cover_path.stat().st_size > 5 * 1024 * 1024:
                errors.append("封面体积超过 5MB 上限")
            else:
                cover_ok = True
        except Exception as exc:  # pragma: no cover - defensive PIL error
            errors.append(f"封面图像读取失败：{exc}")

    min_book_cjk = int(manifest.get("target_min_book_cjk", 0))
    if min_book_cjk and total_cjk < min_book_cjk:
        errors.append(f"全书纯汉字 {total_cjk:,} 尚未达到目标签约门槛 {min_book_cjk:,}")

    return {
        "ok": len(errors) == 0,
        "work_id": manifest.get("work_id", ""),
        "title": manifest.get("selected_title", ""),
        "chapter_count": len(chapter_reports),
        "total_cjk": total_cjk,
        "cover_ok": cover_ok,
        "cover_size": cover_size,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "chapters": chapter_reports,
    }
