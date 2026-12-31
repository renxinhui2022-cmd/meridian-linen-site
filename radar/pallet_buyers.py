# -*- coding: utf-8 -*-
"""
托盘级买家雷达（Pallet-level Buyer Radar）
============================================================
解决一个问题：起订量是一托盘时，单店/单酒店吃不下货。
本模块只找「一年能吃掉几个托盘」的买家：

  A 级（一托盘起，常年采购）
    · 布草租赁 / 工业洗衣（Mietwäsche / Textilservice / Blanchisserie）
    · 汽车膜 / 车衣批发商（Folienhandel / window film distributor）
    · 酒店用品批发商（Hotelbedarf / hotel supplies wholesale）

  B 级（项目制，一次多托盘）
    · 连锁酒店 / PPF 连锁 / 酒店改造承包商

两条腿走路：
  1) OSM 按名称正则捞（有官网、有实体地址，可核验）
  2) Bing 搜索捞（批发商基本不上地图，只能靠搜索）

用法：
  python pallet_buyers.py            # 默认每类每国 60 条
  python pallet_buyers.py 150
"""

import base64
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import radar_net                      # noqa: E402  统一走本地代理
radar_net.install()
import osm_buyers as ob               # noqa: E402  复用官网抓邮箱逻辑

try:
    import geo
except Exception:  # noqa: BLE001
    geo = None

DB = os.path.join(BASE, "data", "radar.db")
_lock = threading.Lock()

# ---------------------------------------------------------------- 买家分级

TIERS = {
    "laundry_rental": dict(
        tier="A", base=82, pallets="30–100 托盘/年",
        label="布草租赁 / 工业洗衣",
        note="欧洲中型酒店大量租布草而非自购；按 100 次洗涤报废，年采购数千套，一个客户抵几百个单店"),
    "film_wholesale": dict(
        tier="A", base=82, pallets="20–70 托盘/年",
        label="汽车膜 / 车衣批发商",
        note="月耗 100–300 卷；区域批发商同时覆盖几十家贴膜店，是单店采购量的 50–200 倍"),
    "hotel_supply": dict(
        tier="A", base=82, pallets="20–60 托盘/年",
        label="酒店用品批发商",
        note="Hotelbedarf / Hotelausstattung 类批发商，服务区域内几百家酒店，常年补货"),
    "hotel_chain": dict(
        tier="B", base=66, pallets="2–4 托盘/次（翻新年）",
        label="连锁酒店 / 集团采购",
        note="单次翻新可吃 2–4 托盘，但一年只买一次；适合盯改造项目"),
    "film_chain": dict(
        tier="B", base=66, pallets="5–15 托盘/年",
        label="PPF / 贴膜连锁",
        note="多店连锁，集中采购；比单店高一个数量级"),
    "single_site": dict(
        tier="C", base=42, pallets="0.1–0.5 托盘/年",
        label="单店 / 单酒店（仅作市场证据）",
        note="起订量一托盘时吃不下；名单价值在于证明区域密度，用来打动批发商"),
}

# OSM 名称正则（按语言覆盖）
OSM_QUERIES = {
    "laundry_rental": [
        'name~"Mietwäsche|Textilservice|Textilmietservice|Wäscherei|Wäscherei|Blanchisserie|Lavanderia|Linen Rental|Laundry Service|Прачечная|Химчистка",i',
    ],
    "film_wholesale": [
        'name~"Folienhandel|Folienvertrieb|Folien Großhandel|CarWrap|PPF|Window Tint|Tinting|Folie GmbH|Foliengroßhandel|Autofolierung",i',
    ],
    "hotel_supply": [
        'name~"Hotelbedarf|Hotelausstattung|Hotelausrüstung|Gastrobedarf|Cateringbedarf|Hotel Supply|Hotelausstattung|équipement hôtelier|attrezzatura hotel",i',
    ],
    "hotel_chain": [
        'name~"Hotel Group|Hotelgruppe|Hotelkette|Hotels & Resorts|Hotel Resort",i',
    ],
    "film_chain": [
        'name~"CarWrap|PPF Studio|Folie & Folierung|Tinting Studio|Window Tinting",i',
    ],
}

# Bing 搜索词（批发商不在地图上，只能搜）
SEARCH_QUERIES = {
    "laundry_rental": [
        '"Mietwäsche" Hotel Textilservice',
        'hotel linen rental service industrial laundry United States',
        'commercial laundry linen rental service USA hotel',
        'location linge hôtel blanchisserie',
        'lavanderia industrial ropa de hotel alquiler',
        'прачечная для гостиниц аренда белья',
    ],
    "film_wholesale": [
        '"Folienhandel" AutoFolierung Großhandel',
        'window film distributor wholesale supplier United States',
        'ppf film distributor wholesale USA',
        'distributeur film solaire automobile grossiste',
        'Carwrap Folie kaufen Großhandel',
        'оптовая продажа тонировочной пленки',
    ],
    "hotel_supply": [
        '"Hotelbedarf" Großhandel Lieferant',
        'hotel supplies wholesale distributor linen United States',
        'hospitality linen supplier wholesale USA',
        'grossiste équipement hôtelier',
        'attrezzature alberghiere ingrosso',
        'оптовые поставки оборудования для гостиниц',
    ],
    "hotel_chain": [
        'hotel group procurement head office United States',
        'Hotelgruppe Einkauf Zentrale',
    ],
    "film_chain": [
        'car wrap franchise multiple locations United States',
        'PPF Vertriebspartner Deutschland',
    ],
}

# 每类对应的国家/语言市场（Bing mkt）
MARKETS = {
    "laundry_rental": ["en-US", "de-DE", "en-GB", "fr-FR", "es-ES", "ru-RU"],
    "film_wholesale": ["en-US", "de-DE", "en-GB", "fr-FR", "ru-RU"],
    "hotel_supply": ["en-US", "de-DE", "en-GB", "fr-FR", "it-IT", "ru-RU"],
    "hotel_chain": ["en-US", "en-GB", "de-DE"],
    "film_chain": ["en-US", "de-DE", "en-GB"],
}

BBOX = {
    "en-US": (24.39, -124.85, 49.38, -66.88),
    "de-DE": (47.27, 5.87, 55.06, 15.04),
    "en-GB": (49.90, -8.20, 60.90, 1.80),
    "fr-FR": (41.30, -5.20, 51.10, 9.60),
    "es-ES": (35.90, -9.30, 43.80, 4.40),
    "it-IT": (36.60, 6.60, 47.10, 18.50),
    "ru-RU": (41.0, 19.0, 82.0, 190.0),
}

BAD_DOMAINS = ("bing.com", "microsoft", "wikipedia", "facebook.com", "instagram.com",
               "youtube.", "linkedin.com", "amazon.", "yelp.", "tripadvisor",
               "google.", "trustedshops", "scamadviser", "impressum", "x.com",
               "twitter.com", "pinterest", "tiktok", "reddit.com")

EMAIL_RE = ob.EMAIL_RE

# 占位邮箱/模板邮箱，一律丢弃
PLACEHOLDER = ("email.fr", "mondomaine", "exemple", "example", "your@", "yourmail",
               "name@", "xxx@", "test@", "foo@", "bar@", "mail@", "domain.",
               "sentry", "wixpress", "noreply", "no-reply", "@2x", "placeholder")


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        with open(os.path.join(BASE, "data", "radar.log"), "a", encoding="utf-8") as f:
            f.write("[pallet] " + line + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------- 网络

def _get(url, timeout=25):
    req = urllib.request.Request(url, headers={
        "User-Agent": ob.UA,
        "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
        "Accept": "text/html,application/xhtml+xml",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(400000).decode("utf-8", "replace")


SEARCH_CACHE = os.path.join(BASE, "data", "search_cache.json")
_last_search = [0.0]
_search_lock = threading.Lock()


def bing_domains(query, mkt="de-DE", want=25):
    """搜索引擎发现域名（DuckDuckGo lite，经本机代理可达；Bing 已改为纯 JS 渲染，取不到结果）

    DDG 对同 IP 有频次限制，所以：结果落盘缓存 + 强制间隔 20 秒 + 结果为空时自动延长冷却。
    """
    key = "%s|%s" % (query, mkt)
    cache = {}
    try:
        with open(SEARCH_CACHE, "r", encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:
        pass
    if key in cache and cache[key]:
        return cache[key][:want]

    with _search_lock:
        gap = time.time() - _last_search[0]
        if gap < 20:
            time.sleep(20 - gap)
        _last_search[0] = time.time()

    url = "https://lite.duckduckgo.com/lite/?q=" + urllib.parse.quote(query)
    try:
        h = _get(url)
    except Exception:
        return []
    if "result-link" not in h:
        time.sleep(25)
        try:
            h = _get(url)
        except Exception:
            return []
    doms = []
    for raw in re.findall(r'uddg=([^&"\']+)', h):
        u = urllib.parse.unquote(raw)
        host = re.sub(r"^https?://", "", u).split("/")[0].lower()
        host = host[4:] if host.startswith("www.") else host
        if not host or "." not in host:
            continue
        if any(b in host for b in BAD_DOMAINS):
            continue
        if host not in doms:
            doms.append(host)
        if len(doms) >= want:
            break
    if doms:
        cache[key] = doms
        try:
            with open(SEARCH_CACHE, "w", encoding="utf-8") as f:
                json.dump(cache, f, ensure_ascii=False)
        except Exception:
            pass
    return doms


def overpass_names(regex, bbox, limit=80):
    """OSM 名称正则查询（单次尝试，40 秒超时；失败不拖累搜索通道）"""
    ql = '[out:json][timeout:40];nwr["name"~"%s"]%s;out tags %d;' % (
        regex, "(%f,%f,%f,%f)" % bbox, limit)
    try:
        req = urllib.request.Request(
            "https://overpass-api.de/api/interpreter", data=ql.encode("utf-8"),
            headers={"User-Agent": "buyer-radar/1.0"})
        with urllib.request.urlopen(req, timeout=45) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        log("Overpass 跳过（%s）" % type(e).__name__)
        return []
    out = []
    for el in d.get("elements", []):
        t = el.get("tags") or {}
        site = t.get("website") or t.get("contact:website") or ""
        name = t.get("name") or ""
        if not site or not name:
            continue
        out.append({
            "name": name, "website": site,
            "email": t.get("contact:email") or t.get("email") or "",
            "phone": t.get("contact:phone") or t.get("phone") or "",
            "city": t.get("addr:city") or "",
            "osm": "https://www.openstreetmap.org/%s/%s" % (el["type"], el["id"]),
        })
    return out


# ---------------------------------------------------------------- 评分

def score_for(cat, email, phone, website):
    t = TIERS[cat]
    s = t["base"]
    if email:
        s += 6
    else:
        s -= 25
    if phone:
        s += 3
    if website:
        s += 2
    return max(20, min(s, 98))


def row_of(cat, name, site, email, phone, extra=""):
    t = TIERS[cat]
    dom = re.sub(r"^https?://", "", site).split("/")[0]
    country = geo.geo_country(name or "", "", site, "", "buyer") if geo else ""
    return {
        "id": "buyer:%s:%s" % (cat, dom),
        "cat": cat, "org": name or dom,
        "website": site, "email": email, "phone": phone,
        "country": country,
        "score": score_for(cat, email, phone, site),
        "body": "%s ｜ %s ｜ 估算采购量：%s%s" % (t["label"], dom, t["pallets"],
                                              (" ｜ " + extra) if extra else ""),
    }


def save(c, r):
    with _lock:
        try:
            c.execute("ALTER TABLE leads ADD COLUMN country TEXT DEFAULT ''")
        except Exception:
            pass
        c.execute("""INSERT OR IGNORE INTO leads
            (id,score,subreddit,author,created,title,body,url,hits,neg,first_seen,
             notified,comments,source,email,phone,person,website,org,country)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,0,0,?,?,?,?,?,?,?)""",
                  (r["id"], r["score"], r["cat"], "", int(time.time()), r["org"],
                   r["body"], r["website"], TIERS[r["cat"]]["label"], "", int(time.time()),
                   "buyer", r["email"], r["phone"], "", r["website"], r["org"],
                   r.get("country", "")))
        c.commit()


# ---------------------------------------------------------------- 主流程

def rescore_legacy(c):
    """把早期抓的终端店/单酒店按「能不能吃一托盘」重新打分"""
    film_kw = re.compile(r"tint|film|folie|folien|wrap|ppf|тониров|плёнк|пленк", re.I)
    rows = c.execute("SELECT id, org, subreddit FROM leads WHERE source='osm'").fetchall()
    n = 0
    for rid, org, cat in rows:
        if cat == "car_repair":
            s = 66 if film_kw.search(org or "") else 25
        elif cat == "hotel":
            s = 42
        else:
            continue
        c.execute("UPDATE leads SET score=? WHERE id=? AND score>?", (s, rid, s))
        n += 1
    c.commit()
    log("历史名单重打分：%d 条终端店/单酒店降级为 C 级" % n)


def harvest(limit=60, workers=4):
    c = sqlite3.connect(DB, timeout=30)
    c.execute("""CREATE TABLE IF NOT EXISTS leads(
        id TEXT PRIMARY KEY, score INTEGER, subreddit TEXT, author TEXT, created INTEGER,
        title TEXT, body TEXT, url TEXT, hits TEXT, neg TEXT, first_seen INTEGER,
        notified INTEGER DEFAULT 0, comments INTEGER DEFAULT 0, source TEXT DEFAULT 'reddit',
        email TEXT DEFAULT '', phone TEXT DEFAULT '', person TEXT DEFAULT '',
        website TEXT DEFAULT '', org TEXT DEFAULT '')""")
    seen = {r[0] for r in c.execute("SELECT id FROM leads WHERE source='buyer'")}
    rescore_legacy(c)
    log("已有托盘级买家 %d 条，开始采集" % len(seen))

    for cat in ("laundry_rental", "hotel_supply", "hotel_chain"):
        found = {}

        # 1) 搜索引擎先跑（快、稳定，批发商主要靠这条）
        doms = []
        for q in SEARCH_QUERIES.get(cat, []):
            for mk in MARKETS.get(cat, [])[:2]:
                doms += bing_domains(q, mk, want=12)
        log("%s：搜索命中 %d 个域名" % (cat, len(set(doms))))
        for dom in dict.fromkeys(doms):
            found[dom] = {"name": dom, "website": "https://" + dom,
                          "email": "", "phone": "", "city": "", "osm": ""}
        log("%s：搜索命中 %d 个域名" % (cat, len(found)))

        # 2) OSM 补充（实体可核验；失败不影响主流程）
        for mk in MARKETS.get(cat, [])[:2]:
            bb = BBOX.get(mk)
            if not bb:
                continue
            for rgx in OSM_QUERIES.get(cat, []):
                for it in overpass_names(rgx, bb, limit):
                    dom = re.sub(r"^https?://", "", it["website"]).split("/")[0].lower()
                    dom = dom[4:] if dom.startswith("www.") else dom
                    if dom and dom not in found:
                        found[dom] = it
        log("%s：合计 %d 个域名，开始抓官网邮箱" % (cat, len(found)))

        # 3) 补邮箱
        items = [found[d] for d in list(found)[:limit]]
        def work(it):
            if not it["email"]:
                try:
                    it["email"], it["phone"] = ob.enrich(it["website"])
                except Exception:
                    pass
            if it["email"] and any(p in it["email"].lower() for p in PLACEHOLDER):
                it["email"] = ""
            return it
        done = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            for it in ex.map(work, items):
                dom = re.sub(r"^https?://", "", it["website"]).split("/")[0].lower()
                dom = dom[4:] if dom.startswith("www.") else dom
                r = row_of(cat, it["name"], it["website"], it["email"], it["phone"])
                if r["id"] in seen:
                    continue
                save(c, r)
                seen.add(r["id"])
                done += 1
        n = c.execute("SELECT COUNT(*) FROM leads WHERE source='buyer' AND subreddit=?",
                      (cat,)).fetchone()[0]
        e = c.execute("SELECT COUNT(*) FROM leads WHERE source='buyer' AND subreddit=? "
                      "AND email<>''", (cat,)).fetchone()[0]
        log("%s 完成：新增 %d，累计 %d 条（带邮箱 %d）" % (cat, done, n, e))

    total, withmail = c.execute(
        "SELECT COUNT(*), SUM(CASE WHEN email<>'' THEN 1 ELSE 0 END) "
        "FROM leads WHERE source='buyer'").fetchone()
    log("托盘级买家合计 %d 条，带邮箱 %d 条" % (total, withmail or 0))
    c.close()


if __name__ == "__main__":
    harvest(limit=int(sys.argv[1]) if len(sys.argv) > 1 else 60)

