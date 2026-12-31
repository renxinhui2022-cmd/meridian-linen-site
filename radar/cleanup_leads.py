# -*- coding: utf-8 -*-
"""
雷达库清洗归档（可回滚，不物理删除）。

步骤：
  1) 整库复制备份到 data/backup/radar_backup_<stamp>.db；
  2) 归档噪音品类与未分类（window_film / industrial_boiler / home_textile / 空）；
  3) 清模板占位假邮箱（email 置空，避免误发；原邮箱进 JSON 备份）；
  4) 同非占位 email 去重：保留分数最高一条，其余软归档；
  5) <45 分且无邮箱的低质线索软归档（带邮箱的低分线索保留观察）。

用法：
  python cleanup_leads.py --dry-run   只统计不写库
  python cleanup_leads.py             备份后执行
"""
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB = BASE / "data" / "radar.db"
BACKUP = BASE / "data" / "backup"
BACKUP.mkdir(parents=True, exist_ok=True)

ARCHIVE_CATS = ("window_film", "industrial_boiler", "home_textile")
PLACEHOLDER_DOMAINS = ("company.com", "domainmarket.com", "nameify.com", "example.com",
                        "example.org", "test.com", "yourdomain.com", "domain.com", "email.com")
DRY = "--dry-run" in sys.argv


def is_placeholder(email):
    e = (email or "").lower()
    return any(d in e for d in PLACEHOLDER_DOMAINS)


def main():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    def q1(sql, p=()):
        return cur.execute(sql, p).fetchone()[0]

    before = q1("SELECT COUNT(*) FROM leads WHERE archived=0")
    print(f"清洗前未归档: {before}")

    # 2) 归档噪音 + 未分类
    archive_cat = q1(
        "SELECT COUNT(*) FROM leads WHERE archived=0 AND (category IN (?,?,?) OR category IS NULL OR category='')",
        ARCHIVE_CATS)
    print(f"  待归档(噪音/未分类): {archive_cat}")

    # 3) 占位假邮箱
    ph_rows = cur.execute(
        "SELECT id, email FROM leads WHERE archived=0 AND email!='' AND email IS NOT NULL").fetchall()
    ph = [r for r in ph_rows if is_placeholder(r["email"])]
    print(f"  占位假邮箱: {len(ph)}")

    # 4) 非占位重复 email 去重
    dup_keys = cur.execute(
        "SELECT email, COUNT(*) c FROM leads WHERE archived=0 AND email!='' AND email IS NOT NULL "
        "GROUP BY email HAVING c>1").fetchall()
    real_dup = [d["email"] for d in dup_keys if not is_placeholder(d["email"])]
    print(f"  非占位重复 email: {len(real_dup)}")

    # 5) 低分无邮箱
    low_no_email = q1(
        "SELECT COUNT(*) FROM leads WHERE archived=0 AND score<45 AND (email='' OR email IS NULL)")
    print(f"  <45分且无邮箱(归档): {low_no_email}")

    if DRY:
        print("\n[dry-run] 未写库。")
        conn.close()
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy(DB, BACKUP / f"radar_backup_{stamp}.db")
    print(f"\n整库备份: backup/radar_backup_{stamp}.db")

    # 导出被改动行 JSON
    changed = []
    # 归档行
    arch_rows = [dict(r) for r in cur.execute(
        "SELECT * FROM leads WHERE archived=0 AND (category IN (?,?,?) OR category IS NULL OR category='')",
        ARCHIVE_CATS).fetchall()]
    changed += [{"action": "archive", **r} for r in arch_rows]

    # 1) 归档噪音/未分类
    cur.execute(
        "UPDATE leads SET archived=1 WHERE archived=0 AND (category IN (?,?,?) OR category IS NULL OR category='')",
        ARCHIVE_CATS)

    # 2) 清占位邮箱
    for r in ph:
        changed.append({"action": "clear_email", "id": r["id"], "email": r["email"]})
        cur.execute("UPDATE leads SET email='' WHERE id=?", (r["id"],))

    # 3) 去重：同 email 留最高分（并列留最小 id）
    dedup_archived = 0
    for email in real_dup:
        rows = cur.execute(
            "SELECT id, score FROM leads WHERE archived=0 AND email=? ORDER BY score DESC, id ASC",
            (email,)).fetchall()
        for keep in rows[1:]:
            cur.execute("UPDATE leads SET archived=1 WHERE id=?", (keep["id"],))
            changed.append({"action": "dedup_archive", "id": keep["id"], "email": email})
            dedup_archived += 1

    # 4) 低分无邮箱归档
    cur.execute("UPDATE leads SET archived=1 WHERE archived=0 AND score<45 AND (email='' OR email IS NULL)")

    conn.commit()

    json_path = BACKUP / f"leads_cleanup_{stamp}.json"
    json_path.write_text(json.dumps(changed, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"改动明细: {json_path} ({len(changed)} 行)")

    after = q1("SELECT COUNT(*) FROM leads WHERE archived=0")
    main = q1("SELECT COUNT(*) FROM leads WHERE archived=0 AND category='hotel_linen'")
    with_email = q1("SELECT COUNT(*) FROM leads WHERE archived=0 AND email!='' AND email IS NOT NULL")
    print(f"\n清洗后未归档: {after}（主线 hotel_linen {main}，带邮箱 {with_email}）")
    print(f"去重归档: {dedup_archived} 条")
    conn.close()


if __name__ == "__main__":
    main()
