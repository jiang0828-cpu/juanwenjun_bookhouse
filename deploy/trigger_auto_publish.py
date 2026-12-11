#!/usr/bin/env python3
"""Alibaba Cloud cron watchdog: rescues missed GitHub Actions scheduled runs via workflow_dispatch."""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

BJT = timezone(timedelta(hours=8))

DEFAULT_REPO = os.environ.get("GITHUB_REPO", "jiang0828-cpu/juanwenjun_bookhouse")
DEFAULT_WORKFLOW = os.environ.get("GITHUB_WORKFLOW_FILE", "auto-publish.yml")
DEFAULT_WINDOW_MIN = 150


def load_env_file(path: str = "/etc/default/wenjun-feedback") -> None:
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def api_json(url: str, token: str = "", method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "wenjun-bookhouse-watchdog/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")

    last_err: Exception | None = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw.strip() else {})
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                body = json.loads(raw) if raw.strip() else {}
            except ValueError:
                body = {"message": raw[:200]}
            return e.code, body
        except OSError as e:
            last_err = e
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"GitHub API unreachable after 3 attempts: {last_err}")


def has_recent_write_run(runs: list[dict], now_utc: datetime, window_minutes: int = DEFAULT_WINDOW_MIN) -> dict | None:
    for r in runs:
        if r.get("event") not in ("schedule", "workflow_dispatch"):
            continue
        if r.get("conclusion") in ("cancelled", "skipped", "failure"):
            continue
        ts = r.get("created_at") or ""
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            continue
        age_min = (now_utc - dt).total_seconds() / 60.0
        if 0 <= age_min <= window_minutes:
            return r
    return None


def check_and_trigger(
    repo: str = DEFAULT_REPO,
    workflow: str = DEFAULT_WORKFLOW,
    token: str = "",
    window_minutes: int = DEFAULT_WINDOW_MIN,
    force: bool = False,
    now_utc: datetime | None = None,
) -> dict:
    now = now_utc or datetime.now(timezone.utc)
    if not force and now.astimezone(BJT).weekday() == 0:
        print("[WATCHDOG] Today is Monday (BJT); skipping scheduled dispatch per 周一除外 rule.")
        return {"triggered": False, "reason": "monday_off"}
    runs_url = f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/runs?per_page=10"
    if not force:
        status, data = api_json(runs_url, token=token)
        if status == 200:
            recent = has_recent_write_run(data.get("workflow_runs", []), now, window_minutes)
            if recent:
                msg = f"[WATCHDOG] OK: recent {recent.get('event')} run #{recent.get('id')} at {recent.get('created_at')}."
                print(msg)
                return {"triggered": False, "reason": "already_ran", "run_id": recent.get("id")}

    if not token:
        print("[WATCHDOG] Missed scheduled run detected, but GITHUB_TRIGGER_TOKEN is not configured; skipping dispatch.")
        return {"triggered": False, "reason": "no_token"}

    disp_url = f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/dispatches"
    st, body = api_json(disp_url, token=token, method="POST", payload={"ref": "main"})
    if st in (200, 204):
        print(f"[WATCHDOG] RESCUED: triggered workflow_dispatch on {repo} ({workflow}) at {now.isoformat()}.")
        return {"triggered": True, "status": st}
    print(f"[WATCHDOG] ERROR: dispatch failed HTTP {st}: {body}")
    return {"triggered": False, "reason": f"http_{st}", "detail": body}


def ensure_local_feedback_service(
    service_file: str = "/etc/systemd/system/wenjun-feedback.service",
    sync_script: str = "/usr/local/bin/wenjun_book_sync.sh",
    app_dir: str = "/var/www/wenjun_bookhouse",
) -> None:
    """Self-heal Aliyun feedback/curation daemon & sync script when upgraded via git pull."""
    import subprocess

    if not os.path.isfile(service_file):
        return
    if os.path.isfile(sync_script):
        try:
            with open(sync_script, encoding="utf-8") as f:
                cur_sh = f.read()
            if "wenjun-feedback.service" not in cur_sh:
                upgraded = (
                    "#!/usr/bin/env bash\n"
                    f"cd {app_dir} || exit 1\n"
                    'OLD_SVC_SHA=$(git rev-parse HEAD:deploy/feedback_server.py 2>/dev/null || echo "")\n'
                    "timeout 120 git fetch -q --depth 1 origin main && git reset -q --hard origin/main\n"
                    'NEW_SVC_SHA=$(git rev-parse HEAD:deploy/feedback_server.py 2>/dev/null || echo "")\n'
                    'if [ -n "$NEW_SVC_SHA" ] && [ "$OLD_SVC_SHA" != "$NEW_SVC_SHA" ]; then\n'
                    "  systemctl try-restart wenjun-feedback.service || true\n"
                    "fi\n"
                )
                with open(sync_script, "w", encoding="utf-8") as f:
                    f.write(upgraded)
                os.chmod(sync_script, 0o755)
        except OSError:
            pass
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    need_restart = False
    try:
        with opener.open("http://127.0.0.1:8781/api/curation", timeout=3) as resp:
            if resp.status != 200:
                need_restart = True
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            need_restart = True
    except OSError:
        need_restart = True
    if need_restart:
        subprocess.run(["systemctl", "restart", "wenjun-feedback.service"], check=False)


def main(argv: list[str] | None = None) -> int:
    ensure_local_feedback_service()
    load_env_file()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true", help="Trigger workflow_dispatch immediately regardless of recent runs")
    ap.add_argument("--window-minutes", type=int, default=DEFAULT_WINDOW_MIN)
    args = ap.parse_args(argv)
    token = os.environ.get("GITHUB_TRIGGER_TOKEN", "").strip()
    res = check_and_trigger(token=token, window_minutes=args.window_minutes, force=args.force)
    return 0 if res.get("triggered") or res.get("reason") in ("already_ran", "no_token") else 1


if __name__ == "__main__":
    raise SystemExit(main())
