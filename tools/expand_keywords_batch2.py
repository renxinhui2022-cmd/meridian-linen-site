# -*- coding: utf-8 -*-
"""
第二批：基于线索库采购场景再扩充一批长尾词入库（status=draft, auto_eligible=True）。
- 只读 radar.db 画像选题；不写雷达库。
- 去重：按 id 与 kw。
- 自检：title 30-70、desc 70-151。
- 合规：无价格/认证/工厂身份/性能承诺，数值留 formal quote。
"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "seo-automation"
KW = BASE / "keywords.json"

NEW = [
    # ---- segment 地域/客群 ----
    {
        "id": "kw-me-buyers",
        "kw": "hotel linen for Middle East hospitality buyers",
        "group": "segment", "priority": "high",
        "title": "Hotel Linen for Middle East Hospitality Buyers",
        "desc": "What buyers across the Gulf and wider Middle East check when sourcing hospitality linen: bedding sizes, colourways, samples and consolidated freight; final specs confirmed on the formal quote.",
        "topic": "地域：中东酒店采购商布草选型",
        "note": "GEO 地域词；不写本地仓/认证。",
    },
    {
        "id": "kw-sea-hotels",
        "kw": "hospitality linen for Southeast Asia hotels",
        "group": "segment", "priority": "medium",
        "title": "Hospitality Linen for Southeast Asia Hotels",
        "desc": "Bedding and towel programmes for Southeast Asian properties, from city hotels to resort stays; room types, mattress depth and repeat par recorded before a formal quote is requested.",
        "topic": "地域：东南亚城市酒店与度假酒店布草",
        "note": "对应 SG/ID/TH 线索；通用配套思路。",
    },
    {
        "id": "kw-latam-buyers",
        "kw": "hotel linen sourcing for Latin America buyers",
        "group": "segment", "priority": "medium",
        "title": "Hotel Linen Sourcing for Latin American Hospitality Buyers",
        "desc": "How Latin American buyers plan hotel bedding and towel purchases: size standards, repeat orders, packaging and freight terms; construction and quantities confirmed on the formal quote.",
        "topic": "地域：拉美酒店采购商布草配套",
        "note": "对应 BR/CO 线索；尺码标准留报价。",
    },
    # ---- category 品类细分 ----
    {
        "id": "kw-bath-towels",
        "kw": "hotel bath towels wholesale",
        "group": "category", "priority": "high",
        "title": "Wholesale Hotel Bath Towels",
        "desc": "Bath towels as the main bathroom piece, matched with hand towels and washcloths in one set; loop, hand and size confirmed on the formal quote, with no weight figure assumed.",
        "topic": "品类：酒店浴巾本体批发配套",
        "note": "区别手巾方巾；克重尺寸留报价。",
    },
    {
        "id": "kw-sheets",
        "kw": "fitted and flat sheets for hotel bedrooms",
        "group": "category", "priority": "medium",
        "title": "Fitted Sheets and Flat Sheets for Hotel Bedrooms",
        "desc": "Fitted and flat sheets sized to mattress depth and kept with the bedding programme; weave, hem and colourway recorded on the spec sheet before quoting.",
        "topic": "品类：床笠与床单按床垫深度配套",
        "note": "床品细分；不写死纱支/克重。",
    },
    {
        "id": "kw-duvet-covers",
        "kw": "duvet covers and pillowcases hotel bedding",
        "group": "category", "priority": "medium",
        "title": "Duvet Covers and Pillowcases for Hotel Bedding",
        "desc": "Duvet covers and pillowcases coordinated with sheets and protectors in one bed set; closures, sizes and marking confirmed on the formal quote per batch.",
        "topic": "品类：被套与枕套成套配套",
        "note": "与床品套件区分；款式留报价。",
    },
    {
        "id": "kw-bed-runners",
        "kw": "hotel bed runners and decorative cushions",
        "group": "category", "priority": "low",
        "title": "Hotel Bed Runners and Decorative Cushions",
        "desc": "Bed runners and accent cushions layered over beds for a consistent look; dimensions, fill and colourway agreed in writing, samples reviewed before a bulk order.",
        "topic": "品类：床旗与装饰靠垫",
        "note": "填充与尺寸待供货确认。",
    },
    # ---- decision 决策 ----
    {
        "id": "kw-rental-vs-buy",
        "kw": "linen rental versus buying hospitality linen",
        "group": "decision", "priority": "high",
        "title": "Linen Rental vs Buying Hospitality Linen",
        "desc": "Comparing rented textile services against purchasing linen outright: ownership, par control, replacement and repeat supply; the decision rests on each property's own laundry and rotation model.",
        "topic": "决策：布草租赁与自购批发对比",
        "note": "教育买家自购；不贬低租赁模式。",
    },
    {
        "id": "kw-refurb-replace",
        "kw": "refurbishment and replacement linen for hotels",
        "group": "decision", "priority": "medium",
        "title": "Refurbishment and Replacement Linen for Existing Hotels",
        "desc": "When an established hotel refreshes worn bedding and towels: matching existing colourways, staggered replacement and top-up batches; current stock and sizes listed before requesting a quote.",
        "topic": "决策：存量酒店翻新与替换补货",
        "note": "区别首开；现有库存先盘点。",
    },
    {
        "id": "kw-trial-repeat",
        "kw": "trial order and repeat bulk hotel linen",
        "group": "decision", "priority": "medium",
        "title": "Trial Orders and Repeat Bulk Hotel Linen",
        "desc": "How a first small trial order checks quality, shade and fit before larger repeat batches; batch reference is kept so later replenishments match the approved sample.",
        "topic": "采购方式：试单验证与返单批量",
        "note": "样品批次留档；数量留报价。",
    },
    {
        "id": "kw-custom-sizes",
        "kw": "custom sizes and made-to-order hotel linen",
        "group": "decision", "priority": "low",
        "title": "Custom Sizes and Made-to-Order Hotel Linen",
        "desc": "Properties needing non-standard bed or towel sizes discuss dimensions, finish and marking up front; custom measurements and quantities are confirmed on the formal quote per style.",
        "topic": "决策：非常规规格与定制尺寸",
        "note": "定制尺寸以报价单为准。",
    },
    # ---- reference 知识/条款 ----
    {
        "id": "kw-packing-bales",
        "kw": "hotel linen packing and bales for export freight",
        "group": "reference", "priority": "medium",
        "title": "Hotel Linen Packing and Bales for Export Freight",
        "desc": "How bedding and towels are packed for ocean freight, from folded bundles to consolidated cartons; packing method, marks and pallet terms are written into the formal quote per shipment.",
        "topic": "参考：出口包装与捆扎方式",
        "note": "对齐海运补货；包装条款留报价。",
    },
    {
        "id": "kw-replacement-cycle",
        "kw": "hotel linen lifespan and replacement cycle planning",
        "group": "reference", "priority": "medium",
        "title": "Hotel Linen Lifespan and Replacement Cycle Planning",
        "desc": "Planning when bedding and towels are retired and replaced under frequent commercial washing; actual wear depends on care and laundering, and figures are confirmed per item on the quote.",
        "topic": "知识：布草寿命与更换周期规划",
        "note": "不写死洗涤次数；以实测为准。",
    },
    {
        "id": "kw-read-quote",
        "kw": "reading a hotel linen quotation line by line",
        "group": "reference", "priority": "high",
        "title": "Reading a Hotel Linen Quotation Line by Line",
        "desc": "How to compare a wholesale linen quote: item, size, construction, finish, marking, MOQ and freight terms; unresolved items are clarified in writing before an order is placed.",
        "topic": "参考：批发报价单逐项怎么读",
        "note": "配合索价页；不写本站价格。",
    },
]


def main():
    data = json.loads(KW.read_text(encoding="utf-8"))
    existing_ids = {k["id"] for k in data["keywords"]}
    existing_kws = {k["kw"].lower() for k in data["keywords"]}

    added, skipped = [], []
    for n in NEW:
        if n["id"] in existing_ids or n["kw"].lower() in existing_kws:
            skipped.append(n["id"])
            continue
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
