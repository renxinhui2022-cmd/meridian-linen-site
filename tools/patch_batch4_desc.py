# -*- coding: utf-8 -*-
"""第四批关键词文案长度修正：title 30-70、desc 70-151。"""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent / "seo-automation"
KW = BASE / "keywords.json"

PATCH = {
    "kw-public-tender": {
        "desc": "How a buyer prepares specs, lots and quantities for a tender or framework agreement; criteria and lead times confirmed per formal quote.",
    },
    "kw-africa-hospitality": {
        "desc": "Bedding and towel programmes for East, West and Southern African markets; sizes, colourways and freight planned before a formal quote.",
    },
    "kw-south-asia": {
        "desc": "What South Asian hospitality buyers compare when sourcing sheets, duvets and towels: sizes, samples, par and shipment terms; specifics on the quote.",
    },
    "kw-cruise-liner": {
        "desc": "Uniform bedding and towel programmes for cabins and public areas, with matched spares for high turnover; cabin sizes and finish confirmed on the quote.",
    },
    "kw-oceania": {
        "desc": "Programmes for island resorts and coastal properties across Oceania; sizes, colourways, spare par and export freight arranged before a formal quote.",
    },
    "kw-delivery-inspection": {
        "desc": "A plain-language intake checklist for verifying counts, sizes, colours and finish against the order and sample; shortfalls raised before acceptance.",
    },
    "kw-durable-heavy-use": {
        "desc": "How buyers read construction, finish and wear notes for high-turnover properties; service depends on laundering and is confirmed per item on the quote.",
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
    print("STILL OUT OF RANGE:", bad) if bad else print("all within range")


if __name__ == "__main__":
    main()
