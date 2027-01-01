# -*- coding: utf-8 -*-
"""
把基于线索库采购场景的新长尾词合并进 seo-automation/keywords.json。
- 只读线索库画像作为选题依据；不写 radar.db。
- 去重：按 id 与 kw，已存在则跳过。
- 自检：title 30-70、desc 70-151；越界打印告警但不阻断。
- 合规：新词不带价格/认证/工厂身份/性能承诺，数值一律留 formal quote。
"""
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "seo-automation"
KW = BASE / "keywords.json"

# 选题来源：radar.db 活跃线索 4692 条 hotel_linen；TOP 市场 GB/NO/US/CH/DE/FR/ES/KZ/BR；
# 场景覆盖客群（小旅店/青旅/短租）、品类（枕保护/毛巾细分/床保护/桌布/毛毯/刺绣）、
# 决策（首开/比价/样品/批量）、条款（交期批次/面料术语/付款运输）。

NEW = [
    # ---- segment 客群 ----
    {
        "id": "kw-guest-house-inn",
        "kw": "guest house and inn linen wholesale",
        "group": "segment", "priority": "medium",
        "title": "Wholesale Linen for Guest Houses and Small Inns",
        "desc": "Bedding, towels and related pieces for guest houses and small inns, planned around room count, turnover and matched repeat orders; specs confirmed on the quote.",
        "topic": "客群：小旅店/民宿客栈布草配套与补货",
        "note": "对齐小体量业主；不写死起订与规格。",
    },
    {
        "id": "kw-hostel",
        "kw": "hostel linen supply for high turnover stays",
        "group": "segment", "priority": "medium",
        "title": "Hostel Linen Supply for High-Turnover Stays",
        "desc": "Linen planning for hostels and shared-room stays where turnover is high: rotation par, matched top-ups and consistent basics; sizes and terms confirmed on the formal quote.",
        "topic": "客群：青年旅舍高频换洗布草配套",
        "note": "高频换洗方法论；不承诺耐磨/抗菌。",
    },
    {
        "id": "kw-holiday-let",
        "kw": "holiday let and vacation rental linen programme",
        "group": "segment", "priority": "medium",
        "title": "Linen Programme for Holiday Lets and Vacation Rentals",
        "desc": "How short-let and vacation rental hosts plan bedding and towel sets between turns, keep matched spares and consolidate repeat orders; construction confirmed on the quote.",
        "topic": "客群：短租/度假出租屋布草轮换配套",
        "note": "对应 UK/NO 短租线索；通用轮换思路。",
    },
    {
        "id": "kw-uk-europe-suppliers",
        "kw": "wholesale hotel linen suppliers UK and Europe",
        "group": "segment", "priority": "high",
        "title": "Comparing Wholesale Hotel Linen Suppliers in the UK and Europe",
        "desc": "What UK and European hospitality buyers compare when sourcing linen: specs, batch matching, samples, lead time and consolidated freight; final terms confirmed on the formal quote.",
        "topic": "地域：英国与欧洲采购商比价维度",
        "note": "GEO 地域词嵌入；不宣称本地仓/认证。",
    },
    {
        "id": "kw-nordic-na",
        "kw": "hospitality linen for Nordic and North American hotels",
        "group": "segment", "priority": "medium",
        "title": "Hospitality Linen for Nordic and North American Properties",
        "desc": "Room types, bedding sizes and rotation patterns that matter to Nordic and North American hotel buyers; mattress depth and colourway recorded on the spec sheet before quoting.",
        "topic": "地域：北欧与北美酒店布草选型要点",
        "note": "尺码与床垫深度方法论；不写死规格。",
    },
    # ---- category 品类 ----
    {
        "id": "kw-pillow-protectors",
        "kw": "hotel pillow protectors wholesale",
        "group": "category", "priority": "medium",
        "title": "Wholesale Hotel Pillow Protectors",
        "desc": "Pillow protectors as part of the bed programme: fit, closure and matched batches considered with the rest of the bedding; materials and sizes confirmed on the formal quote.",
        "topic": "配件：酒店枕芯保护套批发配套",
        "note": "区别于被芯保护套；不写防水/填充承诺。",
    },
    {
        "id": "kw-hand-wash-towels",
        "kw": "hand towels and washcloths for hotel bathrooms",
        "group": "category", "priority": "medium",
        "title": "Hand Towels and Washcloths for Hotel Bathrooms",
        "desc": "Matching hand towels and washcloths to bath towels in one bathroom set: loop, hand and colourway kept consistent; weights and sizes confirmed on the formal quote.",
        "topic": "品类：手巾/方巾与浴巾成套配套",
        "note": "毛巾细分；克重尺寸留报价。",
    },
    {
        "id": "kw-mattress-protectors",
        "kw": "hotel mattress protectors and fitted covers",
        "group": "category", "priority": "medium",
        "title": "Hotel Mattress Protectors and Fitted Covers",
        "desc": "Fitted mattress protectors sized to mattress depth and kept with the bedding programme; fabric and finish confirmed on the formal quote, no performance claim assumed.",
        "topic": "配件：床垫保护套/床笠按床垫深度配套",
        "note": "不写防水/防螨；尺寸留报价。",
    },
    {
        "id": "kw-table-linen",
        "kw": "restaurant table linen and napkins for hotels",
        "group": "category", "priority": "low",
        "title": "Restaurant Table Linen and Napkins for Hotels",
        "desc": "Table cloths and napkins for hotel restaurants and meeting rooms, coordinated with the bedding colourway; sizes, hem and marking confirmed on the formal quote.",
        "topic": "品类：酒店餐厅桌布与餐巾配套",
        "note": "酒店场景延伸；通用配套方法论。",
    },
    {
        "id": "kw-throws-blankets",
        "kw": "hotel throws and blankets wholesale",
        "group": "category", "priority": "low",
        "title": "Wholesale Hotel Throws and Bed Blankets",
        "desc": "Throws and blankets layered over bedding sets, chosen for weight and colourway fit; construction and finished dimensions confirmed on the formal quote.",
        "topic": "品类：床毯/装饰毯批发配套",
        "note": "克重材质待供货确认；不写死数值。",
    },
    {
        "id": "kw-embroidery-logo",
        "kw": "embroidery and logo on hotel linen",
        "group": "category", "priority": "high",
        "title": "Embroidery and Logo Marking on Hotel Linen",
        "desc": "Crest, name or logo placement on towels, robes and bedding: thread colour, position and repeat order recorded on the spec sheet; a sample is stitched before bulk.",
        "topic": "定制：布草刺绣标志/绣位与配色",
        "note": "对齐白牌定制；绣位绣线以报价为准。",
    },
    # ---- decision 决策 ----
    {
        "id": "kw-first-opening",
        "kw": "first opening hotel linen order checklist",
        "group": "decision", "priority": "high",
        "title": "Checklist for a First-Opening Hotel Linen Order",
        "desc": "What a new hotel or property includes in its first linen order: room count, per-room quantities, rotation spares and colourway; specs and lead time confirmed on the quote.",
        "topic": "决策：新开业酒店首批布草采购清单",
        "note": "通用清单；数量交期留报价。",
    },
    {
        "id": "kw-compare-suppliers",
        "kw": "comparing hotel linen suppliers on the same basis",
        "group": "decision", "priority": "high",
        "title": "Comparing Hotel Linen Suppliers on the Same Basis",
        "desc": "A level comparison framework for hospitality buyers: construction, finish, size, batch matching, samples and freight, judged against the property's own laundry and rotation needs.",
        "topic": "决策：供应商同口径比价框架",
        "note": "方法论；不贬低同行、不排名。",
    },
    {
        "id": "kw-samples-swatches",
        "kw": "hotel linen samples and swatches before bulk order",
        "group": "decision", "priority": "medium",
        "title": "Hotel Linen Samples and Swatches Before Bulk Orders",
        "desc": "How colour swatches and finished samples confirm shade, hand and fit before production; sample cost and courier quoted per style, batch reference kept for repeat orders.",
        "topic": "决策：大货前样品与色卡核对流程",
        "note": "样品费/快递按款式报价。",
    },
    {
        "id": "kw-bulk-high-turnover",
        "kw": "bulk hotel linen for high turnover properties",
        "group": "decision", "priority": "medium",
        "title": "Bulk Hotel Linen for High-Turnover Properties",
        "desc": "Properties with frequent turns need matched spares, replenishment batches and consistent hand; plan par levels and reorder timing before requesting a formal quote.",
        "topic": "采购方式：高频翻台物业的批量备货节奏",
        "note": "par 级与补货节奏；不写死数量。",
    },
    # ---- reference 条款/知识 ----
    {
        "id": "kw-lead-time-batches",
        "kw": "hotel linen lead time and production batches explained",
        "group": "reference", "priority": "medium",
        "title": "Hotel Linen Lead Time and Production Batches Explained",
        "desc": "How order stages, lot batches and repeat lead times work in a wholesale textile programme; the operative lead time and Incoterms are written into the formal quote per shipment.",
        "topic": "参考：交期、批次与重复补货周期",
        "note": "通用术语；交期以报价为准。",
    },
    {
        "id": "kw-weights-terms",
        "kw": "understanding linen weights and fabric terms for buyers",
        "group": "reference", "priority": "medium",
        "title": "Understanding Linen Weights and Fabric Terms for Buyers",
        "desc": "Plain-language guide to the weight, weave and hand terms buyers encounter in hotel linen quotes; actual figures are confirmed per item on the formal quote, not assumed.",
        "topic": "知识：采购方需懂的面料克重与手感术语",
        "note": "教育向；不写本站 gsm/纱支数值。",
    },
    {
        "id": "kw-payment-shipment",
        "kw": "importing hotel linen payment and shipment terms",
        "group": "reference", "priority": "high",
        "title": "Importing Hotel Linen: Payment and Shipment Terms",
        "desc": "Trade terms for importing hospitality linen: deposit, balance, Incoterms and consolidated freight agreed in writing; each shipment's terms are confirmed on the formal quote.",
        "topic": "参考：进口布草付款方式与运输条款",
        "note": "对齐 30%/70% 定金尾款口径；不写未核实运费。",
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
        # 自检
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
