#!/usr/bin/env python3
"""Private Vault backup and public 3-chapter preview syndication isolation manager.

Prevents Fanqie Novel's web plagiarism crawler from flagging Wenjun Bookhouse's own
public GitHub / book.trialmatch.xin full-text pages during exclusive contract review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bookhouse_cli as cli  # noqa: E402


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def resolve_work_dir(work_id_or_slug: str, root: Path = ROOT) -> Path:
    """Locate ``works/<work_dir>`` by work ID (e.g. ``W-016``), folder name, or title."""
    target = (work_id_or_slug or "").strip()
    if not target:
        raise ValueError("work_id_or_slug cannot be empty")
    works_dir = Path(root) / "works"
    if (works_dir / target).is_dir():
        return works_dir / target
    for wdir in sorted(works_dir.iterdir()):
        if not wdir.is_dir():
            continue
        if wdir.name.startswith(f"{target}_"):
            return wdir
        meta_p = wdir / "meta.json"
        if meta_p.exists():
            meta = json.loads(meta_p.read_text(encoding="utf-8"))
            if meta.get("id") == target or meta.get("title") == target or meta.get("slug") == target:
                return wdir
    raise FileNotFoundError(f"Work not found under {works_dir}: {work_id_or_slug}")


def backup_to_vault(work_id_or_slug: str, *, root: Path = ROOT, vault_root: Path | None = None) -> dict[str, Any]:
    """Copy a work's full manuscript and metadata into ``vault/works/<work_dir>`` with SHA-256 verification."""
    root = Path(root)
    vault_base = Path(vault_root) if vault_root else (root / "vault" / "works")
    wdir = resolve_work_dir(work_id_or_slug, root=root)
    meta = json.loads((wdir / "meta.json").read_text(encoding="utf-8"))
    dst_dir = vault_base / wdir.name
    dst_ch_dir = dst_dir / "chapters"
    dst_ch_dir.mkdir(parents=True, exist_ok=True)

    for doc_name in ("meta.json", "BLUEPRINT.md", "LEDGER.md", "CRITIC_NOTES.md"):
        src_doc = wdir / doc_name
        if src_doc.exists():
            shutil.copy2(src_doc, dst_dir / doc_name)

    src_chapters = sorted((wdir / "chapters").glob("*.md"), key=cli.chapter_sort_key)
    if not src_chapters:
        raise ValueError(f"No markdown chapters found in {wdir / 'chapters'}")

    files_manifest: list[dict[str, Any]] = []
    total_words = 0
    for cf in src_chapters:
        dst_cf = dst_ch_dir / cf.name
        shutil.copy2(cf, dst_cf)
        src_sha = _sha256_file(cf)
        dst_sha = _sha256_file(dst_cf)
        if src_sha != dst_sha:
            raise RuntimeError(f"SHA-256 mismatch while backing up {cf.name}")
        raw = cf.read_text(encoding="utf-8", errors="replace")
        body = "\n".join(raw.splitlines()[1:]) if raw.lstrip().startswith("#") else raw
        words = cli.count_cjk(body)
        total_words += words
        files_manifest.append({
            "file": cf.name,
            "sha256": dst_sha,
            "bytes": dst_cf.stat().st_size,
            "cjk_chars": words,
        })

    manifest = {
        "work_id": meta.get("id", wdir.name),
        "work_dir": wdir.name,
        "title": meta.get("title", ""),
        "backed_up_at": cli.now_str(),
        "chapter_count": len(files_manifest),
        "total_cjk_chars": total_words,
        "chapters": files_manifest,
    }
    (dst_dir / "vault_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"vault_dir": str(dst_dir), **manifest}


def set_syndication_preview(
    work_id: str,
    *,
    enabled: bool,
    preview_chapters: int = 3,
    platform: str = "番茄小说",
    external_url: str = "",
    move_public_files: bool = False,
    rebuild_static: bool = False,
    root: Path = ROOT,
    vault_root: Path | None = None,
) -> dict[str, Any]:
    """Enable or disable public preview truncation for ``work_id``.

    Always creates/verifies a full SHA-256 backup in ``vault/`` before enabling preview mode.
    When ``move_public_files=True`` and ``enabled=True``, chapters after ``preview_chapters`` are
    removed from the public ``works/<dir>/chapters/`` folder (safely preserved in ``vault/``) so
    public Git pushes never expose full chapters. When ``enabled=False``, all chapters are restored
    from ``vault/`` if any were moved.
    """
    if preview_chapters < 1:
        raise ValueError("preview_chapters must be >= 1")

    root = Path(root)
    vault_base = Path(vault_root) if vault_root else (root / "vault" / "works")
    wdir = resolve_work_dir(work_id, root=root)
    meta = json.loads((wdir / "meta.json").read_text(encoding="utf-8"))
    wid = str(meta.get("id", work_id))
    vdir = vault_base / wdir.name
    manifest_p = vdir / "vault_manifest.json"

    if enabled:
        # Ensure vault has the complete manuscript before touching anything
        cur_chapters = sorted((wdir / "chapters").glob("*.md"), key=cli.chapter_sort_key)
        existing_vault_cnt = 0
        if manifest_p.exists():
            existing_vault_cnt = int(json.loads(manifest_p.read_text(encoding="utf-8")).get("chapter_count", 0))
        if len(cur_chapters) >= existing_vault_cnt:
            backup_info = backup_to_vault(wid, root=root, vault_root=vault_base)
        else:
            backup_info = json.loads(manifest_p.read_text(encoding="utf-8"))

        moved_files: list[str] = []
        if move_public_files:
            # Double-verify every file in vault before unlinking public chapter > preview_chapters
            vault_hashes = {c["file"]: c["sha256"] for c in backup_info["chapters"]}
            for idx, cf in enumerate(cur_chapters, start=1):
                if idx <= preview_chapters:
                    continue
                vcf = vdir / "chapters" / cf.name
                if not vcf.exists() or _sha256_file(vcf) != vault_hashes.get(cf.name):
                    raise RuntimeError(f"Aborting public truncation: vault copy unverified for {cf.name}")
                cf.unlink()
                moved_files.append(cf.name)
    else:
        moved_files = []
        backup_info = {}
        if manifest_p.exists():
            backup_info = json.loads(manifest_p.read_text(encoding="utf-8"))
            for item in backup_info.get("chapters", []):
                vcf = vdir / "chapters" / item["file"]
                dst_cf = wdir / "chapters" / item["file"]
                if vcf.exists() and not dst_cf.exists():
                    shutil.copy2(vcf, dst_cf)
                    moved_files.append(item["file"])

    cur_path = root / "curation.json"
    curation = json.loads(cur_path.read_text(encoding="utf-8-sig")) if cur_path.exists() else {"works": {}}
    curation.setdefault("works", {})
    w_cfg = curation["works"].setdefault(wid, {"listed": True, "auto_write": False, "badge": "完结"})
    if enabled:
        w_cfg["auto_write"] = False
        w_cfg["syndication"] = {
            "enabled": True,
            "platform": platform,
            "preview_chapters": preview_chapters,
            "external_url": external_url,
            "full_chapter_count": int(backup_info.get("chapter_count", 0)),
            "full_total_words": int(backup_info.get("total_cjk_chars", 0)),
        }
    else:
        if "syndication" in w_cfg:
            w_cfg["syndication"]["enabled"] = False
    curation["updated_at"] = cli.now_str()
    cur_path.write_text(json.dumps(curation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if rebuild_static and root == ROOT:
        cli.cmd_build_static(argparse.Namespace(safe=False, single_file=False))

    return {
        "work_id": wid,
        "enabled": enabled,
        "preview_chapters": preview_chapters,
        "moved_or_restored_files": moved_files,
        "full_chapter_count": backup_info.get("chapter_count", 0),
        "full_total_words": backup_info.get("total_cjk_chars", 0),
    }
