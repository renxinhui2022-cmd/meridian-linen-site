# -*- coding: utf-8 -*-
"""本地名单导入器（零成本、纯本地、不调用任何付费 API）

用途：把手动收集或从其它渠道导出的买家名单（CSV / JSON）批量导入雷达线索库，
     补齐官网邮箱/电话，再由邮件中心按白名单与分数闸门决定是否进自动发信队列。

支持文件（统一放在 data/inbox/ 目录，跑完可把已处理文件移走）：

  CSV 表头（大小写不敏感，列可缺省）：
    company,website,email,phone,country,title,note
    例：Grand Plaza Hotel,https://grandplaza.example.com,info@grandplaza.example.com,+1 555 0100,US,,酒店翻新项目

  JSON 两种形态：
    1) 数组：[{ "company":..., "website":..., "email":..., "phone":..., "country":"US" }, ...]
    2) 对象：{ "category": "hotel_linen", "leads": [ { ...同上... } ] }

  可选字段：category（默认 hotel_linen）、title（公司/项目名覆盖）、note（备注并入 body）。

用法：
  python import_leads.py            # 导入 data/inbox 下全部文件，限量补邮箱 20 家
  python import_leads.py --enrich 40
  python import_leads.py --queue    # 导入后把 manual 源加入 import_sources 白名单
                                    # （默认不加，名单先在看板人工过目）
"""
import csv
import json
import os
import re
import sys
import time
import urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
DATA = os.path.join(BASE, "data")
INBOX = os.path.join(DATA, "inbox")
DB = os.path.join(DATA, "radar.db")

import osm_buyers as ob  # 复用官网邮箱/电话抓取
try:
    import geo
except Exception:  # noqa: BLE001
    geo = None

# 与 google_harvest 一致的公开站点黑名单（不采平台/目录/黄页/社媒域名）
BAD_HOSTS = (
    "google.", "youtube.", "facebook.", "instagram.", "linkedin.", "twitter.", "x.com",
    "pinterest.", "tiktok.", "reddit.", "wikipedia.", "amazon.", "ebay.", "aliexpress.",
    "alibaba.", "made-in-china.", "europages.", "wlw.", "lieferanten.", "kompass.",
    "tradekey.", "exporthub.", "go4worldbusiness.", "yellowpages.", "yelp.", "tripadvisor.",
    "booking.", "trustedshops.", "scamadviser.", "apple.", "microsoft.", "baidu.",
)
BUSINESS_WORDS = re.compile(r"hotel|resort|lodge|inn|hospitality|laundry|linen|bed|bedding|"
                             r"textile|hotel supply|guest room", re.I)


def host_of(url):
    try:
        h = (urllib.parse.urlparse(str(url or "")).hostname or "").lower().strip(".")
        return h[4:] if h.startswith("www.") else h
    except Exception:
        return ""


def norm_site(site):
    site = str(site or "").strip()
    if not site:
        return ""
    if not site.lower().startswith("http"):
        site = "https://" + site
    return site


def clean_mail(email):
    e = str(email or "").strip().lower().strip(".,;:")
    if not re.fullmatch(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}", e):
        return ""
    if any(b in e for b in ob.BAD_MAIL):
        return ""
    return e


def score_lead(website, email, phone, text):
    s = 50
    if website:
        s += 12
    if email:
        s += 18
    if phone:
        s += 4
    if BUSINESS_WORDS.search(text or ""):
        s += 8
    return min(s, 90)


def parse_row(row, default_cat):
    """把一条原始记录归一化成 lead dict；返回 None 表示跳过。"""
    company = str(row.get("company") or row.get("org") or row.get("name") or "").strip()
    website = norm_site(row.get("website") or row.get("site") or row.get("url") or "")
    email = clean_mail(row.get("email") or row.get("mail") or "")
    phone = str(row.get("phone") or row.get("tel") or "").strip()
    country = str(row.get("country") or row.get("region") or "").strip()
    title = str(row.get("title") or company or "").strip()
    note = str(row.get("note") or row.get("body") or "").strip()
    cat = str(row.get("category") or default_cat or "hotel_linen").strip()

    host = host_of(website)
    if not company and not website and not email:
        return None
    if host and any(x in host for x in BAD_HOSTS):
        return None
    if website and not host:
        return None

    text = " ".join([company, title, note])
    score = score_lead(website, email, phone, text)
    lead_id = "manual:" + (host or re.sub(r"\W+", "-", company.lower())[:40] or str(time.time()))
    body_parts = ["本地手动导入名单", "渠道候选，需首次联系确认采购方向"]
    if note:
        body_parts.append("备注：" + note)
    return {
        "id": lead_id,
        "score": score,
        "subreddit": cat,
        "author": host,
        "created": int(time.time()),
        "title": title or company or host,
        "body": "｜".join(body_parts),
        "url": website,
        "hits": "本地手动导入",
        "neg": "",
        "source": "manual",
        "website": website,
        "org": company,
        "email": email,
        "phone": phone,
        "country": country,
        "category": cat,
    }


def load_files():
    leads, seen_files = [], []
    if not os.path.isdir(INBOX):
        return leads, seen_files
    for fn in sorted(os.listdir(INBOX)):
        path = os.path.join(INBOX, fn)
        if not os.path.isfile(path):
            continue
        ext = fn.lower().rsplit(".", 1)[-1]
        try:
            if ext == "csv":
                with open(path, encoding="utf-8-sig", newline="") as f:
                    for row in csv.DictReader(f):
                        leads.append(parse_row(row, "hotel_linen"))
            elif ext == "json":
                data = json.loads(open(path, encoding="utf-8").read())
                if isinstance(data, dict):
                    default_cat = data.get("category") or "hotel_linen"
                    items = data.get("leads") or data.get("items") or []
                elif isinstance(data, list):
                    default_cat, items = "hotel_linen", data
                else:
                    continue
                for row in items:
                    leads.append(parse_row(row, default_cat))
            else:
                continue
            seen_files.append(fn)
        except Exception as e:  # noqa: BLE001
            print("[warn] 解析 %s 失败：%s" % (fn, e))
    return [x for x in leads if x], seen_files


def import_leads(enrich_limit=20):
    import sqlite3
    leads, files = load_files()
    if not leads:
        return {"files": files, "inserted": 0, "duplicate": 0, "rejected": 0,
                "with_email": 0, "enriched": 0, "note": "inbox 无有效名单"}

    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(leads)")}
    for col, ddl in (("category", "TEXT DEFAULT ''"), ("enrich_tried", "INTEGER DEFAULT 0"),
                      ("country", "TEXT DEFAULT ''"), ("contact_ts", "INTEGER DEFAULT 0"),
                      ("email_source", "TEXT DEFAULT ''")):
        if col not in cols:
            conn.execute("ALTER TABLE leads ADD COLUMN %s %s" % (col, ddl))

    inserted = duplicate = with_email = enriched = 0
    enrich_left = enrich_limit
    for lead in leads:
        if not lead["email"] and not lead["website"]:
            duplicate += 1
            continue
        # 名单自带邮箱=manual；后续官网 enrich 补到的=website；分级供闸门与审计使用
        email_source = "manual" if lead["email"] else ""
        # geo 回填
        if not lead["country"] and geo is not None:
            lead["country"] = geo.geo_country(lead["title"], lead["body"],
                                              lead["website"], lead["url"], "manual")
        cur = conn.execute(
            "INSERT OR IGNORE INTO leads(id,score,subreddit,author,created,title,body,url,hits,neg,"
            "first_seen,comments,source,email,phone,person,website,org,category,country,contact_ts,email_source) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (lead["id"], lead["score"], lead["subreddit"], lead["author"], lead["created"],
             lead["title"], lead["body"], lead["url"], lead["hits"], lead["neg"],
             int(time.time()), 0, "manual", lead["email"], lead["phone"], "",
             lead["website"], lead["org"], lead["category"], lead["country"], 0, email_source))
        if cur.rowcount == 0:
            duplicate += 1
            continue
        inserted += 1
        if lead["email"]:
            with_email += 1
        # 限量补官网邮箱/电话
        if not lead["email"] and lead["website"] and enrich_left > 0:
            try:
                email, phone = ob.enrich(lead["website"])
                if email and any(b in email.lower() for b in ob.BAD_MAIL):
                    email = ""
                if email:
                    lead["email"] = email
                    with_email += 1
                if phone:
                    lead["phone"] = phone
                lead["score"] = score_lead(lead["website"], lead["email"], lead["phone"], lead["title"])
                esrc = "website" if lead["email"] else ""
                conn.execute("UPDATE leads SET email=?,phone=?,score=?,contact_ts=?,enrich_tried=1,email_source=? WHERE id=?",
                             (lead["email"], lead["phone"], lead["score"], int(time.time()), esrc, lead["id"]))
                enriched += 1
                enrich_left -= 1
            except Exception:  # noqa: BLE001
                conn.execute("UPDATE leads SET enrich_tried=1 WHERE id=?", (lead["id"],))
            time.sleep(0.8)
        else:
            conn.execute("UPDATE leads SET enrich_tried=1 WHERE id=?", (lead["id"],))
    conn.commit()

    # 统计 manual 源库存
    total, mail = conn.execute(
        "SELECT COUNT(*), SUM(email<>'') FROM leads WHERE source='manual'").fetchone()
    conn.close()
    return {"files": files, "inserted": inserted, "duplicate": duplicate,
            "with_email": with_email, "enriched": enriched,
            "manual_total": total, "manual_with_email": mail}


if __name__ == "__main__":
    enrich_n = 20
    add_queue = "--queue" in sys.argv
    if "--enrich" in sys.argv:
        i = sys.argv.index("--enrich")
        enrich_n = int(sys.argv[i + 1]) if i + 1 < len(sys.argv) else 20

    result = import_leads(enrich_limit=enrich_n)
    print(json.dumps(result, ensure_ascii=False, indent=2))

    if add_queue:
        cfg_path = os.path.join(BASE, "mail_config.json")
        cfg = json.loads(open(cfg_path, encoding="utf-8").read())
        allow = [s for s in (cfg.get("import_sources") or []) if str(s).strip()]
        if "manual" not in allow:
            allow.append("manual")
        cfg["import_sources"] = allow
        open(cfg_path, "w", encoding="utf-8").write(json.dumps(cfg, ensure_ascii=False, indent=2))
        print("[ok] manual 已加入 import_sources；不加分隔符、不改动其它配置")
