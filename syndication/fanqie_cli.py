#!/usr/bin/env python3
"""Unified CLI hub for Wenjun Bookhouse -> Fanqie Writer Workspace automation.

Examples:
  python syndication/fanqie_cli.py diagnose --work W-016 --level lv0
  python syndication/fanqie_cli.py adapt --work W-016 --level lv0
  python syndication/fanqie_cli.py vault-backup --work W-016
  python syndication/fanqie_cli.py preview-toggle --work W-016 --enable --preview-chapters 3
  python syndication/fanqie_cli.py login-init
  python syndication/fanqie_cli.py import-db --work W-016 --mode completion_sign
  python syndication/fanqie_cli.py bind-book --work W-016 --book-id 7390000000000000000
  python syndication/fanqie_cli.py patrol --dry-run
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from syndication import fanqie_adapter as adp  # noqa: E402
from syndication import fanqie_analytics as fa  # noqa: E402
from syndication import fanqie_guard as fg  # noqa: E402
from syndication import fanqie_publisher as fp  # noqa: E402
from syndication import vault_manager as vm  # noqa: E402

DEFAULT_DB = ROOT / "syndication" / "runtime" / "fanqie_state.sqlite"


def build_parser() -> argparse.ArgumentParser:
    """Build argument parser for all Fanqie automation subcommands."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(DEFAULT_DB), help="Path to fanqie_state.sqlite")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_diag = sub.add_parser("diagnose", help="Diagnose work eligibility and signing gap for Fanqie")
    p_diag.add_argument("--work", default="ALL", help="Work ID (e.g. W-016) or ALL")
    p_diag.add_argument("--level", default="lv0", choices=["lv0", "lv1", "lv2"])

    p_adapt = sub.add_parser("adapt", help="Smart-split chapters, generate 600x800 cover & CTR package")
    p_adapt.add_argument("--work", required=True)
    p_adapt.add_argument("--level", default="lv0", choices=["lv0", "lv1", "lv2"])
    p_adapt.add_argument("--target-chars", type=int, default=2150)

    p_aud = sub.add_parser("audit-pkg", help="Audit an exported Fanqie package directory")
    p_aud.add_argument("--work", required=True)

    p_vb = sub.add_parser("vault-backup", help="Back up full manuscript into private vault/ with SHA-256 manifest")
    p_vb.add_argument("--work", required=True)

    p_pt = sub.add_parser("preview-toggle", help="Toggle public 3-chapter preview truncation for anti-plagiarism safety")
    p_pt.add_argument("--work", required=True)
    g_pt = p_pt.add_mutually_exclusive_group(required=True)
    g_pt.add_argument("--enable", action="store_true")
    g_pt.add_argument("--disable", action="store_true")
    p_pt.add_argument("--preview-chapters", type=int, default=3)
    p_pt.add_argument("--external-url", default="")
    p_pt.add_argument("--move-public-files", action="store_true", help="Move chapter 4+ files out of public works/ into vault/")
    p_pt.add_argument("--rebuild-static", action="store_true", help="Immediately rebuild dist/index.html & dist/data.json")

    p_li = sub.add_parser("login-init", help="Open persistent browser profile for one-time QR login")
    p_li.add_argument("--wait-seconds", type=int, default=180)

    p_im = sub.add_parser("import-db", help="Register adapted package into local SQLite scheduling database")
    p_im.add_argument("--work", required=True)
    p_im.add_argument("--mode", choices=["completion_sign", "serialized_schedule"], default=None)
    p_im.add_argument("--book-id", default="")
    p_im.add_argument("--daily-chapters", type=int, default=2)

    p_bb = sub.add_parser("bind-book", help="Bind created Fanqie Book ID to a registered work")
    p_bb.add_argument("--work", required=True)
    p_bb.add_argument("--book-id", required=True)

    p_pa = sub.add_parser("patrol", help="Run daily autonomous queue refill & health patrol")
    p_pa.add_argument("--work", default="")
    p_pa.add_argument("--dry-run", action="store_true")
    p_pa.add_argument("--no-desktop-notify", action="store_true")

    p_da = sub.add_parser("dashboard", help="Print and refresh STATUS_DASHBOARD.md")

    p_ev = sub.add_parser("evolve-metrics", help="Diagnose retention metrics and feed insights into Master brains")
    p_ev.add_argument("--work", required=True)

    return ap


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = build_parser().parse_args(argv)
    db_path = Path(args.db)

    if args.cmd == "diagnose":
        targets = []
        if args.work.upper() == "ALL":
            for mp in sorted((ROOT / "works").glob("*/meta.json")):
                m = json.loads(mp.read_text(encoding="utf-8"))
                if m.get("status") == "completed" or m.get("id") in ("W-016", "W-017", "W-018", "W-013", "W-011"):
                    targets.append(m["id"])
        else:
            targets = [args.work]
        for wid in targets:
            rep = adp.diagnose_work_for_fanqie(wid, author_level=args.level)
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "adapt":
        res = adp.adapt_work_to_fanqie(args.work, author_level=args.level, target_chars=args.target_chars)
        aud = res["audit"]
        st = "PASS" if aud["ok"] else "FAIL"
        print(
            f"[{st}] Exported Fanqie package -> {res['package_dir']}\n"
            f"  Title: 《{res['manifest']['selected_title']}》 | Chapters: {aud['chapter_count']} | "
            f"Pure CJK: {aud['total_cjk']:,} | Cover: {aud['cover_size']} | "
            f"Errors: {aud['error_count']} | Warnings: {aud['warning_count']}"
        )
        for e in aud["errors"][:10]:
            print(f"  [ERR ] {e}")
        return 0 if aud["ok"] else 1

    if args.cmd == "audit-pkg":
        wdir = vm.resolve_work_dir(args.work)
        pkg_dir = ROOT / "vault" / "packages" / wdir.name
        aud = fg.audit_fanqie_package(pkg_dir)
        print(json.dumps({k: v for k, v in aud.items() if k != "chapters"}, ensure_ascii=False, indent=2))
        return 0 if aud["ok"] else 1

    if args.cmd == "vault-backup":
        info = vm.backup_to_vault(args.work)
        print(f"Vault backup verified: {info['vault_dir']} ({info['chapter_count']} chapters, {info['total_cjk_chars']:,} CJK chars)")
        return 0

    if args.cmd == "preview-toggle":
        res = vm.set_syndication_preview(
            args.work,
            enabled=bool(args.enable),
            preview_chapters=args.preview_chapters,
            external_url=args.external_url,
            move_public_files=args.move_public_files,
            rebuild_static=args.rebuild_static,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "login-init":
        station = fp.FanqieBrowserStation()
        res = station.interactive_login(wait_seconds=args.wait_seconds)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["logged_in"] else 1

    conn = fp.init_state_db(db_path)
    try:
        if args.cmd == "import-db":
            wdir = vm.resolve_work_dir(args.work)
            pkg_dir = ROOT / "vault" / "packages" / wdir.name
            res = fp.import_package_to_db(
                conn,
                pkg_dir,
                mode=args.mode,
                fanqie_book_id=args.book_id,
                daily_chapters=args.daily_chapters,
            )
            fp.render_status_dashboard(conn, db_path.parent / "STATUS_DASHBOARD.md")
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if args.cmd == "bind-book":
            wdir = vm.resolve_work_dir(args.work)
            meta = json.loads((wdir / "meta.json").read_text(encoding="utf-8"))
            wid = meta["id"]
            conn.execute("UPDATE books SET fanqie_book_id = ? WHERE work_id = ?", (args.book_id.strip(), wid))
            conn.commit()
            fp.render_status_dashboard(conn, db_path.parent / "STATUS_DASHBOARD.md")
            print(f"Bound {wid} -> Fanqie Book ID {args.book_id.strip()}")
            return 0

        if args.cmd == "patrol":
            res = fp.run_daily_patrol(
                conn,
                work_id=args.work,
                dry_run=args.dry_run,
                allow_desktop_notify=not args.no_desktop_notify,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if args.cmd == "dashboard":
            md = fp.render_status_dashboard(conn, db_path.parent / "STATUS_DASHBOARD.md")
            print(md)
            return 0

        if args.cmd == "evolve-metrics":
            res = fa.sync_insights_to_bookhouse(conn, args.work)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
