import json
import msvcrt
import os
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
DATA.mkdir(exist_ok=True)
LOGS.mkdir(exist_ok=True)
OLLAMA = ROOT / "runtime" / "ollama" / "ollama.exe"
MODELS = ROOT / "runtime" / "models"
NOTIFY = ROOT / "notify.ps1"
LOCK_PATH = DATA / "watchdog.lock"
LOG_PATH = LOGS / "watchdog.log"
MODEL = "qwen2.5:7b"
LAST_REPORT = ""
LAST_HARVEST_WARN = 0
LAST_CHROME_START = 0
CHROME_COOLDOWN = 600  # 拉起冷却 10 分钟，冷却期内不再重复拉起后台 Chrome
PULL_PROCESS = None


def log(message):
    line = f"{datetime.now().isoformat(timespec='seconds')} {message}"
    if LOG_PATH.exists() and LOG_PATH.stat().st_size > 1_000_000:
        LOG_PATH.replace(LOG_PATH.with_suffix(".old.log"))
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def rotate_if_big(path, limit=2_000_000):
    """日志超阈值时轮转成 .old.log，避免单文件无限膨胀。"""
    try:
        if path.exists() and path.stat().st_size > limit:
            path.replace(path.with_suffix(".old.log"))
    except OSError:
        pass


def port_online(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            return True
    except OSError:
        return False


def paused(name):
    return (DATA / f"{name}.paused").exists()


def start_python(script):
    log_path = LOGS / f"{Path(script).stem}.log"
    rotate_if_big(log_path)
    handle = log_path.open("a", encoding="utf-8")
    subprocess.Popen([sys.executable, str(ROOT / script)], cwd=ROOT, stdin=subprocess.DEVNULL,
        stdout=handle, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), close_fds=True)
    log(f"started {script}")


def ollama_env():
    env = os.environ.copy()
    env["OLLAMA_MODELS"] = str(MODELS)
    return env


def start_ollama():
    if not OLLAMA.exists():
        log("Ollama executable missing; AI fallback remains active")
        return
    MODELS.mkdir(parents=True, exist_ok=True)
    rotate_if_big(LOGS / "ollama.log")
    log_path = (LOGS / "ollama.log").open("a", encoding="utf-8")
    subprocess.Popen([str(OLLAMA), "serve"], cwd=OLLAMA.parent, env=ollama_env(), stdin=subprocess.DEVNULL,
        stdout=log_path, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), close_fds=True)
    log("started Ollama")


def ensure_model():
    global PULL_PROCESS
    if PULL_PROCESS is not None:
        if PULL_PROCESS.poll() is None:
            return
        log(f"model pull finished with code {PULL_PROCESS.returncode}")
        PULL_PROCESS = None
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:11434/api/tags", timeout=3) as response:
            data = json.loads(response.read().decode("utf-8"))
        names = [item.get("name", "") for item in data.get("models", [])]
        if any(name == MODEL or name.startswith(MODEL + ":") for name in names):
            return
    except Exception:
        return
    log_path = (LOGS / "ollama-pull.log").open("a", encoding="utf-8")
    PULL_PROCESS = subprocess.Popen([str(OLLAMA), "pull", MODEL], cwd=OLLAMA.parent, env=ollama_env(),
        stdin=subprocess.DEVNULL, stdout=log_path, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), close_fds=True)
    log(f"pulling missing local model {MODEL}")


def notify(title, body):
    if not NOTIFY.exists():
        return
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(NOTIFY),
            "-Title", title, "-Body", body], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass


def daily_report():
    global LAST_REPORT
    current = datetime.now()
    today = current.date().isoformat()
    if current.hour != 20 or LAST_REPORT == today:
        return
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:8778/api/mail/state", timeout=5) as response:
            state = json.loads(response.read().decode("utf-8"))
        stats = state["reply_stats"]
        body = f"今日已发 {state['sent_today']}；待发送 {state['counts'].get('ready', 0)}；有效回信 {stats['replies']}；需求沟通中 {stats['collecting']}；待报价/PI {stats['pi_pending']}。"
        notify("采购雷达 · 每日开发漏斗", body)
        LAST_REPORT = today
        log("daily report sent")
    except Exception as exc:
        log(f"daily report failed: {exc}")


CHROME_CANDIDATES = [
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
HARVEST_LOG = DATA / "radar.log"


def chrome_path():
    for p in CHROME_CANDIDATES:
        try:
            if p and os.path.isfile(p):
                return p
        except Exception:
            continue
    return ""


def chrome_running():
    """按 CIM 进程表统计 chrome.exe 进程数；查询异常时保守视为在跑，避免误拉。"""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "@(Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\").Count"],
            capture_output=True, text=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        n = int((out.stdout or "0").strip() or "0")
        return n > 0
    except Exception:
        return True          # 查不到就当它在跑，避免反复拉起


def start_chrome():
    exe = chrome_path()
    if not exe:
        log("Chrome 未安装或路径变了，采集浏览器无法自启")
        return False
    # --no-startup-window：只把浏览器拉进后台跑插件，不弹窗口打扰人
    subprocess.Popen([exe, "--no-startup-window"], cwd=ROOT, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), close_fds=True)
    log("started Chrome (background, for Google harvest)")
    return True


def harvest_age_minutes():
    """radar.log 里最后一条「Google 搜索」距今多少分钟；没有记录返回 9999。"""
    try:
        if not HARVEST_LOG.exists():
            return 9999
        with HARVEST_LOG.open("rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 200_000))
            tail = f.read().decode("utf-8", "replace").splitlines()
        for line in reversed(tail):
            if "Google 搜索" in line:
                stamp = line[1:16] if line.startswith("[") else ""
                try:
                    when = datetime.strptime(stamp, "%m-%d %H:%M")
                    when = when.replace(year=datetime.now().year)
                except Exception:
                    return 0
                return max(0, (datetime.now() - when).total_seconds() / 60)
    except Exception:
        pass
    return 9999


def warn_if_harvest_stale():
    """浏览器在跑但 Google 采集超过 45 分钟没动静 —— 多半是插件被关了，提醒一次。"""
    global LAST_HARVEST_WARN
    if paused("browser"):
        return
    age = harvest_age_minutes()
    if age < 45:
        LAST_HARVEST_WARN = 0
        return
    now = time.time()
    if now - LAST_HARVEST_WARN < 7200:
        return
    LAST_HARVEST_WARN = now
    log("Google 采集已 %d 分钟没动静，请检查浏览器插件是否被停用" % int(age))
    notify("采购雷达 · Google 采集停摆",
           "浏览器在跑，但插件已 %d 分钟没回传结果。打开 Chrome 扩展页确认「采购雷达采集」是启用状态。"
           % int(age))


def main():
    global LAST_CHROME_START
    lock_handle = LOCK_PATH.open("a+b")
    if LOCK_PATH.stat().st_size == 0:
        lock_handle.write(b"\0")
        lock_handle.flush()
    try:
        lock_handle.seek(0)
        msvcrt.locking(lock_handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return
    log("watchdog started")
    while True:
        try:
            if not paused("radar") and not port_online(8777):
                start_python("monitor.py")
            if not paused("mailer") and not port_online(8778):
                start_python("mailer.py")
            if not port_online(11434):
                start_ollama()
            # Google 采集渠道：独立 try，出任何问题都只记录，绝不牵连雷达和邮件
            try:
                if not paused("browser"):
                    if not chrome_running() and time.time() - LAST_CHROME_START >= CHROME_COOLDOWN:
                        if start_chrome():
                            LAST_CHROME_START = time.time()
                warn_if_harvest_stale()
            except Exception as exc:
                log(f"browser guard skipped: {exc}")
            ensure_model()
            daily_report()
        except Exception as exc:
            log(f"watchdog cycle error: {exc}")
        time.sleep(60)


if __name__ == "__main__":
    main()
