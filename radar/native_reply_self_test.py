import json
import sqlite3
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API = "http://127.0.0.1:8778"
BACKUP = ROOT / "data" / "native_test_original_config.json"
HELD_BACKUP = ROOT / "data" / "native_test_held_queue.json"
EMAIL = "renxinhui2022@gmail.com"
ALLOWED = {"sender_name", "company_name", "website", "whatsapp", "test_recipient", "auto_send", "auto_followup", "reply_monitor", "local_ai_enabled", "ai_model", "ai_timeout_seconds", "daily_limit", "min_interval_minutes", "start_hour", "end_hour", "minimum_score", "weekdays_only"}


def request(path, payload=None):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(API + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def cleanup():
    with sqlite3.connect(ROOT / "data" / "mailer.db", timeout=20) as conn:
        for table in ["queue", "replies", "conversations", "suppression"]:
            conn.execute(f"DELETE FROM {table} WHERE lower(email)=?", (EMAIL,))


def prepare():
    original = request("/api/mail/state")["config"]
    BACKUP.write_text(json.dumps(original, ensure_ascii=False, indent=2), encoding="utf-8")
    patch = {"sender_name": "Radar Native Reply Test", "company_name": "Local Test Only", "test_recipient": EMAIL, "auto_send": True,
        "auto_followup": True, "reply_monitor": True, "local_ai_enabled": True, "daily_limit": 2,
        "min_interval_minutes": 5, "start_hour": 0, "end_hour": 24, "minimum_score": 0, "weekdays_only": False}
    try:
        cleanup()
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        with sqlite3.connect(ROOT / "data" / "mailer.db", timeout=20) as conn:
            held = [{"id": row[0], "status": row[1], "error": row[2]} for row in conn.execute(
                "SELECT id,status,error FROM queue WHERE lower(email)<>? AND status IN ('ready','sending')", (EMAIL,))]
            HELD_BACKUP.write_text(json.dumps(held, ensure_ascii=False), encoding="utf-8")
            conn.execute("UPDATE queue SET status='test_hold' WHERE lower(email)<>? AND status IN ('ready','sending')", (EMAIL,))
        result = request("/api/mail/settings", patch)
        with sqlite3.connect(ROOT / "data" / "mailer.db", timeout=20) as conn:
            conn.execute("""INSERT INTO queue(dedup_key,category,language,score,company,email,subject,body,website,phone,source_row,status,created_at,sent_at,error,kind)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", ("native-reply-self-test-" + run_id, "hotel_linen", "en", 99, "Gmail 原会话自测", EMAIL,
                "Gmail AI 原会话询价自测 " + run_id + "（非客户开发信）", "Please send your best price for hotel bedding.", "", "", 0, "ready", datetime.now().isoformat(timespec="seconds"), None, "", "initial"))
        print(json.dumps({"ok": True, "prepared": EMAIL, "auto_send": result["config"]["auto_send"], "daily_limit": 2, "test_recipient": result["config"].get("test_recipient"), "other_ready_frozen": len(held)}, ensure_ascii=False))
    except Exception:
        request("/api/mail/settings", {key: original[key] for key in ALLOWED if key in original})
        if HELD_BACKUP.exists():
            held = json.loads(HELD_BACKUP.read_text(encoding="utf-8"))
            with sqlite3.connect(ROOT / "data" / "mailer.db", timeout=20) as conn:
                for row in held:
                    conn.execute("UPDATE queue SET status=?,error=? WHERE id=?", (row["status"], row["error"], row["id"]))
            HELD_BACKUP.unlink()
        raise


def status():
    with sqlite3.connect(ROOT / "data" / "mailer.db", timeout=20) as conn:
        conn.row_factory = sqlite3.Row
        replies = [dict(r) for r in conn.execute("SELECT id,subject,thread_url,processed_at,ai_status,ai_confidence,length(full_text) full_length FROM replies WHERE lower(email)=? ORDER BY id", (EMAIL,))]
        followups = [dict(r) for r in conn.execute("SELECT id,status,kind,thread_url,sent_at,error,body FROM queue WHERE lower(email)=? ORDER BY id", (EMAIL,))]
        conversation = conn.execute("SELECT stage,reply_count,round_count,requirements FROM conversations WHERE lower(email)=?", (EMAIL,)).fetchone()
    state = request("/api/mail/state")
    print(json.dumps({"replies": replies, "queue": followups, "conversation": dict(conversation) if conversation else None,
        "auto_send": state["config"]["auto_send"], "sent_today": state["sent_today"]}, ensure_ascii=False, indent=2))


def restore():
    if BACKUP.exists():
        original = json.loads(BACKUP.read_text(encoding="utf-8"))
        request("/api/mail/settings", {key: original[key] for key in ALLOWED if key in original})
        BACKUP.unlink()
    if HELD_BACKUP.exists():
        held = json.loads(HELD_BACKUP.read_text(encoding="utf-8"))
        with sqlite3.connect(ROOT / "data" / "mailer.db", timeout=20) as conn:
            for row in held:
                conn.execute("UPDATE queue SET status=?,error=? WHERE id=?", (row["status"], row["error"], row["id"]))
        HELD_BACKUP.unlink()
        request("/api/mail/settings", {key: original[key] for key in ALLOWED if key in original})
    cleanup()
    state = request("/api/mail/state")
    print(json.dumps({"ok": True, "restored": True, "auto_send": state["config"]["auto_send"], "sender_name": state["config"]["sender_name"], "company_name": state["config"]["company_name"]}, ensure_ascii=False))


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    {"prepare": prepare, "status": status, "restore": restore}[action]()
