"""
Unit tests for YouGileClient stage resolution and MCP compatibility.
"""
import unittest
from src.yougile_client import YouGileClient, STAGES_MAP


class TestYouGileClient(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = YouGileClient(api_key="test_key")

    def test_resolve_stage_id(self):
        # Default fallback is the first stage in the example funnel
        self.assertEqual(self.client.resolve_stage_id(None), STAGES_MAP["новая заявка"])
        self.assertEqual(self.client.resolve_stage_id(""), STAGES_MAP["новая заявка"])

        # Aliases from funnel.example.json
        self.assertEqual(self.client.resolve_stage_id("Квалификация"), STAGES_MAP["квалификация"])
        self.assertEqual(self.client.resolve_stage_id("Консультация"), STAGES_MAP["консультация"])
        self.assertEqual(self.client.resolve_stage_id("Встреча"), STAGES_MAP["встреча"])
        self.assertEqual(self.client.resolve_stage_id("Успех"), STAGES_MAP["успех"])
        self.assertEqual(self.client.resolve_stage_id("Отказ"), STAGES_MAP["отказ"])

    async def test_list_tools(self):
        tools = await self.client.list_tools()
        names = [t["name"] for t in tools]
        self.assertIn("create_deal", names)
        self.assertIn("search_deals", names)
        self.assertIn("get_deal_details", names)
        self.assertIn("crm_list_funnels", names)
        self.assertIn("move_deal", names)

        # Check create_deal properties schema
        create_tool = next(t for t in tools if t["name"] == "create_deal")
        props = create_tool["inputSchema"]["properties"]
        self.assertIn("telegram", props)
        self.assertIn("position", props)
        self.assertIn("request", props)
        self.assertIn("email", props)

    def test_parse_task_card(self):
        task = {
            "id": "task-uuid-1",
            "title": "Иван Пример",
            "columnId": "11111111-1111-4111-8111-111111111103",
            "description": "📞 Телефон: 79000000000\n✈️ Телеграм: @client_name\n💼 Род деятельности: Пример отрасли\n🎯 Запрос: Пример запроса\n📝 Заметки: Пример заметки\n🤖 Создано через Telegram-бота",
            "deal": {"contactPersonIds": ["contact-uuid-1"]},
        }
        contact = {
            "id": "contact-uuid-1",
            "fields": {
                "phone": "+79000000000",
                "position": "Пример отрасли",
            },
        }
        card = self.client._parse_task_card(task, contact)
        self.assertEqual(card["title"], "Иван Пример")
        self.assertEqual(card["phone"], "+79000000000")
        self.assertEqual(card["telegram"], "@client_name")
        self.assertEqual(card["position"], "Пример отрасли")
        self.assertEqual(card["request"], "Пример запроса")
        self.assertEqual(card["notes"], "Пример заметки")
        self.assertTrue(card["has_crm_contact"])
        self.assertIn("Встреча", card["stage"])

    def test_parse_task_card_from_deal_custom_fields(self):
        task = {
            "id": "task-uuid-2",
            "title": "Иван Тестовый",
            "columnId": "11111111-1111-4111-8111-111111111101",
            "description": "Заметка без явного тега",
            "deal": {
                "contactPersonIds": ["contact-uuid-2"],
                "customFields": {"Telegram": "@ivan_custom_tg"},
            },
        }
        contact = {
            "id": "contact-uuid-2",
            "fields": {
                "phone": "+79991112233",
            },
        }
        card = self.client._parse_task_card(task, contact)
        self.assertEqual(card["telegram"], "@ivan_custom_tg")
        self.assertEqual(card["phone"], "+79991112233")


if __name__ == "__main__":
    unittest.main()
