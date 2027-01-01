# -*- coding: utf-8 -*-
"""
第四批：draft 储备词，留在 keywords.json 供后续每日自动成文（本轮不立即上线）。
- 去重按 id/kw；自检 title 30-70、desc 70-151；合规口径同前几批。
- 场景来自线索库：公开招标/框架协议、非洲、南亚、邮轮、大洋洲、到货验收、耐用重使用。
"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "seo-automation"
KW = BASE / "keywords.json"

NEW = [
    {
        "id": "kw-public-tender",
        "kw": "public tender and framework agreement hotel linen supply",
        "group": "decision", "priority": "high",
        "title": "Public Tender and Framework Agreement Linen Supply",
        "desc": "How a hotel group or public buyer prepares specs, lots and quantities for a tender or framework agreement; evaluation criteria and lead times confirmed per formal quote.",
        "topic": "决策：公开招标与框架协议采购",
        "note": "对应 UNOPS/各国招标线索；不承诺中标。",
    },
    {
        "id": "kw-africa-hospitality",
        "kw": "hospitality linen for African hotel buyers",
        "group": "segment", "priority": "medium",
        "title": "Hospitality Linen for African Hotel Buyers",
        "desc": "Bedding and towel programmes for East, West and Southern African markets; room types, sizes, colourways and freight planned before a formal quotation is issued.",
        "topic": "地域：非洲酒店布草配套",
        "note": "地域为大类；不写本地仓与认证。",
    },
    {
        "id": "kw-south-asia",
        "kw": "hotel linen buyers in South Asia",
        "group": "segment", "priority": "medium",
        "title": "Hotel Linen Buyers in South Asian Markets",
        "desc": "What hospitality buyers in South Asia compare when sourcing sheets, duvets and towels: sizes, samples, repeat par and shipment terms; specifics confirmed on the quote.",
        "topic": "地域：南亚采购商选型",
        "note": "尺码与条款留报价。",
    },
    {
        "id": "kw-cruise-liner",
        "kw": "linen for cruise ships and onboard hospitality",
        "group": "segment", "priority": "low",
        "title": "Linen for Cruise Ships and Onboard Hospitality",
        "desc": "Uniform bedding and towel programmes for cabins and public areas, with matched spares for high turnover; cabin sizes and finish confirmed on the formal quote.",
        "topic": "客群：邮轮与船上布草",
        "note": "船上尺码特殊；通用配套思路。",
    },
    {
        "id": "kw-oceania",
        "kw": "hospitality linen for Oceania and Pacific island hotels",
        "group": "segment", "priority": "low",
        "title": "Hospitality Linen for Oceania and Pacific Island Hotels",
        "desc": "Programmes for island resorts and coastal properties across Oceania; sizes, colourways, spare par and export freight arranged before a formal quotation.",
        "topic": "地域：大洋洲与太平洋海岛酒店",
        "note": "海岛运输周期长；不写本地仓。",
    },
    {
        "id": "kw-delivery-inspection",
        "kw": "checking received hotel linen against the order spec",
        "group": "decision", "priority": "high",
        "title": "Checking Received Hotel Linen Against the Order Spec",
        "desc": "A plain-language intake checklist for verifying counts, sizes, colours and finish against the order and sample; any shortfall or discrepancy raised before acceptance.",
        "topic": "决策：到货验收与规格核对",
        "note": "验收口径；不写供应商承诺。",
    },
    {
        "id": "kw-durable-heavy-use",
        "kw": "choosing durable hotel linen for heavy daily use",
        "group": "reference", "priority": "medium",
        "title": "Choosing Durable Hotel Linen for Heavy Daily Use",
        "desc": "How buyers read construction, finish and repeat-wear notes for high-turnover properties; expected service depends on laundering and is confirmed per item on the quote.",
        "topic": "知识：重使用场景的耐用性判断",
        "note": "不承诺耐磨年限/抗菌；以实测为准。",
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
