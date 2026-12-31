# -*- coding: utf-8 -*-
"""
噪音线索归档（可回滚）：
- 只软标记 archived=1，不物理删除；归档前全字段导出 JSON 备份。
- 保留 hotel_linen 主线；归档 window_film / industrial_boiler / home_textile / 未分类。
用法：
  python archive_leads.py --dry-run   只打印将归档清单与抽样，不写库
  python archive_leads.py             备份后执行归档标记
"""
import json
import os
import sqlite3
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "data", "radar.db")
BACKUP_DIR = os.path.join(BASE, "data", "backup")

ARCHIVE_CATS = {"window_film", "industrial_boiler", "home_textile"}
MAIN_CAT = "hotel_linen"

DRY = "--dry-run" in sys.argv


def main():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cols = [r[1] for r in conn.execute("PRAGMA table_info(leads)")]
    if "archived" not in cols:
        conn.execute("ALTER TABLE leads ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
        conn.commit()

    def rows_where(where, params=()):
        return [dict(r) for r in conn.execute(
            f"SELECT * FROM leads WHERE {where}", params)]

    # 将归档：非主线品类 + 未分类
    archive_rows = rows_where(
        "category IN (?, ?, ?) OR category IS NULL OR category=''",
        tuple(ARCHIVE_CATS))
    main_rows = rows_where("category=?", (MAIN_CAT,))

    by_cat = {}
    for r in archive_rows:
        by_cat[r["category"] or "(空)"] = by_cat.get(r["category"] or "(空)", 0) + 1

    print("== 归档前计数 ==")
    print("  主线 hotel_linen:", len(main_rows))
    print("  待归档合计:", len(archive_rows))
    for k, v in sorted(by_cat.items()):
        print(f"    {k}: {v}")

    # 未分类抽样，确认没有混入主线买家
    uncategorized = [r for r in archive_rows if not r["category"]]
    print("\n== 未分类抽样 10 条（核对是否误归档主线） ==")
    for r in uncategorized[:10]:
        print(f"  [{r['source']}] {str(r['title'])[:50]} | email={r['email'] or '-'}")

    # 高分无邮箱 / 空国家 仅统计，不动
    high_no_email = conn.execute(
        "SELECT COUNT(*) FROM leads WHERE score>=85 AND (email='' OR email IS NULL)").fetchone()[0]
    no_country = conn.execute(
        "SELECT COUNT(*) FROM leads WHERE country IS NULL OR country=''").fetchone()[0]
    print("\n== 仅统计（本次不动） ==")
    print("  高分(>=85)无邮箱:", high_no_email)
    print("  空国家:", no_country)

    if DRY:
        print("\n[dry-run] 未写库。确认无误后去掉 --dry-run 执行归档。")
        conn.close()
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = os.path.join(BACKUP_DIR, f"leads_archive_{stamp}.json")
    with open(backup_path, "w", encoding="utf-8") as f:
        json.dump(archive_rows, f, ensure_ascii=False, indent=2)
    print("\n备份已写入:", backup_path, f"({len(archive_rows)} 行)")

    cur = conn.execute(
        "UPDATE leads SET archived=1 WHERE category IN (?, ?, ?) OR category IS NULL OR category=''",
        tuple(ARCHIVE_CATS))
    conn.commit()
    print("已归档标记行数:", cur.rowcount)

    left = conn.execute("SELECT COUNT(*) FROM leads WHERE archived=0").fetchone()[0]
    print("归档后库内未归档剩余:", left)
    conn.close()


if __name__ == "__main__":
    main()
