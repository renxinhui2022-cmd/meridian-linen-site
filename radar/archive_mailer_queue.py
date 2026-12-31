# -*- coding: utf-8 -*-
"""
mailer 发信队列噪音软归档（可回滚）。
- 只软标记 archived=1，不物理删除；归档前备份 db 文件 + 全字段导出 JSON。
- 归档：已停发品类（off_category）全部；非主线品类（window_film/industrial_boiler/home_textile）的 held/review。
- 保留：hotel_linen 的 held/review（低分会/人工复核，可复用）、ready、sent、sending/uncertain/failed。
用法：
  python archive_mailer_queue.py --dry-run   只打印计数与抽样，不写库
  python archive_mailer_queue.py             备份后执行归档标记
"""
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "data", "mailer.db")
BACKUP_DIR = os.path.join(BASE, "data", "backup")

OFF_CATS = {"window_film", "industrial_boiler", "home_textile"}
MAIN_CAT = "hotel_linen"
ARCHIVE_WHERE = ("status='off_category' OR (category IN ('window_film','industrial_boiler','home_textile') "
                 "AND status IN ('held','review'))")
DRY = "--dry-run" in sys.argv


def main():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    cols = [r[1] for r in conn.execute("PRAGMA table_info(queue)")]
    if "archived" not in cols:
        if DRY:
            print("[dry-run] 将要新增 archived 列")
        else:
            conn.execute("ALTER TABLE queue ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
            conn.commit()

    archive_rows = [dict(r) for r in conn.execute(f"SELECT * FROM queue WHERE {ARCHIVE_WHERE}")]
    keep_rows = [dict(r) for r in conn.execute("SELECT * FROM queue WHERE NOT (" + ARCHIVE_WHERE + ")")]

    by_cat = {}
    for r in archive_rows:
        k = f"{r['category']}/{r['status']}"
        by_cat[k] = by_cat.get(k, 0) + 1

    print("== 归档前计数 ==")
    print("  待归档合计:", len(archive_rows))
    for k, v in sorted(by_cat.items()):
        print(f"    {k}: {v}")
    print("  保留合计:", len(keep_rows))
    keep_states = {}
    for r in keep_rows:
        keep_states[r["status"]] = keep_states.get(r["status"], 0) + 1
    print("  保留状态分布:", dict(sorted(keep_states.items())))

    print("\n== 待归档抽样 12 条（核对是否误归档主线） ==")
    for r in archive_rows[:12]:
        print(f"  [{r['category']}/{r['status']}] {str(r['company'])[:34]} | {r['email']}")

    main_in_archive = [r for r in archive_rows if r["category"] == MAIN_CAT]
    print("\n  误归档主线 hotel_linen 条数:", len(main_in_archive))

    if DRY:
        print("\n[dry-run] 未写库。")
        conn.close()
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    db_backup = os.path.join(BACKUP_DIR, f"mailer_backup_{stamp}.db")
    # 在线一致备份（backup API），避免拷贝到半写入文件
    b = sqlite3.connect(db_backup)
    conn.backup(b)
    b.close()
    print("\ndb 文件备份:", db_backup)

    json_backup = os.path.join(BACKUP_DIR, f"mailer_queue_archive_{stamp}.json")
    with open(json_backup, "w", encoding="utf-8") as f:
        json.dump(archive_rows, f, ensure_ascii=False, indent=2)
    print("归档行 JSON 备份:", json_backup, f"({len(archive_rows)} 行)")

    cur = conn.execute(f"UPDATE queue SET archived=1 WHERE {ARCHIVE_WHERE}")
    conn.commit()
    print("已归档标记行数:", cur.rowcount)

    left = conn.execute("SELECT COUNT(*) FROM queue WHERE archived=0").fetchone()[0]
    print("归档后未归档剩余:", left)
    conn.close()


if __name__ == "__main__":
    main()
