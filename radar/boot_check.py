# -*- coding: utf-8 -*-
"""
开机体检：登录后由计划任务拉起，核对雷达 / 邮件中心 / 本地 AI / 线上站点 / 队列库存。
- 核心服务离线或站点打不开 => FAIL；局部退化 => WARN；其余 => PASS。
- 详细结果追加到 logs/boot_check.log，最新快照写 data/boot_latest.json，并弹系统通知。
- 只读检查，不改动业务数据；服务拉起由 watchdog.py 负责，本脚本只等待与核对。
"""
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime, date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
LOGS.mkdir(exist_ok=True)
DATA.mkdir(exist_ok=True)
NOTIFY = ROOT / "notify.ps1"

SERVICES = [
    ("雷达采集", 8777),
    ("邮件中心", 8778),
    ("本地 AI", 11434),
]
MAILER_STATE = "http://127.0.0.1:8778/api/mail/state"
SITE_URL = "https://meridianlinens.com/"
WAIT_CORE_SECONDS = 90   # 给 watchdog 拉起核心服务的最长等待
POLL_EVERY = 10

# 禁代理直连：本地回环与线上站点都不走 7890 代理，避免代理规则干扰回环访问
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_json(url, timeout=8):
    with _opener.open(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def port_online(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3):
            return True
    except OSError:
        return False


def http_head(url, timeout=15):
    try:
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "Meridian-BootCheck/1.0"})
        with _opener.open(req, timeout=timeout) as r:
            return r.status, None
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception as e:
        return None, str(e)


def today_start_ts():
    d = date.today()
    return datetime(d.year, d.month, d.day).timestamp()


def main():
    started = datetime.now()
    lines = []
    fails, warns, oks = [], [], []
    detail = {"time": started.isoformat(timespec="seconds"), "services": {}, "mail": {}, "radar": {}, "site": {}}

    def log(line):
        lines.append(line)

    # 1. 核心服务：先给 watchdog 一点拉起时间，再轮询
    deadline = time.time() + WAIT_CORE_SECONDS
    core = ["雷达采集", "邮件中心"]
    online = {}
    while time.time() < deadline:
        for name, port in SERVICES:
            online[name] = port_online(port)
        if all(online[n] for n in core):
            break
        time.sleep(POLL_EVERY)

    for name, port in SERVICES:
        up = online.get(name, port_online(port))
        detail["services"][name] = {"port": port, "online": up}
        if up:
            oks.append(f"{name}在线")
            log(f"[svc] {name}:{port} 在线")
        else:
            if name == "本地 AI":
                warns.append(f"{name}离线(AI 兜底仍可用)")
                log(f"[svc] {name}:{port} 离线(WARN)")
            else:
                fails.append(f"{name}离线")
                log(f"[svc] {name}:{port} 离线(FAIL)")

    # 2. 邮件中心状态（服务在线才取）
    state = None
    if online.get("邮件中心"):
        try:
            state = http_json(MAILER_STATE, timeout=8)
            cfg = state.get("config", {})
            counts = state.get("counts", {})
            reply = state.get("reply_stats", {}) or {}
            detail["mail"] = {
                "auto_send": cfg.get("auto_send"),
                "reply_monitor": cfg.get("reply_monitor"),
                "auto_followup": cfg.get("auto_followup"),
                "sent_today": state.get("sent_today"),
                "counts": counts,
                "reply_stats": reply,
                "last_sent_at": state.get("last_sent_at", ""),
                "mailbox_configured": state.get("mailbox_configured"),
                "missing_identity": state.get("missing_identity"),
            }
            log(f"[mail] auto_send={cfg.get('auto_send')} reply={cfg.get('reply_monitor')} "
                f"followup={cfg.get('auto_followup')} sent_today={state.get('sent_today')}")
            log(f"[mail] queue={counts} reply={reply}")
            log(f"[mail] last_sent={state.get('last_sent_at','')} mailbox_configured={state.get('mailbox_configured')} "
                f"missing_identity={state.get('missing_identity')}")

            if state.get("missing_identity"):
                warns.append("发信身份未填全(姓名/公司)")
            if state.get("mailbox_configured") is False:
                warns.append("邮箱发信链路未配置好")
            if cfg.get("auto_send") is False:
                warns.append("自动发信处于关闭状态")
            if not cfg.get("reply_monitor"):
                warns.append("回信监控处于关闭状态")
            held = counts.get("held", 0) + counts.get("review", 0)
            if held:
                log(f"[mail] 待人工确认 held/review={held}")
        except Exception as e:
            fails.append("邮件中心状态接口取不到")
            log(f"[mail] 状态接口异常: {e} (FAIL)")

    # 3. 队列库存（直读库，服务在不在都能看历史）
    try:
        mdb = sqlite3.connect(DATA / "mailer.db")
        mdb.row_factory = sqlite3.Row
        qstatus = dict(mdb.execute("SELECT status,COUNT(*) n FROM queue GROUP BY status").fetchall())
        ready_no_email = mdb.execute(
            "SELECT COUNT(*) FROM queue WHERE status='ready' AND (email='' OR email IS NULL)").fetchone()[0]
        recent = mdb.execute(
            "SELECT created_at,outcome,substr(email,1,28),substr(detail,1,40) FROM logs ORDER BY id DESC LIMIT 5").fetchall()
        n_reply = mdb.execute("SELECT COUNT(*) FROM replies").fetchone()[0]
        n_conv = mdb.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        n_supp = mdb.execute("SELECT COUNT(*) FROM suppression").fetchone()[0]
        detail["mail"].update({"ready_no_email": ready_no_email, "replies": n_reply,
                                "conversations": n_conv, "suppression": n_supp})
        log(f"[queue] status={qstatus} ready无邮箱={ready_no_email} replies={n_reply} conv={n_conv} supp={n_supp}")
        for row in recent:
            log(f"[logs] {row[0]} {row[1]} {row[2]} {row[3]}")
        if ready_no_email:
            warns.append(f"待发队列 {ready_no_email} 条缺邮箱")
        uncertain = qstatus.get("uncertain", 0) + qstatus.get("failed", 0)
        if uncertain:
            warns.append(f"失败/待确认队列 {uncertain} 条需人工看")
        mdb.close()
    except Exception as e:
        log(f"[queue] 读库失败: {e}")

    # 4. 雷达库存
    try:
        rdb = sqlite3.connect(DATA / "radar.db")
        total, with_email = rdb.execute(
            "SELECT COUNT(*),SUM(email<>'') FROM leads WHERE IFNULL(archived,0)=0").fetchone()
        today_new = rdb.execute(
            "SELECT COUNT(*) FROM leads WHERE IFNULL(archived,0)=0 AND first_seen>=?", (today_start_ts(),)).fetchone()[0]
        detail["radar"] = {"total": total, "with_email": with_email, "today_new": today_new}
        log(f"[radar] 线索总数={total} 带邮箱={with_email} 今日新增={today_new}")
        if today_new == 0:
            warns.append("雷达今日暂无新增线索")
        rdb.close()
    except Exception as e:
        log(f"[radar] 读库失败: {e}")

    # 5. 线上站点
    code, err = http_head(SITE_URL)
    detail["site"] = {"url": SITE_URL, "status": code, "error": err}
    if code == 200:
        oks.append("线上站点可访问")
        log(f"[site] {SITE_URL} -> 200")
    else:
        fails.append("线上站点打不开")
        log(f"[site] {SITE_URL} -> status={code} err={err} (FAIL)")

    # 6. 汇总分级
    if fails:
        level = "FAIL"
    elif warns:
        level = "WARN"
    else:
        level = "PASS"

    summary = f"{'、'.join(oks)}" if oks else ""
    problems = fails + warns
    detail["level"] = level
    detail["summary"] = summary
    detail["problems"] = problems

    # 落日志
    with (LOGS / "boot_check.log").open("a", encoding="utf-8") as f:
        f.write(f"\n===== {started.isoformat(timespec='seconds')}  level={level} =====\n")
        for line in lines:
            f.write(line + "\n")
    (DATA / "boot_latest.json").write_text(
        json.dumps(detail, ensure_ascii=False, indent=2), encoding="utf-8")

    # 弹窗通知（精简，详细看日志）
    if level == "PASS":
        title = "开机体检 · 采购系统正常"
        body = f"雷达/邮件/AI 在线；站点正常。{summary}"
    else:
        title = f"开机体检 · {level}，{len(problems)} 项需关注"
        body = "；".join(problems[:4])
    try:
        if NOTIFY.exists():
            subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(NOTIFY),
                 "-Title", title, "-Body", body],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass

    print(level)
    for line in lines:
        print(line)
    sys.exit(1 if level == "FAIL" else 0)


if __name__ == "__main__":
    main()
