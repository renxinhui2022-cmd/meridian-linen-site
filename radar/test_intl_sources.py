#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全球情报源联调：世行公告 + 多语种新闻 + 信号打分。

不碰生产库，只验证「能不能拿到、拿到的能不能用」。
用法：python test_intl_sources.py
"""

import io
import json
import time

import intl_sources as I

try:  # Google 新闻必须走代理，直接从 config.json 取
    _cfg = json.load(io.open("config.json", encoding="utf-8"))
    I.set_proxy(_cfg.get("proxy") or "")
except Exception:  # noqa: BLE001
    pass

ok = fail = 0


def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print("  PASS  %s %s" % (name, extra))
    else:
        fail += 1
        print("  FAIL  %s %s" % (name, extra))


print("[1] 世行采购公告（qterm+公告类型，正文复核、日期本地过滤）")
# 真实窗口（120 天）命中率天然极低，可能为 0，不算失败
recent = I.worldbank(["linen", "bed linen", "towel", "boiler", "window film"], days=120, rows=100)
check("近 120 天窗口可跑通（允许 0 命中）", isinstance(recent, list), "-> %d 条" % len(recent))
# 全历史窗口验证抓取管线与字段正确性
rows = I.worldbank(["linen", "bed linen", "towel", "boiler", "window film"], days=4000, rows=100)
check("全历史有返回", len(rows) > 0, "-> %d 条" % len(rows))
check("全部是招标类，无 Contract Award",
      all("contract award" not in r["body"].lower() for r in rows))
check("带项目名与国别", all(r["title"] and r["country"] for r in rows))
check("链接可点", all(r["url"].startswith("https://projects.worldbank.org") for r in rows))
check("关键词真出现在正文/项目名里", all(
    r["kw"].lower() in (r["body"] + r["title"]).lower() for r in rows))
if rows:
    print("       例：%s | %s | %s" % (rows[0]["country"], rows[0]["kw"], rows[0]["title"][:60]))

print("[2] Google News 多语种")
for label, q in (("英文", ("hotel", '"new hotel" (opens OR opening) rooms', "en-US", "US", "US:en")),
                 ("法文", ("hôtel", '("nouvel hôtel" OR ouverture) hôtel', "fr", "FR", "FR:fr")),
                 ("德文", ("Wäscherei", '(Wäscherei OR "neues Hotel") eröffnet', "de", "DE", "DE:de"))):
    try:
        items = I.gnews(q[1], hl=q[2], gl=q[3], ceid=q[4], limit=12)
    except Exception as e:  # noqa: BLE001
        check("%s新闻可抓" % label, False, str(e)[:50])
        continue
    check("%s新闻可抓" % label, len(items) > 0, "-> %d 条" % len(items))
    if items:
        print("       %s" % items[0]["title"][:70])
    time.sleep(0.6)

print("[3] 信号打分")
s, h, n = I.score_signal("New 240-room hotel opens in Lagos next spring", "", time.time(), "hotel")
check("扩张信号得分合格", s >= 58, "score=%d %s" % (s, h))
s2, _, _ = I.score_signal("Hotel market size forecast to 2030 report", "", time.time(), "hotel")
check("研报类被压分", s2 < 58, "score=%d" % s2)
s3, _, _ = I.score_signal("Steam boiler replacement tender for district hospital", "", time.time(), "boiler")
check("锅炉改造信号合格", s3 >= 58, "score=%d" % s3)
s4, _, _ = I.score_signal("Celebrity opens boutique hotel", "", time.time(), "hotel")
check("八卦类被压分", s4 < 58, "score=%d" % s4)
s5, _, _ = I.score_signal("unrelated text", "", time.time(), "hotel")
check("无关内容不得分", s5 == 0)

print("[4] 公司注册库")
import json as _json
import os as _os
_cfg = _json.load(open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "config.json"),
                       encoding="utf-8"))
_reg = ((_cfg.get("intl") or {}).get("registries") or {})
_ch = _reg.get("ch") or {}
if _ch.get("key"):
    rows = I.companies_house(_ch["key"], "55100", "hotel_linen", size=5, start=0)
    check("英国注册库可拉酒店名录", len(rows) > 0, "-> %d 家" % len(rows))
    if rows:
        check("英国名册带公司号与地址", bool(rows[0]["url"]) and "注册地址" in rows[0]["body"])
        print("       例：%s | %s" % (rows[0]["title"][:40], rows[0]["body"].split("\n")[1][:50]))
    bad = I.companies_house("", "55100", "hotel_linen", size=5)
    check("无 key 时不报错只返回空", bad == [])
else:
    print("       （跳过英国：config 里没有 key）")

I.set_proxy(_cfg.get("proxy") or "")
rows = I.brreg("55.100", "hotel_linen", size=5, page=0)
check("挪威注册库可拉酒店名录", len(rows) > 0, "-> %d 家" % len(rows))
if rows:
    check("挪威名册 id/来源正确", rows[0]["id"].startswith("brreg:") and rows[0]["source"] == "brreg")

print("[5] 世界采购平台：联合国 / 巴西 / 哥伦比亚")
_icfg = (_cfg.get("intl") or {})
_world = (_icfg.get("world") or {})
I.set_proxy(_cfg.get("proxy") or "")

try:
    rows = I.ungm(((_world.get("ungm") or {}).get("keywords") or ["linen"]),
                  pages=2, days=45)
    check("联合国 UNGM 可跑通（允许 0 命中）", isinstance(rows, list), "-> %d 条" % len(rows))
    if rows:
        check("UNGM 链接与机构齐全", all(r["url"].startswith("https://www.ungm.org/")
                                       and r["buyer"] for r in rows))
        print("       例：%s | %s | %s" % (rows[0]["country"], rows[0]["buyer"],
                                          rows[0]["title"][:50]))
except Exception as e:  # noqa: BLE001
    check("联合国 UNGM 可跑通", False, str(e)[:60])

try:
    rows = I.pncp(((_world.get("pncp") or {}).get("keywords") or ["toalha"]),
                  pages=1, days=30, budget=240)
    check("巴西 PNCP 有返回", len(rows) > 0, "-> %d 条" % len(rows))
    if rows:
        check("PNCP id/链接正确", all(r["id"].startswith("pncp:")
                                     and "pncp.gov.br" in r["url"] for r in rows))
        check("PNCP 关键词真在标的里", all(
            I._fold(r["kw"]) in I._fold(r["title"] + " " + r["body"]) for r in rows))
        print("       例：%s | %s" % (rows[0]["title"][:60], rows[0]["buyer"][:30]))
except Exception as e:  # noqa: BLE001
    check("巴西 PNCP 有返回", False, str(e)[:60])

try:
    rows = I.secop(((_world.get("secop") or {}).get("keywords") or ["sabanas"]),
                   days=45, limit=30, budget=240)
    check("哥伦比亚 SECOP 有返回", len(rows) > 0, "-> %d 条" % len(rows))
    if rows:
        check("SECOP id/来源正确", all(r["id"].startswith("secop:")
                                      and r["source"] == "secop" for r in rows))
        bad = [r for r in rows if "desechable" in r["title"].lower()
               or "de grado" in r["title"].lower()]
        check("绶带/一次性纸巾类噪声已排除", not bad, "-> 噪声 %d 条" % len(bad))
        print("       例：%s | %s" % (rows[0]["title"][:60], rows[0]["buyer"][:30]))
except Exception as e:  # noqa: BLE001
    check("哥伦比亚 SECOP 有返回", False, str(e)[:60])

try:
    rows = I.isdb(((_world.get("isdb") or {}).get("keywords") or ["linen"]),
                  pages=2, days=120, budget=240)
    check("IsDB 可跑通（允许 0 命中）", isinstance(rows, list), "-> %d 条" % len(rows))
    if rows:
        check("IsDB 链接与国家齐全", all(r["url"].startswith("https://www.isdb.org/")
                                       and r["buyer"] for r in rows))
        print("       例：%s | %s | %s" % (rows[0]["country"], rows[0]["buyer"],
                                          rows[0]["title"][:50]))
except Exception as e:  # noqa: BLE001
    check("IsDB 可跑通", False, str(e)[:60])

try:
    rows = I.tned(((_world.get("tned") or {}).get("keywords") or ["linnen"]),
                  pages=1, days=30, budget=240)
    check("荷兰 TenderNed 可跑通（允许 0 命中）", isinstance(rows, list), "-> %d 条" % len(rows))
    if rows:
        check("TenderNed 链接与采购方齐全", all(r["url"].startswith("http") and r["buyer"] for r in rows))
        print("       例：%s | %s" % (rows[0]["buyer"][:30], rows[0]["title"][:50]))
except Exception as e:  # noqa: BLE001
    check("荷兰 TenderNed 可跑通", False, str(e)[:60])

try:
    rows = I.boamp(((_world.get("boamp") or {}).get("keywords") or ["chaudiere"]),
                   rows=20, days=30, budget=240)
    check("法国 BOAMP 可跑通（允许 0 命中）", isinstance(rows, list), "-> %d 条" % len(rows))
    if rows:
        check("BOAMP 链接与编号齐全", all(r["id"].startswith("boamp:") and r["buyer"] for r in rows))
        print("       例：%s | %s" % (rows[0]["buyer"][:30], rows[0]["title"][:50]))
except Exception as e:  # noqa: BLE001
    check("法国 BOAMP 可跑通", False, str(e)[:60])

print("[6] 品类识别（多语种）")
_multi = [("Lençóis e toalhas para hotel", "hotel_linen"),
          ("Suministro de ropa de cama para hospital", "hotel_linen"),
          ("Bed linen for UNHCR guest house", "hotel_linen"),
          ("Edredones y cobijas para dormitorios", "home_textile"),
          ("Caldeira industrial a vapor", "industrial_boiler"),
          ("Película de control solar", "window_film"),
          ("โรงแรมใหม่เปิดให้บริการพร้อมห้องพัก", "hotel_linen"),
          ("Khách sạn mới khai trương tại trung tâm", "hotel_linen"),
          ("فندق جديد تم افتتاحه في المدينة", "hotel_linen"),
          ("Levering van linnen en handdoeken voor hotel", "hotel_linen"),
          ("Vervanging van stoomketel in fabriek", "industrial_boiler")]
import categories as _C
for text, want in _multi:
    got = _C.classify(text)
    check("%s → %s" % (text[:34], want), got == want, "实际 %s" % (got or "空"))

print("\n结果：%d 通过 / %d 失败" % (ok, fail))
raise SystemExit(0 if fail == 0 else 1)