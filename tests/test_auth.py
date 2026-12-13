"""
Unit tests for Admin Authentication (Telegram WebApp & Token fallback).
"""
import unittest
from unittest.mock import MagicMock
try:
    from fastapi import HTTPException
    from src.web.api import verify_admin_request
    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False

from src.config import Config


@unittest.skipUnless(HAS_FASTAPI, "fastapi not installed in current python environment")
class TestAdminAuth(unittest.TestCase):
    def setUp(self):
        self.config = Config(
            BOT_TOKEN="123456:ABC-DEF",
            ADMIN_TG_ID=100000001,
            ADMIN_TOKEN="test_secret_admin_token_123",
            BOT_USERNAME="example_bot",
            ADMIN_TG_IDS={100000001, 100000002},
            TELEGRAM_API_ID=None,
            TELEGRAM_API_HASH=None,
            YOUGILE_ENDPOINT="https://test.yougile.com",
            YOUGILE_AUTH_TOKEN="Bearer test",
            YOUGILE_API_KEY="test_api_key",
            YOUGILE_API_URL="https://ru.yougile.com/api-v2",
            YOUGILE_PROJECT_ID="project-id",
            YOUGILE_BOARD_ID="board-id",
            DADATA_API_KEY="test_dadata_key",
            GEMINI_API_KEY=None,
            GEMINI_MODEL="gemini-3.8-flash-high",
            POLZA_API_KEY=None,
            POLZA_BASE_URL="https://api.polza.ai/v1",
            LLM_MODEL="claude-3-7-sonnet",
            HOST="0.0.0.0",
            PORT=8195,
            DB_PATH=":memory:",
            WEBAPP_BASE_URL="https://test.domain",
            CRM_PROJECT_NAME="CRM",
            FUNNEL_NAME="Воронка",
            FUNNEL_FILE="funnel.example.json",
        )

    def test_token_in_x_admin_token_header(self):
        res = verify_admin_request(
            self.config,
            x_telegram_init_data=None,
            x_admin_token="test_secret_admin_token_123",
            authorization=None,
        )
        self.assertEqual(res["id"], 100000001)
        self.assertEqual(res["role"], "owner")

    def test_token_in_bearer_authorization_header(self):
        res = verify_admin_request(
            self.config,
            x_telegram_init_data=None,
            x_admin_token=None,
            authorization="Bearer test_secret_admin_token_123",
        )
        self.assertEqual(res["id"], 100000001)

    def test_invalid_token_raises_401(self):
        with self.assertRaises(HTTPException) as ctx:
            verify_admin_request(
                self.config,
                x_telegram_init_data=None,
                x_admin_token="wrong_token",
                authorization=None,
            )
        self.assertEqual(ctx.exception.status_code, 401)

    def test_empty_headers_raises_401(self):
        with self.assertRaises(HTTPException) as ctx:
            verify_admin_request(
                self.config,
                x_telegram_init_data=None,
                x_admin_token=None,
                authorization=None,
            )
        self.assertEqual(ctx.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main()
