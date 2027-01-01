# -*- coding: utf-8 -*-
"""只读：输出活跃 hotel_linen 线索标题样本，供选题参考。不写库。"""
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent.parent.parent / "reddit-buyer-radar" / "data" / "radar.db"
c = sqlite3.connect(DB)
rows = c.execute(
    "select title, country, score from leads "
    "where archived=0 and category='hotel_linen' and title!='' "
    "order by score desc limit 60"
).fetchall()
for t, cc, s in rows:
    print(f"[{cc or '?':<3}] {t[:100]}")
