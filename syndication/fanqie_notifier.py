#!/usr/bin/env python3
"""Multi-channel alert and status notification manager for Fanqie continuous operations.

Primary channel (default): Windows native desktop balloon/toast notification + local status log.
Optional channels (configured in ``syndication/config.local.json``):
- Feishu bot webhook (``feishu_webhook``)
- WeCom / Enterprise WeChat bot webhook (``wecom_webhook``)
- SMTP email alert (``smtp``)
"""
from __future__ import annotations

import datetime as dt
import json
import os
import smtplib
import subprocess
import urllib.request
from email.message import EmailMessage
from pathlib import Path
from typing import Any

SYNDICATION_DIR = Path(__file__).resolve().parent
RUNTIME_DIR = SYNDICATION_DIR / "runtime"
BJT = dt.timezone(dt.timedelta(hours=8))


def load_notifier_config(config_path: Path | None = None) -> dict[str, Any]:
    """Load notification configuration from ``config.local.json`` or ``config.example.json``."""
    candidates = (
        [Path(config_path)]
        if config_path
        else [SYNDICATION_DIR / "config.local.json", SYNDICATION_DIR / "config.example.json"]
    )
    for p in candidates:
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8-sig"))
                if isinstance(data, dict):
                    return data
            except (OSError, ValueError):
                continue
    return {"desktop_notification": True}


def _append_alert_log(level: str, title: str, message: str, runtime_dir: Path = RUNTIME_DIR) -> Path:
    runtime_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S")
    log_file = runtime_dir / "alerts.log"
    entry = f"[{stamp}] [{level.upper()}] {title} — {message.replace(chr(10), ' | ')}\n"
    with log_file.open("a", encoding="utf-8") as f:
        f.write(entry)
    return log_file


def send_windows_desktop_notification(title: str, message: str, *, timeout_ms: int = 6000) -> bool:
    """Display a non-blocking Windows system-tray balloon notification using built-in PowerShell."""
    if os.name != "nt":
        return False
    safe_title = (title or "文隽书屋·番茄工作站").replace("'", "''")[:60]
    safe_msg = (message or "").replace("'", "''")[:220]
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "Add-Type -AssemblyName System.Drawing; "
        "$n = New-Object System.Windows.Forms.NotifyIcon; "
        "$n.Icon = [System.Drawing.SystemIcons]::Information; "
        "$n.Visible = $true; "
        f"$n.ShowBalloonTip({int(timeout_ms)}, '{safe_title}', '{safe_msg}', [System.Windows.Forms.ToolTipIcon]::Info); "
        "Start-Sleep -Milliseconds 1200; "
        "$n.Dispose()"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _post_json_webhook(url: str, payload: dict[str, Any]) -> bool:
    if not url or not url.startswith(("https://", "http://")):
        return False
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except OSError:
        return False


def notify_alert(
    title: str,
    message: str,
    *,
    level: str = "info",
    config: dict[str, Any] | None = None,
    runtime_dir: Path = RUNTIME_DIR,
    allow_desktop: bool = True,
) -> dict[str, Any]:
    """Dispatch an operational alert to local logs, Windows desktop notification, and configured webhooks."""
    cfg = config if config is not None else load_notifier_config()
    log_path = _append_alert_log(level, title, message, runtime_dir=runtime_dir)

    channels_sent: list[str] = ["log"]
    if allow_desktop and cfg.get("desktop_notification", True):
        if send_windows_desktop_notification(title, message):
            channels_sent.append("windows_desktop")

    feishu_url = str(cfg.get("feishu_webhook") or "").strip()
    if feishu_url:
        if _post_json_webhook(feishu_url, {"msg_type": "text", "content": {"text": f"【{title}】\n{message}"}}):
            channels_sent.append("feishu")

    wecom_url = str(cfg.get("wecom_webhook") or "").strip()
    if wecom_url:
        if _post_json_webhook(wecom_url, {"msgtype": "text", "text": {"content": f"【{title}】\n{message}"}}):
            channels_sent.append("wecom")

    smtp_cfg = cfg.get("smtp")
    if isinstance(smtp_cfg, dict) and smtp_cfg.get("host") and smtp_cfg.get("to"):
        try:
            msg = EmailMessage()
            msg["Subject"] = f"[文隽书屋·番茄巡检] {title}"
            msg["From"] = str(smtp_cfg.get("from") or smtp_cfg.get("user") or "noreply@bookhouse.local")
            msg["To"] = str(smtp_cfg["to"])
            msg.set_content(message)
            with smtplib.SMTP_SSL(str(smtp_cfg["host"]), int(smtp_cfg.get("port", 465)), timeout=10) as srv:
                if smtp_cfg.get("user") and smtp_cfg.get("password"):
                    srv.login(str(smtp_cfg["user"]), str(smtp_cfg["password"]))
                srv.send_message(msg)
            channels_sent.append("smtp")
        except OSError:
            pass

    return {"log_path": str(log_path), "channels": channels_sent, "level": level}
