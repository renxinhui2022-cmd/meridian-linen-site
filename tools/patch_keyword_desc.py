# -*- coding: utf-8 -*-
"""按 id 覆盖新关键词的 desc 为合规短版（70-151），长度越界即告警。"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "seo-automation"
KW = BASE / "keywords.json"

DESC = {
    "kw-guest-house-inn": "Bedding and towels for guest houses and small inns, planned around room count, turnover and matched repeat orders; specs on the quote.",
    "kw-hostel": "Hostel and shared-room linen for high turnover: rotation par, matched top-ups and consistent basics; terms on the formal quote.",
    "kw-holiday-let": "Short-let and vacation rental bedding and towels: planning between turns, matched spares and repeat orders; construction on the quote.",
    "kw-uk-europe-suppliers": "What UK and European buyers compare: specs, batch matching, samples, lead time and freight; final terms on the formal quote.",
    "kw-nordic-na": "Room types, bedding sizes and rotation for Nordic and North American buyers; mattress depth and colourway on the spec sheet.",
    "kw-pillow-protectors": "Pillow protectors in the bed programme: fit, closure and matched batches with the bedding; materials and sizes on the quote.",
    "kw-hand-wash-towels": "Hand towels and washcloths matched to bath towels: loop, hand and colourway consistent; weights and sizes on the quote.",
    "kw-mattress-protectors": "Fitted mattress protectors sized to mattress depth, kept with the bedding programme; finish on the quote, no performance claim.",
    "kw-table-linen": "Table cloths and napkins for hotel restaurants and meeting rooms, matched to the bedding colourway; sizes and hem on the quote.",
    "kw-embroidery-logo": "Crest, name or logo on towels, robes and bedding: thread colour, position and repeat order on the spec sheet; a sample is stitched before bulk.",
    "kw-first-opening": "First-order checklist for a new hotel: room count, quantities, rotation spares and colourway; specs and lead time on the quote.",
    "kw-compare-suppliers": "Level comparison for buyers: construction, finish, size, batch matching, samples and freight against the property's laundry needs.",
    "kw-samples-swatches": "Swatches and samples confirm shade, hand and fit before production; sample cost and courier per style, batch kept for repeats.",
    "kw-bulk-high-turnover": "High-turnover properties need matched spares, replenishment batches and consistent hand; plan par levels before the quote.",
    "kw-lead-time-batches": "Order stages, lot batches and repeat lead times in a wholesale textile programme; lead time and Incoterms on the formal quote.",
    "kw-weights-terms": "Plain-language guide to the weight, weave and hand terms in hotel linen quotes; actual figures are confirmed per item on the formal quote, not assumed.",
    "kw-payment-shipment": "Importing hospitality linen: deposit, balance, Incoterms and freight agreed in writing; shipment terms on the formal quote.",
}

data = json.loads(KW.read_text(encoding="utf-8"))
by_id = {k["id"]: k for k in data["keywords"]}
bad = []
for kid, desc in DESC.items():
    if kid not in by_id:
        print(f"[MISS] {kid}")
        continue
    if not (70 <= len(desc) <= 151):
        bad.append((kid, len(desc)))
    by_id[kid]["desc"] = desc

KW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
print("patched:", len(DESC), "bad_len:", bad)
for k in data["keywords"]:
    if k.get("auto_eligible"):
        print(len(k["desc"]), k["id"])
