# -*- coding: utf-8 -*-
"""只读：盘点 radar.db 业态/国家/品类分布，供关键词扩写参考。不写库。"""
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent.parent.parent / "reddit-buyer-radar" / "data" / "radar.db"
c = sqlite3.connect(DB)
cur = c.cursor()

tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")]
print("TABLES:", tables)

for t in tables:
    cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})")]
    cnt = cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    print(f"\n== {t} ({cnt} rows) ==")
    print("COLS:", cols)

def dist(col, where="archived IS NULL OR archived=0"):
    print(f"\n-- {col} (active) --")
    for r in cur.execute(f"SELECT {col}, COUNT(*) n FROM leads WHERE {where} GROUP BY {col} ORDER BY n DESC LIMIT 25"):
        print(f"  {r[1]:5d}  {r[0]}")

dist("category")
dist("country")

print("\n-- active title samples (English) --")
for r in cur.execute("SELECT title, country, category FROM leads WHERE (archived IS NULL OR archived=0) AND title IS NOT NULL ORDER BY id DESC LIMIT 30"):
    print("  •", (r[0] or "")[:90], "|", r[1], "|", r[2])
