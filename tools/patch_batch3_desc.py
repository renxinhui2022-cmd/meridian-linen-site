# -*- coding: utf-8 -*-
"""第三批关键词文案长度修正：title 30-70、desc 70-151。"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "seo-automation"
KW = BASE / "keywords.json"

PATCH = {
    "kw-duvet-inserts": {
        "desc": "Duvet inserts and fills chosen with covers and protectors in one programme; construction, weight and finish confirmed on the formal quote per item.",
    },
    "kw-towels-per-room": {
        "desc": "Working out bath, hand and washcloth counts per room from occupancy and turnover, with matched spares; counts on the spec sheet before quoting.",
    },
    "kw-wash-care": {
        "desc": "Plain-language notes on care that affects how bedding and towels wear; actual wear depends on laundering, specifics confirmed per item on the quote.",
    },
    "kw-resort-villa": {
        "desc": "Programmes for resorts and villas where room types vary and seasonal turnover peaks; colourway, sizes and spares planned before a formal quote.",
    },
    "kw-export-docs": {
        "desc": "Which papers and packing lists accompany a wholesale textile shipment; document requirements are confirmed with the forwarder and noted on the quote.",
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
        print(f"{kid:20} title={tlen} desc={dlen}")
    KW.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("STILL OUT OF RANGE:", bad) if bad else print("all within range")


if __name__ == "__main__":
    main()
