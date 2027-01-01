# -*- coding: utf-8 -*-
"""第二批关键词文案长度修正：title 30-70、desc 70-151，越界打印告警。"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "seo-automation"
KW = BASE / "keywords.json"

PATCH = {
    "kw-me-buyers": {
        "desc": "Gulf and Middle East buyers check bedding sizes, colourways, samples and freight when sourcing hospitality linen; specs confirmed on the quote.",
    },
    "kw-sea-hotels": {
        "desc": "Bedding and towel programmes for Southeast Asian city hotels and resort stays; room types and mattress depth recorded before a formal quote.",
    },
    "kw-latam-buyers": {
        "desc": "How Latin American buyers plan hotel bedding and towel purchases: size standards, repeat orders, packaging and freight terms; quantities quoted.",
    },
    "kw-bath-towels": {
        "title": "Wholesale Bath Towels for Hotel Bathrooms",
        "desc": "Bath towels matched with hand towels and washcloths in one set; loop, hand and size confirmed on the formal quote, with no weight assumed.",
    },
    "kw-duvet-covers": {
        "desc": "Duvet covers and pillowcases coordinated with sheets and protectors in one bed set; closures, sizes and marking confirmed on the formal quote.",
    },
    "kw-bed-runners": {
        "desc": "Bed runners and accent cushions layered over beds for a consistent look; dimensions, fill and colourway agreed in writing before bulk.",
    },
    "kw-rental-vs-buy": {
        "desc": "Rented services versus buying linen outright: ownership, par control, replacement and repeat supply; the choice rests on each property's laundry model.",
    },
    "kw-refurb-replace": {
        "desc": "An established hotel refreshing worn bedding: matching colourways, staggered replacement and top-up batches; stock and sizes listed before quoting.",
    },
    "kw-trial-repeat": {
        "desc": "A small trial order checks quality, shade and fit before larger repeat batches; batch reference kept so later top-ups match the approved sample.",
    },
    "kw-custom-sizes": {
        "desc": "Non-standard bed or towel sizes: dimensions, finish and marking discussed up front; custom measurements and quantities confirmed on the formal quote.",
    },
    "kw-packing-bales": {
        "desc": "How bedding and towels are packed for ocean freight, from folded bundles to cartons; packing method, marks and pallet terms agreed in the formal quote.",
    },
    "kw-replacement-cycle": {
        "desc": "Planning when bedding and towels are retired under frequent commercial washing; wear depends on care, figures confirmed per item on the quote.",
    },
    "kw-read-quote": {
        "desc": "Comparing a wholesale linen quote: item, size, construction, finish, marking, MOQ and freight; unclear items clarified in writing before ordering.",
    },
}


def main():
    data = json.loads(KW.read_text(encoding="utf-8"))
    by_id = {k["id"]: k for k in data["keywords"]}
    bad = []
    for kid, fields in PATCH.items():
        entry = by_id[kid]
        entry.update(fields)
        tlen, dlen = len(entry["title"]), len(entry["desc"])
        if not (30 <= tlen <= 70) or not (70 <= dlen <= 151):
            bad.append((kid, tlen, dlen))
        print(f"{kid:22} title={tlen} desc={dlen}")
    KW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    if bad:
        print("STILL OUT OF RANGE:", bad)
    else:
        print("all within range")


if __name__ == "__main__":
    main()
