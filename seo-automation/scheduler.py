# -*- coding: utf-8 -*-
"""
Lightweight SEO daily scheduler (no elevated rights, reuses the startup vbs channel).
Checks every 60s; once past the daily run hour and not yet successful today, runs in order:
  1) seo_health.py         site health check
  2) gsc_report.py         read back GSC query data (safe skip without credentials)
  3) auto_draft_articles.py  turn eligible keywords into ready article drafts
  4) draft_journal.py      manual skeleton drafts for reference
  5) publish_articles.py --deploy  gate, render and publish approved drafts
No external links, no mailing. Repeated launches are blocked by the lock file.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
LOGS = BASE / "logs"
LOGS.mkdir(exist_ok=True)
LOCK = BASE / "logs" / "scheduler.lock"
STATE = LOGS / "last-run.json"
RUN_HOUR = 9
POLL_SEC = 60
PY = sys.executable


def log(msg):
    line = f"{datetime.now().isoformat(timespec='seconds')} {msg}"
    with (LOGS / "scheduler.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def _pid_alive(pid):
    if pid <= 0:
        return False
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            kernel32.CloseHandle(handle)
            return True
        return False
    except Exception:
        return False


def already_running():
    if LOCK.exists():
        try:
            pid = int(LOCK.read_text(encoding="utf-8").strip())
            if _pid_alive(pid):
                return True
        except (ValueError, OSError):
            pass
    LOCK.write_text(str(os.getpid()), encoding="utf-8")
    return False


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_state(d):
    STATE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def run_step(script, extra=None):
    cmd = [PY, str(BASE / script)] + (extra or [])
    p = subprocess.run(cmd, capture_output=True,
                       text=True, encoding="utf-8", cwd=str(BASE))
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    if already_running():
        log("scheduler already running, exit")
        return
    log("SEO scheduler started")
    try:
        while True:
            now = datetime.now()
            state = load_state()
            today = now.strftime("%Y-%m-%d")
            if now.hour >= RUN_HOUR and state.get("last_ok") != today:
                log(f"daily run {today}")
                hc, ho = run_step("seo_health.py")
                log(f"health exit={hc}")
                gc, go = run_step("gsc_report.py")
                log(f"gsc exit={gc}")
                ac, ao = run_step("auto_draft_articles.py")
                log(f"auto-draft exit={ac}")
                dc, do = run_step("draft_journal.py")
                log(f"draft exit={dc}")
                pc, po = run_step("publish_articles.py", ["--deploy"])
                log(f"publish exit={pc}")
                save_state({"last_ok": today, "health_exit": hc, "gsc_exit": gc,
                            "auto_exit": ac, "draft_exit": dc, "publish_exit": pc,
                            "at": now.isoformat(timespec="seconds")})
            time.sleep(POLL_SEC)
    finally:
        if LOCK.exists():
            LOCK.unlink()


if __name__ == "__main__":
    main()
