"""
Unit tests for Userbot broadcast engine, contact extraction, and database tables.
"""
import os
import tempfile
import unittest

from src import db
from src.broadcast import extract_contact_info, normalize_phone


class TestBroadcastEngine(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_admin.db")
        db.init_db(self.db_path, admin_tg_id=100000001)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_normalize_phone(self):
        self.assertEqual(normalize_phone("+7 (999) 888-77-66"), "+79998887766")
        self.assertEqual(normalize_phone("8 (916) 123-45-67"), "+79161234567")
        self.assertEqual(normalize_phone("9998887766"), "+79998887766")
        self.assertEqual(normalize_phone("+79991234567"), "+79991234567")
        self.assertIsNone(normalize_phone("12345"))
        self.assertIsNone(normalize_phone("не телефон"))

    def test_extract_contact_info_full(self):
        title = "Мария (+79000000000) @client_name"
        desc = "Первичная встреча в кафе"
        info = extract_contact_info(title, desc)

        self.assertEqual(info["name"], "Мария")
        self.assertEqual(info["phone"], "+79000000000")
        self.assertEqual(info["username"], "@client_name")
        self.assertEqual(info["target"], "@client_name")
        self.assertEqual(info["target_type"], "username")

    def test_extract_contact_info_phone_only(self):
        title = "Алексей Смирнов: 8 (926) 555-44-33"
        info = extract_contact_info(title)

        self.assertEqual(info["name"], "Алексей Смирнов")
        self.assertEqual(info["phone"], "+79265554433")
        self.assertIsNone(info["username"])
        self.assertEqual(info["target"], "+79265554433")
        self.assertEqual(info["target_type"], "phone")

    def test_extract_contact_info_from_description(self):
        title = "Компания Ромашка"
        desc = "📞 Телефон: +79169998811\nTelegram: t.me/romashka_director"
        info = extract_contact_info(title, desc)

        self.assertEqual(info["name"], "Компания Ромашка")
        self.assertEqual(info["phone"], "+79169998811")
        self.assertEqual(info["username"], "@romashka_director")
        self.assertEqual(info["target"], "@romashka_director")
        self.assertEqual(info["target_type"], "username")

    def test_userbot_settings_db(self):
        db.set_userbot_setting(self.db_path, "telegram_api_id", "1234567")
        db.set_userbot_setting(self.db_path, "telegram_api_hash", "abcdef123456")

        settings = db.get_userbot_settings(self.db_path)
        self.assertEqual(settings.get("telegram_api_id"), "1234567")
        self.assertEqual(settings.get("telegram_api_hash"), "abcdef123456")

        # Clear setting
        db.set_userbot_setting(self.db_path, "telegram_api_id", None)
        settings_after = db.get_userbot_settings(self.db_path)
        self.assertNotIn("telegram_api_id", settings_after)

    def test_userbot_sessions_lifecycle(self):
        saved = db.save_userbot_session(
            self.db_path,
            telegram_id=100000001,
            phone="+79991234567",
            session_string="1BVtsOH...dummy_session",
            first_name="Алексей",
            username="avkuchin",
        )
        self.assertEqual(saved["telegram_id"], 100000001)
        self.assertEqual(saved["phone"], "+79991234567")
        self.assertEqual(saved["username"], "avkuchin")

        # Get active session
        session = db.get_userbot_session(self.db_path)
        self.assertIsNotNone(session)
        self.assertEqual(session["first_name"], "Алексей")

        # Delete session
        deleted = db.delete_userbot_session(self.db_path, telegram_id=100000001)
        self.assertTrue(deleted)
        self.assertIsNone(db.get_userbot_session(self.db_path))

    def test_broadcast_campaign_lifecycle(self):
        camp = db.create_broadcast_campaign(
            self.db_path,
            campaign_id="test-camp-1",
            title="Тестовая рассылка",
            stage_id="stage-123",
            stage_name="1. Первое касание",
            message_template="Привет, {name}!",
            total_count=5,
            created_by=100000001,
        )
        self.assertEqual(camp["id"], "test-camp-1")
        self.assertEqual(camp["status"], "pending")

        # Log entries
        db.log_broadcast_entry(
            self.db_path,
            campaign_id="test-camp-1",
            recipient_target="@client_name",
            recipient_name="Мария",
            status="sent",
        )
        db.log_broadcast_entry(
            self.db_path,
            campaign_id="test-camp-1",
            recipient_target="+79990001122",
            recipient_name="Михаил",
            status="failed",
            error_text="User not found",
        )

        # Update progress
        db.update_broadcast_campaign_progress(
            self.db_path,
            campaign_id="test-camp-1",
            sent_count=1,
            failed_count=1,
            skipped_count=0,
            status="completed",
            completed=True,
        )

        updated = db.get_broadcast_campaign(self.db_path, "test-camp-1")
        self.assertEqual(updated["status"], "completed")
        self.assertEqual(updated["sent_count"], 1)
        self.assertEqual(updated["failed_count"], 1)

        logs = db.get_broadcast_campaign_logs(self.db_path, "test-camp-1")
        self.assertEqual(len(logs), 2)
        self.assertEqual(logs[0]["status"], "sent")
        self.assertEqual(logs[1]["status"], "failed")


if __name__ == "__main__":
    unittest.main()
