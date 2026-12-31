# -*- coding: utf-8 -*-
"""接收 Chrome 插件送来的 Google 结果，严格筛选并补全公开联系方式。"""
import os
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import osm_buyers as ob

try:
    import geo
except Exception:  # noqa: BLE001
    geo = None

BASE = os.path.dirname(os.path.abspath(__file__))
_executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="buyer-contact")
_lock = threading.Lock()

BAD_HOSTS = (
    "google.", "youtube.", "facebook.", "instagram.", "linkedin.", "twitter.", "x.com",
    "pinterest.", "tiktok.", "reddit.", "wikipedia.", "amazon.", "ebay.", "aliexpress.",
    "alibaba.", "made-in-china.", "europages.", "wlw.", "lieferanten.", "kompass.",
    "tradekey.", "exporthub.", "go4worldbusiness.", "yellowpages.", "yelp.", "tripadvisor.",
    "booking.", "trustedshops.", "scamadviser.", "apple.", "microsoft.", "baidu.",
)

CHANNEL = re.compile(
    r"wholesal|distribut|supplier|wholesale|großhandel|grosshandel|händler|handel|vertrieb|"
    r"lieferant|grossiste|fournisseur|ingrosso|fornitor|mayorista|distribuidor|proveedor|"
    r"опт|дистриб|дилер|постав|rental|rent|miet|textilservice|blanchisserie|lavander|"
    r"noleggio|alquiler|аренда|прачеч|dealer|engineering|montage|монтаж", re.I)

CATS = {
    "laundry_rental": {
        "label": "布草租赁 / 工业洗衣",
        "product": re.compile(r"linen|laundry|textil|wäsche|linge|biancheria|ropa|бель|прачеч|hotel", re.I),
    },
    "hotel_supply": {
        "label": "酒店用品 / 酒店布草渠道商",
        "product": re.compile(r"hotel|linen|bedding|textil|wäsche|linge|biancheria|ropa|текстил|бель", re.I),
    },
}


def host_of(url):
    try:
        host = (urllib.parse.urlparse(url).hostname or "").lower().strip(".")
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def acceptable_host(host):
    return (host and "." in host and len(host) < 120 and " " not in host
            and not any(x in host for x in BAD_HOSTS)
            and not host.endswith((".gov", ".edu")))


INFO_PAGE = re.compile(
    r"\bvs\.?\b|comparison|how to|what is|benefits|guide|cost of|price comparison|"
    r"best \d+|top \d+|对比|怎么选择|选购指南", re.I)
ASSOCIATION = re.compile(r"trade association|industry association|association member|行业协会|会员名录", re.I)
OEM_RISK = re.compile(r"\bOEM\b|\bODM\b|factory direct|direct from (the )?factory|manufacturer|manufacturing|ab Werk|生产工厂|源头工厂|\bBosch\b|\bViessmann\b", re.I)
DIRECTORY_PAGE = re.compile(r"\bdirectory\b|\bdirectories\b|manufacturers?,?\s+(?:and|&)\s+suppliers|supplier list|find suppliers|yellow pages", re.I)


def risk_note(host, title, body, email="", phone=""):
    """识别同行/制造商，避免把供应商当成海外买家。"""
    digits = re.sub(r"\D", "", phone or "")
    if host.endswith(".cn") or email.endswith(".cn") or digits.startswith("86"):
        return "中国供应商/同行，已排除高分推荐", 25
    if OEM_RISK.search((title or "") + " " + (body or "")):
        return "OEM/制造商候选，需先确认是否外采", 45
    return "", None


def score(cat, title, snippet, email="", phone=""):
    text = (title + " " + snippet).strip()
    s = 54
    if CHANNEL.search(title or ""):
        s += 13
    elif CHANNEL.search(text):
        s += 9
    if CATS[cat]["product"].search(text):
        s += 9
    if email:
        s += 10
    if phone:
        s += 4
    return min(94, s)


def _contact_and_update(store, lead, notify, log):
    try:
        email, phone = ob.enrich(lead["website"])
    except Exception:
        email, phone = "", ""
    if email and any(x in email.lower() for x in ob.BAD_MAIL):
        email = ""
    lead["email"], lead["phone"] = email, phone
    lead["score"] = score(lead["subreddit"], lead["title"], lead["body"], email, phone)
    host = host_of(lead["website"])
    risk, cap = risk_note(host, lead["title"], lead["body"], email, phone)
    if risk:
        lead["score"] = min(lead["score"], cap)
        lead["body"] += "｜风险标记：" + risk
    with store.lock:
        store.conn.execute(
            "UPDATE leads SET email=?, phone=?, score=?, body=?, contact_ts=? WHERE id=?",
            (email, phone, lead["score"], lead["body"], int(time.time()), lead["id"]))
        store.conn.commit()
    if not risk and callable(notify) and email and lead["score"] >= 75:
        try:
            notify("新渠道买家 %d 分 · %s" % (lead["score"], CATS[lead["subreddit"]]["label"]),
                   lead["org"][:65] + "\n✉ " + email)
            store.mark_notified(lead["id"])
        except Exception:
            pass
    try:
        log("Google 买家：%s｜邮箱 %s｜电话 %s" % (lead["org"], email or "无", phone or "无"))
    except Exception:
        pass


def ingest(payload, store, notify, log):
    """返回接收统计；联系人补全在后台执行，避免插件等待超时。"""
    cat = str(payload.get("cat") or "")
    query = str(payload.get("query") or "")[:300]
    rows = payload.get("results") or []
    if cat not in CATS:
        return {"ok": False, "error": "unknown category"}
    if not isinstance(rows, list):
        return {"ok": False, "error": "results must be a list"}

    accepted, rejected, duplicate = [], 0, 0
    for item in rows[:20]:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "")
        title = str(item.get("title") or "")[:500]
        snippet = str(item.get("snippet") or "")[:1200]
        host = host_of(url)
        evidence = title + " " + snippet
        if (not acceptable_host(host) or not CHANNEL.search(evidence)
                or not CATS[cat]["product"].search(evidence)
                or INFO_PAGE.search(title) or ASSOCIATION.search(evidence)
                or DIRECTORY_PAGE.search(evidence)):
            rejected += 1
            continue
        website = "https://" + host + "/"
        lead = {
            "id": "buyer:%s:%s" % (cat, host),
            "score": score(cat, title, snippet),
            "subreddit": cat,
            "author": host,
            "created": int(time.time()),
            "title": title or host,
            "body": "%s｜渠道买家候选，需首次联系确认采购方向｜搜索词：%s｜%s" % (
                CATS[cat]["label"], query, snippet[:350]),
            "url": url,
            "hits": CATS[cat]["label"] + "｜Google 浏览器采集",
            "neg": "",
            "source": "buyer",
            "website": website,
            "org": title or host,
            "email": "",
            "phone": "",
            "country": (geo.geo_country(title, snippet, website, url, "buyer") if geo else ""),
        }
        if not store.add(lead):
            duplicate += 1
            continue
        risk, cap = risk_note(host, title, snippet)
        if risk:
            lead["score"] = min(lead["score"], cap)
            lead["body"] += "｜风险标记：" + risk
            with store.lock:
                store.conn.execute("UPDATE leads SET score=?, body=? WHERE id=?",
                                   (lead["score"], lead["body"], lead["id"]))
                store.conn.commit()
        accepted.append(lead)

    for lead in accepted[:10]:
        _executor.submit(_contact_and_update, store, lead, notify, log)
    try:
        log("Google 搜索「%s」：收录 %d，重复 %d，过滤 %d" % (query, len(accepted), duplicate, rejected))
    except Exception:
        pass
    return {"ok": True, "received": len(rows), "inserted": len(accepted),
            "duplicate": duplicate, "rejected": rejected, "category": cat}


def backfill_missing(store, log, limit=24):
    """重启后补抓未完成的联系方式；同一条每天最多重试一次。"""
    cutoff = int(time.time()) - 86400
    with store.lock:
        rows = [dict(r) for r in store.conn.execute(
            "SELECT id,subreddit,title,body,website,email,phone FROM leads "
            "WHERE source='buyer' AND score>=45 AND email='' AND website<>'' "
            "AND IFNULL(contact_ts,0)<? ORDER BY score DESC LIMIT ?",
            (cutoff, limit))]
    for row in rows:
        if row["subreddit"] not in CATS:
            continue
        lead = dict(row)
        lead["org"] = row["title"]
        _executor.submit(_contact_and_update, store, lead, None, log)
    try:
        log("渠道联系方式补抓：本轮 %d 条" % len(rows))
    except Exception:
        pass
    return len(rows)
