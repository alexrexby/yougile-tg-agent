"""
Unit tests for Telegram Markdown formatting and normalization.
"""
import unittest
from src.bot.formatting import normalize_telegram_markdown


class TestFormatting(unittest.TestCase):
    def test_replaces_headers(self):
        src = "## 📋 Карточка клиента: Иван Пример\n\nТекущий этап: 🤝 Встреча"
        res = normalize_telegram_markdown(src)
        self.assertNotIn("##", res)
        self.assertIn("*📋 Карточка клиента: Иван Пример*", res)

    def test_protects_usernames_with_underscores(self):
        src = "• 💬 Telegram: @client_name"
        res = normalize_telegram_markdown(src)
        self.assertIn("`@client_name`", res)

    def test_does_not_double_wrap_already_in_backticks(self):
        src = "• 💬 Telegram: `@client_name`"
        res = normalize_telegram_markdown(src)
        self.assertEqual(res.count("`"), 2)
        self.assertIn("`@client_name`", res)

    def test_username_without_underscores_kept_or_wrapped(self):
        src = "• 💬 Telegram: @clientname"
        res = normalize_telegram_markdown(src)
        # Without underscore it does not break Telegram italics, but is preserved
        self.assertIn("@clientname", res)

    def test_full_sample_message(self):
        sample = (
            "## 📋 Карточка клиента: Иван Пример\n\n"
            "Текущий этап: 🤝 Встреча\n\n"
            "Контактные данные:\n"
            "• 📞 Телефон: +7 900 000-00-00\n"
            "• 💬 Telegram: @client_name\n\n"
            "Бизнес-профиль:\n"
            "• 🏢 Род деятельности: Пример отрасли\n"
            "• 🎯 Запрос клиента: Пример запроса\n\n"
            "ID сделки в YouGile: 00000000-0000-4000-8000-000000000000"
        )
        res = normalize_telegram_markdown(sample)
        self.assertNotIn("##", res)
        self.assertIn("*📋 Карточка клиента: Иван Пример*", res)
        self.assertIn("`@client_name`", res)


if __name__ == "__main__":
    unittest.main()
