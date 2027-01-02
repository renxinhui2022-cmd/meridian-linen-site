# -*- coding: utf-8 -*-
"""
轻量 SEO 每日调度器（免提权，复用开机自启 vbs 通道）。
每 60 秒检查一次；当天到点（默认 09:00）且未成功跑过，则依次执行：
  1) seo_health.py   站点健康巡检
  2) draft_journal.py 起草待核对指南草稿
不做外链、不自动上线、不发信。重复启动由 lock 文件拦截。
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
    sp = Path(script)
    target = sp if sp.is_absolute() else BASE / sp
    cmd = [PY, str(target)] + (extra or [])
    try:
        p = subprocess.run(cmd, capture_output=True,
                           text=True, encoding="utf-8", errors="replace",
                           cwd=str(BASE))
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        # 单步异常不得中断整个调度器：记录错误并继续后续步骤
        return 999, f"run_step exception: {type(e).__name__}: {e}"


def main():
    if already_running():
        log("已有调度器在运行，退出")
        return
    log("SEO 调度器启动")
    try:
        while True:
            now = datetime.now()
            state = load_state()
            today = now.strftime("%Y-%m-%d")
            if now.hour >= RUN_HOUR and state.get("last_ok") != today:
                log(f"触发每日巡检 {today}")
                hc, ho = run_step("seo_health.py")
                log(f"health exit={hc}")
                deep_script = str(BASE.parent / "tools" / "audit_seo_deep.py")
                dc_deep, do_deep = run_step(deep_script)
                log(f"deep-audit exit={dc_deep}")
                gc, go = run_step("gsc_report.py")
                log(f"gsc exit={gc}")
                ac, ao = run_step("auto_draft_articles.py")
                log(f"auto-draft exit={ac}")
                dj, dj_out = run_step("draft_journal.py")
                log(f"draft exit={dj}")
                pc, po = run_step("publish_articles.py", ["--deploy"])
                log(f"publish exit={pc}")
                ic, io = run_step("indexnow_ping.py")
                log(f"indexnow exit={ic}")
                save_state({"last_ok": today, "health_exit": hc, "deep_exit": dc_deep,
                            "gsc_exit": gc, "auto_exit": ac, "draft_exit": dj,
                            "publish_exit": pc, "indexnow_exit": ic,
                            "at": now.isoformat(timespec="seconds")})
            time.sleep(POLL_SEC)
    finally:
        if LOCK.exists():
            LOCK.unlink()


if __name__ == "__main__":
    main()
