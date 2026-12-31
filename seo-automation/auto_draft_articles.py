# -*- coding: utf-8 -*-
"""
Unattended article drafter (zero cost, deterministic templates, no paid API).

Boundary:
- Only turns keywords flagged auto_eligible:true into ready article JSON (status=draft);
- Sections are generic procurement methodology; no fixed GSM/yarn/price/certification/performance/factory claims;
- Output still goes through publish_articles.py compliance gate; blocked drafts never render a page;
- Does not depend on a local LLM, to keep unattended English articles from going live uncontrolled.

Keyword state: draft -> queued (entered the drafting pipeline). Existing published/blocked/queued slugs are skipped.
"""
import json
import re
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
KW_FILE = BASE / "keywords.json"
ART_DIR = BASE / "articles"
ART_DIR.mkdir(exist_ok=True)

TEMPLATES = {
    "decision": {
        "kick": "Buying decision",
        "sections": [
            ("Start with the property's real requirements",
             ["A sound purchasing decision begins with the room count, turnover and laundry arrangement rather than the cheapest item in the list. Note how the property operates, what repeats each season, and what must stay matched across rooms before comparing suppliers.",
              "The target keyword reflects what buyers compare when planning a programme; the useful answer is the criteria and checklist, not a single catalogue claim."]),
            ("Compare options on the same basis",
             ["Construction, hand, size and finish trade off against each other, and no single option suits every property. Keep the same comparison criteria across suppliers so the choice rests on the property's own laundry, rotation and colourway needs.",
              "Leave unconfirmed construction and dimensions to the formal quote; samples and swatches are checked before bulk production."]),
            ("What to put on the request list",
             ["List room count, categories, per-room quantities, destination, any colourway or crest, and a target window. Construction, finished dimensions and lead times are confirmed on the formal quote.",
              "One spec sheet per category keeps later repeat orders matched to the first delivery."])
        ],
        "faq": [
            ("What is the minimum order?", "100 pieces per item for a trade programme, consolidated into a scheduled run; final terms are confirmed on the formal quote."),
            ("Can categories be bundled into one programme?", "Yes, groups can be combined into one scheduled run to keep batches matched and freight consolidated, with sizes named on the spec sheet."),
            ("How is a repeat order kept matched?", "A spec sheet records the construction, colourway and batch reference; replenishments reuse that sheet so later lots match the first delivery.")
        ]
    },
    "segment": {
        "kick": "Programme",
        "sections": [
            ("What this segment needs from a linen programme",
             ["Different hospitality segments run different turnover, stay length and laundry patterns. A programme should be planned around how the rooms are actually used, so the bedding, towels and related pieces hold up through their real rotation rather than a general catalogue standard.",
              "Record the property type, room count and colourway before staging the programme, so every category stays consistent."]),
            ("Match the set to the room",
             ["Sheets, towels and soft furnishings that share one colourway read as a considered programme when produced together in the same run. A matched set also makes repeat top-ups simpler, since the whole bed references one spec.",
              "Construction and finished dimensions are confirmed on the formal quote; samples are quoted per style."]),
            ("Plan rotation and replenishment",
             ["Cover sets in use, in the wash and in reserve, with a small buffer for spills and late washes. Record the batch or dye reference so any later top-up matches the first delivery.",
              "Lead time, consolidation and transit are written into the quote per shipment."])
        ],
        "faq": [
            ("What is the minimum order for a trade programme?", "100 pieces per item, with categories consolidated where possible; final terms are confirmed on the formal quote."),
            ("Can one programme cover several room types?", "Yes, quantities and sizes are named per room type on the spec sheet so the programme stages consistently."),
            ("How are samples checked?", "A finished sample shows cloth hand, fit and finish at scale; sample cost and courier are quoted per style.")
        ]
    },
    "category": {
        "kick": "Product",
        "sections": [
            ("What this item does in the room",
             ["This item carries a specific role in the hospitality bed or bathroom, and it should be judged alongside the rest of the programme rather than on its own. Note how it is used and how often it is changed before comparing options.",
              "The relevant comparison points are construction, hand, finish and fit, all confirmed against the property's actual laundry and rotation."]),
            ("Specify the details that matter",
             ["Finished size, fit and any embroidery or crest are named on the spec sheet; the cloth and construction are confirmed on the formal quote. Avoid locking to unverified figures from a catalogue.",
              "Keeping the item in the same programme as related pieces keeps batches matched and reduces repeat freight."]),
            ("Check before bulk production",
             ["A swatch shows shade and hand; a finished sample shows size, construction and finish at actual scale. Sample cost and courier are quoted per style.",
              "Record the batch reference so a repeat order matches the first delivery."])
        ],
        "faq": [
            ("What is the minimum order?", "100 pieces per item for a trade programme; final terms are confirmed on the formal quote."),
            ("Can it be ordered with the rest of the bedding?", "Yes, it can be bundled into the same programme with one size chart and batch reference."),
            ("What goes on the spec sheet?", "Room count, sizes, rotation par, colourway and any marking; construction and dimensions are confirmed on the formal quote.")
        ]
    },
    "reference": {
        "kick": "Reference",
        "sections": [
            ("What the term means",
             ["The term describes a standard part of a wholesale textile programme, and understanding it lets buyers compare trade offers on the same basis. It covers how the order is staged, checked or shipped.",
              "Each supplier may phrase terms slightly differently, so the operative definition should be confirmed in the formal quote rather than assumed."]),
            ("How it applies to a linen order",
             ["Terms interact across the order: minimum quantities, samples, lead time and freight are agreed together rather than read in isolation. Keeping one spec sheet and batch reference makes later stages easier to reconcile.",
              "The operative construction, dimensions and Incoterms are written into the quote per shipment."]),
            ("What to confirm in writing",
             ["Before bulk, record the quantities, sample plan, expected lead time, destination and any crest or colourway. Payment terms and shipment terms are agreed in writing.",
              "Samples are quoted per style so the cloth and finish can be checked before production."])
        ],
        "faq": [
            ("What does the MOQ cover?", "The minimum quantity per item; programmes can bundle categories into one run, with the final MOQ on the formal quote."),
            ("What is a batch reference?", "The lot and colourway record a delivery came from, so a repeat order can match the first lot."),
            ("Where are the final terms confirmed?", "Construction, lead time, Incoterms and payment terms are written into the formal quote per shipment.")
        ]
    }
}


def slug_of(kw):
    return re.sub(r"[^a-z0-9]+", "-", kw.lower()).strip("-")[:60]


def build_article(entry, tpl):
    kw = entry["kw"]
    title = entry.get("title") or entry["topic"]
    desc = entry.get("desc") or f"Wholesale linen guidance around {kw}, for trade buyers comparing programmes, terms and repeat orders on one basis."
    sections = [{"h": h, "paras": [p.format(kw=kw) for p in paras]} for h, paras in tpl["sections"]]
    return {
        "slug": slug_of(kw),
        "title": title,
        "desc": desc[:151],
        "kw": kw,
        "kick": tpl["kick"],
        "status": "draft",
        "sections": sections,
        "faq": [[q, a] for q, a in tpl["faq"]],
    }


def main():
    data = json.loads(KW_FILE.read_text(encoding="utf-8"))
    existing = {p.stem for p in ART_DIR.glob("*.json")}
    drafted = []
    for entry in data["keywords"]:
        if entry.get("status") not in ("draft",):
            continue
        if entry.get("auto_eligible") is not True:
            continue
        group = entry.get("group", "reference")
        tpl = TEMPLATES.get(group, TEMPLATES["reference"])
        slug = slug_of(entry["kw"])
        if slug in existing:
            continue
        art = build_article(entry, tpl)
        (ART_DIR / f"{slug}.json").write_text(
            json.dumps(art, ensure_ascii=False, indent=2), encoding="utf-8")
        entry["status"] = "queued"
        drafted.append(slug)
    KW_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"generated": drafted, "count": len(drafted),
                      "at": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
