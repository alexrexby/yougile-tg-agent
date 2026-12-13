"""
Unit tests for database and user management.
"""
import os
import tempfile
import unittest

from src import db


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_admin.db")
        self.admin_id = 999999
        db.init_db(self.db_path, self.admin_id)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_owner_seeded(self):
        user = db.get_user(self.db_path, self.admin_id)
        self.assertIsNotNone(user)
        self.assertEqual(user["role"], "owner")
        self.assertEqual(user["is_active"], 1)

    def test_add_and_update_user(self):
        new_id = 12345
        db.add_or_update_user(
            self.db_path,
            telegram_id=new_id,
            full_name="Иван Тестовый",
            username="ivan_test",
            role="manager",
        )
        user = db.get_user(self.db_path, new_id)
        self.assertIsNotNone(user)
        self.assertEqual(user["full_name"], "Иван Тестовый")
        self.assertEqual(user["role"], "manager")

        # Update role
        db.update_user_role(self.db_path, new_id, "intern")
        updated = db.get_user(self.db_path, new_id)
        self.assertEqual(updated["role"], "intern")

        # Toggle status
        db.set_user_status(self.db_path, new_id, False)
        deactivated = db.get_user(self.db_path, new_id)
        self.assertEqual(deactivated["is_active"], 0)

    def test_invites(self):
        token = db.create_invite(self.db_path, role="manager", created_by=self.admin_id)
        self.assertTrue(len(token) > 10)

        # Consume invite
        new_tg_id = 777777
        user = db.consume_invite(
            self.db_path,
            token=token,
            telegram_id=new_tg_id,
            full_name="Мария Новая",
            username="maria",
        )
        self.assertIsNotNone(user)
        self.assertEqual(user["role"], "manager")

        # Attempt to consume again should fail
        fail = db.consume_invite(
            self.db_path,
            token=token,
            telegram_id=888888,
            full_name="Второй Пользователь",
        )
        self.assertIsNone(fail)

    def test_audit_log(self):
        db.log_audit(
            self.db_path,
            telegram_id=self.admin_id,
            action="test_action",
            payload="test_payload",
        )
        logs = db.get_audit_logs(self.db_path, limit=10)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["action"], "test_action")


if __name__ == "__main__":
    unittest.main()
