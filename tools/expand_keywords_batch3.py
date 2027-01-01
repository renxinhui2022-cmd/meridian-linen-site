# -*- coding: utf-8 -*-
"""
第三批：draft 储备词，留在 keywords.json 供后续每日自动成文（本轮不立即上线）。
- 去重按 id/kw；自检 title 30-70、desc 70-151；合规口径同前两批。
"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "seo-automation"
KW = BASE / "keywords.json"

NEW = [
    {
        "id": "kw-central-asia",
        "kw": "hospitality linen for Central Asian hotels",
        "group": "segment", "priority": "medium",
        "title": "Hospitality Linen for Central Asian Hotels",
        "desc": "Bedding and towel programmes for Kazakhstan, Uzbekistan and surrounding markets; room types, sizes and repeat par recorded before a formal quote.",
        "topic": "地域：中亚酒店布草配套",
        "note": "对应 KZ/UZ/AZ/KG 线索；尺码留报价。",
    },
    {
        "id": "kw-eastern-europe",
        "kw": "hotel linen buyers in Eastern Europe",
        "group": "segment", "priority": "low",
        "title": "Hotel Linen Buyers in Eastern European Markets",
        "desc": "What buyers across Eastern Europe compare when sourcing bedding and towels: sizes, colourways, samples and freight terms; specs confirmed on the quote.",
        "topic": "地域：东欧及周边采购商选型",
        "note": "对应 RU/BY 线索；不写本地仓。",
    },
    {
        "id": "kw-duvet-inserts",
        "kw": "hotel duvet inserts and bedding fills wholesale",
        "group": "category", "priority": "medium",
        "title": "Hotel Duvet Inserts and Bedding Fills",
        "desc": "Duvet inserts and bedding fills chosen with the covers and protectors in one programme; construction, weight and finish confirmed on the formal quote per item.",
        "topic": "品类：被芯与填充配套",
        "note": "填充克重待供货确认；不写死。",
    },
    {
        "id": "kw-towels-per-room",
        "kw": "how many towels per hotel room",
        "group": "decision", "priority": "high",
        "title": "How Many Towels Per Hotel Room",
        "desc": "Working out bath, hand and washcloth quantities per room from occupancy and turnover, with matched spares; per-room counts listed on the spec sheet before quoting.",
        "topic": "决策：每房毛巾配置数量测算",
        "note": "配置量按房型；不写死数量。",
    },
    {
        "id": "kw-bedding-par",
        "kw": "bedding par levels for hotel rooms",
        "group": "decision", "priority": "medium",
        "title": "Bedding Par Levels for Hotel Rooms",
        "desc": "Setting sets in use, in the wash and in reserve for sheets, duvets and protectors; par levels follow each property's laundry cycle and repeat turnover.",
        "topic": "决策：床品周转配置量规划",
        "note": "par 级随洗涤节奏；不写死。",
    },
    {
        "id": "kw-wash-care",
        "kw": "linen washing and care guidance for buyers",
        "group": "reference", "priority": "medium",
        "title": "Linen Washing and Care Guidance for Buyers",
        "desc": "Plain-language notes on care that affects how bedding and towels wear over time; actual wear depends on laundering, and specifics are confirmed per item on the quote.",
        "topic": "知识：洗涤护理与耐用性视角",
        "note": "不承诺耐磨/抗菌；以实测为准。",
    },
    {
        "id": "kw-resort-villa",
        "kw": "linen programme for resorts and holiday villas",
        "group": "segment", "priority": "medium",
        "title": "Linen Programme for Resorts and Holiday Villas",
        "desc": "Programmes for resorts and standalone villas where room types vary and seasonal turnover peaks; colourway, sizes and spares planned before requesting a formal quote.",
        "topic": "客群：度假酒店与独立别墅布草",
        "note": "季节性周转；通用配套思路。",
    },
    {
        "id": "kw-export-docs",
        "kw": "export documents and packing lists for linen orders",
        "group": "reference", "priority": "low",
        "title": "Export Documents and Packing Lists for Linen Orders",
        "desc": "Which papers and packing lists accompany a wholesale textile shipment, from packing list to labels; document requirements are confirmed with the forwarder and noted on the quote.",
        "topic": "参考：出口单证与装箱清单",
        "note": "单证以货代与报价为准。",
    },
]


def main():
    data = json.loads(KW.read_text(encoding="utf-8"))
    existing_ids = {k["id"] for k in data["keywords"]}
    existing_kws = {k["kw"].lower() for k in data["keywords"]}
    added, skipped = [], []
    for n in NEW:
        if n["id"] in existing_ids or n["kw"].lower() in existing_kws:
            skipped.append(n["id"]); continue
        tlen, dlen = len(n["title"]), len(n["desc"])
        if not (30 <= tlen <= 70):
            print(f"[WARN] title len {tlen}: {n['id']}")
        if not (70 <= dlen <= 151):
            print(f"[WARN] desc len {dlen}: {n['id']}")
        entry = dict(n)
        entry["status"] = "draft"
        entry["auto_eligible"] = True
        data["keywords"].append(entry)
        added.append(n["id"])
    KW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"added": added, "added_count": len(added),
                      "skipped": skipped, "total": len(data["keywords"])},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
