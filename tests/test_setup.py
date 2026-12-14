"""Checks that a fresh clone can see what is still missing."""
import unittest

from src.agent import AIAgent
from src.config import Config
from src.yougile_client import YouGileClient, build_funnel_payload


def _config(**overrides):
    values = dict(
        BOT_TOKEN="123:ABC",
        ADMIN_TG_ID=100000001,
        ADMIN_TOKEN="admin-token",
        BOT_USERNAME="example_bot",
        ADMIN_TG_IDS={100000001},
        TELEGRAM_API_ID=None,
        TELEGRAM_API_HASH=None,
        YOUGILE_ENDPOINT="",
        YOUGILE_AUTH_TOKEN="",
        YOUGILE_API_KEY="key",
        YOUGILE_API_URL="https://ru.yougile.com/api-v2",
        YOUGILE_PROJECT_ID="project",
        YOUGILE_BOARD_ID="board",
        DADATA_API_KEY="",
        GEMINI_API_KEY=None,
        GEMINI_MODEL="gemini-test",
        POLZA_API_KEY="polza",
        POLZA_BASE_URL="https://api.polza.ai/v1",
        LLM_MODEL="google/gemini-2.5-flash",
        HOST="127.0.0.1",
        PORT=8195,
        DB_PATH=":memory:",
        WEBAPP_BASE_URL="",
        CRM_PROJECT_NAME="CRM",
        FUNNEL_NAME="Воронка",
        FUNNEL_FILE="funnel.example.json",
        AGENT_BACKEND="tools",
    )
    values.update(overrides)
    return Config(**values)


class TestReadiness(unittest.TestCase):
    def test_ready_without_optional_integrations(self):
        report = _config().readiness_report(example_funnel=False)
        self.assertTrue(report["ready"])
        self.assertEqual(report["missing"], [])
        self.assertFalse(report["webapp"])
        self.assertFalse(report["dadata"])

    def test_example_funnel_and_empty_key_are_listed(self):
        report = _config(POLZA_API_KEY="", YOUGILE_API_KEY="").readiness_report(True)
        self.assertFalse(report["ready"])
        self.assertIn("POLZA_API_KEY", report["missing"])
        self.assertIn("YOUGILE_API_KEY", report["missing"])
        self.assertIn("funnel.json", report["missing"])


class TestFunnelExport(unittest.TestCase):
    def test_build_payload_strips_numeric_prefix(self):
        payload = build_funnel_payload(
            [
                {"id": "col-1", "title": "1. Новая заявка"},
                {"id": "", "title": "пусто"},
                {"id": "col-2", "title": "Отказ"},
            ],
            "Воронка",
        )
        self.assertEqual(len(payload["stages"]), 2)
        self.assertEqual(payload["stages"][0]["aliases"], ["новая заявка"])
        self.assertEqual(payload["stages"][1]["id"], "col-2")

    def test_example_client_refuses_to_create_a_deal(self):
        client = YouGileClient(api_key="test")
        self.assertTrue(client.uses_example_funnel())


class TestAgentBackend(unittest.IsolatedAsyncioTestCase):
    async def test_example_funnel_does_not_create_a_deal(self):
        client = YouGileClient(api_key="test")
        result = await client.create_deal(name="Иван Пример")
        self.assertFalse(result["success"])
        self.assertIn("export_funnel.py", result["error"])

    async def test_missing_model_key_does_not_pretend_success(self):
        agent = AIAgent(_config(POLZA_API_KEY=""), mcp_client=object())
        text = await agent.process_user_query({"role": "owner", "full_name": "Тест"}, "заведи сделку")
        self.assertIn("POLZA_API_KEY", text)
        self.assertNotIn("Запрос принят", text)


if __name__ == "__main__":
    unittest.main()
