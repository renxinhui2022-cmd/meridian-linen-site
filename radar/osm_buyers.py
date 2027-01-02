# -*- coding: utf-8 -*-
"""
OSM 买家名单采集器（零注册、零成本、合法公开数据）

做什么：
  1) 从 OpenStreetMap（Overpass 镜像）按国家拉取目标门店/酒店 POI
  2) 有官网的，登门抓邮箱 / 电话（德国/奥地利/瑞士法定 Impressum 页必带邮箱）
  3) 写进 radar.db，和招标线索放在同一个看板里，直接导出 CSV

用法：
  python osm_buyers.py            # 增量采集（每类最多 400 家，可重复跑）
  python osm_buyers.py 1200       # 每类最多 1200 家
"""
import json
import os
import re
import sqlite3
import sys
import time
import threading
import urllib.request
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
try:
    import radar_net
    radar_net.install()
except Exception:
    pass

try:
    import geo
except Exception:  # noqa: BLE001
    geo = None

DB = os.path.join(BASE, "data", "radar.db")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.osm.ch/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# 国家 bbox（south, west, north, east）
COUNTRIES = {
    "Germany": (47.27, 5.87, 55.06, 15.04),
    "France": (41.30, -5.20, 51.10, 9.60),
    "Netherlands": (50.75, 3.36, 53.55, 7.23),
    "Belgium": (49.50, 2.50, 51.50, 6.40),
    "Austria": (46.37, 9.53, 49.02, 17.16),
    "Switzerland": (45.80, 5.95, 47.81, 10.50),
    "Spain": (35.90, -9.30, 43.80, 4.40),
    "Italy": (36.60, 6.60, 47.10, 18.50),
    "Poland": (49.00, 14.10, 54.90, 24.20),
    "United Kingdom": (49.90, -8.20, 60.90, 1.80),
    "Sweden": (55.30, 10.90, 69.10, 24.20),
    "Denmark": (54.50, 8.00, 57.80, 15.20),
    "United States": (24.39, -124.85, 49.38, -66.88),
    # 中东
    "Turkey": (35.80, 26.00, 42.10, 44.80),
    "UAE": (22.60, 51.60, 26.10, 56.40),
    "Saudi Arabia": (16.00, 34.90, 32.20, 55.70),
    "Egypt": (22.00, 24.70, 31.70, 36.90),
    # 高加索/中亚
    "Georgia": (41.00, 40.00, 43.60, 46.70),
    "Armenia": (38.80, 43.40, 41.30, 46.60),
    "Azerbaijan": (38.40, 44.80, 41.90, 49.60),
    "Kazakhstan": (40.50, 46.50, 55.50, 87.50),
    "Uzbekistan": (37.10, 55.90, 45.60, 73.20),
    "Kyrgyzstan": (39.20, 69.20, 43.20, 80.30),
    # 东南亚
    "Malaysia": (1.26, 99.60, 7.70, 119.30),
    "Philippines": (4.60, 116.90, 21.10, 126.60),
    # 探针达标新增（2027-01-02，详见 data/osm_country_probe.json）
    "Australia": (-43.90, 113.30, -10.50, 153.60),
    "Canada": (41.70, -141.00, 83.10, -52.60),
    "Mexico": (14.50, -118.70, 32.70, -86.60),
    "South Africa": (-34.80, 16.50, -22.10, 32.90),
    "Thailand": (5.60, 97.30, 20.50, 105.60),
    # 东南欧/东欧
    "Portugal": (36.90, -9.50, 42.20, -6.20),
    "Greece": (34.80, 19.40, 41.70, 26.60),
    "Czechia": (48.60, 12.10, 51.10, 18.90),
    "Hungary": (45.70, 16.10, 48.60, 22.90),
    "Romania": (43.60, 20.30, 48.30, 29.70),
    "Belarus": (51.30, 23.20, 56.20, 32.70),
    "Ukraine": (44.40, 22.10, 52.40, 40.20),
}

# 品类：酒店布草主攻（膜/汽修品类已收敛，不再采集）
# 住宿业态覆盖 hotel/B&B民宿/公寓酒店/青旅/汽车旅馆/度假村/度假公寓/木屋；
# id 前缀沿用 hotel 以避免存量 element 被重复入库。
_LODGING_TAGS = ("hotel|guest_house|aparthotel|hostel|motel|resort|apartment|chalet")
CATEGORIES = {
    "hotel": (f'["tourism"~"^({_LODGING_TAGS})$"]',
              "住宿业态（酒店/B&B/民宿/公寓酒店/青旅/度假村/度假公寓/木屋）"),
}

# 美国分块（south,west,north,east）：全美国单次查询负载大、易超时/400，切块后单块 2s 内返回
US_BLOCKS = [
    ("US-NW", (36.0, -124.85, 49.38, -95.0)),
    ("US-SW", (24.39, -124.85, 36.0, -95.0)),
    ("US-NE", (36.0, -95.0, 49.38, -66.88)),
    ("US-SE", (24.39, -95.0, 36.0, -66.88)),
]

# 美国定向采集品类（酒店 + 商业洗衣/干洗）
US_CATEGORIES = {
    "hotel": (f'["tourism"~"^({_LODGING_TAGS})$"]', "住宿业态（酒店/B&B/民宿/公寓酒店/度假村等）"),
    "laundry": ('["shop"="laundry"]', "商业洗衣/布草租赁（B2B）"),
    "dry_cleaning": ('["shop"="dry_cleaning"]', "干洗/洗衣门店（C级市场证据）"),
}

# B2B 商业洗衣关键词：布草/工装/纺织品供应、工业洗衣、酒店布草租赁——A级托盘买家
LAUNDRY_B2B = re.compile(
    r"linen|uniform|textile|workwear|commercial|industrial|hospitality|"
    r"rental|garment rental|linen company", re.I)
# 纯自助/干洗门店——C 级，仅作区域密度证据，不做主攻
LAUNDRY_C = re.compile(
    r"laundromat|dry clean|dryclean|wash[ -]?fold|self[ -]?service|"
    r"laundry mat|coin|garment care|cleaners", re.I)
# 加拿大城市/省份/域名：美国 bbox 南部渗入，需剔除（含集团官网 URL 里的城市名）
_CA_RE = re.compile(
    r"canada|toronto|vancouver|montreal|montréal|calgary|edmonton|ottawa|winnipeg|"
    r"quebec|québec|alberta|ontario|british columbia|limoilou|\.qc\.ca", re.I)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
BAD_MAIL = ("example.", "sentry", "wixpress", "domain.com", "email.com", "email.fr",
            "mondomaine", "exemple", "votre@", "your@", "yourmail", "name@",
            "xxx@", "test@", "foo@", "bar@", "mail@", "placeholder",
            "yourdomain", "sentry.io", "wordpress", "no-reply", "noreply",
            "donotreply", "do-not-reply", "postmaster", "abuse@", "bounce@",
            "unsubscribe", "majordomo", "mailer-daemon", "mailerdaemon", "newsletter@")
PHONE_RE = re.compile(r"(?:\+|00)\d[\d\s\-().]{7,17}\d")

_AT_RE = re.compile(r"\s*[\[\(]at[\]\)]\s*", re.I)
_DOT_RE = re.compile(r"\s*[\[\(]dot[\]\)]\s*", re.I)


def _decode_cfemail(hexstr):
    """解码 Cloudflare 邮件保护混淆（data-cfemail 十六进制）。"""
    try:
        h = (hexstr or "").strip()
        if not h or len(h) < 4 or len(h) % 2:
            return ""
        k = int(h[:2], 16)
        return "".join(chr(int(h[i:i + 2], 16) ^ k) for i in range(2, len(h), 2))
    except Exception:
        return ""


def _masked_emails(html):
    """把隐藏写法还原成候选邮箱：Cloudflare cfemail、mailto、schema email、[at][dot] 转写。"""
    out = []
    for h in re.findall(r'data-cfemail="([0-9a-fA-F]+)"', html):
        e = _decode_cfemail(h)
        if e:
            out.append(e)
    for m in re.findall(r'mailto:([^"\'\s>]+)', html, re.I):
        out.append(urllib.parse.unquote(m.split("?")[0]))
    for m in re.findall(r'itemprop="email"[^>]*content="([^"]+)"', html, re.I):
        out.append(m)
    txt = _AT_RE.sub("@", html)
    txt = _DOT_RE.sub(".", txt)
    out += EMAIL_RE.findall(txt)
    return out
CONTACT_PATHS = ["", "/contact", "/kontakt", "/contact-us", "/kontakt.html",
                 "/impressum", "/imprint", "/about", "/about-us", "/team",
                 "/nous-contacter", "/kontakty", "/контакты", "/о-компании",
                 "/o-kompanii", "/contacts", "/contacte", "/contact.html",
                 "/contacto", "/legal", "/impressum.html", "/kontakt-oss"]

# 跨 180 度经线或用中心点更准的国家，改用 OSM area（按 ISO 码）查询
AREA_ISO = {
    "Russia": "RU", "Kazakhstan": "KZ", "Uzbekistan": "UZ", "Belarus": "BY",
    "Kyrgyzstan": "KG", "Georgia": "GE", "Armenia": "AM", "Azerbaijan": "AZ",
}

_lock = threading.Lock()


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        with open(BASE + r"\data\radar.log", "a", encoding="utf-8") as f:
            f.write("[osm] " + line + "\n")
    except Exception:
        pass


def overpass(ql):
    """全球镜像优先（覆盖俄语区/中亚），排队满就退避重试；本地镜像兜底"""
    last = None
    for h in MIRRORS:
        wait = 6
        for _ in range(4):
            try:
                req = urllib.request.Request(h, data=ql.encode("utf-8"),
                                             headers={"User-Agent": "buyer-radar/1.0",
                                                      "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=180) as r:
                    return json.loads(r.read().decode("utf-8", "replace"))
            except urllib.error.HTTPError as e:
                last = e
                if e.code in (429, 502, 503, 504):
                    time.sleep(wait)
                    wait = min(wait * 2, 45)
                    continue
                break
            except Exception as e:
                last = e
                time.sleep(wait)
                wait = min(wait * 2, 45)
        time.sleep(1.5)
    raise last


def fetch_html(url, timeout=12):
    if not url.lower().startswith("http"):
        url = "http://" + url
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en,de,fr;q=0.8",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(420000)
        enc = "utf-8"
        ct = r.headers.get("Content-Type", "")
        m = re.search(r"charset=([\w\-]+)", ct, re.I)
        if m:
            enc = m.group(1)
        try:
            return raw.decode(enc, "replace")
        except LookupError:
            return raw.decode("utf-8", "replace")


def pick_emails(html, host):
    out = []
    for m in _masked_emails(html):
        e = m.strip(".,;:").lower()
        if len(e) > 70 or any(b in e for b in BAD_MAIL):
            continue
        if e.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".css", ".js")):
            continue
        if e not in out:
            out.append(e)
    # 同域邮箱优先
    dom = host.replace("www.", "")
    out.sort(key=lambda x: (0 if dom in x.split("@")[-1] else 1, len(x)))
    return out[:2]


def enrich(site):
    """登门抓邮箱/电话/WhatsApp，返回 (email, phone)"""
    host = re.sub(r"^https?://", "", site).split("/")[0]
    emails, phones, wa = [], [], []
    for p in CONTACT_PATHS:
        url = site.rstrip("/") + p if p else site
        try:
            html = fetch_html(url)
        except Exception:
            continue
        emails += pick_emails(html, host)
        # WhatsApp 直聊号（wa.me / api.whatsapp.com / whatsapp://）
        for m in re.findall(r"(?:wa\.me/|api\.whatsapp\.com/send\?phone=|whatsapp://send\?phone=)(\+?\d{7,16})", html):
            d = re.sub(r"\D", "", m)
            if len(d) >= 8 and d not in wa:
                wa.append(d)
        for ph in re.findall(r'href="tel:([^"]{6,35})"', html) + PHONE_RE.findall(html):
            ph = urllib.parse.unquote(ph)
            ph = re.sub(r"\s+", " ", ph).strip()
            digits = re.sub(r"\D", "", ph)
            if 9 <= len(digits) <= 15 and ph not in phones:
                phones.append(ph)
        if emails:
            break
        time.sleep(0.6)
    phone = phones[0] if phones else ""
    if wa:
        phone = "WhatsApp +" + wa[0]
    return (emails[0] if emails else ""), phone


def ensure_db():
    c = sqlite3.connect(DB, timeout=30)
    c.execute("""CREATE TABLE IF NOT EXISTS leads(
        id TEXT PRIMARY KEY, score INTEGER, subreddit TEXT, author TEXT, created INTEGER,
        title TEXT, body TEXT, url TEXT, hits TEXT, neg TEXT, first_seen INTEGER,
        notified INTEGER DEFAULT 0, comments INTEGER DEFAULT 0, source TEXT DEFAULT 'reddit',
        email TEXT DEFAULT '', phone TEXT DEFAULT '', person TEXT DEFAULT '',
        website TEXT DEFAULT '', org TEXT DEFAULT '')""")
    c.commit()
    return c


def save(c, row):
    with _lock:
        try:
            c.execute("ALTER TABLE leads ADD COLUMN country TEXT DEFAULT ''")
        except Exception:
            pass
        c.execute("""INSERT OR IGNORE INTO leads
            (id,score,subreddit,author,created,title,body,url,hits,neg,first_seen,
             notified,comments,source,email,phone,person,website,org,country)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,0,0,?,?,?,?,?,?,?)""",
                  (row["id"], row["score"], row["cat"], "", row["created"], row["title"],
                   row["body"], row["url"], "", "", int(time.time()), "osm",
                   row["email"], row["phone"], "", row["website"], row["org"],
                   row.get("country", "")))
        c.commit()


def score_of(email, phone, website):
    s = 30
    if website:
        s += 15
    if phone:
        s += 15
    if email:
        s += 35
    return min(s, 95)


def harvest_us(per_block=200, workers=4):
    """美国定向增量：分块拉酒店 + 商业洗衣/干洗 POI，有官网的登门抓联系方式。

    与欧洲主库隔离：country 固定 US；洗衣按名称分 B2B（租赁/工业/酒店布草）与 C 级门店。
    """
    c = ensure_db()
    have = {r[0] for r in c.execute("SELECT id FROM leads WHERE source='osm'")}
    log(f"美国定向采集启动：已有 OSM 线索 {len(have)} 条")
    rows = []

    for bname, bb in US_BLOCKS:
        bbox = f"({bb[0]},{bb[1]},{bb[2]},{bb[3]})"
        for cat, (filt, label) in US_CATEGORIES.items():
            ql = f'[out:json][timeout:60];nwr{filt}["website"]{bbox};out tags {per_block};'
            try:
                data = overpass(ql)
            except Exception as e:
                log(f"{bname}/{cat} Overpass 失败 {type(e).__name__}")
                continue
            els = data.get("elements", [])
            for el in els:
                t = el.get("tags") or {}
                site = t.get("website") or t.get("contact:website") or ""
                if not site:
                    continue
                name = t.get("name") or label
                city = t.get("addr:city") or t.get("addr:suburb") or ""
                email = t.get("contact:email") or t.get("email") or ""
                host = (urllib.parse.urlparse(site).hostname or "").lower().replace("www.", "")
                mail_dom = email.lower().split("@")[-1]
                # 剔除 bbox 南部渗入的加拿大站点：域名/邮箱域/名称城市/官网 URL 任一命中
                if host.endswith(".ca") or mail_dom.endswith(".ca") \
                        or _CA_RE.search(" ".join([name, city, site])):
                    continue
                phone = t.get("contact:phone") or t.get("phone") or ""
                rid = f"osm:{cat}:{el['type']}:{el['id']}"
                if rid in have:
                    continue
                if cat in ("laundry", "dry_cleaning"):
                    if LAUNDRY_B2B.search(name) and not LAUNDRY_C.search(name):
                        cat2, base, lab = "laundry_b2b", 58, "商业洗衣/布草租赁（B2B）"
                    else:
                        cat2, base, lab = "laundry_c", 28, "干洗/洗衣门店（C级市场证据）"
                else:
                    cat2, base, lab = "hotel", 30, label
                rows.append({
                    "id": rid, "cat": cat2, "created": int(time.time()),
                    "title": f"{name} · {city or 'United States'}",
                    "body": f"{lab} ｜ United States ｜ OSM 公开资料",
                    "url": f"https://www.openstreetmap.org/{el['type']}/{el['id']}",
                    "website": site, "org": name, "email": email, "phone": phone,
                    "country": "US", "score": base, "_base": base,
                })
            log(f"{bname}/{cat}: POI {len(els)} 个，累计待处理 {len(rows)}")

    def work(r):
        # C 级自助/干洗门店吃不下一托盘，不登门抓邮箱，仅保留 OSM 自带联系方式
        if r["cat"] != "laundry_c" and not r["email"]:
            try:
                r["email"], r["phone"] = enrich(r["website"])
            except Exception:
                pass
        base = r["_base"]
        s = base + (18 if r["email"] else 0) + (10 if r["phone"] else 0)
        if not r["email"] and not r["phone"]:
            s = max(s - 10, 20)
        r["score"] = min(s, 95)
        return r

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for r in ex.map(work, rows):
            save(c, r)
            have.add(r["id"])
            done += 1
    n, e = c.execute(
        "SELECT COUNT(*), SUM(CASE WHEN email<>'' THEN 1 ELSE 0 END) "
        "FROM leads WHERE source='osm'").fetchone()
    log(f"美国定向完成：新增 {done} 家，OSM 累计 {n} 条，带邮箱 {e} 条")
    c.close()


def harvest(per_cat=400, workers=4):
    c = ensure_db()
    have = {r[0] for r in c.execute("SELECT id FROM leads WHERE source='osm'")}
    log(f"已有 OSM 线索 {len(have)} 条，开始采集")

    for cat, (filt, label) in CATEGORIES.items():
        for country, bb in COUNTRIES.items():
            bbox = f"({bb[0]},{bb[1]},{bb[2]},{bb[3]})"
            iso = AREA_ISO.get(country)
            if iso:
                ql = (f'[out:json][timeout:180];'
                      f'area["ISO3166-1"="{iso}"][admin_level=2]->.a;'
                      f'nwr{filt}["website"](area.a);out tags {per_cat};')
            else:
                ql = (f'[out:json][timeout:120];'
                      f'nwr{filt}["website"]{bbox};out tags {per_cat};')
            try:
                data = overpass(ql)
            except Exception as e:
                log(f"{country}/{cat} Overpass 失败 {type(e).__name__}")
                continue
            els = data.get("elements", [])
            rows = []
            for el in els:
                t = el.get("tags") or {}
                site = t.get("website") or t.get("contact:website") or ""
                if not site:
                    continue
                name = t.get("name") or f"{label}"
                city = t.get("addr:city") or t.get("addr:suburb") or ""
                email = t.get("contact:email") or t.get("email") or ""
                phone = t.get("contact:phone") or t.get("phone") or ""
                rid = f"osm:{cat}:{el['type']}:{el['id']}"
                if rid in have:
                    continue
                rows.append({
                    "id": rid, "cat": cat, "created": int(time.time()),
                    "title": f"{name} · {city or country}",
                    "body": f"{label} ｜ {country} ｜ OSM 公开资料" + (f" ｜ {t.get('addr:street','')}" if t.get("addr:street") else ""),
                    "url": f"https://www.openstreetmap.org/{el['type']}/{el['id']}",
                    "website": site, "org": name,
                    "email": email, "phone": phone,
                    "country": (geo.code_from_name(country) if geo else ""),
                    "score": score_of(email, phone, site),
                })
            log(f"{country}/{cat}: POI {len(els)} 个，有官网待抓 {len(rows)} 家")

            if not rows:
                continue

            def work(r):
                if not r["email"]:
                    try:
                        r["email"], r["phone"] = enrich(r["website"])
                    except Exception:
                        pass
                    if not r["email"] and not r["phone"]:
                        r["score"] = max(r["score"] - 10, 20)
                    else:
                        r["score"] = score_of(r["email"], r["phone"], r["website"])
                return r

            done = 0
            with ThreadPoolExecutor(max_workers=workers) as ex:
                for r in ex.map(work, rows):
                    save(c, r)
                    have.add(r["id"])
                    done += 1
                    if done % 25 == 0:
                        log(f"  …{country}/{cat} 已处理 {done}/{len(rows)}")
            with_email = sum(1 for r in rows if r["email"])
            log(f"{country}/{cat} 完成：{done} 家，带邮箱 {with_email} 家")

    n, e = c.execute("SELECT COUNT(*), SUM(CASE WHEN email<>'' THEN 1 ELSE 0 END) "
                     "FROM leads WHERE source='osm'").fetchone()
    log(f"OSM 累计 {n} 条，其中带邮箱 {e} 条")
    c.close()


if __name__ == "__main__":
    per = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    harvest(per_cat=per)
