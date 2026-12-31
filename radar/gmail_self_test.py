import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "mailer.db"
CONFIG = ROOT / "mail_config.json"
KEY = "SELF_TEST_20261210_01"

if len(sys.argv) < 2 or sys.argv[1] not in {"setup", "cleanup"}:
    raise SystemExit("usage: python gmail_self_test.py setup EMAIL | cleanup")

if sys.argv[1] == "setup":
    email = sys.argv[2].strip()
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    backup = ROOT / "data" / "self_test_config_backup.json"
    backup.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    config.update({
        "sender_name": "采购雷达自动发送测试",
        "company_name": "本机自测（非客户开发信）",
        "website": "", "whatsapp": "",
        "auto_send": True, "daily_limit": 1, "min_interval_minutes": 5,
        "start_hour": 0, "end_hour": 24, "weekdays_only": False,
    })
    CONFIG.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    with sqlite3.connect(DB) as conn:
        conn.execute("DELETE FROM queue WHERE dedup_key=?", (KEY,))
        conn.execute("""INSERT INTO queue(dedup_key,category,language,score,company,email,subject,body,website,phone,source_row,status,created_at,error)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            KEY, "system_test", "zh", 999, "本机自测", email,
            "采购雷达 Gmail 自动发送自测（非开发信）",
            "这是一封从本机 Gmail 自动发送程序发给您自己的测试邮件。\n\n没有向任何客户发送开发信。\n\n验证内容：Chrome 登录态、收件人、主题、正文、发送回执和每日限额。",
            "", "", 0, "ready", datetime.now().isoformat(timespec="seconds"), "自测邮件，不是客户线索。"
        ))
    print("SELF_TEST_READY")
else:
    backup = ROOT / "data" / "self_test_config_backup.json"
    if backup.exists():
        config = json.loads(backup.read_text(encoding="utf-8"))
        backup.unlink()
    else:
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        config.update({
            "sender_name": "", "company_name": "", "website": "", "whatsapp": "",
            "auto_send": False, "daily_limit": 10, "min_interval_minutes": 8,
            "start_hour": 9, "end_hour": 18, "weekdays_only": True,
        })
    CONFIG.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    with sqlite3.connect(DB) as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM queue WHERE dedup_key=?", (KEY,))]
        if ids:
            conn.execute(f"DELETE FROM logs WHERE queue_id IN ({','.join('?' * len(ids))})", ids)
        conn.execute("DELETE FROM queue WHERE dedup_key=?", (KEY,))
    print("SELF_TEST_CLEANED")
