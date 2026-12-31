import tempfile
import unittest
from pathlib import Path

import mailer


SELF = "renxinhui2022@gmail.com"
CUSTOMER = "customer@example.com"


class MailerIsolationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        mailer.DB_PATH = root / "mailer.db"
        mailer.CONFIG_PATH = root / "config.json"
        mailer.OUT = root
        mailer.init_db()
        mailer.save_config({"sender_name": "Test Sender", "company_name": "Test Company", "auto_send": True,
            "test_recipient": SELF, "daily_limit": 10, "min_interval_minutes": 5, "start_hour": 0,
            "end_hour": 24, "weekdays_only": False, "minimum_score": 0})

    def tearDown(self):
        self.tmp.cleanup()

    def insert_ready(self, email, score=90):
        with mailer.db() as conn:
            conn.execute("""INSERT INTO queue(dedup_key,category,language,score,company,email,subject,body,status,created_at,kind,thread_url)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", ("key-" + email, "hotel_linen", "en", score, email, email,
                "Test", "Test body", "ready", mailer.now(), "initial", ""))

    def test_only_test_recipient_can_be_claimed(self):
        self.insert_ready(CUSTOMER, 100)
        self.insert_ready(SELF, 1)
        result = mailer.next_message()
        self.assertTrue(result["send"])
        self.assertEqual(result["item"]["to"], SELF)

    def test_no_test_message_never_falls_through_to_customer(self):
        self.insert_ready(CUSTOMER, 100)
        result = mailer.next_message()
        self.assertFalse(result["send"])
        self.assertEqual(result["reason"], "empty")
        with mailer.db() as conn:
            status = conn.execute("SELECT status FROM queue WHERE email=?", (CUSTOMER,)).fetchone()[0]
        self.assertEqual(status, "ready")


if __name__ == "__main__":
    unittest.main()
