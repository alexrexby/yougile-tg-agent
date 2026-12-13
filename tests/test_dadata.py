"""
Unit tests for DaData client and formatting.
"""
import unittest
from unittest.mock import AsyncMock, patch

from src.dadata_client import DaDataClient


class TestDaDataClient(unittest.TestCase):
    def setUp(self):
        self.client = DaDataClient("test_token_123")

    def test_format_telegram_card_legal(self):
        party = {
            "value": "ПАО СБЕРБАНК",
            "full_name": "ПУБЛИЧНОЕ АКЦИОНЕРНОЕ ОБЩЕСТВО \"СБЕРБАНК РОССИИ\"",
            "inn": "7707083893",
            "kpp": "773601001",
            "ogrn": "1027700132195",
            "status": "🟢 Действующая",
            "leader_name": "Греф Герман Оскарович",
            "leader_post": "ПРЕЗИДЕНТ",
            "address": "г Москва, ул Вавилова, д 19",
            "okved": "64.19",
        }
        card = DaDataClient.format_telegram_card(party)
        self.assertIn("ПАО СБЕРБАНК", card)
        self.assertIn("7707083893", card)
        self.assertIn("773601001", card)
        self.assertIn("Греф Герман Оскарович", card)
        self.assertIn("🟢 Действующая", card)
        self.assertIn("ул Вавилова", card)

    def test_format_telegram_card_individual(self):
        party = {
            "value": "ИП Иванов Иван Иванович",
            "full_name": "Индивидуальный предприниматель Иванов Иван Иванович",
            "inn": "771234567890",
            "kpp": None,
            "ogrn": "315774600000000",
            "status": "🟢 Действующая",
            "leader_name": "Иванов Иван Иванович",
            "leader_post": "Индивидуальный предприниматель",
            "address": "г Москва",
            "okved": "62.01",
        }
        card = DaDataClient.format_telegram_card(party)
        self.assertIn("ИП Иванов Иван Иванович", card)
        self.assertIn("771234567890", card)
        self.assertNotIn("КПП", card)  # ИП has no KPP


if __name__ == "__main__":
    unittest.main()
