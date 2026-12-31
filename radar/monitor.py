#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
采购意向雷达 · 常驻版
============================================================
双源监控「真实的采购需求」：

  1) Reddit    —— 卖家、酒店、装修商、批发商在帖子里公开找供应商/要报价
  2) EU 招标库 —— TED 官方开放接口，欧洲医院/酒店/市政/监狱正在采购
                  床品布草、锅炉、玻璃膜等（真实买家 + 真金白银 + 有截止日）

  · 每 10 分钟自动增量扫描（可改 config.json）
  · 出现 55 分以上的新线索 → Windows 系统通知 + 提示音
  · 浏览器看板 http://127.0.0.1:8777 ：搜索、按来源/分数筛选、一键扫描
  · 全部线索存 SQLite，重启不丢、不重复提醒

零依赖：仅 Python 标准库 + 系统自带 PowerShell 通知。
启动：双击 启动雷达.bat     停止：双击 停止雷达.bat
调试：python monitor.py --scan   （只跑一次扫描，打印结果）
"""

import argparse
import csv
import hashlib
import html
import io
import json
import os
import queue
import re
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
CFG_PATH = os.path.join(BASE_DIR, "config.json")

try:  # 全球采购情报源（世行公告 + 多语种新闻信号）
    import intl_sources as INTL
except Exception:  # noqa: BLE001
    INTL = None

try:  # 地域（国家/地区）推断
    import geo
except Exception:  # noqa: BLE001
    geo = None

# pythonw 的 stdout 默认是 GBK，遇到 č/ć/ü 之类字符会抛 UnicodeEncodeError，
# 把整轮扫描带崩（看板会显示“出错：'gbk' codec ...”）。统一改成 UTF-8 + 替换非法字符。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
DB_PATH = os.path.join(DATA_DIR, "radar.db")
LOG_PATH = os.path.join(DATA_DIR, "radar.log")
NOTIFY_PS1 = os.path.join(BASE_DIR, "notify.ps1")

ARCTIC = "https://arctic-shift.photon-reddit.com/api/posts/search?"
PULLPUSH = "https://api.pullpush.io/reddit/search/submission"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) buyer-radar/4.0"

# 统一走本机代理（config.json 的 proxy 字段），Google / Bing / Overpass / TED 全通
try:
    import radar_net
    radar_net.install()
except Exception:
    pass


# ================================================================= 配置 / 日志

def load_cfg():
    with open(CFG_PATH, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    for k, v in (("interval_minutes", 10), ("initial_days", 45), ("posts_per_subreddit", 400),
                 ("min_score", 40), ("notify_min_score", 55), ("max_notify_per_scan", 3),
                 ("sound", True), ("web_port", 8777), ("workers", 2), ("niche_terms", [])):
        cfg.setdefault(k, v)
    return cfg


_LOG_LOCK = threading.Lock()

try:  # 与开发信队列共用一份品类口径
    import categories as _CATS
    CATEGORY_LABELS = {k: v["label"] for k, v in _CATS.CATEGORIES.items()}
    CATEGORY_OPTIONS = [(k, _CATS.CATEGORIES[k]["label"]) for k in _CATS.CATEGORY_ORDER]
except Exception:  # noqa: BLE001
    CATEGORY_LABELS = {}
    CATEGORY_OPTIONS = []


def log(msg):
    line = "[%s] %s" % (datetime.now().strftime("%m-%d %H:%M:%S"), msg)
    with _LOG_LOCK:
        try:
            print(line, flush=True)
        except Exception:  # noqa: BLE001  控制台编码问题不能影响采集
            pass
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:  # noqa: BLE001
            pass


# ================================================================= 存储

class Store:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS leads(
                id TEXT PRIMARY KEY,
                score INTEGER, subreddit TEXT, author TEXT, created INTEGER,
                title TEXT, body TEXT, url TEXT, hits TEXT, neg TEXT,
                first_seen INTEGER, notified INTEGER DEFAULT 0, comments INTEGER DEFAULT 0,
                source TEXT DEFAULT 'reddit',
                email TEXT DEFAULT '', phone TEXT DEFAULT '', person TEXT DEFAULT '',
                website TEXT DEFAULT '', org TEXT DEFAULT '', contact_ts INTEGER DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_score ON leads(score DESC, created DESC);
            CREATE INDEX IF NOT EXISTS idx_seen ON leads(first_seen DESC);
            CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
            """)
            # 老库补列
            cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(leads)")}
            for col, ddl in (("comments", "INTEGER DEFAULT 0"), ("source", "TEXT DEFAULT 'reddit'"),
                             ("email", "TEXT DEFAULT ''"), ("phone", "TEXT DEFAULT ''"),
                             ("person", "TEXT DEFAULT ''"), ("website", "TEXT DEFAULT ''"),
                             ("org", "TEXT DEFAULT ''"), ("contact_ts", "INTEGER DEFAULT 0"),
                             ("category", "TEXT DEFAULT ''"), ("enrich_tried", "INTEGER DEFAULT 0"),
                             ("country", "TEXT DEFAULT ''"), ("email_source", "TEXT DEFAULT ''")):
                if col not in cols:
                    self.conn.execute("ALTER TABLE leads ADD COLUMN %s %s" % (col, ddl))
            self.cat_col = "category" in {r["name"] for r in
                                          self.conn.execute("PRAGMA table_info(leads)")}
            self.conn.commit()
        self.backfill_country()

    def get_meta(self, k):
        with self.lock:
            r = self.conn.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r["v"] if r else None

    def set_meta(self, k, v):
        with self.lock:
            self.conn.execute("INSERT INTO meta(k,v) VALUES(?,?) "
                              "ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
            self.conn.commit()

    def add(self, lead):
        country = lead.get("country") or ""
        if not country and geo is not None:
            country = geo.geo_country(lead.get("title", ""), lead.get("body", ""),
                                      lead.get("website", ""), lead.get("url", ""),
                                      lead.get("source", "reddit"))
        with self.lock:
            if self.cat_col:
                cur = self.conn.execute(
                    "INSERT OR IGNORE INTO leads(id,score,subreddit,author,created,title,body,url,hits,neg,first_seen,comments,source,email,phone,person,website,org,category,country)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (lead["id"], lead["score"], lead["subreddit"], lead["author"], lead["created"],
                     lead["title"], lead["body"], lead["url"], lead["hits"], lead["neg"],
                     int(time.time()), lead.get("comments", 0), lead.get("source", "reddit"),
                     lead.get("email", ""), lead.get("phone", ""), lead.get("person", ""),
                     lead.get("website", ""), lead.get("org", ""), lead.get("category", ""),
                     country))
            else:
                cur = self.conn.execute(
                    "INSERT OR IGNORE INTO leads(id,score,subreddit,author,created,title,body,url,hits,neg,first_seen,comments,source,email,phone,person,website,org,country)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (lead["id"], lead["score"], lead["subreddit"], lead["author"], lead["created"],
                     lead["title"], lead["body"], lead["url"], lead["hits"], lead["neg"],
                     int(time.time()), lead.get("comments", 0), lead.get("source", "reddit"),
                     lead.get("email", ""), lead.get("phone", ""), lead.get("person", ""),
                     lead.get("website", ""), lead.get("org", ""), country))
            self.conn.commit()
            return cur.rowcount > 0

    def backfill_country(self):
        """给历史及新入库线索补国家标签；幂等，只填空 country 的行。"""
        if geo is None:
            return
        with self.lock:
            rows = self.conn.execute(
                "SELECT id, title, body, website, url, source, email FROM leads "
                "WHERE IFNULL(country,'')=''").fetchall()
            n = 0
            for r in rows:
                code = geo.geo_country(r["title"] or "", r["body"] or "",
                                       r["website"] or "", r["url"] or "",
                                       r["source"] or "", email=r["email"] or "")
                if code:
                    self.conn.execute(
                        "UPDATE leads SET country=? WHERE id=? AND IFNULL(country,'')=''",
                        (code, r["id"]))
                    n += 1
            self.conn.commit()
        if n:
            log("国家标签回填：%d 条" % n)

    def set_contact(self, lead_id, c):
        with self.lock:
            if c.get("email_source"):
                self.conn.execute(
                    "UPDATE leads SET email=?, phone=?, person=?, website=?, org=?, email_source=? WHERE id=?",
                    (c.get("email", ""), c.get("phone", ""), c.get("person", ""),
                     c.get("website", ""), c.get("org", ""), c["email_source"], lead_id))
            else:
                self.conn.execute(
                    "UPDATE leads SET email=?, phone=?, person=?, website=?, org=? WHERE id=?",
                    (c.get("email", ""), c.get("phone", ""), c.get("person", ""),
                     c.get("website", ""), c.get("org", ""), lead_id))
            self.conn.commit()

    def missing_contact(self, source, limit=15):
        """找出还没抓过联系方式的招标线索。"""
        with self.lock:
            return [dict(r) for r in self.conn.execute(
                "SELECT id, url, author, org FROM leads WHERE source=? AND IFNULL(email,'')='' "
                "AND IFNULL(phone,'')='' AND IFNULL(archived,0)=0 ORDER BY score DESC LIMIT ?", (source, limit))]

    def missing_news(self, limit=3):
        """新闻线索：没联系方式、且没试过的（避免同一批反复试）。"""
        with self.lock:
            return [dict(r) for r in self.conn.execute(
                "SELECT id, title, author FROM leads WHERE source='news' AND IFNULL(email,'')='' "
                "AND IFNULL(phone,'')='' AND IFNULL(enrich_tried,0)=0 AND IFNULL(archived,0)=0 "
                "ORDER BY score DESC LIMIT ?", (limit,))]

    def missing_registry(self, limit=2):
        """注册库名册（英国/挪威）：没联系方式、且没试过的，交给后台补官网。"""
        with self.lock:
            return [dict(r) for r in self.conn.execute(
                "SELECT id, title, org, website, source, score FROM leads WHERE source IN ('ch','brreg') "
                "AND IFNULL(email,'')='' AND IFNULL(phone,'')='' AND IFNULL(enrich_tried,0)=0 AND IFNULL(archived,0)=0 "
                "ORDER BY score DESC LIMIT ?", (limit,))]

    def missing_site(self, source, limit=2):
        """指定来源：已带官网、无联系方式、还没试过的。"""
        with self.lock:
            return [dict(r) for r in self.conn.execute(
                "SELECT id, org, website, source FROM leads WHERE source=? "
                "AND website<>'' AND IFNULL(email,'')='' AND IFNULL(phone,'')='' "
                "AND IFNULL(enrich_tried,0)=0 AND IFNULL(archived,0)=0 ORDER BY score DESC LIMIT ?", (source, limit))]

    def missing_buyer_site(self, limit=2):
        return self.missing_site("buyer", limit)

    def missing_osm_site(self, limit=2):
        return self.missing_site("osm", limit)

    def mark_enrich_tried(self, lead_id):
        with self.lock:
            self.conn.execute("UPDATE leads SET enrich_tried=1 WHERE id=?", (lead_id,))
            self.conn.commit()

    def mark_notified(self, lead_id):
        with self.lock:
            self.conn.execute("UPDATE leads SET notified=1 WHERE id=?", (lead_id,))
            self.conn.commit()

    def all(self, limit=3000):
        with self.lock:
            return [dict(r) for r in self.conn.execute(
                "SELECT * FROM leads WHERE IFNULL(archived,0)=0 ORDER BY score DESC, created DESC LIMIT ?",
                (limit,))]

    def stats(self):
        with self.lock:
            total = self.conn.execute("SELECT COUNT(*) c FROM leads WHERE IFNULL(archived,0)=0").fetchone()["c"]
            day0 = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
            today = self.conn.execute("SELECT COUNT(*) c FROM leads WHERE archived=0 AND first_seen>=?",
                                      (day0,)).fetchone()["c"]
            hot = self.conn.execute("SELECT COUNT(*) c FROM leads WHERE IFNULL(archived,0)=0 AND score>=70").fetchone()["c"]
            email_n = self.conn.execute(
                "SELECT COUNT(*) c FROM leads WHERE IFNULL(archived,0)=0 AND IFNULL(email,'')<>''").fetchone()["c"]
            contact_n = self.conn.execute(
                "SELECT COUNT(*) c FROM leads WHERE IFNULL(archived,0)=0 AND (IFNULL(email,'')<>'' OR IFNULL(phone,'')<>'')").fetchone()["c"]
        return {"total": total, "today": today,
                "hot": hot, "email_n": email_n, "contact_n": contact_n}


# ================================================================= 抓取

_THROTTLE_LOCK = threading.Lock()
_LAST_CALL = [0.0]
MIN_GAP = 0.4


def _throttle():
    """全局限速：数据源对并发极敏感，并发 6 会直接 502。"""
    with _THROTTLE_LOCK:
        gap = time.time() - _LAST_CALL[0]
        if gap < MIN_GAP:
            time.sleep(MIN_GAP - gap)
        _LAST_CALL[0] = time.time()


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _get_json(url, timeout=25, retries=4):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    last = None
    for i in range(retries):
        _throttle()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            if e.code in (400, 404):
                return None
            time.sleep(1.5 * (i + 1))
        except Exception as e:  # noqa: BLE001
            last = type(e).__name__
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(str(last))


def fetch_sub(sub, after_iso, want):
    out, before_epoch, pages = [], None, 0
    after_ts = datetime.strptime(after_iso, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    while len(out) < want and pages < 8:
        limit = min(100, want - len(out))
        d = None
        # 1) pullpush 归档镜像（Arctic 长期 500/301 失效后的替代）
        try:
            params = {"subreddit": sub, "size": limit, "sort": "desc"}
            if before_epoch:
                params["before"] = int(before_epoch)
            d = _get_json(PULLPUSH + "?" + urllib.parse.urlencode(params), timeout=20)
        except Exception:
            d = None
        # 2) Arctic 兜底
        if d is None:
            params = {"subreddit": sub, "limit": limit, "sort": "desc"}
            if before_epoch:
                params["before"] = iso(int(before_epoch))
            d = _get_json(ARCTIC + urllib.parse.urlencode(params))
        pages += 1
        rows = (d or {}).get("data") or []
        if not rows:
            break
        stop = False
        for x in rows:
            created = int(x.get("created_utc") or 0)
            if created < after_ts:
                stop = True
                continue
            out.append(x)
        if stop or len(rows) < limit:
            break
        before_epoch = min(int(x.get("created_utc") or 0) for x in rows)
    return out


# ================================================================= 招标源（EU TED）

TED_API = "https://api.ted.europa.eu/v3/notices/search"
TED_FIELDS = ["publication-number", "notice-title", "buyer-name", "publication-date",
              "place-of-performance", "deadline-receipt-tender-date-lot",
              "classification-cpv", "links"]


def _post_json(url, payload, timeout=30, retries=3):
    body = json.dumps(payload).encode("utf-8")
    last = None
    for i in range(retries):
        _throttle()
        try:
            req = urllib.request.Request(url, data=body, headers={
                "Content-Type": "application/json", "User-Agent": UA,
                "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(str(last))


def _multi_text(v, n=2):
    """TED 的多语言字段：优先英文，否则取第一个有值的。"""
    if isinstance(v, dict):
        for k in ("eng", "en", "enu"):
            if v.get(k):
                x = v[k]
                return " / ".join(map(str, x[:n])) if isinstance(x, list) else str(x)
        for x in v.values():
            if x:
                return " / ".join(map(str, x[:n])) if isinstance(x, list) else str(x)
        return ""
    if isinstance(v, list):
        return ", ".join(str(x) for x in v[:3])
    return str(v or "")


def _first(x):
    if isinstance(x, list):
        return str(x[0]) if x else ""
    return str(x or "")


def _ymd_to_ts(s):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(s or ""))
    if not m:
        return 0
    try:
        return int(datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                            tzinfo=timezone.utc).timestamp())
    except Exception:  # noqa: BLE001
        return 0


BIG_BUYER = re.compile(
    r"hospital|hotel|prison|municipal|city of|ministr|ministr|defen[cs]e|army|university|"
    r"school|academy|housing|care home|nursing|resort|clinic|sanatorium|authority|"
    r"social|welfare|police|refugee|asylum|inn|spa\b|lodging|hostel", re.I)
SUPPLY_WORD = re.compile(
    r"supply|deliver|purchase|procure|framework|contract notice|tender|order|"
    r"acquisition|equipment|installation|provision", re.I)
QUANTITY = re.compile(
    r"\b\d[\d.,]*\s?(?:kg|kgs|ton|tons|tonnes?|pcs|pieces?|sets?|units?|items?|rolls?|"
    r"m2|m²|sqm|litres?|liters?|packs?|pallets?|containers?)\b", re.I)

# 招标里那些「看着像、其实不是买货」的词
TED_NEG = [
    (r"repair and maintenance|maintenance service|servis\b|wartung|entretien|instandhaltung|"
     r"spare parts|replacement parts|servicing", -32),
    (r"bedding plants?|flower|seedling|nursery|ornamental|horticultur|pflanzen|kwiaty|květin", -45),
    (r"consultanc|advisory service|feasibility study|technical assistance|training service", -30),
    (r"laundry service|washing service|textile care|housekeeping service|cleaning service", -26),
    (r"rental|leasing|hire of|renting", -22),
    (r"sleeping bag|sleeping-bag", -12),
]
_TED_NEG_C = [(re.compile(p, re.I), w) for p, w in TED_NEG]


def _country_of(title, place):
    t = re.sub(r"^[A-Z][A-Za-z\. ]{2,28}\s*–\s*", "", title or "")
    m = re.match(r"^([A-Z][A-Za-z\. ]{2,28})\s*–\s*", title or "")
    if m:
        return m.group(1).strip()
    p = (place or "").split(",")[0].strip()
    return p[:28] or "EU"


def _fold_txt(s):
    """去重音 + 小写：让 lençol / lençol、sábana / sabana 能互相对上。"""
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.lower()


def score_tender(title, body, pub_ts, deadline_ts, kw):
    """招标线索打分：招标本身就是买方，重点看「品类对不对、买家像不像、还来不来得及」。"""
    text = (title + " " + body)
    low = _fold_txt(text)
    k = _fold_txt(kw)
    if not k or k not in low:
        return 0, [], []
    s, hits = 45.0, ["招标·" + kw]
    if k in _fold_txt(title):
        s += 18
        hits.append("标题命中品类")
    if SUPPLY_WORD.search(text):
        s += 8
        hits.append("采购/供货")
    if BIG_BUYER.search(text):
        s += 10
        hits.append("机构买家")
    q = QUANTITY.search(text)
    if q:
        s += 5
        hits.append("有数量·" + q.group(0)[:12])

    age = max(0.0, (time.time() - pub_ts) / 86400.0)
    for lim, bonus in ((3, 14), (7, 12), (14, 8), (30, 5), (60, 2)):
        if age <= lim:
            s += bonus
            break

    neg, negsum = [], 0
    for pat, w in _TED_NEG_C:
        m = pat.search(text)
        if m:
            negsum += w
            neg.append(m.group(0)[:26])

    if deadline_ts:
        left = (deadline_ts - time.time()) / 86400.0
        if left <= 0:
            return 0, [], ["已过截止"]          # 截止过了就不用看了
        if left <= 21:
            s += 8
            hits.append("截止 %d 天" % int(left))
        elif left <= 45:
            s += 3

    return max(0, min(100, round(s + negsum))), hits, neg


# ================================================================= 联系方式抽取

TED_NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "efac": "http://data.europa.eu/p27/eforms-ubl-extension-aggregate-components/1",
}

# 这些不是买方的联系人，是申诉机构 / 发布平台，抓了也没用
NOT_BUYER = re.compile(
    r"odwoławcz|odwolania|vergabekammer|review body|appeal|beschaffungsamt des bmi|"
    r"esender|mercell|eu-supply|tenders electronic|digitale|publication@|"
    r"krajowa izba|kammer|rechtsmittel|bezirksregierung|senatsverwaltung für", re.I)


def _ns(tag):
    pre, name = tag.split(":")
    return "{%s}%s" % (TED_NS[pre], name)


def _txt(node, path):
    x = node.find(path, TED_NS) if node is not None else None
    return (x.text or "").strip() if x is not None and x.text else ""


def ted_contact(pn, buyer):
    """从招标公告的官方 XML 里抽买方联系人、邮箱、电话。"""
    import xml.etree.ElementTree as ET
    url = "https://ted.europa.eu/en/notice/%s/xml" % pn
    root = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/xml"})
            with urllib.request.urlopen(req, timeout=35) as r:
                root = ET.fromstring(r.read())
            break
        except Exception:  # noqa: BLE001
            if attempt == 1:
                return {}
            time.sleep(1.5)
    if root is None:
        return {}

    cands = []
    for comp in root.iter(_ns("efac:Company")):
        org = _txt(comp, _ns("cac:PartyName") + "/" + _ns("cbc:Name"))
        ct = comp.find(_ns("cac:Contact"), TED_NS)
        if ct is None:
            continue
        mail = _txt(ct, _ns("cbc:ElectronicMail"))
        tel = _txt(ct, _ns("cbc:Telephone"))
        if not mail and not tel:
            continue
        if NOT_BUYER.search(org) or NOT_BUYER.search(mail):
            continue
        cands.append({
            "org": org, "person": _txt(ct, _ns("cbc:Name")),
            "email": mail, "phone": tel, "website": _txt(ct, _ns("cbc:WebsiteURI")),
        })
    if not cands:
        return {}

    # 挑和买方名字最像的那个组织
    b = (buyer or "").lower()
    def sim(c):
        o = (c["org"] or "").lower()
        if not b or not o:
            return 0.0
        import difflib
        return difflib.SequenceMatcher(None, b, o).ratio()
    cands.sort(key=lambda c: (sim(c), 1 if c["email"] else 0), reverse=True)
    best = cands[0]
    best["email"] = best["email"].strip().lower()
    return best


# ================================================================= 新闻线索补联系方式

# 标题里这些动词之后的部分是「发生了什么事」，之前的部分才是公司名
NEWS_VERB = re.compile(
    r"\b(opens?|opening|opened|reopens?|reopening|reopened|to open|launch\w*|invest\w*|"
    r"expand\w*|plan(?:s|ned)?|breaks? ground|undergo\w*|renovat\w*|refurbish\w*|retrofit\w*|"
    r"rebuild\w*|award\w*|acquires?|buys?|signs?|unveils?|announc\w*|adds?|debuts?|"
    r"delay\w*|close\w*|sell\w*|will|set to|named?|taps?|installs?|"
    r"eröffnet|investiert|ouvre|inaugur\w*|abre|inaugura)\b", re.I)

PUBLISHER_TAIL = re.compile(r"\s+[-–|]\s+[^-–|]{2,45}$")

# 这些词开头说明抓到的不是公司名，是新闻主语
GENERIC_START = re.compile(
    r"^(permit|delay|plan|work|works|project|city|council|county|state|ministry|government|"
    r"mayor|developer|owner|firm|company|group|hotel|resort|laundry|plant|factory|why|how|"
    r"what|when|where|which|who|inside|report|market|industry|study|survey|analysis)\b", re.I)

# 公司名里出现这些词，说明后面跟的是地点/业态，要切掉
CUT_WORDS = re.compile(r"\s+(?:hotel|hotels|resort|suites|inn|plant|factory|facility|"
                       r"in|at|near|on|after|amid|over|for)\s+", re.I)


def news_company(title):
    """从新闻标题里提出「买家公司名」，提不出来就返回空串。"""
    t = PUBLISHER_TAIL.sub("", title or "")
    t = t.split("|")[0]
    t = re.split(r"\s*[:：]\s*", t)[0]
    t = re.sub(r"^[\s\"'“”‘’【\[]+", "", t)
    t = re.sub(r"['’]s\b", "", t)
    m = NEWS_VERB.search(t)
    if m and m.start() >= 3:
        t = t[:m.start()]
    t = re.sub(r"^(?:new|the|a|an)\s+", "", t.strip(), flags=re.I)
    t = re.sub(r"\s+(?:to|will|is|has|has just|just|now|set to)$", "", t.strip(), flags=re.I)
    t = t.strip(" ,.:;-\"'“”")
    m2 = CUT_WORDS.search(" " + t + " ")
    if m2 and m2.start() >= 3:
        t = t[:m2.start()].strip(" ,.:;-")
    if not t or len(t) < 3 or len(t.split()) > 8:
        return ""
    if GENERIC_START.match(t):
        return ""
    if not re.search(r"[A-ZÄÖÜÀ-Þ]", t):      # 全小写基本是普通名词，不是公司
        return ""
    if re.match(r"^(?:bbc|cnn|reuters|ap|sky|itv|dw|nhk|abc|nbc|cbs|france ?24|euronews|"
                r"le monde|telegraph|guardian|times|independent|mirror|daily|weekly)\b", t, re.I):
        return ""
    return t


DOM_BLOCK = re.compile(
    r"wikipedia|linkedin|facebook|instagram|twitter|x\.com|youtube|yelp|tripadvisor|"
    r"bloomberg|reuters|booking\.|expedia|glassdoor|crunchbase|indeed|reddit|"
    r"hoteldive|hotelnews|hospitalitynet|hotelmanagement|ttgmedia|traveldaily|"
    r"prnewswire|globenewswire|businesswire|yahoo|msn\.|bbc\.|cnn\.|nytimes|"
    r"theguardian|forbes|foxnews|apnews|usatoday|medium\.com|substack", re.I)

CO_STOP = {"hotel", "hotels", "resort", "group", "international", "company", "the",
           "and", "new", "plant", "laundry", "brewery", "limited", "ltd", "inc", "gmbh",
           "nice", "city", "town", "grand", "royal", "park", "plaza", "palace", "garden",
           "house", "home", "star", "sun", "sea", "beach", "bay", "mountain", "river",
           "lake", "central", "first", "best", "more", "mairie", "stadt", "ville"}

# 只试最可能的几个后缀，命中即停；不存在域名 DNS 秒失败，成本可控
SITE_TLDS = ("com", "co.uk", "de", "fr", "es", "eu")

_SITE_CACHE = {}


def _page_title(html):
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.S | re.I)
    if not m:
        return ""
    t = re.sub(r"<[^>]+>", " ", m.group(1))
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\s+", " ", t).lower())


def _try_slug(slug, toks, tlds=None):
    """逐个后缀试域名；命中要求「网页标题里出现公司名」，否则认错人比空手更糟。"""
    for tld in (tlds or SITE_TLDS):
        host = "%s.%s" % (slug, tld)
        try:
            req = urllib.request.Request("https://" + host, headers={
                "User-Agent": UA, "Accept": "text/html",
                "Accept-Language": "en,de,fr,es,it;q=0.8"})
            with urllib.request.urlopen(req, timeout=5) as r:
                h = r.read(150000).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            continue
        if len(h) < 500:
            continue
        nt = _page_title(h)
        if not nt:
            continue
        if slug[:8] in nt or (toks and all(t in nt for t in toks[:2])):
            return host
    return ""


def reg_company(name):
    """注册库公司名去法人后缀：ARMSTRONG PUBS LIMITED -> ARMSTRONG PUBS。"""
    s = " " + re.sub(r"[^A-Za-z0-9&'. ]", " ", (name or "")) + " "
    for _ in range(3):
        s = re.sub(r"(?i)\s+(LIMITED|LTD|PLC|LLP|CIC|GROUP HOLDINGS|HOLDINGS|GROUP|"
                   r"AS|ASA|ANS|DA|SA|AB|OY|GMBH|BV|NV|SRL|SPA|SL|INC|LLC|CO|COMPANY)\s*$",
                   " ", s)
    s = re.sub(r"^\s*\d{6,}\s*", "", s)
    return re.sub(r"\s+", " ", s).strip(" .,&")


def guess_site(company, tlds=None):
    """把公司名压成域名逐个后缀试（不依赖搜索引擎：DDG/Bing 抓取已被挡）。

    命中条件：页面可访问、体积正常、正文里出现公司特征词。宁可空手也不乱认。
    多词公司名整名猜不到时，退化到第一个特征词（Hilton Houston Westchase -> hilton）。
    tlds 传了就只试这几个后缀（英国名册只试 com/co.uk，省时间）。
    """
    if not company:
        return ""
    key = company.lower() + ("|" + ",".join(tlds) if tlds else "")
    if key in _SITE_CACHE:
        return _SITE_CACHE[key]
    toks = [w for w in re.findall(r"[a-z]{4,}", company.lower()) if w not in CO_STOP]
    slug = re.sub(r"[^a-z0-9]", "", company.lower())
    best = ""
    if len(slug) >= 4 and toks:
        best = _try_slug(slug, toks, tlds)
    if not best and len(toks) > 1:
        best = _try_slug(toks[0], [toks[0]], tlds)
    _SITE_CACHE[key] = best
    return best


def cse_site(company, key, cx):
    """Google 自定义搜索（免费额度 100 次/天，需自己申请 key+cx），准确率远高于猜域名。"""
    if not (key and cx and company):
        return ""
    url = ("https://www.googleapis.com/customsearch/v1?key=%s&cx=%s&num=5&q=%s"
           % (urllib.parse.quote(key), urllib.parse.quote(cx),
              urllib.parse.quote('"%s" official site' % company)))
    try:
        raw = _get(url, timeout=15)
        data = json.loads(raw or "{}")
    except Exception:  # noqa: BLE001
        return ""
    toks = [w for w in re.findall(r"[a-z]{4,}", company.lower()) if w not in CO_STOP]
    for item in (data.get("items") or []):
        host = re.sub(r"^https?://", "", (item.get("link") or "")).split("/")[0].lower()
        if not host or DOM_BLOCK.search(host):
            continue
        core = host.replace("www.", "").split(".")[0]
        if any(t in core for t in toks):
            return host
    return ""


def find_site(company, cse=None, tlds=None):
    site = guess_site(company, tlds)
    if not site and cse:
        site = cse_site(company, cse.get("key"), cse.get("cx"))
        if site:
            _SITE_CACHE[company.lower()] = site
    return site

FTS_API = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"


def _get_bytes(url, timeout=90, retries=3):
    """分块读 + 重试：这个接口单次要拉 1MB+，直连偶发 IncompleteRead。"""
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept": "application/json",
                "Accept-Encoding": "gzip, deflate"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                chunks = []
                while True:
                    b = r.read(65536)
                    if not b:
                        break
                    chunks.append(b)
                return b"".join(chunks)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 + 2 * i)
    raise RuntimeError(str(last)[:80])


def uk_scan(since_iso, keywords, limit=100, until_iso=None):
    """拉英国 Find a Tender 的增量公告（OCDS 官方接口，含买方联系人）。"""
    url = "%s?updatedFrom=%s&limit=%d" % (FTS_API, urllib.parse.quote(since_iso), limit)
    if until_iso:
        url += "&updatedTo=" + urllib.parse.quote(until_iso)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    d = json.loads(_get_bytes(url).decode("utf-8", "replace"))
    out = []
    for pkg in (d.get("releases") or []):
        tags = pkg.get("tag") or []
        if "tender" not in tags:
            continue
        t = pkg.get("tender") or {}
        if (t.get("status") or "") not in ("active", "planned", "withdrawn", ""):
            continue
        text = ("%s %s" % (t.get("title") or "", t.get("description") or "")).lower()
        title_low = (t.get("title") or "").lower()
        # 英国公告标题偏"工程"，只认标题命中，避免描述里一个 heating 就混进来
        kw = next((k for k in keywords if k.lower() in title_low), None)
        if not kw:
            continue
        end = ((t.get("tenderPeriod") or {}).get("endDate") or "")[:10]
        end_ts = _ymd_to_ts(end)
        if end_ts and end_ts < time.time():
            continue
        buyer = pkg.get("buyer") or {}
        contact = {}
        for p in (pkg.get("parties") or []):
            if "buyer" in (p.get("roles") or []):
                cp = p.get("contactPoint") or {}
                if cp.get("email") or cp.get("telephone"):
                    contact = {"org": p.get("name") or buyer.get("name") or "",
                               "person": cp.get("name") or "",
                               "email": (cp.get("email") or "").strip().lower(),
                               "phone": cp.get("telephone") or "",
                               "website": cp.get("url") or ""}
                    break
        rid = str(pkg.get("id") or "")
        pub_ts = _ymd_to_ts(((t.get("tenderPeriod") or {}).get("startDate") or
                             pkg.get("date") or "")[:10])
        out.append({
            "id": "uk:" + (rid or str(pkg.get("ocid"))),
            "title": t.get("title") or "(no title)",
            "buyer": buyer.get("name") or contact.get("org") or "—",
            "deadline": end, "deadline_ts": end_ts, "pub_ts": pub_ts or int(time.time()),
            "url": "https://www.find-tender.service.gov.uk/Notice/" + rid,
            "kw": kw, "contact": contact,
            "value": ((t.get("value") or {}).get("amount")),
        })
    return out


# ================================================================= 打分（Reddit）

STRONG = [
    (r"looking for (?:a |an )?(?:supplier|manufacturer|factory|vendor|wholesaler)", 30),
    (r"need (?:a |an )?(?:supplier|manufacturer|factory|vendor)", 28),
    (r"can (?:anyone|someone|somebody) recommend (?:a |an )?(?:supplier|manufacturer|factory)", 28),
    (r"(?:supplier|manufacturer) (?:recommendation|suggestion|recommendations|suggestions)", 26),
    (r"where (?:can|do) i (?:buy|get|source).{0,45}(?:bulk|wholesale|supplier)", 26),
    (r"where to (?:buy|source).{0,35}(?:bulk|wholesale)", 24),
    (r"(?:hire|need|looking for|find) (?:a |an )?(?:sourcing agent|sourcing agency|sourcing company)", 26),
    (r"(?:find|finding) (?:a )?(?:reliable |good |cheap )?(?:supplier|manufacturer|factory)", 24),
    (r"who (?:can|should i) (?:supply|contact)", 22),
    (r"looking to (?:import|source)", 22),
    (r"(?:need|want|get|request) (?:a )?quote", 16),
    (r"trusted (?:supplier|manufacturer)", 20),
    (r"(?:supplier|manufacturer|factory) for (?:my|our) (?:brand|business|store|shop)", 24),
    (r"(?:start|starting) (?:a |my )?(?:brand|business|store).{0,40}(?:supplier|manufacturer|factory)", 20),
    (r"(?:any|anyone) (?:good |reliable )?(?:supplier|manufacturer)", 18),
    (r"(?:source|sourcing) (?:from|in) china", 18),
    (r"how (?:do|can) i (?:find|get in touch with) (?:a )?(?:supplier|manufacturer)", 20),
    (r"bulk (?:order|purchase|buy).{0,30}(?:from|with)", 18),
    (r"(?:recommend|suggest) (?:a |an )?(?:supplier|manufacturer|factory|vendor)", 20),
]

SOFT = [
    (r"private labell?(?:ing|ed)?", 10), (r"\bmoq\b", 10), (r"\boem\b|\bodm\b", 10),
    (r"\bwholesale\b", 6), (r"\bbulk\b", 6), (r"\bsupplier\b", 4), (r"\bmanufacturer\b", 4),
    (r"\bfactory\b", 4), (r"\bali(?:baba|express)\b", 4), (r"\bdropship", 3),
    (r"\bsample\b", 3), (r"\bproduction run\b", 4), (r"\bpurchase order\b", 4),
]

NEGATIVE = [
    (r"(?:i|we) (?:am|are) (?:a |an )?(?:supplier|manufacturer|factory|wholesaler|sourcing agent)", 35),
    (r"(?:we|i) (?:offer|provide|speciali[sz]e in).{0,50}(?:manufactur|supplier|oem)", 30),
    (r"(?:our|my) (?:own )?factory", 30),
    (r"(?:dm|pm|message) (?:me|us).{0,25}(?:price|quote|sample)", 25),
    (r"\[for hire\]", 40), (r"\[hiring\]", 40),
    (r"\bhiring\b", 20), (r"\bjob (?:opening|posting)\b", 25),
    (r"looking for (?:a )?(?:job|freelancer|intern|developer|va)\b", 30),
    (r"(?:free|cheap) (?:seo|marketing|website|audit)", 25),
    (r"\bpromo code\b", 20),
    (r"(?:was|were) scammed|scammer alert", 18),
    (r"\bi(?:'m| am) (?:selling|offering)\b", 30),
    (r"\bwe (?:sell|produce|make|manufacture)\b", 25),
    (r"\bdropshipping agent\b|\bfreight forwarder\b|\bagent in (?:shenzhen|china|guangzhou|yiwu)\b", 28),
    (r"\bfrom the (?:factory|supplier) side\b", 30),
    (r"\bbook (?:a )?call\b|\blink in (?:bio|comments)\b|\bwe help (?:brands|sellers|ecommerce)\b", 22),
    (r"\bmy (?:company|factory|product)\b", 12),
    (r"how to (?:tell|spot|verify|vet|check)\b", 14),
    (r"\bred flags?\b", 10),
    (r"\blessons? (?:learned|from)\b", 8),
]

CONTACT = [
    (r"[\w.+-]+@[\w-]+\.[\w.]{2,}", 10),
    (r"(?:whats?app|telegram|wechat|signal)", 8),
    (r"\bdm me\b|\bcontact me\b|\bemail me\b", 6),
    (r"\+\d{1,3}[\s-]?\d{6,}", 6),
]

BUYER_VOICE = re.compile(r"\b(?:i|we|i'm|i am|we're|we are|my|our)\b")
_STRONG_C = [(re.compile(p), w) for p, w in STRONG]
_SOFT_C = [(re.compile(p), w) for p, w in SOFT]
_NEG_C = [(re.compile(p), w) for p, w in NEGATIVE]
_CONTACT_C = [(re.compile(p), w) for p, w in CONTACT]


def score_post(title, body, created, comments, author, cfg):
    text = (title + "\n" + body).lower()
    if len(text) < 25 or author in ("AutoModerator", "[deleted]") or author.endswith("bot"):
        return 0, [], []
    head = (title + "\n" + body[:420]).lower()

    s, hits, strong_n = 0.0, [], 0
    for pat, w in _STRONG_C:
        m = pat.search(head)
        if m:
            s += w
            strong_n += 1
            hits.append("求购·" + m.group(0)[:38])
    deep_only = False
    if strong_n == 0:
        for pat, _ in _STRONG_C:
            if pat.search(text):
                s += 6
                hits.append("求购(正文深处)")
                break
        else:
            return 0, [], []
        deep_only = True

    s += min(sum(w for pat, w in _SOFT_C if pat.search(text)), 14)

    for pat, w in _CONTACT_C:
        if pat.search(text):
            s += w
            hits.append("有联系方式")
            break

    neg, negsum = [], 0
    for pat, w in _NEG_C:
        m = pat.search(text)
        if m:
            negsum += w
            neg.append(m.group(0)[:38])

    niche = [t for t in cfg.get("niche_terms", []) if re.search(r"\b" + re.escape(t), text)]
    if niche:
        s += 12
        hits.append("品类·" + ",".join(niche[:3]))

    if not BUYER_VOICE.search(text[:900]):
        s -= 12
        neg.append("无买家口吻")

    age_d = max(0.0, (time.time() - created) / 86400.0)
    for limit, bonus in ((1, 18), (3, 14), (7, 10), (14, 6), (30, 4), (60, 2)):
        if age_d <= limit:
            s += bonus
            break

    if comments >= 3:
        s += 4
    if negsum >= 28 or deep_only:
        s = min(s, 36)
    if not niche and cfg.get("require_niche", False):
        s = min(s, 35)          # 跟你四个品类都不沾边的帖子，不占位置
        neg.append("非目标品类")
    return max(0, min(100, round(s))), hits, neg


# ================================================================= 通知

def toast(title, body):
    """弹系统通知。notify.ps1 用返回码表示成败，避免中文编码问题。"""
    try:
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", NOTIFY_PS1, "-Title", title, "-Body", body],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def beep():
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:  # noqa: BLE001
        pass


# ================================================================= 引擎

def tkey(title):
    return re.sub(r"[^a-z]", "", (title or "").lower())[:40]


class Engine(threading.Thread):
    def __init__(self, store, cfg):
        super().__init__(daemon=True)
        self.store = store
        self.cfg = cfg
        self.stop_flag = threading.Event()
        self.wake = threading.Event()
        self.scanning = False
        self.next_run = 0.0
        self.last_scan = store.get_meta("last_scan") or "—"
        self.progress = "等待首次扫描"
        self.new_count = 0
        self.seen_title = {tkey(r["title"]) for r in store.all(100000)}

    def scan_now(self):
        self.wake.set()

    def news_enrich_loop(self):
        """常驻线程：慢慢给新闻线索补官网/邮箱，不占用扫描时间。

        每条之间歇 15 秒，避免把本机和目标站都打爆；一天能跑约 2000 次尝试。
        """
        time.sleep(90)                      # 启动后先让主扫描跑完
        while not self.stop_flag.is_set():
            try:
                todo = self.store.missing_news(2)
                leads = [dict(r, score=0, source="news") for r in todo]
                if leads:
                    self.enrich_news(leads, nmax=2)
                reg = self.store.missing_registry(1)
                if reg:
                    self.enrich_registry(reg, nmax=1)
                buyer = self.store.missing_site("buyer", 3)
                if buyer:
                    self.enrich_site_leads(buyer, nmax=3, label="买家")
                osm = self.store.missing_site("osm", 2)
                if osm:
                    self.enrich_site_leads(osm, nmax=2, label="地图名录")
            except Exception as e:  # noqa: BLE001
                log("补邮箱线程异常：%s" % str(e)[:70])
            for _ in range(15):
                if self.stop_flag.is_set():
                    return
                time.sleep(1)

    def stop(self):
        self.stop_flag.set()
        self.wake.set()

    def run(self):
        while not self.stop_flag.is_set():
            try:
                self.do_scan()
            except Exception as e:  # noqa: BLE001
                log("扫描出错：%s" % e)
                self.progress = "出错：%s" % e
            if self.stop_flag.is_set():
                break
            interval = max(1, int(self.cfg.get("interval_minutes", 10))) * 60
            self.next_run = time.time() + interval
            self.wake.wait(interval)
            self.wake.clear()

    def scan_tenders(self):
        """扫 EU 官方招标库，返回新增的招标线索。"""
        tcfg = self.cfg.get("ted") or {}
        if not tcfg.get("enabled", True):
            return []
        kws = tcfg.get("keywords") or []
        days = int(tcfg.get("days", 45))
        per = int(tcfg.get("per_keyword", 25))
        start = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y%m%d")
        out, seen = [], set()

        for i, kw in enumerate(kws, 1):
            self.progress = "招标查询 %d/%d" % (i, len(kws))
            q = 'FT~"%s" AND publication-date>=%s' % (kw, start)
            try:
                d = _post_json(TED_API, {"query": q, "fields": TED_FIELDS,
                                         "page": 1, "limit": per})
            except Exception as e:  # noqa: BLE001
                log("招标查询失败(%s)：%s" % (kw, str(e)[:80]))
                continue
            for n in (d.get("notices") or []):
                pn = str(n.get("publication-number") or "")
                if not pn or pn in seen:
                    continue
                seen.add(pn)
                title = _multi_text(n.get("notice-title"))
                buyer = _multi_text(n.get("buyer-name"))
                place = _multi_text(n.get("place-of-performance"))
                cpv = _first(n.get("classification-cpv"))
                ddl = _multi_text(n.get("deadline-receipt-tender-date-lot"), 1)
                pub_ts = _ymd_to_ts(n.get("publication-date"))
                ddl_ts = _ymd_to_ts(ddl)
                body = "买方：%s\n地点：%s\nCPV：%s\n截止：%s" % (buyer, place, cpv, ddl[:10] or "—")
                score, hits, neg = score_tender(title, body, pub_ts, ddl_ts, kw)
                if score < int(self.cfg.get("min_score", 40)):
                    continue
                lead = {
                    "id": "ted:" + pn, "score": score,
                    "subreddit": _country_of(title, place),
                    "author": buyer[:60] or "—",
                    "created": pub_ts, "title": title[:300], "body": body,
                    "comments": 0,
                    "url": "https://ted.europa.eu/en/notice/-/detail/" + pn,
                    "hits": " | ".join(hits), "neg": " | ".join(neg),
                    "source": "ted",
                }
                if self.store.add(lead):
                    out.append(lead)
        log("招标扫描：%d 个关键词，新增 %d 条" % (len(kws), len(out)))
        self.enrich_contacts(out[:int(self.cfg.get("enrich_max", 12))])
        return out

    def enrich_contacts(self, leads):
        """去公告 XML 里挖买方联系人 / 邮箱 / 电话。"""
        for l in sorted(leads, key=lambda x: -x["score"]):
            if l.get("source") != "ted":
                continue
            pn = l["id"][4:]
            try:
                c = ted_contact(pn, l.get("author"))
            except Exception as e:  # noqa: BLE001
                log("联系方式抓取失败(%s)：%s" % (pn, str(e)[:60]))
                continue
            if c:
                self.store.set_contact(l["id"], c)
                l.update({"email": c.get("email", ""), "phone": c.get("phone", ""),
                          "person": c.get("person", ""), "website": c.get("website", "")})
                l["hits"] = (l["hits"] + " | 有联系方式").strip(" |")

    def enrich_news(self, leads, nmax=2):
        """新闻线索：从标题提公司名 -> 猜官网 -> 抓 info/sales 邮箱。

        抓到邮箱的新闻线索才能进自动发信队列；抓不到也保留为人工跟进线索，
        但会打上 enrich_tried 标记，不再反复试同一批。
        """
        cands = [l for l in sorted(leads, key=lambda x: -x["score"])
                 if l.get("source") == "news" and not l.get("email")]
        if not cands:
            return
        import osm_buyers as OB
        for l in cands[:nmax]:
            company = news_company(l.get("title", ""))
            try:
                if not company:
                    continue
                self.progress = "新闻补邮箱：%s" % company[:18]
                site = find_site(company, (self.cfg.get("intl") or {}).get("cse"))
                if not site:
                    log("新闻补邮箱：%s 没找到官网，转人工" % company[:26])
                    continue
                try:
                    email, phone = OB.enrich("https://" + site)
                except Exception:  # noqa: BLE001
                    continue
                # 电话只留像电话的：数字 9-15 位、非数字字符不超过 3 个
                digits = re.sub(r"\D", "", phone or "")
                if not digits or not (9 <= len(digits) <= 15) or \
                        len(re.sub(r"\d", "", phone or "")) > 3:
                    phone = ""
                if not email and not phone:
                    log("新闻补邮箱：%s 官网 %s 没抓到邮箱" % (company[:22], site))
                    continue
                c = {"org": company, "website": "https://" + site,
                     "email": email, "phone": phone, "person": ""}
                self.store.set_contact(l["id"], c)
                l.update(c)
                l["hits"] = (l.get("hits", "") + " | 已补联系方式").strip(" |")
                log("新闻补到联系方式：%s -> %s %s" % (company[:26], email or "-", phone or "-"))
            finally:
                try:
                    self.store.mark_enrich_tried(l["id"])
                except Exception:  # noqa: BLE001
                    pass

    def enrich_registry(self, leads, nmax=2):
        """注册库名册：公司名 -> 官方域名 -> info/sales 邮箱。

        挪威 Brreg 有时直接带官网，那就跳过猜域名这一步。
        """
        cands = [l for l in sorted(leads, key=lambda x: -x.get("score", 0))
                 if l.get("source") in ("ch", "brreg") and not l.get("email")]
        if not cands:
            return
        import osm_buyers as OB
        for l in cands[:nmax]:
            company = reg_company(l.get("org") or l.get("title") or "")
            site = (l.get("website") or "").replace("https://", "").replace("http://", "").strip("/")
            try:
                if not company and not site:
                    continue
                if not site:
                    self.progress = "名录补官网：%s" % company[:16]
                    tlds = ["com", "co.uk"] if l.get("source") == "ch" else ["no", "com"]
                    site = find_site(company, (self.cfg.get("intl") or {}).get("cse"), tlds)
                if not site:
                    log("名录补官网：%s 没找到官网，转人工" % company[:24])
                    continue
                try:
                    email, phone = OB.enrich("https://" + site)
                except Exception as e:  # noqa: BLE001
                    log("名录补官网：%s 官网站点 %s 打不开（%s）" % (
                        company[:20], site, type(e).__name__))
                    continue
                digits = re.sub(r"\D", "", phone or "")
                if not digits or not (9 <= len(digits) <= 15) or \
                        len(re.sub(r"\d", "", phone or "")) > 3:
                    phone = ""
                if not email and not phone:
                    log("名录补官网：%s 官网 %s 没抓到邮箱" % (company[:20], site))
                    continue
                c = {"org": company, "website": "https://" + site,
                     "email": email, "phone": phone, "person": ""}
                self.store.set_contact(l["id"], c)
                l.update(c)
                log("名录补到联系方式：%s -> %s %s" % (company[:24], email or "-", phone or "-"))
            finally:
                try:
                    self.store.mark_enrich_tried(l["id"])
                except Exception:  # noqa: BLE001
                    pass

    def enrich_site_leads(self, leads, nmax=2, label="渠道"):
        """已有官网的线索：直接抓官网联系页补邮箱/电话，不猜域名。

        邮箱证据分级标 website；buyer / osm 渠道共用。
        """
        cands = [l for l in leads if not l.get("email")]
        if not cands:
            return
        import osm_buyers as OB
        for l in cands[:nmax]:
            site = (l.get("website") or "").replace("https://", "").replace("http://", "").strip("/")
            try:
                if not site:
                    continue
                try:
                    email, phone = OB.enrich("https://" + site)
                except Exception as e:
                    log("%s补邮箱：%s 官网打不开（%s）" % (label, site[:20], type(e).__name__))
                    continue
                digits = re.sub(r"\D", "", phone or "")
                if not digits or not (9 <= len(digits) <= 15) or \
                        len(re.sub(r"\d", "", phone or "")) > 3:
                    phone = ""
                if not email and not phone:
                    log("%s补邮箱：%s 官网没抓到邮箱" % (label, site[:24]))
                    continue
                self.store.set_contact(l["id"], {"org": l.get("org", ""), "website": "https://" + site,
                                                 "email": email, "phone": phone, "person": "",
                                                 "email_source": "website"})
                log("%s补到联系方式：%s -> %s %s" % (label, site[:22], email or "-", phone or "-"))
            finally:
                try:
                    self.store.mark_enrich_tried(l["id"])
                except Exception:
                    pass

    def enrich_buyer_site(self, leads, nmax=2):
        self.enrich_site_leads(leads, nmax=nmax, label="买家")

    def backfill_contacts(self, n=4):
        """老线索慢慢补齐联系方式，每轮补几条。"""
        try:
            todo = self.store.missing_contact("ted", n)
        except Exception:  # noqa: BLE001
            return
        for row in todo:
            pn = row["id"][4:]
            try:
                c = ted_contact(pn, row.get("author"))
            except Exception:  # noqa: BLE001
                continue
            if c:
                self.store.set_contact(row["id"], c)

    def scan_uk(self):
        """英国 Find a Tender：增量扫，带买方联系人。"""
        ucfg = self.cfg.get("uk") or {}
        if not ucfg.get("enabled", True):
            return []
        kws = ucfg.get("keywords") or (self.cfg.get("ted") or {}).get("keywords") or []
        days = int(ucfg.get("initial_days", 3))
        now = datetime.now(timezone.utc)
        cp = self.store.get_meta("cp:uk")
        try:
            start = datetime.strptime(cp, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc) \
                if cp else now - timedelta(days=days)
        except Exception:  # noqa: BLE001
            start = now - timedelta(days=days)
        if start >= now - timedelta(minutes=5):
            return []

        out, cursor, pages = [], start, 0
        while cursor < now and pages < 12:
            end = min(cursor + timedelta(hours=12), now)
            self.progress = "英国招标 %d/%d" % (pages + 1, max(1, int((now - start).total_seconds() // 43200) + 1))
            try:
                rows = uk_scan(cursor.strftime("%Y-%m-%dT%H:%M:%S"), kws, 100,
                               end.strftime("%Y-%m-%dT%H:%M:%S"))
            except Exception as e:  # noqa: BLE001
                log("英国招标抓取失败：%s" % str(e)[:80])
                return out
            for r in rows:
                body = "买方：%s\n截止：%s" % (r["buyer"], r["deadline"] or "—")
                if r.get("value"):
                    body += "\n预算：%.0f" % float(r["value"])
                score, hits, neg = score_tender(r["title"], body, r["pub_ts"],
                                                r["deadline_ts"], r["kw"])
                if score < int(self.cfg.get("min_score", 45)):
                    continue
                c = r.get("contact") or {}
                lead = {
                    "id": r["id"], "score": score, "subreddit": "UK",
                    "author": (r["buyer"] or "—")[:60], "created": r["pub_ts"],
                    "title": r["title"][:300], "body": body, "comments": 0,
                    "url": r["url"], "hits": " | ".join(hits), "neg": " | ".join(neg),
                    "source": "uk", "email": c.get("email", ""), "phone": c.get("phone", ""),
                    "person": c.get("person", ""), "website": c.get("website", ""),
                    "org": c.get("org", ""),
                }
                if self.store.add(lead):
                    out.append(lead)
            cursor = end
            pages += 1
        self.store.set_meta("cp:uk", (datetime.now(timezone.utc) - timedelta(minutes=2))
                            .strftime("%Y-%m-%dT%H:%M:%S"))
        log("英国招标：%d 个窗口，新增 %d 条" % (pages, len(out)))
        return out

    def scan_registries(self):
        """公司注册库：英国 Companies House + 挪威 Brreg，按行业码轮转拉在营公司。

        这两路只给名册（公司名/地址/行业），邮箱靠后台「域名直猜 + 标题校验」补，
        所以默认不进自动发信队列，只当高精度买家池。
        """
        icfg = self.cfg.get("intl") or {}
        rcfg = icfg.get("registries") or {}
        if not rcfg.get("enabled") or INTL is None:
            return []
        INTL.set_proxy(self.cfg.get("proxy") or "")
        base = int(rcfg.get("score", 78))
        cap = int(rcfg.get("max_new_per_run", 60))
        per = int(rcfg.get("max_new_per_source", 30))
        day_cap = int(rcfg.get("max_new_per_day", 200))
        # 每日配额：名册池子很大，不设上限会把库撑爆、也会把补邮箱线程压死
        today = datetime.now().strftime("%Y-%m-%d")
        try:
            if (self.store.get_meta("reg:day") or "") != today:
                self.store.set_meta("reg:day", today)
                self.store.set_meta("reg:count", 0)
            used = int(self.store.get_meta("reg:count") or 0)
        except Exception:  # noqa: BLE001
            used = 0
        left = max(0, day_cap - used)
        if left <= 0:
            return []
        cap = min(cap, left)
        out = []
        counts = {"ch": 0, "brreg": 0}

        def _push(r, cat, src):
            if len(out) >= cap or counts.get(src, 0) >= per:
                return
            score = base + (2 if cat else 0)
            lead = {
                "id": r["id"], "score": min(96, score),
                "subreddit": ("英国" if src == "ch" else "挪威"),
                "author": (r.get("buyer") or r["title"])[:60], "created": int(time.time()),
                "title": r["title"], "body": r["body"], "comments": 0,
                "url": r["url"],
                "hits": " | ".join([x for x in ("名册·在营", ("品类·" + cat) if cat else "") if x]),
                "neg": "",
                "source": src, "org": r.get("buyer") or r["title"],
                "website": r.get("website") or "",
                "category": cat or (_CATS.classify(r["title"], r["body"])
                                    if _CATS else ""),
            }
            if self.store.add(lead):
                out.append(lead)
                counts[src] = counts.get(src, 0) + 1

        # 1) 英国：SIC 码轮转
        ch = rcfg.get("ch") or {}
        if ch.get("key") and ch.get("sic"):
            for item in ch["sic"]:
                if len(out) >= cap or counts["ch"] >= per:
                    break
                code = str(item.get("code") or "").strip()
                cat = str(item.get("category") or "").strip()
                if not code:
                    continue
                meta_k = "cp:ch:%s" % code
                try:
                    start = int(self.store.get_meta(meta_k) or 0)
                except Exception:  # noqa: BLE001
                    start = 0
                self.progress = "英国注册库 SIC %s" % code
                try:
                    rows = INTL.companies_house(ch["key"], code, cat,
                                                size=int(ch.get("size", 50)), start=start)
                except Exception as e:  # noqa: BLE001
                    log("英国注册库失败(SIC %s)：%s" % (code, str(e)[:60]))
                    continue
                for r in rows:
                    _push(r, cat, "ch")
                if rows:
                    nxt = start + int(ch.get("size", 50))
                    self.store.set_meta(meta_k, 0 if nxt >= int(ch.get("max_scan", 2000)) else nxt)

        # 2) 挪威：NACE 码轮转
        no = rcfg.get("brreg") or {}
        if (no.get("enabled", True)) and no.get("koder"):
            for item in no["koder"]:
                if len(out) >= cap or counts["brreg"] >= per:
                    break
                code = str(item.get("code") or "").strip()
                cat = str(item.get("category") or "").strip()
                if not code:
                    continue
                meta_k = "cp:no:%s" % code
                try:
                    page = int(self.store.get_meta(meta_k) or 0)
                except Exception:  # noqa: BLE001
                    page = 0
                self.progress = "挪威注册库 %s" % code
                try:
                    rows = INTL.brreg(code, cat, size=int(no.get("size", 50)), page=page)
                except Exception as e:  # noqa: BLE001
                    log("挪威注册库失败(%s)：%s" % (code, str(e)[:60]))
                    continue
                for r in rows:
                    _push(r, cat, "brreg")
                if rows:
                    self.store.set_meta(meta_k, page + 1 if page < int(no.get("max_page", 40)) else 0)

        if out:
            try:
                self.store.set_meta("reg:count", used + len(out))
            except Exception:  # noqa: BLE001
                pass
            log("注册库：新增 %d 家（英国 %d / 挪威 %d），今日累计 %d/%d" % (
                len(out), len([x for x in out if x["source"] == "ch"]),
                len([x for x in out if x["source"] == "brreg"]), used + len(out), day_cap))
        return out

    def scan_intl(self):
        """全球采购情报：世行贷款项目招标 + 多语种扩张信号新闻。"""
        icfg = self.cfg.get("intl") or {}
        if not icfg.get("enabled", False) or INTL is None:
            return []
        INTL.set_proxy(self.cfg.get("proxy") or "")
        out = []
        cap = int(icfg.get("max_new_per_scan", 15))
        minsc = int(icfg.get("min_score", 58))

        # 1) 世行采购公告：正在招的机构买家（带公告正文，数据量大，默认每小时跑一次）
        wb = icfg.get("worldbank") or {}
        wb_due = False
        if wb.get("enabled", True):
            every = max(15, int(wb.get("every_minutes", 60)))
            try:
                last = float(self.store.get_meta("cp:wb") or 0)
            except Exception:  # noqa: BLE001
                last = 0.0
            wb_due = (time.time() - last) >= every * 60
        if wb_due:
            days = int(wb.get("days", 7))
            self.progress = "世行公告"
            try:
                rows = INTL.worldbank(wb.get("keywords") or [], days=days,
                                      rows=int(wb.get("rows", 300)))
            except Exception as e:  # noqa: BLE001
                log("世行公告失败：%s" % str(e)[:70])
                rows = []
            for r in rows:
                if len(out) >= cap:
                    break
                kw = r.get("kw") or ""
                score, hits, neg = score_tender(r["title"], r["body"], r["ts"], 0, kw)
                if score < minsc:
                    continue
                lead = {
                    "id": r["id"], "score": score, "subreddit": r["country"][:28],
                    "author": (r["buyer"] or "—")[:60], "created": r["ts"],
                    "title": r["title"], "body": r["body"], "comments": 0,
                    "url": r["url"], "hits": " | ".join(hits), "neg": " | ".join(neg),
                    "source": "wb",
                    "category": (_CATS.classify(r["title"], r["body"], kw)
                                 if _CATS else ""),
                }
                if self.store.add(lead):
                    out.append(lead)
            self.store.set_meta("cp:wb", str(int(time.time())))

        # 2) 新闻信号：新酒店/新洗衣厂/锅炉改造/贴膜扩店
        ncfg = icfg.get("news") or {}
        if ncfg.get("enabled", True) and len(out) < cap:
            per = int(ncfg.get("per_query", 12))
            seen_title = set()
            for q in (ncfg.get("queries") or []):
                if len(out) >= cap:
                    break
                self.progress = "新闻信号·%s" % str(q.get("kw") or "")[:8]
                try:
                    items = INTL.gnews(q["q"], hl=q.get("hl", "en-US"),
                                       gl=q.get("gl", "US"), ceid=q.get("ceid", "US:en"),
                                       limit=per)
                except Exception as e:  # noqa: BLE001
                    log("新闻信号失败(%s)：%s" % (str(q.get("q"))[:24], str(e)[:60]))
                    continue
                for it in items:
                    if len(out) >= cap:
                        break
                    tk = tkey(it["title"])
                    if not tk or tk in self.seen_title or tk in seen_title:
                        continue
                    seen_title.add(tk)
                    score, hits, neg = INTL.score_signal(
                        it["title"], it["desc"], it["ts"], q.get("kw") or "")
                    if score < minsc:
                        continue
                    pub = it.get("publisher") or ""
                    body = (it.get("desc") or "")[:600]
                    if pub:
                        body = "来源：%s\n%s" % (pub, body)
                    lead = {
                        "id": "news:" + hashlib.md5(it["link"].encode("utf-8")).hexdigest()[:16],
                        "score": score, "subreddit": (pub or "新闻")[:28],
                        "author": (pub or "新闻")[:60], "created": it["ts"] or int(time.time()),
                        "title": it["title"][:300], "body": body, "comments": 0,
                        "url": it["link"], "hits": " | ".join(hits), "neg": " | ".join(neg),
                        "source": "news",
                        "country": (geo.geo_country(it["title"], it["desc"], "", it["link"],
                                                    "news", gl=q.get("gl", "")) if geo else ""),
                        "category": (_CATS.classify(it["title"], it["desc"], q.get("kw") or "")
                                     if _CATS else ""),
                    }
                    if self.store.add(lead):
                        self.seen_title.add(tk)
                        out.append(lead)
        if out:
            log("全球情报：新增 %d 条（世行招标 + 新闻信号）" % len(out))
        return out

    def scan_world(self):
        """世界采购平台：联合国 UNGM / 巴西 PNCP / 哥伦比亚 SECOP。

        三路各自独立 try/except：任何一路报错只写日志，其余照跑。
        与注册库同一套闸门：单轮总量、单源上限、每日上限，避免把库撑爆。
        """
        icfg = self.cfg.get("intl") or {}
        wcfg = icfg.get("world") or {}
        if not wcfg.get("enabled") or INTL is None:
            return []
        INTL.set_proxy(self.cfg.get("proxy") or "")
        cap = int(wcfg.get("max_new_per_run", 24))
        per = int(wcfg.get("max_new_per_source", 10))
        day_cap = int(wcfg.get("max_new_per_day", 90))
        minsc = int(wcfg.get("min_score", 56))
        today = datetime.now().strftime("%Y-%m-%d")
        try:
            if (self.store.get_meta("world:day") or "") != today:
                self.store.set_meta("world:day", today)
                self.store.set_meta("world:count", 0)
            used = int(self.store.get_meta("world:count") or 0)
        except Exception:  # noqa: BLE001
            used = 0
        left = max(0, day_cap - used)
        if left <= 0:
            return []
        cap = min(cap, left)
        out, counts = [], {}
        names = {"ungm": "联合国采购", "pncp": "巴西采购", "secop": "哥伦比亚采购",
                 "isdb": "IsDB 伊斯兰开发银行", "tned": "荷兰采购", "boamp": "法国采购",
                 "prozorro": "乌克兰采购", "mrgovil": "以色列采购", "bsky": "Bluesky 社媒监听"}

        for src in ("ungm", "pncp", "secop", "isdb", "tned", "boamp", "prozorro", "mrgovil", "bsky"):
            scfg = wcfg.get(src) or {}
            if not scfg.get("enabled", True):
                continue
            every = max(20, int(scfg.get("every_minutes", 180)))
            meta = "cp:world:%s" % src
            try:
                last = float(self.store.get_meta(meta) or 0)
            except Exception:  # noqa: BLE001
                last = 0.0
            if time.time() - last < every * 60:
                continue
            self.progress = names.get(src, src)
            rows = []
            try:
                kws = [k for k in (scfg.get("keywords") or []) if k]
                # 关键词轮转：每源有整轮时间预算，一轮跑不完全部关键词时，
                # 下一轮从上次断点接着跑，保证所有关键词都能覆盖到。
                if src in ("pncp", "secop", "tned", "boamp", "prozorro", "mrgovil") and kws:
                    rmeta = "cp:world:rot:%s" % src
                    try:
                        rot = int(self.store.get_meta(rmeta) or 0)
                    except Exception:  # noqa: BLE001
                        rot = 0
                    rot = rot % len(kws)
                    kws = kws[rot:] + kws[:rot]
                    self.store.set_meta(rmeta, str((rot + 1) % len(kws)))
                if src == "ungm":
                    rows = INTL.ungm(kws, pages=int(scfg.get("pages", 6)),
                                     days=int(scfg.get("days", 10)))
                elif src == "pncp":
                    rows = INTL.pncp(kws, pages=int(scfg.get("pages", 1)),
                                     days=int(scfg.get("days", 15)))
                elif src == "isdb":
                    rows = INTL.isdb(kws, pages=int(scfg.get("pages", 3)),
                                     days=int(scfg.get("days", 120)))
                elif src == "tned":
                    rows = INTL.tned(kws, pages=int(scfg.get("pages", 2)),
                                     days=int(scfg.get("days", 30)))
                elif src == "boamp":
                    rows = INTL.boamp(kws, rows=int(scfg.get("rows", 20)),
                                      days=int(scfg.get("days", 30)))
                elif src == "prozorro":
                    rows = INTL.prozorro(kws, pages=int(scfg.get("pages", 1)),
                                         days=int(scfg.get("days", 30)))
                elif src == "mrgovil":
                    rows = INTL.mrgovil(kws, pages=int(scfg.get("pages", 1)),
                                        days=int(scfg.get("days", 30)))
                elif src == "bsky":
                    rows = INTL.bsky(kws, limit=int(scfg.get("limit", 8)),
                                     days=int(scfg.get("days", 7)))
                else:
                    rows = INTL.secop(kws, days=int(scfg.get("days", 20)),
                                      limit=int(scfg.get("limit", 40)))
            except Exception as e:  # noqa: BLE001
                log("%s 抓取失败：%s" % (names.get(src, src), str(e)[:70]))
                rows = []
            self.store.set_meta(meta, str(int(time.time())))
            log("%s：抓到 %d 条候选" % (names.get(src, src), len(rows)))
            for r in rows:
                if len(out) >= cap or counts.get(src, 0) >= per:
                    break
                if src == "bsky":
                    score, hits, neg = INTL.score_social(r["title"], r["body"], r["ts"], r["kw"])
                else:
                    score, hits, neg = score_tender(r["title"], r["body"], r["ts"],
                                                    r["deadline_ts"], r["kw"])
                thr = 50 if src == "bsky" else minsc
                if score < thr:
                    continue
                cat = ""
                if _CATS:
                    cat = _CATS.classify(r["title"], r["body"], r["kw"],
                                         scfg.get("category") or "")
                hit_tags = list(hits)
                if cat:
                    hit_tags.append("品类·" + cat)
                lead = {
                    "id": r["id"], "score": score,
                    "subreddit": (r.get("country") or "全球")[:28],
                    "author": (r.get("buyer") or r["title"])[:60],
                    "created": r["ts"], "title": r["title"], "body": r["body"],
                    "comments": 0, "url": r["url"],
                    "hits": " | ".join([x for x in hit_tags if x]),
                    "neg": " | ".join(neg), "source": src,
                    "category": cat,
                    "org": r.get("buyer") or "",
                }
                if self.store.add(lead):
                    out.append(lead)
                    counts[src] = counts.get(src, 0) + 1

        if out:
            try:
                self.store.set_meta("world:count", used + len(out))
            except Exception:  # noqa: BLE001
                pass
            log("世界采购：新增 %d 条（联合国 %d / 巴西 %d / 哥伦比亚 %d / IsDB %d / 荷兰 %d / 法国 %d / 乌克兰 %d / 以色列 %d / 社媒 %d），今日累计 %d/%d" % (
                len(out), counts.get("ungm", 0), counts.get("pncp", 0),
                counts.get("secop", 0), counts.get("isdb", 0),
                counts.get("tned", 0), counts.get("boamp", 0),
                counts.get("prozorro", 0), counts.get("mrgovil", 0),
                counts.get("bsky", 0), used + len(out), day_cap))
        return out

    def do_scan(self):
        self.scanning = True
        t0 = time.time()
        subs = self.cfg["subreddits"]
        want = int(self.cfg.get("posts_per_subreddit", 400))
        initial = int(self.cfg.get("initial_days", 45)) * 86400

        jobs, first_any = [], False
        for sub in subs:
            cp = self.store.get_meta("cp:" + sub)
            if cp is None:
                first_any = True
            jobs.append((sub, cp or iso(time.time() - initial), cp is None))

        log("开始扫描 %d 个板块%s" % (len(subs), "（首次，拉历史帖）" if first_any else "（增量）"))
        self.progress = "扫描中 0/%d" % len(subs)
        raw, lock, done = [], threading.Lock(), [0]

        def work(sub, after, first):
            try:
                rows = fetch_sub(sub, after, want if first else 60)
                with lock:
                    raw.extend((sub, x) for x in rows)
            except Exception as e:  # noqa: BLE001
                log("r/%s 抓取失败：%s" % (sub, e))
            finally:
                with lock:
                    done[0] += 1
                    self.progress = "扫描中 %d/%d" % (done[0], len(subs))

        with ThreadPoolExecutor(max_workers=max(1, int(self.cfg.get("workers", 2)))) as ex:
            futs = [ex.submit(work, s, a, f) for s, a, f in jobs]
            for _ in as_completed(futs):
                pass

        newest, seen_ids, new_leads = {}, set(), []
        for sub, x in raw:
            pid = x.get("id") or ""
            if not pid or pid in seen_ids:
                continue
            seen_ids.add(pid)
            created = int(x.get("created_utc") or 0)
            newest[sub] = max(newest.get(sub, 0), created)
            title = (x.get("title") or "").strip()
            body = (x.get("selftext") or "").strip()
            score, hits, neg = score_post(title, body, created, int(x.get("num_comments") or 0),
                                          x.get("author") or "", self.cfg)
            if score < int(self.cfg.get("min_score", 40)):
                continue
            tk = tkey(title)
            if tk and tk in self.seen_title:
                continue
            lead = {
                "id": pid, "score": score, "subreddit": sub, "author": x.get("author") or "",
                "created": created, "title": title, "body": body,
                "comments": int(x.get("num_comments") or 0),
                "url": "https://www.reddit.com" + (x.get("permalink") or ""),
                "hits": " | ".join(hits), "neg": " | ".join(neg),
            }
            if self.store.add(lead):
                self.seen_title.add(tk)
                new_leads.append(lead)

        for sub, ts in newest.items():
            if ts:
                self.store.set_meta("cp:" + sub, iso(ts))

        ted_new = []
        try:
            ted_new = self.scan_tenders()
        except Exception as e:  # noqa: BLE001
            log("招标扫描出错：%s" % e)
        new_leads.extend(ted_new)

        uk_new = []
        try:
            uk_new = self.scan_uk()
        except Exception as e:  # noqa: BLE001
            log("英国招标出错：%s" % e)
        new_leads.extend(uk_new)

        intl_new = []
        try:
            intl_new = self.scan_intl()
        except Exception as e:  # noqa: BLE001
            log("全球情报出错：%s" % e)
        new_leads.extend(intl_new)

        reg_new = []
        try:
            reg_new = self.scan_registries()
        except Exception as e:  # noqa: BLE001
            log("注册库出错：%s" % e)
        new_leads.extend(reg_new)

        world_new = []
        try:
            world_new = self.scan_world()
        except Exception as e:  # noqa: BLE001
            log("世界采购出错：%s" % e)
        new_leads.extend(world_new)

        try:
            self.backfill_contacts(int(self.cfg.get("backfill_per_scan", 4)))
        except Exception as e:  # noqa: BLE001
            log("补齐联系方式出错：%s" % e)

        self.last_scan = datetime.now().strftime("%m-%d %H:%M")
        self.store.set_meta("last_scan", self.last_scan)
        self.new_count = len(new_leads)

        new_leads.sort(key=lambda d: -d["score"])
        log("扫描完成：%d 帖 + %d 条欧盟招标 + %d 条英国招标 + %d 条全球情报 + %d 条世界采购，新线索 %d 条，用时 %.1fs" % (
            len(seen_ids), len(ted_new), len(uk_new), len(intl_new), len(world_new),
            len(new_leads), time.time() - t0))
        self.progress = "空闲"

        hot = [l for l in new_leads if l["score"] >= int(self.cfg.get("notify_min_score", 55))
               and not (l.get("source") in ("ch", "brreg") and not l.get("email"))]
        for lead in hot[:int(self.cfg.get("max_notify_per_scan", 3))]:
            if lead.get("source") == "ted":
                head = "欧盟招标 %d 分 · %s" % (lead["score"], lead["subreddit"])
            elif lead.get("source") == "uk":
                head = "英国招标 %d 分 · %s" % (lead["score"], lead["author"][:28])
            elif lead.get("source") == "wb":
                head = "世行招标 %d 分 · %s" % (lead["score"], lead["subreddit"])
            elif lead.get("source") == "news":
                head = "采购信号 %d 分 · %s" % (lead["score"], lead["subreddit"])
            elif lead.get("source") == "ungm":
                head = "联合国采购 %d 分 · %s" % (lead["score"], lead["subreddit"])
            elif lead.get("source") == "pncp":
                head = "巴西采购 %d 分 · %s" % (lead["score"], lead["subreddit"])
            elif lead.get("source") == "secop":
                head = "哥伦比亚采购 %d 分 · %s" % (lead["score"], lead["subreddit"])
            elif lead.get("source") == "isdb":
                head = "IsDB 开发银行 %d 分 · %s" % (lead["score"], lead["subreddit"])
            elif lead.get("source") == "tned":
                head = "荷兰采购 %d 分 · %s" % (lead["score"], lead["author"][:28])
            elif lead.get("source") == "boamp":
                head = "法国采购 %d 分 · %s" % (lead["score"], lead["author"][:28])
            elif lead.get("source") == "bsky":
                head = "社媒监听 %d 分 · %s" % (lead["score"], lead["author"][:28])
            elif lead.get("source") == "ch":
                head = "英国名册 %d 分 · %s" % (lead["score"], lead["category"] and "新买家" or "在营公司")
            elif lead.get("source") == "brreg":
                head = "挪威名册 %d 分 · %s" % (lead["score"], lead["category"] and "新买家" or "在营公司")
            else:
                head = "新采购线索 %d 分 · r/%s" % (lead["score"], lead["subreddit"])
            if lead.get("email"):
                lead_body = lead["title"][:80] + "\n✉ " + lead["email"]
            else:
                lead_body = lead["title"][:110]
            ok = toast(head, lead_body)
            self.store.mark_notified(lead["id"])
            log("系统通知：%s%s" % (lead["title"][:44], "" if ok else "（通知失败）"))
        if hot and self.cfg.get("sound", True):
            beep()
        self.scanning = False


# ================================================================= 网页看板

PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>采购意向看板</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f3f4f6;color:#0f172a;
 font:15px/1.65 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
header{position:sticky;top:0;z-index:20;background:#0f172a;color:#fff;padding:13px 22px;
 display:flex;align-items:center;gap:16px;flex-wrap:wrap}
header h1{font-size:15px;margin:0;font-weight:600;letter-spacing:.4px}
.hstat{font-size:12px;color:#94a3b8}
.hstat b{color:#fff;font-size:14px;margin:0 2px}
.right{margin-left:auto;display:flex;align-items:center;gap:14px}
.live{font-size:12px;color:#4ade80;display:flex;align-items:center;gap:6px}
.dot{width:7px;height:7px;border-radius:50%;background:#4ade80}
.dot.busy{background:#fbbf24;animation:p .9s infinite}
@keyframes p{0%,100%{opacity:1}50%{opacity:.3}}
.btn{border:1px solid #334155;background:#1e293b;color:#e2e8f0;border-radius:8px;
 padding:6px 12px;font-size:12.5px;cursor:pointer}
.btn:hover{background:#334155}
.btn.danger{border-color:#7f1d1d;color:#fca5a5}
.wrap{max-width:1000px;margin:0 auto;padding:18px 18px 80px}
.bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
.chip{border:1px solid #d8dde5;background:#fff;border-radius:9px;padding:6px 12px;font-size:13px;
 cursor:pointer;color:#334155}
.chip.on{background:#0f172a;border-color:#0f172a;color:#fff}
input.search{flex:1;min-width:170px;border:1px solid #d8dde5;border-radius:9px;
 padding:7px 12px;font-size:13.5px;outline:none}
input.search:focus{border-color:#94a3b8}
select{border:1px solid #d8dde5;border-radius:9px;padding:7px 10px;font-size:13.5px;background:#fff}
.card{background:#fff;border:1px solid #e5e8ee;border-radius:14px;padding:15px 17px;margin-bottom:11px;
 transition:.15s}
.card:hover{border-color:#c7d2e0;box-shadow:0 4px 14px rgba(15,23,42,.06)}
.card.new{box-shadow:inset 3px 0 0 #22c55e}
.head{display:flex;gap:10px;align-items:flex-start}
.head>div{flex:1;min-width:0}
.score{flex:0 0 auto;width:40px;height:40px;border-radius:11px;color:#fff;font-weight:700;
 display:flex;align-items:center;justify-content:center;font-size:15px}
.title{font-weight:600;font-size:15.5px;color:#0f172a;text-decoration:none;line-height:1.45}
.title:hover{text-decoration:underline}
.meta{color:#94a3b8;font-size:12px;margin-top:3px}
.body{color:#475569;font-size:13.8px;margin:9px 0;display:-webkit-box;-webkit-line-clamp:2;
 -webkit-box-orient:vertical;overflow:hidden}
.tags{display:flex;flex-wrap:wrap;gap:6px}
.tag{background:#eef2ff;color:#4338ca;font-size:11px;padding:2px 8px;border-radius:6px}
.ctag{font-size:11px;padding:2px 8px;border-radius:6px;font-weight:700;white-space:nowrap}
.tag.neg{background:#fef2f2;color:#b91c1c}
.tag.src{background:#0f172a;color:#fff}
.contacts{display:flex;flex-wrap:wrap;gap:6px;margin:9px 0 3px}
.cbtn{font-size:12px;text-decoration:none;border:1px solid #dbeafe;background:#eff6ff;color:#1d4ed8;
 padding:3px 9px;border-radius:7px;cursor:pointer;white-space:nowrap}
.cbtn:hover{background:#dbeafe}
.cbtn.tel{background:#ecfdf5;border-color:#a7f3d0;color:#047857}
.cbtn.tel:hover{background:#d1fae5}
.cbtn.person{background:#f5f3ff;border-color:#ede9fe;color:#6d28d9}
.cbtn.none{background:#f8fafc;border-color:#e5e8ee;color:#94a3b8}
.empty{text-align:center;color:#94a3b8;padding:70px 0;font-size:14px;line-height:2}
@media(max-width:640px){
  header{padding:10px 12px;flex-wrap:wrap;gap:6px}
  header h1{font-size:15px}
  .hstat{font-size:11px}
  .wrap{padding:12px 10px 70px}
  .bar{gap:6px}
  .chip{padding:5px 9px;font-size:12px}
  select,input.search{font-size:12.5px;padding:6px 8px;min-width:0;width:100%}
  .card{padding:12px 12px;border-radius:12px}
  .title{font-size:14px}
  .body{-webkit-line-clamp:3}
  .score{width:34px;height:34px;font-size:13px;border-radius:9px}
  .cbtn{font-size:11px;padding:4px 8px}
  .btn{padding:5px 9px;font-size:11.5px}
}
</style></head><body>
<header>
  <h1>采购意向雷达 <span style="color:#64748b;font-weight:400">招标 + 渠道买家 + 地图</span></h1>
  <span class="hstat">累计 <b id="s-total">0</b></span>
  <span class="hstat">今日新增 <b id="s-today">0</b></span>
  <span class="hstat">70+ 分 <b id="s-hot">0</b></span>
  <span class="hstat">有邮箱 <b id="s-email">0</b>/<b id="s-total2">0</b></span>
  <div class="right">
    <span class="live"><i class="dot" id="dot"></i><span id="stat">连接中…</span></span>
    <button class="btn" id="btn-csv">导出 CSV</button>
    <button class="btn" id="btn-scan">立即扫描</button>
    <button class="btn danger" id="btn-quit">退出</button>
  </div>
</header>
<div class="wrap">
  <div class="bar">
    <button class="chip on" data-min="0">全部</button>
    <button class="chip" data-min="55">≥55</button>
    <button class="chip" data-min="70">≥70</button>
    <button class="chip" data-min="85">≥85</button>
    <button class="chip" id="chip-contact">有联系方式</button>
    <input class="search" id="q" placeholder="搜标题 / 买家 / 邮箱 / 关键词…">
    <select id="cat"><option value="">全部品类</option><option value="hotel_linen">酒店布草</option><option value="home_textile">家纺</option><option value="window_film">玻璃膜</option><option value="industrial_boiler">工业锅炉</option><option value="__none__">未分类</option></select>
    <select id="src"><option value="">全部来源</option><option value="buyer">渠道买家(批发/租赁/经销)</option><option value="ungm">联合国采购</option><option value="pncp">巴西采购</option><option value="secop">哥伦比亚采购</option><option value="isdb">IsDB 伊斯兰开发银行</option><option value="tned">荷兰采购</option><option value="boamp">法国采购</option><option value="prozorro">乌克兰采购</option><option value="mrgovil">以色列采购</option><option value="bsky">Bluesky 社媒监听</option><option value="ted">欧盟招标</option><option value="wb">世行招标</option><option value="news">采购信号(新闻)</option><option value="osm">地图名录(OSM)</option><option value="ch">英国注册库</option><option value="brreg">挪威注册库</option><option value="uk">英国招标</option><option value="reddit">Reddit</option></select>
    <select id="geo"><option value="">全部地区</option><option value="US">美国</option><option value="GB">英国</option><option value="NO">挪威</option><option value="DE">德国</option><option value="FR">法国</option><option value="ES">西班牙</option><option value="NL">荷兰</option><option value="BR">巴西</option><option value="CO">哥伦比亚</option><option value="RU">俄罗斯</option><option value="CA">加拿大</option><option value="AU">澳大利亚</option><option value="OTHER">其他/未识别</option></select>
    <select id="sub"><option value="">全部板块</option></select>
  </div>
  <div id="list"><div class="empty">加载中…</div></div>
</div>
<script>
var DATA=[], minScore=0, onlyContact=false;
var CATC={hotel_linen:['#0f6b5c','#e6f3ef'],window_film:['#1f5f8b','#e7f0f8'],industrial_boiler:['#8a4b16','#f8efe4'],home_textile:['#6b4b8a','#f1ecf7']};
function copyText(t){
  if(navigator.clipboard){navigator.clipboard.writeText(t);}
  else{var x=document.createElement('textarea');x.value=t;document.body.appendChild(x);x.select();
       document.execCommand('copy');x.remove();}
}
function esc(s){return (s||'').replace(/[&<>"']/g,function(c){
  return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
function color(v){return v>=85?'#16a34a':v>=70?'#22c55e':v>=55?'#eab308':'#94a3b8';}
function apply(){
  var q=(document.getElementById('q').value||'').toLowerCase();
  var sub=document.getElementById('sub').value;
  var src=document.getElementById('src').value;
  var cat=document.getElementById('cat').value;
  var geo=document.getElementById('geo').value;
  var out=[];
  DATA.forEach(function(d){
    if(d.score<minScore) return;
    if(onlyContact && !(d.email||d.phone)) return;
    if(src && d.source!==src) return;
    if(cat==='__none__'){ if(d.category) return; }
    else if(cat && d.category!==cat) return;
    if(geo==='OTHER'){ if(d.country) return; }
    else if(geo && d.country!==geo) return;
    if(sub && (d.source+'|'+d.subreddit)!==sub) return;
    if(q && (d.title+' '+d.body+' '+d.subreddit+' '+d.author+' '+d.email+' '+(d.country_name||'')).toLowerCase().indexOf(q)<0) return;
    out.push(d);
  });
  var box=document.getElementById('list');
  if(!out.length){box.innerHTML='<div class="empty">没有符合条件的线索</div>';return;}
  box.innerHTML=out.map(function(d){
    var tags=(d.hits||'').split(' | ').filter(Boolean).map(function(t){
      return '<span class="tag">'+esc(t)+'</span>';}).join('');
    var negs=(d.neg||'').split(' | ').filter(Boolean).map(function(t){
      return '<span class="tag neg">'+esc(t)+'</span>';}).join('');
    var isNew = (Date.now()/1000 - d.first_seen) < 900;
    var meta, badge='';
    if(d.source==='ted') meta='欧盟招标 · '+esc(d.subreddit)+' · '+esc(d.author)+' · '+esc(d.when);
    else if(d.source==='wb') meta='世行招标 · '+esc(d.subreddit)+' · '+esc(d.author);
    else if(d.source==='news') meta='采购信号 · '+esc(d.subreddit)+' · '+esc(d.when);
    else if(d.source==='uk') meta='英国招标 · '+esc(d.author)+' · 发布 '+esc(d.when);
    else if(d.source==='osm') meta='地图名录 · '+esc(d.org||d.title)+' · 官网已核';
    else if(d.source==='ch') meta='英国注册库 · '+esc(d.org||d.title)+' · 在营';
    else if(d.source==='brreg') meta='挪威注册库 · '+esc(d.org||d.title)+' · 在营';
    else if(d.source==='ungm') meta='联合国采购 · '+esc(d.subreddit)+' · '+esc(d.author);
    else if(d.source==='pncp') meta='巴西采购 · '+esc(d.subreddit)+' · '+esc(d.author);
    else if(d.source==='secop') meta='哥伦比亚采购 · '+esc(d.subreddit)+' · '+esc(d.author);
    else if(d.source==='isdb') meta='IsDB 开发银行 · '+esc(d.subreddit)+' · '+esc(d.author);
    else if(d.source==='tned') meta='荷兰采购 · '+esc(d.subreddit)+' · '+esc(d.author);
    else if(d.source==='boamp') meta='法国采购 · '+esc(d.subreddit)+' · '+esc(d.author);
    else if(d.source==='prozorro') meta='乌克兰采购 · '+esc(d.subreddit)+' · '+esc(d.author);
    else if(d.source==='mrgovil') meta='以色列采购 · '+esc(d.subreddit)+' · '+esc(d.author);
    else if(d.source==='bsky') meta='Bluesky 社媒 · '+esc(d.subreddit)+' · '+esc(d.author);
    else if(d.source==='buyer') meta='渠道买家 · '+esc(d.hits||'')+' · '+esc(d.author||'');
    else meta='r/'+esc(d.subreddit)+' · u/'+esc(d.author)+' · '+esc(d.when)+' · '+d.comments+' 条评论';
    if(d.source==='ted') badge='<span class="tag src">招标</span>';
    else if(d.source==='wb') badge='<span class="tag src">世行标</span>';
    else if(d.source==='news') badge='<span class="tag src">信号</span>';
    else if(d.source==='uk') badge='<span class="tag src">英国标</span>';
    else if(d.source==='osm') badge='<span class="tag src">地图买家</span>';
    else if(d.source==='ch') badge='<span class="tag src">英国名册</span>';
    else if(d.source==='brreg') badge='<span class="tag src">挪威名册</span>';
    else if(d.source==='ungm') badge='<span class="tag src">联合国标</span>';
    else if(d.source==='pncp') badge='<span class="tag src">巴西标</span>';
    else if(d.source==='secop') badge='<span class="tag src">哥伦比亚标</span>';
    else if(d.source==='prozorro') badge='<span class="tag src">乌克兰标</span>';
    else if(d.source==='mrgovil') badge='<span class="tag src">以色列标</span>';
    else if(d.source==='bsky') badge='<span class="tag src">社媒</span>';
    else if(d.source==='buyer') badge='<span class="tag src">渠道</span>';
    if(d.country_name) badge+='<span class="tag src">'+esc(d.country_name)+'</span>';
    var ct='';
    if(d.person) ct+='<span class="cbtn person">'+esc(d.person)+'</span>';
    if(d.email) ct+='<a class="cbtn" href="mailto:'+esc(d.email)+'">✉ '+esc(d.email)+'</a>';
    if(d.phone){
      var pd=d.phone.replace(/[^0-9+]/g,'');
      var isWa=/whatsapp/i.test(d.phone);
      var href=isWa?'https://wa.me/'+pd.replace('+',''):'tel:'+pd;
      ct+='<a class="cbtn tel" target="_blank" rel="noreferrer" href="'+href+'">'+(isWa?'WhatsApp ':'☎ ')+esc(d.phone)+'</a>';
    }
    if(d.website) ct+='<a class="cbtn" target="_blank" rel="noreferrer" href="'+esc(d.website)+'">官网</a>';
    if(d.email||d.phone) ct+='<span class="cbtn" data-copy="'+esc((d.person+' '+(d.email||'')+' '+(d.phone||'')).trim())+'" onclick="copyText(this.dataset.copy)">复制</span>';
    if(!d.email && !d.phone && d.source!=='reddit'){
      var waitMsg = d.enrich_tried ? '官网未公开联系方式' : '联系方式排队抓取中';
      ct='<span class="cbtn none">'+waitMsg+'</span>';
    }
    var cc=CATC[d.category]||['#64748b','#eef2f6'];
    var catTag='<span class="ctag" style="background:'+cc[1]+';color:'+cc[0]+'">'+esc(d.category_name||'未分类')+'</span>';
    return '<article class="card'+(isNew?' new':'')+'">'
      +'<div class="head"><span class="score" style="background:'+color(d.score)+'">'+d.score+'</span>'+catTag
      +'<div><a class="title" target="_blank" rel="noreferrer" href="'+esc(d.url)+'">'+esc(d.title)+'</a>'
      +'<div class="meta">'+meta+'</div></div></div>'
      +'<p class="body">'+esc((d.body||'').slice(0,300))+'</p>'
      +'<div class="contacts">'+ct+'</div>'
      +'<div class="tags">'+badge+tags+negs+'</div></article>';
  }).join('');
}
function load(){
  fetch('/api/leads').then(function(r){return r.json()}).then(function(j){
    DATA=j.leads;
    document.getElementById('s-total').textContent=j.stats.total;
    document.getElementById('s-today').textContent=j.stats.today;
    document.getElementById('s-hot').textContent=j.stats.hot;
    document.getElementById('s-email').textContent=j.stats.email_n||0;
    document.getElementById('s-total2').textContent=j.stats.total;
    var keys=[],labels={};
    var SN={ted:'招标 · ',osm:'地图 · ',ch:'英国名册 · ',brreg:'挪威名册 · ',buyer:'渠道 · ',
            ungm:'联合国标 · ',pncp:'巴西标 · ',secop:'哥伦比亚标 · ',prozorro:'乌克兰标 · ',mrgovil:'以色列标 · ',bsky:'社媒 · '};
    DATA.forEach(function(d){
      var k=d.source+'|'+d.subreddit;
      if(keys.indexOf(k)<0){
        keys.push(k);
        labels[k]=(SN[d.source]||'r/')+d.subreddit;
      }
    });
    var sel=document.getElementById('sub'), cur=sel.value;
    sel.innerHTML='<option value="">全部板块</option>'+keys.sort(function(a,b){
      return labels[a]<labels[b]?-1:1;}).map(function(k){
      return '<option value="'+esc(k)+'">'+esc(labels[k])+'</option>'}).join('');
    sel.value=cur;
    apply();
  }).catch(function(e){
    document.getElementById('list').innerHTML='<div class="empty">数据加载失败：'+esc(e.message||String(e))+'</div>';
  });
}
function status(){
  fetch('/api/status').then(function(r){return r.json()}).then(function(s){
    var d=document.getElementById('dot');
    d.className='dot'+(s.scanning?' busy':'');
    document.getElementById('stat').textContent =
      (s.scanning? s.progress : '上次 '+s.last_scan+' · 下次 '+s.next) ;
    document.getElementById('btn-scan').textContent = s.scanning?'扫描中…':'立即扫描';
  }).catch(function(){
    document.getElementById('stat').textContent='已断开，请重新启动程序';
    document.getElementById('dot').className='dot';
  });
}
document.querySelectorAll('.chip').forEach(function(b){
  if(b.id==='chip-contact') return;
  b.onclick=function(){
    document.querySelectorAll('.chip').forEach(function(x){x.classList.remove('on')});
    b.classList.add('on'); minScore=+b.dataset.min; apply();
  };
});
document.getElementById('chip-contact').onclick=function(){
  onlyContact=!onlyContact;
  this.classList.toggle('on', onlyContact);
  apply();
};
document.getElementById('q').oninput=apply;
document.getElementById('src').onchange=apply;
document.getElementById('geo').onchange=apply;
document.getElementById('sub').onchange=apply;
document.getElementById('cat').onchange=apply;
document.getElementById('btn-csv').onclick=function(){
  window.location.href='/api/export.csv';
};
document.getElementById('btn-scan').onclick=function(){
  fetch('/api/scan',{method:'POST'}).then(function(){setTimeout(load,1200);setTimeout(status,600);});
};
document.getElementById('btn-quit').onclick=function(){
  if(!confirm('退出后就不再监控和提醒了，确定吗？')) return;
  fetch('/api/quit',{method:'POST'}).then(function(){
    document.body.innerHTML='<div class="empty" style="padding-top:120px">已退出监控，双击「启动雷达.bat」可重新开启</div>';
  });
};
load(); status();
setInterval(load, 20000);
setInterval(status, 3000);
</script></body></html>"""


def lead_json(r):
    cat = (r.get("category") or "") if hasattr(r, "get") else ""
    return {
        "id": r["id"], "score": r["score"], "subreddit": r["subreddit"], "author": r["author"],
        "title": r["title"], "body": r["body"], "url": r["url"], "hits": r["hits"], "neg": r["neg"],
        "comments": r.get("comments", 0), "first_seen": r["first_seen"],
        "source": r.get("source") or "reddit",
        "category": cat, "category_name": CATEGORY_LABELS.get(cat, ""),
        "email": r.get("email") or "", "phone": r.get("phone") or "",
        "person": r.get("person") or "", "website": r.get("website") or "",
        "org": r.get("org") or "",
        "enrich_tried": int(r["enrich_tried"]) if "enrich_tried" in r.keys() and r["enrich_tried"] else 0,
        "email_source": r.get("email_source") or "",
        "country": (r["country"] if "country" in r.keys() else "") or "",
        "country_name": (geo.country_name(r["country"]) if geo and "country" in r.keys() else ""),
        "when": datetime.fromtimestamp(r["created"]).strftime("%m-%d %H:%M"),
    }


class Handler(BaseHTTPRequestHandler):
    store = None
    engine = None
    server_ref = [None]

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:  # noqa: BLE001
            pass

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif path == "/api/leads":
            rows = self.store.all(3000)
            payload = {"leads": [lead_json(r) for r in rows], "stats": self.store.stats()}
            self._send(200, json.dumps(payload, ensure_ascii=False))
        elif path == "/api/export.csv":
            rows = self.store.all(5000)
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["分数", "来源", "地区", "国家/板块", "买方", "联系人", "邮箱", "电话",
                        "官网", "标题", "详情", "截止/摘要", "链接", "发布时间"])
            for r in rows:
                cc = r["country"] if "country" in r.keys() else ""
                w.writerow([r["score"], r.get("source") or "reddit", geo.country_name(cc) if geo else "",
                            r["subreddit"], r["author"],
                            r.get("person") or "", r.get("email") or "", r.get("phone") or "",
                            r.get("website") or "", r["title"], (r["body"] or "").replace("\n", " "),
                            "", r["url"],
                            datetime.fromtimestamp(r["created"]).strftime("%Y-%m-%d %H:%M")])
            data = ("\ufeff" + buf.getvalue()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition",
                             'attachment; filename="leads_%s.csv"'
                             % datetime.now().strftime("%Y%m%d_%H%M"))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except Exception:  # noqa: BLE001
                pass
        elif path == "/api/status":
            e = self.engine
            left = int(max(0, e.next_run - time.time())) if e.next_run else 0
            self._send(200, json.dumps({
                "scanning": e.scanning, "progress": e.progress, "last_scan": e.last_scan,
                "next": ("%d 分钟后" % max(1, left // 60)) if left else "即将开始",
                "new": e.new_count,
            }, ensure_ascii=False))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):  # noqa: N802
        path = self.path.split("?")[0]
        length = min(int(self.headers.get("Content-Length") or 0), 1000000)
        raw = self.rfile.read(length) if length else b""
        if path == "/api/browser_ingest":
            try:
                from google_harvest import ingest
                payload = json.loads(raw.decode("utf-8"))
                result = ingest(payload, self.store, toast, log)
                self._send(200, json.dumps(result, ensure_ascii=False))
            except Exception as e:
                log("Chrome 插件数据接收失败：%s" % e)
                self._send(400, json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        elif path == "/api/scan":
            self.engine.scan_now()
            self._send(200, json.dumps({"ok": True}))
        elif path == "/api/quit":
            self._send(200, json.dumps({"ok": True}))
            log("收到退出指令，程序结束")
            threading.Thread(target=self._shutdown, daemon=True).start()
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def _shutdown(self):
        time.sleep(0.4)
        try:
            self.engine.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self.server_ref[0]:
                self.server_ref[0].shutdown()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.3)
        os._exit(0)

    def log_message(self, *a):
        pass


def start_server(store, engine, port):
    Handler.store = store
    Handler.engine = engine
    for p in (port, port + 1, port + 2):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), Handler)
        except OSError:
            continue
        Handler.server_ref[0] = srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv, p
    return None, None


# ================================================================= 入口

def buyer_contact_loop(store):
    """后台补全渠道联系方式，重启未完成任务也会续跑。"""
    while True:
        try:
            from google_harvest import backfill_missing
            backfill_missing(store, log, limit=24)
        except Exception as e:
            log("渠道联系方式补抓失败：%s" % e)
        time.sleep(1800)


def daily_pallet():
    """每天 09:20 自动跑一次托盘级买家增量（批发商/租赁商），结果进同一个库"""
    while True:
        try:
            now = datetime.now()
            target = now.replace(hour=9, minute=20, second=0, microsecond=0)
            if target <= now:
                target += timedelta(days=1)
            time.sleep(max(30, (target - now).total_seconds()))
            log("每日托盘级买家增量：开始")
            import pallet_buyers
            pallet_buyers.harvest(limit=40)
            log("每日托盘级买家增量：完成")
        except Exception as e:
            log("每日托盘级买家增量失败：%s" % e)
            time.sleep(600)


def daily_us_osm():
    """每天 08:40 跑一次美国定向 OSM 增量（酒店 + 商业洗衣/干洗），幂等去重"""
    while True:
        try:
            now = datetime.now()
            target = now.replace(hour=8, minute=40, second=0, microsecond=0)
            if target <= now:
                target += timedelta(days=1)
            time.sleep(max(30, (target - now).total_seconds()))
            log("每日美国 OSM 增量：开始")
            import osm_buyers
            osm_buyers.harvest_us(per_block=120, workers=4)
            log("每日美国 OSM 增量：完成")
        except Exception as e:
            log("每日美国 OSM 增量失败：%s" % e)
            time.sleep(600)


def daily_world_osm():
    """每天 10:00 跑一次世界目标市场 OSM 增量（中东/中亚/东南亚/东南欧酒店），幂等去重"""
    while True:
        try:
            now = datetime.now()
            target = now.replace(hour=10, minute=0, second=0, microsecond=0)
            if target <= now:
                target += timedelta(days=1)
            time.sleep(max(30, (target - now).total_seconds()))
            log("每日世界 OSM 增量：开始")
            import osm_buyers
            osm_buyers.harvest(per_cat=120, workers=4)
            log("每日世界 OSM 增量：完成")
        except Exception as e:
            log("每日世界 OSM 增量失败：%s" % e)
            time.sleep(600)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan", action="store_true", help="只跑一次扫描并打印结果（调试）")
    ap.add_argument("--no-browser", action="store_true", help="启动时不自动打开浏览器")
    args = ap.parse_args()

    if not args.scan:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8777/api/status", timeout=2) as r:
                if r.status == 200:
                    print("采购雷达已在运行，无需重复启动")
                    return
        except Exception:
            pass

    cfg = load_cfg()
    store = Store(DB_PATH)
    engine = Engine(store, cfg)

    if args.scan:
        engine.do_scan()
        print(json.dumps(store.stats(), ensure_ascii=False))
        return

    srv, port = start_server(store, engine, int(cfg.get("web_port", 8777)))
    if not srv:
        log("端口都被占用了，无法启动看板")
        print("端口被占用：请关掉占用 8777 的程序，或改 config.json 里的 web_port")
        return

    engine.start()
    threading.Thread(target=engine.news_enrich_loop, daemon=True).start()
    threading.Thread(target=buyer_contact_loop, args=(store,), daemon=True).start()
    threading.Thread(target=daily_pallet, daemon=True).start()
    threading.Thread(target=daily_us_osm, daemon=True).start()
    threading.Thread(target=daily_world_osm, daemon=True).start()
    url = "http://127.0.0.1:%d/" % port
    log("看板已启动：%s" % url)
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        engine.stop()
        log("程序退出")


if __name__ == "__main__":
    main()