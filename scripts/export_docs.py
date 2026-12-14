#!/usr/bin/env python3
"""Export ``docs/文隽书屋说明书.md`` to a versioned self-contained HTML file in ``docs/export/``.

Never overwrites an existing versioned HTML export; extracts ``文档版本：vN`` from the markdown
header (or increments to the next free version suffix if needed).
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC_MD = ROOT / "docs" / "文隽书屋说明书.md"
EXPORT_DIR = ROOT / "docs" / "export"


def markdown_to_styled_html(md_text: str, title: str = "文隽书屋说明书") -> str:
    """Render GitHub-flavored Markdown (headings, tables, code blocks, lists, blockquotes) into clean HTML."""
    lines = md_text.replace("\r\n", "\n").splitlines()
    out: list[str] = []
    in_code = False
    code_lang = ""
    code_buf: list[str] = []
    table_buf: list[str] = []
    list_buf: list[str] = []

    def _inl(s: str) -> str:
        esc = html.escape(s)
        esc = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", esc)
        esc = re.sub(r"`([^`]+)`", r"<code>\1</code>", esc)
        esc = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', esc)
        return esc

    def _flush_table() -> None:
        nonlocal table_buf
        if not table_buf:
            return
        rows = [
            [cell.strip() for cell in r.strip().strip("|").split("|")]
            for r in table_buf
            if not re.match(r"^\s*\|?[\s:-]+\|", r)
        ]
        if rows:
            out.append("<table><thead><tr>" + "".join(f"<th>{_inl(c)}</th>" for c in rows[0]) + "</tr></thead><tbody>")
            for r in rows[1:]:
                out.append("<tr>" + "".join(f"<td>{_inl(c)}</td>" for c in r) + "</tr>")
            out.append("</tbody></table>")
        table_buf = []

    def _flush_list() -> None:
        nonlocal list_buf
        if not list_buf:
            return
        out.append("<ul>" + "".join(f"<li>{_inl(item)}</li>" for item in list_buf) + "</ul>")
        list_buf = []

    for line in lines:
        if line.strip().startswith("```"):
            _flush_table()
            _flush_list()
            if not in_code:
                in_code = True
                code_lang = line.strip()[3:].strip()
                code_buf = []
            else:
                in_code = False
                out.append(f'<pre data-lang="{html.escape(code_lang)}"><code>{html.escape(chr(10).join(code_buf))}</code></pre>')
            continue
        if in_code:
            code_buf.append(line)
            continue
        if line.strip().startswith("|"):
            _flush_list()
            table_buf.append(line)
            continue
        _flush_table()

        s = line.strip()
        if not s:
            _flush_list()
            continue
        if re.match(r"^[-*]\s+", s) or re.match(r"^\d+\.\s+", s):
            item_txt = re.sub(r"^(?:[-*]|\d+\.)\s+", "", s)
            list_buf.append(item_txt)
            continue
        _flush_list()

        if s == "---":
            out.append("<hr />")
        elif s.startswith("# "):
            out.append(f"<h1>{_inl(s[2:])}</h1>")
        elif s.startswith("## "):
            out.append(f"<h2>{_inl(s[3:])}</h2>")
        elif s.startswith("### "):
            out.append(f"<h3>{_inl(s[4:])}</h3>")
        elif s.startswith("> "):
            out.append(f"<blockquote>{_inl(s[2:])}</blockquote>")
        else:
            out.append(f"<p>{_inl(s)}</p>")

    _flush_table()
    _flush_list()

    body_html = "\n".join(out)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(title)}</title>
  <style>
    :root {{ --bg: #F8F4EC; --card: #FFFDF9; --ink: #241C16; --muted: #6C5D50; --brand: #8F4324; --border: #E4DAC8; }}
    body {{ margin: 0; padding: 32px 18px; background: var(--bg); color: var(--ink); font-family: "Noto Serif SC", "Songti SC", "Microsoft YaHei", serif; line-height: 1.78; }}
    main {{ max-width: 960px; margin: 0 auto; background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 36px 42px; box-shadow: 0 6px 24px rgba(36,28,22,0.05); }}
    h1 {{ font-size: 28px; color: var(--brand); border-bottom: 2px solid var(--border); padding-bottom: 12px; margin-top: 0; }}
    h2 {{ font-size: 20px; color: var(--brand); margin-top: 30px; border-left: 4px solid var(--brand); padding-left: 10px; }}
    h3 {{ font-size: 16.5px; margin-top: 20px; }}
    blockquote {{ margin: 14px 0; padding: 10px 16px; background: rgba(143,67,36,0.06); border-left: 3px solid var(--brand); color: var(--muted); }}
    code {{ background: rgba(36,28,22,0.07); padding: 2px 6px; border-radius: 4px; font-family: Consolas, monospace; font-size: 0.92em; }}
    pre {{ background: #231D19; color: #F5EFE6; padding: 14px 18px; border-radius: 8px; overflow-x: auto; line-height: 1.55; }}
    pre code {{ background: none; padding: 0; color: inherit; }}
    table {{ width: 100%; border-collapse: collapse; margin: 16px 0; font-size: 14px; }}
    th, td {{ border: 1px solid var(--border); padding: 8px 11px; text-align: left; vertical-align: top; }}
    th {{ background: rgba(143,67,36,0.08); font-weight: 700; }}
    hr {{ border: 0; border-top: 1px solid var(--border); margin: 26px 0; }}
    a {{ color: var(--brand); }}
  </style>
</head>
<body>
  <main>
{body_html}
  </main>
</body>
</html>
"""


def export_program_doc(doc_path: Path = DOC_MD, export_dir: Path = EXPORT_DIR) -> Path:
    """Export ``doc_path`` to ``docs/export/文隽书屋说明书_v<N>.html`` without overwriting older versions."""
    if not doc_path.exists():
        raise FileNotFoundError(f"Missing program manual: {doc_path}")
    md_text = doc_path.read_text(encoding="utf-8")
    m_ver = re.search(r"文档版本[：:]\s*v(\d+)", md_text, re.IGNORECASE)
    ver_num = int(m_ver.group(1)) if m_ver else 1

    export_dir.mkdir(parents=True, exist_ok=True)
    target = export_dir / f"文隽书屋说明书_v{ver_num}.html"
    while target.exists():
        ver_num += 1
        target = export_dir / f"文隽书屋说明书_v{ver_num}.html"

    html_out = markdown_to_styled_html(md_text, title=f"文隽书屋说明书 (v{ver_num})")
    target.write_text(html_out, encoding="utf-8")
    return target


def main() -> int:
    out_p = export_program_doc()
    print(f"Exported program documentation HTML -> {out_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
