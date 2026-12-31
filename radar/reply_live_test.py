import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "mailer.db"
EMAIL = "renxinhui2022@gmail.com"


def connect():
    conn = sqlite3.connect(DB, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def cleanup(conn):
    conn.execute("DELETE FROM queue WHERE lower(email)=?", (EMAIL,))
    conn.execute("DELETE FROM replies WHERE lower(email)=?", (EMAIL,))
    conn.execute("DELETE FROM conversations WHERE lower(email)=?", (EMAIL,))
    conn.execute("DELETE FROM suppression WHERE lower(email)=?", (EMAIL,))


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    with connect() as conn:
        if action == "cleanup":
            cleanup(conn)
            print(json.dumps({"ok": True, "cleanup": True}))
            return
        if action == "prepare":
            cleanup(conn)
            conn.execute("""INSERT INTO queue(dedup_key,category,language,score,company,email,subject,body,website,phone,source_row,status,created_at,sent_at,error,kind)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", ("live-reply-self-test", "hotel_linen", "en", 99, "Gmail 自测", EMAIL,
                "采购雷达 Gmail 自动发送自测（非开发信）", "仅用于回信监控联调", "", "", 0, "sent", datetime.now().isoformat(timespec="seconds"), datetime.now().isoformat(timespec="seconds"), "", "initial"))
            print(json.dumps({"ok": True, "prepared": EMAIL, "auto_send_remains_disabled": True}, ensure_ascii=False))
            return
        replies = [dict(r) for r in conn.execute("SELECT id,email,subject,thread_url,read_attempts,processed_at,read_error,length(full_text) full_length,classification FROM replies WHERE lower(email)=? ORDER BY id", (EMAIL,))]
        followups = [dict(r) for r in conn.execute("SELECT id,status,subject,error FROM queue WHERE lower(email)=? AND kind='followup'", (EMAIL,))]
        conversation = conn.execute("SELECT stage,reply_count,round_count,requirements FROM conversations WHERE lower(email)=?", (EMAIL,)).fetchone()
        print(json.dumps({"replies": replies, "followups": followups, "conversation": dict(conversation) if conversation else None}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
