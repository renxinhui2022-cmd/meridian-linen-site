# -*- coding: utf-8 -*-
"""对 keywords.json 逐条跑发布闸口 BLOCK/WARN 规则，输出命中。只读不写。"""
import json
import re
import sys
from pathlib import Path

SEOA = Path(__file__).resolve().parent.parent / "seo-automation"
sys.path.insert(0, str(SEOA))
from publish_articles import BLOCK_RULES, WARN_RULES  # noqa: E402

data = json.loads((SEOA / "keywords.json").read_text(encoding="utf-8"))
hits = 0
for k in data["keywords"]:
    text = " ".join([k.get("kw", ""), k.get("title", ""), k.get("desc", "")])
    for pat, why in BLOCK_RULES:
        if re.search(pat, text, re.I):
            print(f"[BLOCK] {k['id']} :: {why}")
            hits += 1
    for pat, why in WARN_RULES:
        if re.search(pat, text, re.I):
            print(f"[WARN ] {k['id']} :: {why}")
            hits += 1
print(f"total keywords: {len(data['keywords'])}, rule hits: {hits}")
