import json
import sqlite3
import unittest
from unittest.mock import patch

from reply_automation import complete_reply_read, ingest_replies, init_reply_tables, next_reply_to_read


class ReplyAutomationTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE queue(
            id INTEGER PRIMARY KEY AUTOINCREMENT, dedup_key TEXT UNIQUE NOT NULL,
            category TEXT NOT NULL, language TEXT NOT NULL, score INTEGER DEFAULT 0,
            company TEXT, email TEXT NOT NULL, subject TEXT, body TEXT, website TEXT,
            phone TEXT, source_row INTEGER, status TEXT DEFAULT 'ready', attempts INTEGER DEFAULT 0,
            created_at TEXT, claimed_at TEXT, sent_at TEXT, error TEXT DEFAULT ''
        );
        CREATE TABLE suppression(email TEXT PRIMARY KEY,reason TEXT,created_at TEXT);
        """)
        init_reply_tables(self.conn)
        self.config = {"sender_name": "Test Sender", "company_name": "Test Company", "auto_followup": True, "local_ai_enabled": False}

    def add_initial(self, email, category="hotel_linen"):
        self.conn.execute("""INSERT INTO queue(dedup_key,category,language,score,company,email,subject,body,website,phone,status,sent_at,kind)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", (email + category, category, "en", 90, "Buyer", email,
            "Wholesale supply", "Initial", "", "", "sent", "2026-12-10T09:00:00", "initial"))

    def ingest(self, email, snippet, suffix=""):
        return ingest_replies(self.conn, [{"email": email, "subject": "Re: Wholesale supply", "snippet": snippet,
            "thread_id": "thread-" + email, "thread_url": "", "received_at": suffix}], self.config)

    def mark_last_followup_sent(self, email):
        row = self.conn.execute("SELECT id FROM queue WHERE email=? AND kind='followup' ORDER BY id DESC LIMIT 1", (email,)).fetchone()
        self.conn.execute("UPDATE queue SET status='sent',sent_at='2026-12-10T10:00:00' WHERE id=?", (row["id"],))

    def test_unlimited_rounds_until_pi(self):
        email = "buyer@example.com"
        self.add_initial(email)
        self.ingest(email, "Please send your best offer.")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()[0], 1)
        body = self.conn.execute("SELECT body FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()[0]
        self.assertIn("Exact item sizes", body)
        self.mark_last_followup_sent(email)
        self.ingest(email, "We need 1000 sets, king size 200x200 cm, 100% cotton.")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()[0], 2)
        body = self.conn.execute("SELECT body FROM queue WHERE email=? AND kind='followup' ORDER BY id DESC LIMIT 1", (email,)).fetchone()[0]
        self.assertIn("Delivery country and city", body)
        self.assertNotIn("Exact item sizes", body)
        self.mark_last_followup_sent(email)
        self.ingest(email, "Delivery to Hamburg, Germany. Please prepare the offer.")
        conversation = self.conn.execute("SELECT * FROM conversations WHERE email=?", (email,)).fetchone()
        self.assertEqual(conversation["stage"], "pi_pending")
        self.assertEqual(conversation["round_count"], 2)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()[0], 2)
        self.ingest(email, "One more message after PI should not trigger mail.")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()[0], 2)

    def test_unsubscribe_stops_everything(self):
        email = "stop@example.com"
        self.add_initial(email)
        self.ingest(email, "Not interested. Please unsubscribe me.")
        self.assertEqual(self.conn.execute("SELECT stage FROM conversations WHERE email=?", (email,)).fetchone()[0], "unsubscribed")
        self.assertTrue(self.conn.execute("SELECT 1 FROM suppression WHERE email=?", (email,)).fetchone())
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()[0], 0)

    def test_contract_question_goes_to_human(self):
        email = "terms@example.com"
        self.add_initial(email)
        self.ingest(email, "Do you accept letter of credit and what is your warranty?")
        self.assertEqual(self.conn.execute("SELECT stage FROM conversations WHERE email=?", (email,)).fetchone()[0], "needs_human")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()[0], 0)

    def test_full_body_read_and_boiler_requirements(self):
        email = "boiler@example.com"
        self.add_initial(email, "industrial_boiler")
        ingest_replies(self.conn, [{"email": email, "subject": "Re: Wholesale supply", "snippet": "Interested",
            "thread_id": "full-1", "thread_url": "https://mail.google.com/mail/u/0/#inbox/full-1"}], self.config)
        item = next_reply_to_read(self.conn)
        self.assertEqual(item["email"], email)
        complete_reply_read(self.conn, item["id"], "We need a 2000 kg/h natural gas boiler at 10 bar, delivery to Almaty, Kazakhstan.", "", self.config)
        self.assertEqual(self.conn.execute("SELECT stage FROM conversations WHERE email=?", (email,)).fetchone()[0], "pi_pending")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()[0], 0)

    def test_unrelated_old_thread_is_ignored(self):
        email = "old@example.com"
        self.add_initial(email)
        result = ingest_replies(self.conn, [{"email": email, "subject": "An unrelated old conversation", "snippet": "Please quote",
            "thread_id": "old-thread", "thread_url": ""}], self.config)
        self.assertEqual(result["inserted"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM replies WHERE email=?", (email,)).fetchone()[0], 0)

    def test_duplicate_reply_is_idempotent(self):
        email = "duplicate@example.com"
        self.add_initial(email)
        record = {"email": email, "subject": "Re: Wholesale supply", "snippet": "unread, Please quote", "thread_id": "same", "thread_url": ""}
        ingest_replies(self.conn, [record], self.config)
        read_record = dict(record)
        read_record["snippet"] = "Please quote"
        ingest_replies(self.conn, [read_record], self.config)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM replies WHERE email=?", (email,)).fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()[0], 1)
    def test_original_thread_is_attached_to_followup(self):
        email = "thread@example.com"
        self.add_initial(email)
        ingest_replies(self.conn, [{"email": email, "subject": "Re: Wholesale supply", "snippet": "Please quote",
            "thread_id": "native-1", "thread_url": "https://mail.google.com/mail/u/0/#inbox/native-1"}], self.config)
        item = next_reply_to_read(self.conn)
        complete_reply_read(self.conn, item["id"], "Please send your quotation.", "", self.config)
        followup = self.conn.execute("SELECT thread_url FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()
        self.assertEqual(followup["thread_url"], "https://mail.google.com/mail/u/0/#inbox/native-1")

    def test_mailer_daemon_is_mapped_to_failed_recipient(self):
        email = "bounce@example.com"
        self.add_initial(email)
        ingest_replies(self.conn, [{"email": "mailer-daemon@googlemail.com", "subject": "Delivery Status Notification (Failure)",
            "snippet": "Delivery failed to bounce@example.com", "thread_id": "bounce-1", "thread_url": ""}], self.config)
        self.assertEqual(self.conn.execute("SELECT stage FROM conversations WHERE email=?", (email,)).fetchone()[0], "bounced")
        self.assertTrue(self.conn.execute("SELECT 1 FROM suppression WHERE email=?", (email,)).fetchone())

    @patch("reply_automation.analyze_email")
    def test_ai_questions_are_used_after_validation(self, mock_ai):
        email = "ai@example.com"
        self.add_initial(email)
        self.config["local_ai_enabled"] = True
        mock_ai.return_value = {"classification": "reply", "confidence": 0.93, "reason": "clear request", "model": "test-model",
            "requirements": {key: False for key in ["quantity", "size", "material", "film_type", "roll_size", "capacity", "fuel", "pressure", "destination", "timeline"]},
            "opening": "Thank you for your detailed request.", "questions": {"size": "What sizes do you need?", "material": "Which fabric do you prefer?", "quantity": "How many sets?", "destination": "Where should we deliver?"}}
        self.ingest(email, "Please send me an offer.")
        row = self.conn.execute("SELECT body FROM queue WHERE email=? AND kind='followup'", (email,)).fetchone()
        self.assertIn("Thank you for your detailed request.", row["body"])
        self.assertIn("How many sets?", row["body"])
        self.assertEqual(self.conn.execute("SELECT ai_status FROM replies WHERE email=?", (email,)).fetchone()[0], "success")

    @patch("reply_automation.analyze_email", side_effect=RuntimeError("model offline"))
    def test_ai_failure_falls_back_without_stopping(self, mock_ai):
        email = "fallback@example.com"
        self.add_initial(email)
        self.config["local_ai_enabled"] = True
        self.ingest(email, "Please send your offer.")
        self.assertTrue(self.conn.execute("SELECT 1 FROM queue WHERE email=? AND kind='followup' AND status='ready'", (email,)).fetchone())
        self.assertEqual(self.conn.execute("SELECT ai_status FROM replies WHERE email=?", (email,)).fetchone()[0], "fallback")


if __name__ == "__main__":
    unittest.main(verbosity=2)
