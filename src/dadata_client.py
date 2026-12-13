"""
DaData API client for searching organizations and entrepreneurs by INN / OGRN.
Uses standard library urllib wrapped in asyncio.to_thread for maximum portability.
https://dadata.ru/api/find-party/
"""
import asyncio
import json
import logging
import urllib.request
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

STATUS_MAP = {
    "ACTIVE": "🟢 Действующая",
    "LIQUIDATING": "🟡 В процессе ликвидации",
    "LIQUIDATED": "🔴 Ликвидирована",
    "BANKRUPT": "🔴 Банкротство",
    "REORGANIZING": "🟠 В процессе реорганизации",
}


class DaDataClient:
    def __init__(self, api_key: str, base_url: str = "https://suggestions.dadata.ru/suggestions/api/4_1/rs"):
        self.api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")

    def _sync_find_by_id(self, query: str, count: int = 1) -> List[Dict[str, Any]]:
        clean_query = query.strip().replace(" ", "").replace("-", "")
        url = f"{self.base_url}/findById/party"
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Token {self.api_key}",
        }
        payload = json.dumps({"query": clean_query, "count": count}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data.get("suggestions", [])
        except Exception as e:
            logger.error(f"DaData request error for '{clean_query}': {e}")
            return []

    async def find_by_id(self, query: str, count: int = 1) -> List[Dict[str, Any]]:
        """Find party by INN or OGRN asynchronously."""
        if not self.api_key:
            logger.error("DaDataClient: missing API key")
            return []
        return await asyncio.to_thread(self._sync_find_by_id, query, count)

    async def find_first(self, query: str) -> Optional[Dict[str, Any]]:
        """Find first matching organization/entrepreneur by INN or OGRN."""
        suggestions = await self.find_by_id(query, count=1)
        if not suggestions:
            return None

        item = suggestions[0]
        data = item.get("data", {})
        state = data.get("state", {})
        management = data.get("management") or {}
        address_obj = data.get("address") or {}
        opf = data.get("opf") or {}
        names = data.get("name") or {}

        # Determine leader / CEO / entrepreneur
        person_name = management.get("name")
        person_post = management.get("post")
        if not person_name and data.get("type") == "INDIVIDUAL":
            fio = data.get("fio") or {}
            person_name = f"{fio.get('surname', '')} {fio.get('name', '')} {fio.get('patronymic', '')}".strip()
            person_post = "Индивидуальный предприниматель"

        status_code = state.get("status", "UNKNOWN")
        status_readable = STATUS_MAP.get(status_code, f"⚪ {status_code}")

        return {
            "value": item.get("value") or names.get("short_with_opf") or "Организация",
            "full_name": names.get("full_with_opf") or item.get("unrestricted_value") or item.get("value"),
            "inn": data.get("inn"),
            "kpp": data.get("kpp"),
            "ogrn": data.get("ogrn"),
            "type": data.get("type"),  # LEGAL / INDIVIDUAL
            "opf_short": opf.get("short"),
            "status_code": status_code,
            "status": status_readable,
            "leader_name": person_name,
            "leader_post": person_post,
            "address": address_obj.get("value") or address_obj.get("unrestricted_value"),
            "okved": data.get("okved"),
            "raw": item,
        }

    @staticmethod
    def format_telegram_card(party: Dict[str, Any]) -> str:
        """Format party dictionary into a rich Markdown string for Telegram."""
        title = party.get("value", "Организация")
        full_name = party.get("full_name")
        inn = party.get("inn") or "—"
        kpp = party.get("kpp")
        ogrn = party.get("ogrn") or "—"
        status = party.get("status", "—")
        leader = party.get("leader_name")
        post = party.get("leader_post")
        address = party.get("address") or "Не указан"
        okved = party.get("okved")

        lines = [
            f"🏢 **{title}**",
        ]
        if full_name and full_name != title:
            lines.append(f"_{full_name}_\n")
        else:
            lines.append("")

        inn_kpp = f"• **ИНН:** `{inn}`"
        if kpp:
            inn_kpp += f" | **КПП:** `{kpp}`"
        lines.append(inn_kpp)
        lines.append(f"• **ОГРН:** `{ogrn}`")
        lines.append(f"• **Статус:** {status}")

        if leader:
            post_str = f" ({post})" if post else ""
            lines.append(f"• **Руководитель:** {leader}{post_str}")

        lines.append(f"• **Юр. адрес:** {address}")

        if okved:
            lines.append(f"• **ОКВЭД:** `{okved}`")

        return "\n".join(lines)
