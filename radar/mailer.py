import csv
import hashlib
import json
import re
import sqlite3
import ssl
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from categories import CATEGORY_ORDER, CATEGORIES, classify as classify_category, label as category_label, normalize as normalize_category, order_index
from mail_templates import CATEGORY_NAMES, LANGUAGE_NAMES, TEMPLATE_VERSION, category_for, clean_company, language_for, render_email
from local_ai import health as ai_health
from reply_automation import complete_reply_read, export_reply_progress, ingest_replies, init_reply_tables, next_reply_to_read, on_mail_sent, reply_stats, watchlist
import mailbox_smtp
import docs_center

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "out"
DATA.mkdir(exist_ok=True)
OUT.mkdir(exist_ok=True)
DB_PATH = DATA / "mailer.db"
CONFIG_PATH = ROOT / "mail_config.json"
RADAR_CFG_PATH = ROOT / "config.json"
RADAR_DB = DATA / "radar.db"
DEFAULT_CATEGORY_SETTINGS = {"enabled": True, "daily_limit": 4, "min_interval_minutes": 15, "minimum_score": 80}
# 具体数值写在 mail_config.json 的 categories 里；这里只留结构，没配的品类自动继承全局值
DEFAULT_CATEGORIES = {}
DEFAULT_CONFIG = {
    "sender_name": "", "company_name": "", "website": "", "whatsapp": "", "test_recipient": "",
    "auto_send": False, "auto_followup": True, "reply_monitor": True,
    "local_ai_enabled": True, "ai_model": "qwen2.5:7b", "ai_timeout_seconds": 90,
    "min_interval_minutes": 15, "daily_limit": 12,
    "start_hour": 9, "end_hour": 18, "minimum_score": 80, "weekdays_only": True,
    "categories": DEFAULT_CATEGORIES,
    "mailbox": {"transport": "extension", "smtp_host": "", "smtp_port": 587, "smtp_ssl": False,
                "imap_host": "", "imap_port": 993, "username": "", "password": "",
                "from_email": "", "from_name": ""},
}
CONFIG_LOCK = threading.Lock()
DB_LOCK = threading.Lock()
LAST_EXTENSION_POLL = 0.0
# 任何两封自动邮件之间至少间隔 90 秒，避免三个品类同时开火显得像群发
GLOBAL_MIN_GAP_SECONDS = 90


def now():
    return datetime.now().isoformat(timespec="seconds")


def category_settings(config, category):
    """取某个品类的有效配置，缺字段回落到默认值和全局值。"""
    raw = (config.get("categories") or {}).get(category) or {}
    merged = dict(DEFAULT_CATEGORY_SETTINGS)

    def _int(value, default):
        """0 是合法值（间隔 0、门槛 0），只有缺失/空串才回落到默认。"""
        if value is None or value == "":
            return default
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    merged["daily_limit"] = _int(config.get("daily_limit"), 10) // max(1, len(CATEGORY_ORDER))
    merged["min_interval_minutes"] = _int(config.get("min_interval_minutes"), 15)
    merged["minimum_score"] = _int(config.get("minimum_score"), 80)
    merged.update({k: v for k, v in raw.items() if v is not None})
    merged["enabled"] = bool(merged.get("enabled"))
    merged["daily_limit"] = max(1, min(50, int(merged["daily_limit"])))
    merged["min_interval_minutes"] = max(0, min(240, int(merged["min_interval_minutes"])))
    merged["minimum_score"] = max(0, min(100, int(merged["minimum_score"])))
    return merged


def _ramp_phase(config):
    """预热爬坡：按首个生产发送日起算天数，返回当天有效的额度/门槛/间隔。未启用或未起锚返回 None。"""
    ramp = config.get("ramp") or {}
    if not ramp.get("enabled", False):
        return None
    start = str(ramp.get("start_date") or "").strip()
    if not start:
        day = 1  # 尚未锚定首日：先按第 1 天档位热身
    else:
        try:
            day = (datetime.now() - datetime.fromisoformat(start)).days + 1
        except Exception:
            return None
    schedule = ramp.get("schedule") or []
    if not schedule:
        return None
    picked = schedule[-1]
    for step in schedule:
        lo, hi = step.get("days", [1, 999])
        if int(lo) <= day <= int(hi):
            picked = step
            break
    return {
        "daily_limit": max(1, int(picked.get("daily_limit", config.get("daily_limit", 12)))),
        "minimum_score": max(0, int(picked.get("minimum_score", config.get("minimum_score", 80)))),
        "min_interval_minutes": max(0, int(picked.get("min_interval_minutes", config.get("min_interval_minutes", 15)))),
        "ramp_day": max(1, day),
    }


def ramp_settings(config, category):
    """品类配置叠加预热爬坡后的有效额度/门槛/间隔。"""
    base = category_settings(config, category)
    rp = _ramp_phase(config)
    if not rp:
        return base
    return {**base, "daily_limit": rp["daily_limit"], "minimum_score": rp["minimum_score"],
            "min_interval_minutes": rp["min_interval_minutes"], "ramp_day": rp["ramp_day"]}


def _mark_ramp_start():
    """首封生产发送成功后锚定爬坡起始日（保留 schedule，不覆盖）。"""
    cfg = load_config()
    ramp = dict(cfg.get("ramp") or {})
    if not str(ramp.get("start_date") or "").strip():
        ramp["start_date"] = datetime.now().date().isoformat()
        save_config({"ramp": ramp})


def category_keys(config):
    seen = list(CATEGORY_ORDER)
    for key in (config.get("categories") or {}):
        key = normalize_category(key)
        if key and key not in seen:
            seen.append(key)
    return seen


def sanitize_categories(raw):
    """把前端传来的品类配置收敛成合法结构，未知键丢弃、数值夹到安全范围。"""
    config = load_config()
    existing = config.get("categories") or {}
    cleaned = {}
    for cat, values in (raw or {}).items():
        cat = normalize_category(str(cat))
        if cat not in existing and cat not in CATEGORIES:
            continue
        base = category_settings(config, cat)
        values = values if isinstance(values, dict) else {}
        if "enabled" in values:
            base["enabled"] = bool(values["enabled"])
        for key, lo, hi in (("daily_limit", 1, 50), ("min_interval_minutes", 0, 240), ("minimum_score", 0, 100)):
            if key in values:
                try:
                    base[key] = max(lo, min(hi, int(values[key])))
                except Exception:
                    base[key] = base[key]
        cleaned[cat] = {"enabled": bool(base["enabled"]), "daily_limit": int(base["daily_limit"]),
                        "min_interval_minutes": int(base["min_interval_minutes"]),
                        "minimum_score": int(base["minimum_score"])}
    return {**existing, **cleaned}


def load_config():
    with CONFIG_LOCK:
        current = dict(DEFAULT_CONFIG)
        if CONFIG_PATH.exists():
            current.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        return current


def save_config(patch):
    with CONFIG_LOCK:
        current = dict(DEFAULT_CONFIG)
        if CONFIG_PATH.exists():
            current.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        current.update(patch)
        CONFIG_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        return current


class AutoCloseConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def db():
    conn = sqlite3.connect(DB_PATH, timeout=20, factory=AutoCloseConnection)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS queue(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dedup_key TEXT UNIQUE NOT NULL,
            category TEXT NOT NULL, language TEXT NOT NULL,
            score INTEGER DEFAULT 0, company TEXT, email TEXT NOT NULL,
            subject TEXT, body TEXT, website TEXT, phone TEXT,
            source_row INTEGER, status TEXT DEFAULT 'ready',
            attempts INTEGER DEFAULT 0, created_at TEXT, claimed_at TEXT,
            sent_at TEXT, error TEXT DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_mail_queue ON queue(status, score DESC, id);
        CREATE INDEX IF NOT EXISTS idx_mail_email ON queue(email, status);
        CREATE TABLE IF NOT EXISTS logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            queue_id INTEGER, email TEXT, outcome TEXT, detail TEXT, created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS suppression(
            email TEXT PRIMARY KEY, reason TEXT, created_at TEXT
        );
        """)
        init_reply_tables(conn)
        docs_center.init_docs_db()
        conn.execute("UPDATE queue SET status='uncertain', error='程序重启时上一封结果未知，已停止自动重试。' WHERE status='sending'")


def valid_email(email):
    return bool(re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", (email or "").strip()))


# 退信/系统类邮箱：不主动开发，避免把信发给邮件系统自己
JUNK_MAIL = (
    "noreply", "no-reply", "no-replay", "donotreply", "do-not-reply", "do-not-replay",
    "postmaster", "abuse@", "bounce@", "unsubscribe", "majordomo", "mailer-daemon",
    "mailerdaemon", "newsletter@", "accounts@", "team@", "hello@example",
)

# 一次性/临时邮箱域名黑名单（CC0 公共领域，本地内置快照 data/disposable_domains.txt）
def _load_disposable():
    p = DATA / "disposable_domains.txt"
    out = set()
    try:
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                d = line.strip().lower()
                if d and not d.startswith("#"):
                    out.add(d)
    except Exception:  # noqa: BLE001
        pass
    return out


DISPOSABLE_DOMAINS = _load_disposable()


def disposable_email(email):
    domain = (email or "").split("@")[-1].strip().lower()
    return bool(domain) and domain in DISPOSABLE_DOMAINS


_MX_CACHE = {}
_MX_LOCK = threading.Lock()
_MX_SSL = ssl.create_default_context()
_MX_SSL.check_hostname = False
_MX_SSL.verify_mode = ssl.CERT_NONE


def _radar_proxy():
    try:
        if RADAR_CFG_PATH.exists():
            return json.loads(RADAR_CFG_PATH.read_text(encoding="utf-8")).get("proxy") or ""
    except Exception:  # noqa: BLE001
        return ""
    return ""


def junk_email(email):
    e = (email or "").lower()
    if any(j in e for j in JUNK_MAIL):
        return True
    return disposable_email(email)


def domain_mx_ok(email):
    """查收件域是否有 MX 邮件记录（公开 DoH，走本机代理；任何异常都放行，不误杀）。

    返回：False 仅当域名明确无 MX；查不到/超时/解析失败一律按 True 处理（fail-open）。
    结果按域名缓存，避免批量同步时重复查询。
    """
    domain = (email or "").split("@")[-1].strip().lower()
    if not domain:
        return True
    with _MX_LOCK:
        if domain in _MX_CACHE:
            return _MX_CACHE[domain]
    ok = True
    try:
        qs = urllib.parse.urlencode({"name": domain, "type": "MX"})
        req = urllib.request.Request(
            "https://cloudflare-dns.com/dns-query?" + qs,
            headers={"User-Agent": "radar-mx-check/1.0", "Accept": "application/dns-json"})
        proxy = _radar_proxy()
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}) if proxy else
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=_MX_SSL))
        data = json.loads(opener.open(req, timeout=6).read().decode())
        answer = data.get("Answer") or []
        if data.get("Status") == 0 and answer:
            ok = any(a.get("type") == 15 for a in answer)
        # Status=3 (NXDOMAIN) 或 Answer 为空 -> 无 MX，判 False
        elif data.get("Status") == 3:
            ok = False
    except Exception:  # noqa: BLE001
        ok = True
    with _MX_LOCK:
        _MX_CACHE[domain] = ok
    return ok


def needs_review(notes):
    text = (notes or "").lower()
    return any(k in text for k in ["oem", "制造商", "manufacturer", "fabrication", "fertigt", "производ", "завод", "hersteller", "üretici"])


def upsert_lead(conn, *, raw_category, name, email, phone, website, notes, score, source_row=0):
    email = (email or "").strip()
    if not valid_email(email):
        return False
    category = category_for(raw_category)
    lang = language_for(website, (name or "") + " " + (notes or ""))
    company = clean_company(name, website)
    config = load_config()
    subject, body = render_email(category, lang, company, config)
    key = hashlib.sha256(f"{email.lower()}|{category}|{TEMPLATE_VERSION}".encode()).hexdigest()[:20]
    if needs_review(notes):
        status, error = "review", "疑似制造商或同行，默认不外发。"
    elif not category_settings(config, category)["enabled"]:
        status, error = "off_category", "品类已停发：仅做酒店布草，不再自动外发。"
    elif int(score or 0) < category_settings(config, category)["minimum_score"]:
        status, error = "held", "低于该品类自动发送最低分数。"
    elif junk_email(email):
        status, error = "held", "系统/退信/一次性邮箱，不主动开发。"
    else:
        status, error = "ready", ""
    cur = conn.execute("""INSERT OR IGNORE INTO queue
        (dedup_key,category,language,score,company,email,subject,body,website,phone,source_row,status,created_at,error)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (key, category, lang, int(score or 0), company, email, subject, body, website, phone or "", source_row, status, now(), error))
    return cur.rowcount > 0


def sync_sources():
    """把雷达里「有邮箱」的线索全部同步进发信队列（不再只认 buyer 一路）。

    哪些来源可以进队列由 mail_config.json 的 import_sources 控制；没写默认
    buyer/ted/uk/news/wb（都是机构买家或已核实邮箱的采购信号），地图名录 osm
    默认不进，避免把大众点评式的泛商户拉进来群发。
    """
    inserted = 0
    config = load_config()
    allow = [str(s).strip().lower() for s in
             (config.get("import_sources") or ["buyer", "ted", "uk", "news", "wb"]) if str(s).strip()]
    with DB_LOCK, db() as conn:
        snapshot = ROOT / "mail_queue.json"
        if snapshot.exists():
            for row in json.loads(snapshot.read_text(encoding="utf-8")):
                raw_category = row.get("_category") or row.get("品类")
                inserted += upsert_lead(conn, raw_category=raw_category, name=row.get("企业/页面"), email=row.get("收件邮箱"),
                    phone=row.get("电话/WhatsApp"), website=row.get("官网"), notes=row.get("错误/备注", "") + " " + row.get("_source_page", ""),
                    score=row.get("分数", 0), source_row=row.get("来源行号", 0))
        if RADAR_DB.exists() and allow:
            radar = sqlite3.connect(f"file:{RADAR_DB.as_posix()}?mode=ro", uri=True, timeout=5)
            radar.row_factory = sqlite3.Row
            try:
                cols = [r["name"] for r in radar.execute("PRAGMA table_info(leads)")]
                cat_expr = "COALESCE(category,'')" if "category" in cols else "''"
                marks = ",".join("?" * len(allow))
                sql = ("SELECT subreddit,title,body,url,score,email,phone,website,org,source,%s AS category "
                       "FROM leads WHERE IFNULL(email,'')<>'' AND lower(COALESCE(source,'')) IN (%s)"
                       % (cat_expr, marks))
                for r in radar.execute(sql, allow).fetchall():
                    raw = (r["category"] or "").strip()
                    if not raw:
                        raw = classify_category(r["title"] or "", r["body"] or "") or r["subreddit"]
                    inserted += upsert_lead(conn, raw_category=raw, name=r["org"] or r["title"], email=r["email"],
                        phone=r["phone"], website=r["website"], notes=r["body"], score=r["score"])
            finally:
                radar.close()
    return inserted


def refresh_ready_bodies():
    config = load_config()
    with DB_LOCK, db() as conn:
        rows = conn.execute("SELECT id,category,language,company FROM queue WHERE status IN ('ready','held','review') AND IFNULL(archived,0)=0 AND kind='initial'").fetchall()
        for row in rows:
            subject, body = render_email(row["category"], row["language"], row["company"], config)
            conn.execute("UPDATE queue SET subject=?,body=? WHERE id=?", (subject, body, row["id"]))


def rescore_queue():
    """按各品类自己的最低分数，把 ready 与 held 互相调整（review / 已发送不动）。"""
    config = load_config()
    promoted = demoted = 0
    with DB_LOCK, db() as conn:
        for row in conn.execute("SELECT id,category,score,status FROM queue WHERE status IN ('ready','held') AND IFNULL(archived,0)=0").fetchall():
            category = normalize_category(row["category"])
            cs = category_settings(config, category)
            if not cs["enabled"]:
                continue
            need = cs["minimum_score"]
            want = "ready" if int(row["score"] or 0) >= need else "held"
            if want == row["status"]:
                continue
            conn.execute("UPDATE queue SET status=?,error=? WHERE id=?",
                (want, "" if want == "ready" else "低于该品类自动发送最低分数。", row["id"]))
            if want == "ready":
                promoted += 1
            else:
                demoted += 1
    return {"promoted": promoted, "demoted": demoted}


def lead_category_stats():
    """雷达线索按品类统计；radar.db 里没有 category 列时退回关键词分类。"""
    if not RADAR_DB.exists():
        return {}
    stats = {c: {"total": 0, "with_email": 0, "fresh7": 0} for c in CATEGORY_ORDER}
    try:
        radar = sqlite3.connect(f"file:{RADAR_DB.as_posix()}?mode=ro", uri=True, timeout=5)
        radar.row_factory = sqlite3.Row
        try:
            has = any(r["name"] == "category" for r in radar.execute("PRAGMA table_info(leads)"))
            if has:
                for r in radar.execute("""SELECT COALESCE(NULLIF(category,''),'(none)') cat, COUNT(*) n,
                        SUM(CASE WHEN email<>'' THEN 1 ELSE 0 END) mail,
                        SUM(CASE WHEN created > strftime('%s','now','-7 day') THEN 1 ELSE 0 END) fresh
                    FROM leads GROUP BY 1"""):
                    cat = normalize_category(r["cat"]) or "(none)"
                    stats.setdefault(cat, {"total": 0, "with_email": 0, "fresh7": 0})
                    stats[cat]["total"] += r["n"]
                    stats[cat]["with_email"] += r["mail"] or 0
                    stats[cat]["fresh7"] += r["fresh"] or 0
            else:
                for r in radar.execute("SELECT title,body,email,created FROM leads"):
                    cat = classify_category(r["title"], r["body"]) or "(none)"
                    stats.setdefault(cat, {"total": 0, "with_email": 0, "fresh7": 0})
                    stats[cat]["total"] += 1
                    if r["email"]:
                        stats[cat]["with_email"] += 1
        finally:
            radar.close()
    except Exception:
        return stats
    return stats


def backfill_lead_categories(limit=4000):
    """给雷达新线索补品类标签，供控制中心按品类统计。"""
    if not RADAR_DB.exists():
        return 0
    try:
        radar = sqlite3.connect(RADAR_DB, timeout=10)
        radar.execute("PRAGMA busy_timeout=5000")
        cols = [r[1] for r in radar.execute("PRAGMA table_info(leads)")]
        if "category" not in cols:
            radar.execute("ALTER TABLE leads ADD COLUMN category TEXT DEFAULT ''")
        rows = radar.execute("SELECT id,title,body,hits FROM leads WHERE COALESCE(category,'')='' LIMIT ?", (limit,)).fetchall()
        updated = 0
        for rid, title, body, hits in rows:
            cat = classify_category(title, body, hits)
            if cat:
                radar.execute("UPDATE leads SET category=? WHERE id=?", (cat, rid))
                updated += 1
        radar.commit()
        radar.close()
        return updated
    except Exception:
        return 0


def export_logs():
    with DB_LOCK, db() as conn:
        rows = conn.execute("""SELECT id,category,language,score,company,email,subject,website,status,attempts,created_at,sent_at,error
            FROM queue ORDER BY id DESC""").fetchall()
        path = OUT / "开发信发送日志.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["ID", "品类", "语言", "分数", "企业", "邮箱", "主题", "官网", "状态", "尝试次数", "进入队列", "发送时间", "错误/备注"])
            for r in rows:
                writer.writerow([r["id"], CATEGORY_NAMES.get(r["category"], r["category"]), LANGUAGE_NAMES.get(r["language"], r["language"]),
                    r["score"], r["company"], r["email"], r["subject"], r["website"], r["status"], r["attempts"], r["created_at"], r["sent_at"], r["error"]])
        export_reply_progress(conn)


def category_panels(conn, config):
    """控制中心 / 邮件中心顶部三张品类卡的数据。"""
    leads = lead_category_stats()
    reply_rows = {r["category"]: r for r in conn.execute("""SELECT category,
            SUM(CASE WHEN reply_count>0 THEN 1 ELSE 0 END) replied,
            SUM(CASE WHEN stage='pi_pending' THEN 1 ELSE 0 END) pi,
            SUM(CASE WHEN stage='collecting_requirements' THEN 1 ELSE 0 END) collecting,
            SUM(CASE WHEN needs_human=1 THEN 1 ELSE 0 END) human
        FROM conversations GROUP BY category""")}
    panels = []
    for category in category_keys(config):
        cs = category_settings(config, category)
        counts = {r["status"]: r["n"] for r in conn.execute(
            "SELECT status,COUNT(*) n FROM queue WHERE category=? AND IFNULL(archived,0)=0 GROUP BY status", (category,))}
        sent_today = conn.execute("""SELECT COUNT(*) n FROM queue WHERE status='sent' AND category=?
            AND date(sent_at)=date('now','localtime')""", (category,)).fetchone()["n"]
        sent_total = counts.get("sent", 0)
        reply = reply_rows.get(category)
        ready = counts.get("ready", 0)
        info = CATEGORIES.get(category, {})
        share = sent_today / cs["daily_limit"] if cs["daily_limit"] else 0
        if not cs["enabled"]:
            status, tone = "已停发", "off"
        elif share >= 1:
            status, tone = "今日额度已满", "done"
        elif ready == 0:
            status, tone = "队列待补", "idle"
        else:
            status, tone = "待发 %d 封" % ready, "active"
        panels.append({
            "key": category,
            "label": info.get("label", CATEGORY_NAMES.get(category, category)),
            "short": info.get("short", ""),
            "desc": info.get("desc", ""),
            "accent": info.get("accent", "#0f6b5c"),
            "tint": info.get("tint", "#e6f3ef"),
            **cs,
            "ready": ready, "held": counts.get("held", 0), "review": counts.get("review", 0),
            "sending": counts.get("sending", 0), "failed": counts.get("failed", 0) + counts.get("uncertain", 0),
            "sent_today": sent_today, "sent_total": sent_total,
            "remaining": max(0, cs["daily_limit"] - sent_today),
            "lead_total": leads.get(category, {}).get("total", 0),
            "lead_email": leads.get(category, {}).get("with_email", 0),
            "replied": (reply["replied"] if reply else 0) or 0,
            "pi_pending": (reply["pi"] if reply else 0) or 0,
            "collecting": (reply["collecting"] if reply else 0) or 0,
            "needs_human": (reply["human"] if reply else 0) or 0,
            "status_text": status,
            "status_tone": tone,
        })
    return panels


def state_payload():
    config = load_config()
    with DB_LOCK, db() as conn:
        counts = {r["status"]: r["n"] for r in conn.execute("SELECT status,COUNT(*) n FROM queue WHERE IFNULL(archived,0)=0 GROUP BY status")}
        sent_today = conn.execute("SELECT COUNT(*) n FROM queue WHERE status='sent' AND date(sent_at)=date('now','localtime')").fetchone()["n"]
        items = [dict(r) for r in conn.execute("""SELECT id,category,language,score,company,email,subject,website,status,attempts,sent_at,error
            FROM queue WHERE IFNULL(archived,0)=0 ORDER BY CASE status WHEN 'sending' THEN 0 WHEN 'uncertain' THEN 1 WHEN 'failed' THEN 2 WHEN 'ready' THEN 3 ELSE 4 END,score DESC,id DESC LIMIT 200""")]
        suppressed = [dict(r) for r in conn.execute("SELECT * FROM suppression ORDER BY created_at DESC LIMIT 100")]
        reply_counts, latest_replies, conversations = reply_stats(conn)
        panels = category_panels(conn, config)
        last_sent = conn.execute("SELECT MAX(sent_at) t FROM queue WHERE status='sent'").fetchone()["t"]
    for item in items:
        item["category_name"] = CATEGORY_NAMES.get(item["category"], category_label(item["category"]))
        item["language_name"] = LANGUAGE_NAMES.get(item["language"], item["language"])
    return {"config": config, "counts": counts, "sent_today": sent_today, "items": items, "suppressed": suppressed,
        "reply_stats": reply_counts, "replies": latest_replies, "conversations": conversations,
        "categories": panels, "last_sent_at": last_sent or "",
        "extension_online": bool(LAST_EXTENSION_POLL and time.time() - LAST_EXTENSION_POLL < 90),
        "ai": ai_health(config.get("ai_model", "qwen2.5:7b")),
        "mailbox_mode": config.get("mailbox", {}).get("transport", "extension"),
        "mailbox_configured": mailbox_smtp.configured(config),
        "missing_identity": not (config["sender_name"].strip() and config["company_name"].strip())}


def next_message():
    global LAST_EXTENSION_POLL
    LAST_EXTENSION_POLL = time.time()
    config = load_config()
    if not config["auto_send"]:
        return {"send": False, "reason": "auto_disabled"}
    if not (config["sender_name"].strip() and config["company_name"].strip()):
        return {"send": False, "reason": "missing_identity"}
    test_recipient = str(config.get("test_recipient", "")).strip().lower()
    if test_recipient and not valid_email(test_recipient):
        return {"send": False, "reason": "invalid_test_recipient"}
    current = datetime.now()
    if config["weekdays_only"] and current.weekday() >= 5:
        return {"send": False, "reason": "weekend"}
    if not (int(config["start_hour"]) <= current.hour < int(config["end_hour"])):
        return {"send": False, "reason": "outside_hours"}
    with DB_LOCK, db() as conn:
        sending = conn.execute("SELECT id,claimed_at FROM queue WHERE status='sending'").fetchone()
        if sending:
            try:
                age = (current - datetime.fromisoformat(sending["claimed_at"])).total_seconds()
            except Exception:
                age = 999
            if age > 180:
                conn.execute("UPDATE queue SET status='uncertain',error='发送结果超时且无法确认，已禁止自动重试。' WHERE id=?", (sending["id"],))
                save_config({"auto_send": False})
            return {"send": False, "reason": "busy_or_uncertain"}
        sent_today = conn.execute("SELECT COUNT(*) n FROM queue WHERE status='sent' AND date(sent_at)=date('now','localtime')").fetchone()["n"]
        ramp_global = _ramp_phase(config)
        global_limit = ramp_global["daily_limit"] if ramp_global else int(config["daily_limit"])
        if sent_today >= global_limit:
            return {"send": False, "reason": "daily_limit"}
        last = conn.execute("SELECT MAX(sent_at) t FROM queue WHERE status='sent'").fetchone()["t"]
        if last:
            elapsed = (current - datetime.fromisoformat(last)).total_seconds()
            wait = GLOBAL_MIN_GAP_SECONDS - elapsed
            if wait > 0:
                return {"send": False, "reason": "interval", "wait_seconds": int(wait)}
        # 按品类轮转：每个品类各有自己的每日额度和最小间隔，谁用得最少谁先发
        candidates, blocked = [], {}
        for category in category_keys(config):
            cs = ramp_settings(config, category)
            if not cs["enabled"]:
                blocked[category] = "category_off"
                continue
            sent_cat = conn.execute("""SELECT COUNT(*) n FROM queue
                WHERE status='sent' AND category=? AND date(sent_at)=date('now','localtime')""", (category,)).fetchone()["n"]
            if sent_cat >= cs["daily_limit"]:
                blocked[category] = "category_daily_limit"
                continue
            last_cat = conn.execute("SELECT MAX(sent_at) t FROM queue WHERE status='sent' AND category=?", (category,)).fetchone()["t"]
            if last_cat:
                gap = (current - datetime.fromisoformat(last_cat)).total_seconds()
                if gap < cs["min_interval_minutes"] * 60:
                    blocked[category] = "category_interval"
                    continue
            has_ready = conn.execute("""SELECT 1 FROM queue q
                WHERE q.status='ready' AND IFNULL(q.archived,0)=0 AND q.category=? AND q.score>=?
                  AND (?='' OR lower(q.email)=?)
                  AND NOT EXISTS(SELECT 1 FROM suppression s WHERE lower(s.email)=lower(q.email))
                  AND (q.kind='followup' OR NOT EXISTS(SELECT 1 FROM queue p WHERE lower(p.email)=lower(q.email) AND p.status='sent' AND p.sent_at>datetime('now','-30 day')))
                LIMIT 1""", (category, cs["minimum_score"], test_recipient, test_recipient)).fetchone()
            if not has_ready:
                blocked[category] = "category_empty"
                continue
            candidates.append((sent_cat / cs["daily_limit"], last_cat or "", order_index(category), category))
        if not candidates:
            return {"send": False, "reason": "empty", "blocked": blocked}
        candidates.sort()
        category = candidates[0][3]
        row = conn.execute("""SELECT q.* FROM queue q
            WHERE q.status='ready' AND IFNULL(q.archived,0)=0 AND q.category=? AND q.score>=?
              AND (?='' OR lower(q.email)=?)
              AND NOT EXISTS(SELECT 1 FROM suppression s WHERE lower(s.email)=lower(q.email))
              AND (q.kind='followup' OR NOT EXISTS(SELECT 1 FROM queue p WHERE lower(p.email)=lower(q.email) AND p.status='sent' AND p.sent_at>datetime('now','-30 day')))
            ORDER BY CASE q.kind WHEN 'followup' THEN 0 ELSE 1 END,q.score DESC,q.id ASC LIMIT 1""",
            (category, category_settings(config, category)["minimum_score"], test_recipient, test_recipient)).fetchone()
        if not row:
            return {"send": False, "reason": "empty"}
        changed = conn.execute("UPDATE queue SET status='sending',claimed_at=?,attempts=attempts+1,error='' WHERE id=? AND status='ready'", (now(), row["id"]))
        if changed.rowcount != 1:
            return {"send": False, "reason": "race"}
        return {"send": True, "category": category, "category_name": category_label(category),
            "item": {"id": row["id"], "to": row["email"], "subject": row["subject"], "body": row["body"],
                     "company": row["company"], "kind": row["kind"], "thread_url": row["thread_url"] or "",
                     "category": category, "category_name": category_label(category)}}


def record_result(data):
    qid = int(data.get("id", 0))
    outcome = data.get("outcome")
    detail = str(data.get("error", ""))[:2000]
    if outcome not in {"sent", "failed", "uncertain"}:
        raise ValueError("invalid outcome")
    with DB_LOCK, db() as conn:
        row = conn.execute("SELECT * FROM queue WHERE id=?", (qid,)).fetchone()
        if not row:
            return {"ok": False, "error": "queue item not found"}
        if row["status"] == "sent" and outcome == "sent":
            return {"ok": True, "idempotent": True}
        if row["status"] != "sending":
            return {"ok": False, "error": "item is not in sending state", "status": row["status"]}
        if outcome == "sent":
            conn.execute("UPDATE queue SET status='sent',sent_at=?,error='' WHERE id=?", (now(), qid))
            on_mail_sent(conn, row)
            _mark_ramp_start()
        elif outcome == "failed":
            conn.execute("UPDATE queue SET status='failed',error=? WHERE id=?", (detail or "Gmail 发送失败", qid))
            save_config({"auto_send": False})
        else:
            conn.execute("UPDATE queue SET status='uncertain',error=? WHERE id=?", (detail or "发送结果无法确认，需到 Gmail 已发送中核验。", qid))
            save_config({"auto_send": False})
        conn.execute("INSERT INTO logs(queue_id,email,outcome,detail,created_at) VALUES(?,?,?,?,?)", (qid, row["email"], outcome, detail, now()))
    export_logs()
    return {"ok": True}


from mail_ui import PAGE  # 前端页面独立成文件，改版不碰业务逻辑


class Handler(BaseHTTPRequestHandler):
    server_version = "BuyerMailer/1.0"
    def log_message(self, fmt, *args):
        return
    def json_response(self, data, status=200):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()
        self.wfile.write(raw)
    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > 2_000_000:
            raise ValueError("request too large")
        return json.loads(self.rfile.read(length) or b"{}")
    def _send_docs(self, resp):
        body = resp["body"]
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(resp["status"])
        self.send_header("Content-Type", resp.get("content_type", "application/json; charset=utf-8"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        if resp.get("filename"):
            self.send_header("Content-Disposition",
                             "attachment; filename=\"%s\"" % resp["filename"])
        self.end_headers()
        self.wfile.write(body)
    def do_OPTIONS(self):
        self.json_response({"ok": True})
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            raw = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif path == "/api/mail/state":
            self.json_response({"ok": True, **state_payload()})
        elif path == "/api/mail/replies/watchlist":
            global LAST_EXTENSION_POLL
            LAST_EXTENSION_POLL = time.time()
            with DB_LOCK, db() as conn:
                emails = watchlist(conn)
            self.json_response({"ok": True, "monitor": bool(load_config().get("reply_monitor", True)), "emails": emails})
        elif path == "/api/mail/export":
            export_logs()
            raw = (OUT / "开发信发送日志.csv").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", "attachment; filename=mail-log.csv")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif path.startswith("/docs") or path.startswith("/api/docs"):
            self._send_docs(docs_center.route("GET", self.path))
        else:
            self.json_response({"ok": False, "error": "not found"}, 404)
    def do_POST(self):
        global LAST_EXTENSION_POLL
        path = urlparse(self.path).path
        try:
            if path.startswith("/api/docs"):
                self._send_docs(docs_center.route("POST", self.path, self.read_json()))
                return
            if path == "/api/mail/next":
                self.json_response({"ok": True, **next_message()})
                return
            data = self.read_json()
            if path == "/api/mail/result":
                self.json_response(record_result(data))
            elif path == "/api/mail/replies/ingest":
                LAST_EXTENSION_POLL = time.time()
                with DB_LOCK, db() as conn:
                    outcome = ingest_replies(conn, data.get("replies", []), load_config())
                export_logs()
                self.json_response({"ok": True, **outcome})
            elif path == "/api/mail/replies/next_read":
                LAST_EXTENSION_POLL = time.time()
                with DB_LOCK, db() as conn:
                    item = next_reply_to_read(conn)
                self.json_response({"ok": True, "item": item})
            elif path == "/api/mail/replies/read_result":
                LAST_EXTENSION_POLL = time.time()
                with DB_LOCK, db() as conn:
                    outcome = complete_reply_read(conn, int(data.get("id", 0)), str(data.get("full_text", "")), str(data.get("error", "")), load_config())
                export_logs()
                self.json_response(outcome)
            elif path == "/api/mail/settings":
                allowed = {"sender_name", "company_name", "website", "whatsapp", "test_recipient", "auto_send", "auto_followup", "reply_monitor", "local_ai_enabled", "ai_model", "ai_timeout_seconds", "daily_limit", "min_interval_minutes", "start_hour", "end_hour", "minimum_score", "weekdays_only", "categories"}
                patch = {k: data[k] for k in allowed if k in data}
                if "categories" in patch:
                    patch["categories"] = sanitize_categories(patch["categories"])
                for key in ["sender_name", "company_name", "website", "whatsapp", "test_recipient"]:
                    if key in patch:
                        patch[key] = str(patch[key]).strip()[:300]
                if patch.get("test_recipient") and not valid_email(patch["test_recipient"]):
                    raise ValueError("测试收件邮箱格式不正确")
                if "ai_model" in patch:
                    patch["ai_model"] = str(patch["ai_model"]).strip()[:80]
                    if not re.fullmatch(r"[A-Za-z0-9_.:/-]+", patch["ai_model"]):
                        raise ValueError("AI 模型名称格式不正确")
                if "ai_timeout_seconds" in patch: patch["ai_timeout_seconds"] = max(20, min(180, int(patch["ai_timeout_seconds"])))
                if "daily_limit" in patch: patch["daily_limit"] = max(1, min(50, int(patch["daily_limit"])))
                if "min_interval_minutes" in patch: patch["min_interval_minutes"] = max(5, min(120, int(patch["min_interval_minutes"])))
                if "start_hour" in patch: patch["start_hour"] = max(0, min(23, int(patch["start_hour"])))
                if "end_hour" in patch: patch["end_hour"] = max(1, min(24, int(patch["end_hour"])))
                if "minimum_score" in patch: patch["minimum_score"] = max(0, min(100, int(patch["minimum_score"])))
                merged = {**load_config(), **patch}
                if merged["start_hour"] >= merged["end_hour"]:
                    raise ValueError("结束小时必须晚于开始小时")
                if patch.get("auto_send") and not (merged["sender_name"] and merged["company_name"]):
                    raise ValueError("开启自动发送前必须填写发件人姓名和公司名称")
                save_config(patch)
                refresh_ready_bodies()
                rescore_queue()
                export_logs()
                with DB_LOCK, db() as conn:
                    panels = category_panels(conn, load_config())
                self.json_response({"ok": True, "config": load_config(), "categories": panels})
            elif path == "/api/mail/category":
                category = normalize_category(str(data.get("category", "")))
                if category not in category_keys(load_config()):
                    raise ValueError("未知品类")
                current = dict((load_config().get("categories") or {}).get(category) or {})
                for key in ("enabled", "daily_limit", "min_interval_minutes", "minimum_score"):
                    if key in data:
                        current[key] = data[key]
                patch = {"categories": {category: current}}
                patch["categories"] = sanitize_categories(patch["categories"])
                save_config(patch)
                rescore_queue()
                with DB_LOCK, db() as conn:
                    panels = category_panels(conn, load_config())
                self.json_response({"ok": True, "categories": panels})
            elif path == "/api/mail/suppress":
                email = str(data.get("email", "")).strip().lower()
                if not valid_email(email):
                    raise ValueError("邮箱格式不正确")
                with DB_LOCK, db() as conn:
                    conn.execute("INSERT OR REPLACE INTO suppression(email,reason,created_at) VALUES(?,?,?)", (email, "用户加入退订名单", now()))
                    conn.execute("UPDATE queue SET status='suppressed',error='已加入退订名单' WHERE lower(email)=? AND status IN ('ready','held','failed')", (email,))
                self.json_response({"ok": True})
            elif path == "/api/mail/sync":
                self.json_response({"ok": True, "inserted": sync_sources()})
            else:
                self.json_response({"ok": False, "error": "not found"}, 404)
        except Exception as exc:
            self.json_response({"ok": False, "error": str(exc)}, 400)


def periodic_sync():
    while True:
        time.sleep(600)
        try:
            sync_sources()
            backfill_lead_categories()
        except Exception:
            pass


def validate_contacts(limit=60):
    """后台复核 ready 邮箱：垃圾邮箱降级；无 MX 的死域降级。网络异常一律放行不误杀。

    每次只处理限量行，避免 DoH 查询拖慢发信主流程；域名结果有内存缓存。
    MX 查询是网络操作，先在锁内取清单，锁外做核验，最后再回写，避免长时间占住 DB 锁。
    """
    with DB_LOCK, db() as conn:
        rows = conn.execute(
            "SELECT id,email FROM queue WHERE status='ready' AND IFNULL(archived,0)=0 ORDER BY id LIMIT ?",
            (limit,)).fetchall()
    tasks = []
    for r in rows:
        email = (r["email"] or "").strip()
        if junk_email(email):
            tasks.append((r["id"], "held", "系统/退信/一次性邮箱，不主动开发。"))
        elif not domain_mx_ok(email):
            tasks.append((r["id"], "held", "域名无 MX 邮件记录，疑似死域，待人工复核。"))
    demoted = len(tasks)
    with DB_LOCK, db() as conn:
        for row_id, status, error in tasks:
            conn.execute(
                "UPDATE queue SET status=?,error=? WHERE id=?",
                (status, error, row_id))
    return demoted


def contact_validate_loop():
    time.sleep(90)
    while True:
        try:
            validate_contacts()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(300)


LOCAL_MAILER = "http://127.0.0.1:8778"


def _local_get(path):
    with urllib.request.urlopen(LOCAL_MAILER + path, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _local_post(path, payload):
    req = urllib.request.Request(
        LOCAL_MAILER + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _smtp_mode():
    """原生 SMTP/IMAP 链路是否启用：transport=smtp 且凭据齐全，否则完全走扩展链路。"""
    cfg = load_config()
    return cfg.get("mailbox", {}).get("transport") == "smtp" and mailbox_smtp.configured(cfg)


def smtp_sender_loop():
    """原生 SMTP 发信线程：复用 next/result 的全部闸门、认领与退信状态机。"""
    time.sleep(20)
    while True:
        try:
            if _smtp_mode():
                nxt = _local_get("/api/mail/next")
                if nxt.get("send"):
                    item = nxt["item"]
                    ok, err = mailbox_smtp.smtp_send(
                        load_config(),
                        to=item["to"], subject=item["subject"], body=item["body"],
                    )
                    _local_post("/api/mail/result", {
                        "id": item["id"], "outcome": "sent" if ok else "failed", "error": err,
                    })
        except Exception:
            pass
        time.sleep(25)


def smtp_imap_loop():
    """原生 IMAP 收件线程：按已开发客户清单匹配未读回信，复用统一回信入库流程。"""
    time.sleep(40)
    while True:
        try:
            if _smtp_mode():
                watch = _local_get("/api/mail/replies/watchlist")
                replies = mailbox_smtp.imap_fetch_recent(load_config(), watch.get("emails", []))
                if replies:
                    _local_post("/api/mail/replies/ingest", {"replies": replies})
        except Exception:
            pass
        time.sleep(120)


def main():
    init_db()
    backfill_lead_categories()
    inserted = sync_sources()
    refresh_ready_bodies()
    rescore_queue()
    export_logs()
    threading.Thread(target=periodic_sync, daemon=True).start()
    threading.Thread(target=contact_validate_loop, daemon=True).start()
    threading.Thread(target=smtp_sender_loop, daemon=True).start()
    threading.Thread(target=smtp_imap_loop, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", 8778), Handler)
    print(f"开发信中心：http://127.0.0.1:8778/  新增 {inserted} 条", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
