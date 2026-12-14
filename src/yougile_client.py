"""
YouGile REST API v2 Client.
Direct 24/7 cloud integration with YouGile without requiring open browser tabs or local relays.
Uses standard library urllib in asyncio thread pool for zero external dependency lock-in.
"""
import asyncio
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

DEFAULT_API_BASE = "https://ru.yougile.com/api-v2"
EXAMPLE_STAGE_PREFIX = "11111111-1111-4111-8111-"
DEFAULT_PROJECT_ID = ""
DEFAULT_BOARD_ID = ""
EXAMPLE_FUNNEL_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "funnel.example.json"
)


def build_funnel_payload(columns: List[Dict[str, Any]], funnel_name: str) -> Dict[str, Any]:
    """Turn YouGile columns into the funnel.json document this service reads."""
    stages = []
    for col in columns:
        stage_id = str(col.get("id") or "").strip()
        title = str(col.get("title") or "").strip()
        if not stage_id or not title:
            continue
        plain = title
        head, _, tail = plain.partition(" ")
        if tail and head.rstrip(".)").isdigit():
            plain = tail.strip()
        alias = plain.lower()
        stages.append({
            "id": stage_id,
            "title": title,
            "aliases": [alias] if alias else [],
        })
    return {"funnel_name": funnel_name or "Воронка", "stages": stages}


def load_funnel(path: str) -> Dict[str, Any]:
    """Load column ids, titles and aliases from a funnel JSON file."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    stages = data.get("stages") or []
    if not stages:
        raise ValueError(f"Funnel file has no stages: {path}")
    stages_map: Dict[str, str] = {}
    names_by_id: Dict[str, str] = {}
    for stage in stages:
        stage_id = str(stage["id"])
        title = str(stage.get("title") or stage_id)
        names_by_id[stage_id] = title
        stages_map[title.lower()] = stage_id
        for alias in stage.get("aliases") or []:
            stages_map[str(alias).lower()] = stage_id
    return {
        "funnel_name": data.get("funnel_name") or "Воронка",
        "stages_map": stages_map,
        "names_by_id": names_by_id,
        "default_stage_id": str(stages[0]["id"]),
        "default_stage_title": str(stages[0].get("title") or stages[0]["id"]),
    }


_EXAMPLE_FUNNEL = load_funnel(EXAMPLE_FUNNEL_PATH)
STAGES_MAP = _EXAMPLE_FUNNEL["stages_map"]
STAGE_NAMES_BY_ID = _EXAMPLE_FUNNEL["names_by_id"]


class YouGileClient:
    """Direct YouGile REST API v2 client with MCP compatibility layer."""

    def __init__(
        self,
        api_key: str,
        base_url: str = DEFAULT_API_BASE,
        project_id: str = DEFAULT_PROJECT_ID,
        board_id: str = DEFAULT_BOARD_ID,
        funnel_file: Optional[str] = None,
        funnel_name: Optional[str] = None,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.project_id = project_id
        self.board_id = board_id
        funnel = _EXAMPLE_FUNNEL
        if funnel_file and os.path.isfile(funnel_file):
            funnel = load_funnel(funnel_file)
        self.stages_map = funnel["stages_map"]
        self.stage_names = funnel["names_by_id"]
        self.default_stage_id = funnel["default_stage_id"]
        self.default_stage_title = funnel["default_stage_title"]
        self.funnel_name = funnel_name or funnel["funnel_name"]

    def uses_example_funnel(self) -> bool:
        """True when column ids are still the placeholders from funnel.example.json."""
        ids = list(self.stage_names) or [self.default_stage_id]
        return any(str(stage_id).startswith(EXAMPLE_STAGE_PREFIX) for stage_id in ids)

    def _sync_request(
        self, method: str, path: str, payload: Optional[Dict[str, Any]] = None, params: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        if params:
            query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
            if query:
                url = f"{url}?{query}"

        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method=method,
        )

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read().decode("utf-8")
                return json.loads(body) if body.strip() else {}
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8")
            logger.error(f"YouGile REST error {e.code} on {path}: {err_body}")
            try:
                err_data = json.loads(err_body)
                return {"error": err_data.get("message", f"HTTP {e.code}: {e.reason}")}
            except Exception:
                return {"error": f"HTTP {e.code}: {e.reason}"}
        except Exception as e:
            logger.error(f"YouGile request failed on {path}: {e}")
            return {"error": str(e)}

    async def _request(
        self, method: str, path: str, payload: Optional[Dict[str, Any]] = None, params: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        return await asyncio.to_thread(self._sync_request, method, path, payload, params)

    # -------------------------------------------------------------
    # REST API Core Methods
    # -------------------------------------------------------------
    async def get_projects(self) -> List[Dict[str, Any]]:
        res = await self._request("GET", "/projects")
        return res.get("content", [])

    async def get_boards(self, project_id: Optional[str] = None) -> List[Dict[str, Any]]:
        pid = project_id or self.project_id
        res = await self._request("GET", "/boards", params={"projectId": pid})
        return res.get("content", [])

    async def get_columns(self, board_id: Optional[str] = None) -> List[Dict[str, Any]]:
        bid = board_id or self.board_id
        res = await self._request("GET", "/columns", params={"boardId": bid})
        return res.get("content", [])

    async def get_tasks(self, column_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        res = await self._request("GET", "/tasks", params={"columnId": column_id, "limit": limit})
        return res.get("content", [])

    async def create_task(
        self,
        title: str,
        column_id: str,
        description: Optional[str] = None,
        deal: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "title": title,
            "columnId": column_id,
        }
        if description:
            payload["description"] = description
        if deal:
            payload["deal"] = deal
        return await self._request("POST", "/tasks", payload=payload)

    async def update_task(
        self,
        task_id: str,
        column_id: Optional[str] = None,
        title: Optional[str] = None,
        description: Optional[str] = None,
        deal: Optional[Dict[str, Any]] = None,
        archived: Optional[bool] = None,
        deleted: Optional[bool] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {}
        if column_id:
            payload["columnId"] = column_id
        if title:
            payload["title"] = title
        if description:
            payload["description"] = description
        if deal:
            payload["deal"] = deal
        if archived is not None:
            payload["archived"] = archived
        if deleted is not None:
            payload["deleted"] = deleted
        return await self._request("PUT", f"/tasks/{task_id}", payload=payload)

    # -------------------------------------------------------------
    # High-level CRM & Contact Helpers
    # -------------------------------------------------------------
    def resolve_stage_id(self, stage_name: Optional[str]) -> str:
        """Resolve stage name, alias or UUID to column UUID. Defaults to the first stage."""
        if not stage_name:
            return self.default_stage_id
        clean = stage_name.lower().strip()
        if clean in self.stage_names:
            return clean
        for k, v in self.stages_map.items():
            if k in clean or clean in k:
                return v
        return self.default_stage_id

    async def create_contact_person(
        self,
        name: str,
        phone: Optional[str] = None,
        email: Optional[str] = None,
        position: Optional[str] = None,
        telegram: Optional[str] = None,
        address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a contact person in YouGile CRM directory."""
        fields: Dict[str, Any] = {}
        if phone:
            fields["phone"] = phone
        if email:
            fields["email"] = email
        if position:
            fields["position"] = position
        if address:
            fields["address"] = address

        payload: Dict[str, Any] = {
            "projectId": self.project_id,
            "title": name,
            "fields": fields,
        }
        return await self._request("POST", "/crm/contact-persons", payload=payload)

    async def get_contact_person(self, contact_id: str) -> Dict[str, Any]:
        """Fetch contact person details from YouGile CRM."""
        return await self._request("GET", f"/crm/contact-persons/{contact_id}")

    async def create_deal(
        self,
        name: str,
        phone: Optional[str] = None,
        telegram: Optional[str] = None,
        email: Optional[str] = None,
        position: Optional[str] = None,
        stage: Optional[str] = None,
        notes: Optional[str] = None,
        request: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Create a new CRM deal with automatic YouGile Contact Person creation & linking.
        """
        if self.uses_example_funnel():
            return {
                "success": False,
                "error": (
                    "В funnel.json ещё примерные колонки из funnel.example.json. "
                    "Запустите python scripts/export_funnel.py и перезапустите сервис. "
                    "Пока этого нет, сделки в YouGile не создаются."
                ),
            }

        column_id = self.resolve_stage_id(stage)

        # 1. Try to create contact person in YouGile CRM directory
        contact_id = None
        try:
            contact_res = await self.create_contact_person(
                name=name,
                phone=phone,
                email=email,
                position=position,
                telegram=telegram,
            )
            if contact_res and "id" in contact_res:
                contact_id = contact_res["id"]
        except Exception as e:
            logger.warning(f"Failed to create CRM contact person for {name}: {e}")

        # 2. Build structured description
        desc_parts = []
        if phone:
            desc_parts.append(f"📞 Телефон: {phone}")
        if telegram:
            desc_parts.append(f"✈️ Телеграм: {telegram}")
        if position:
            desc_parts.append(f"💼 Род деятельности: {position}")
        if request:
            desc_parts.append(f"🎯 Запрос: {request}")
        if notes:
            desc_parts.append(f"📝 Заметки: {notes}")
        desc_parts.append("🤖 Создано через Telegram-бота")
        description = "\n".join(desc_parts)

        # 3. Create deal task with linked contact person and deal customFields
        deal_payload: Dict[str, Any] = {}
        if contact_id:
            deal_payload["contactPersonIds"] = [contact_id]
        if telegram:
            deal_payload["customFields"] = {
                "Telegram": telegram,
                "telegram": telegram,
            }

        res = await self.create_task(
            title=name,
            column_id=column_id,
            description=description,
            deal=deal_payload if deal_payload else None,
        )
        if "error" in res:
            return {"success": False, "error": res["error"]}

        task_id = res.get("id")
        stage_title = self.stage_names.get(column_id, self.default_stage_title)
        contact_status = f" (Контакт в CRM: `{contact_id}`)" if contact_id else ""

        return {
            "success": True,
            "id": task_id,
            "contact_id": contact_id,
            "title": name,
            "stage": stage_title,
            "column_id": column_id,
            "text": f"✅ Сделка «{name}» успешно создана в YouGile на этапе «{stage_title}» (ID: {task_id}){contact_status}",
        }

    def _parse_task_card(self, task: Dict[str, Any], contact: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Extract structured fields from task and contact card."""
        title = task.get("title", "")
        desc = task.get("description", "") or ""
        col_id = task.get("columnId", "")
        stage_name = self.stage_names.get(col_id, "Воронка")

        phone = None
        telegram = None
        position = None
        request = None
        notes = []

        # 1. Check deal customFields (stored at task level in CRM)
        deal_cfields = task.get("deal", {}).get("customFields") or {}
        if isinstance(deal_cfields, dict):
            telegram = deal_cfields.get("Telegram") or deal_cfields.get("telegram")

        # 2. Check contact fields
        if contact:
            c_fields = contact.get("fields", {}) or {}
            phone = c_fields.get("phone") or phone
            position = c_fields.get("position") or position
            addr = c_fields.get("address", "")
            if not telegram and "Telegram:" in addr:
                telegram = addr.split("Telegram:")[-1].strip()

        # 3. Parse from description lines
        lines = desc.split("\n")
        capture_request = False
        request_lines = []

        for line in lines:
            line_str = line.strip()
            if not line_str:
                continue
            if line_str.startswith("🤖"):
                capture_request = False
                continue

            if "Телефон:" in line_str or line_str.startswith("📞"):
                raw_p = line_str.replace("📞", "").replace("Телефон:", "").strip()
                if not phone and raw_p:
                    phone = raw_p
                capture_request = False
            elif "Телеграм:" in line_str or "Telegram:" in line_str or line_str.startswith("✈️") or line_str.startswith("💬"):
                raw_tg = (
                    line_str.replace("✈️", "")
                    .replace("💬", "")
                    .replace("Телеграм:", "")
                    .replace("Telegram:", "")
                    .strip()
                )
                if not telegram and raw_tg:
                    telegram = raw_tg
                capture_request = False
            elif "Род деятельности:" in line_str or line_str.startswith("💼"):
                raw_pos = line_str.replace("💼", "").replace("Род деятельности:", "").replace("📝 Заметки:", "").strip()
                if not position and raw_pos:
                    position = raw_pos
                capture_request = False
            elif "Запрос:" in line_str or line_str.startswith("🎯"):
                capture_request = True
                req_first = line_str.replace("🎯", "").replace("Запрос:", "").strip()
                if req_first:
                    request_lines.append(req_first)
            elif "Заметки:" in line_str or line_str.startswith("📝"):
                capture_request = False
                raw_note = line_str.replace("📝", "").replace("Заметки:", "").strip()
                if raw_note:
                    notes.append(raw_note)
            elif capture_request:
                request_lines.append(line_str)

        if request_lines:
            request = "\n".join(request_lines)

        return {
            "id": task.get("id"),
            "id_project": task.get("idTaskProject"),
            "title": title,
            "column_id": col_id,
            "stage": stage_name,
            "phone": phone or "—",
            "telegram": telegram or "—",
            "position": position or "—",
            "request": request or "—",
            "notes": " ".join(notes) if notes else "—",
            "raw_description": desc,
            "has_crm_contact": bool(task.get("deal", {}).get("contactPersonIds")),
        }

    async def get_deal_details(self, task_id_or_name: str) -> Dict[str, Any]:
        """Fetch full deal card with linked contact info by task ID or title."""
        target = task_id_or_name.strip()
        task = None

        # 1. If direct UUID or CRM-XX ID
        if len(target) > 20 or target.upper().startswith("CRM-") or target.upper().startswith("ID-"):
            res = await self._request("GET", f"/tasks/{target}")
            if "id" in res:
                task = res

        # 2. If not found by direct ID, search across board columns
        if not task:
            search_res = await self.search_deals(target, limit=1)
            deals = search_res.get("deals", [])
            if deals:
                first = deals[0]
                first["success"] = True
                return first
            return {
                "success": False,
                "error": f"Сделка «{task_id_or_name}» не найдена в YouGile CRM.",
            }

        # 3. If task found, fetch linked contact if exists
        contact = None
        c_ids = task.get("deal", {}).get("contactPersonIds", [])
        if c_ids:
            try:
                contact = await self.get_contact_person(c_ids[0])
            except Exception as e:
                logger.warning(f"Failed to fetch contact person {c_ids[0]}: {e}")

        card = self._parse_task_card(task, contact)
        card["success"] = True

        tg_val = card["telegram"]
        safe_tg = f"`{tg_val}`" if tg_val != "—" and not tg_val.startswith("`") else tg_val

        lines = [
            f"🎯 **Сделка:** {card['title']}",
            f"📍 **Этап:** {card['stage']}",
            f"📞 **Телефон:** `{card['phone']}`",
            f"✈️ **Телеграм:** {safe_tg}",
            f"💼 **Род деятельности:** {card['position']}",
            f"❓ **Запрос клиента:** {card['request']}",
        ]
        if card["notes"] != "—":
            lines.append(f"📝 **Заметки:** {card['notes']}")
        lines.append(f"🆔 **ID карточки:** `{card['id']}` ({card.get('id_project') or 'CRM'})")
        lines.append(f"👤 **Контакт в CRM:** {'Привязан ✅' if card['has_crm_contact'] else 'Не привязан ⚠️'}")

        card["text"] = "\n".join(lines)
        return card

    async def search_deals(self, query: str, limit: int = 10) -> Dict[str, Any]:
        """Search all columns on the configured board for tasks matching query."""
        q_clean = query.lower().strip()
        columns = await self.get_columns()
        matches = []

        # Pass 1: match title or task ID
        for col in columns:
            col_id = col.get("id")
            tasks = await self.get_tasks(col_id, limit=50)
            for t in tasks:
                t_id = t.get("id", "")
                t_title = t.get("title", "")
                if q_clean in t_title.lower() or t_id == q_clean or q_clean in (t.get("idTaskProject") or "").lower():
                    full_res = await self._request("GET", f"/tasks/{t_id}")
                    if "id" in full_res:
                        matches.append(full_res)
                        if len(matches) >= limit:
                            break
            if len(matches) >= limit:
                break

        # Pass 2: deeper scan into descriptions for phone or telegram
        if not matches:
            for col in columns:
                col_id = col.get("id")
                tasks = await self.get_tasks(col_id, limit=50)
                for t in tasks:
                    t_id = t.get("id", "")
                    full_res = await self._request("GET", f"/tasks/{t_id}")
                    if "id" in full_res:
                        desc = (full_res.get("description") or "").lower()
                        if q_clean in desc:
                            matches.append(full_res)
                            if len(matches) >= limit:
                                break
                if len(matches) >= limit:
                    break

        if not matches:
            return {
                "success": False,
                "count": 0,
                "text": f"Сделок по запросу «{query}» в YouGile CRM не найдено.",
                "deals": [],
            }

        deals_list = []
        text_blocks = []
        for task in matches:
            contact = None
            c_ids = task.get("deal", {}).get("contactPersonIds", [])
            if c_ids:
                try:
                    contact = await self.get_contact_person(c_ids[0])
                except Exception:
                    pass

            card = self._parse_task_card(task, contact)
            deals_list.append(card)

            tg_val = card["telegram"]
            safe_tg = f"`{tg_val}`" if tg_val != "—" and not tg_val.startswith("`") else tg_val

            card_lines = [
                f"👤 **{card['title']}** (Этап: {card['stage']})",
                f"• Телефон: `{card['phone']}` | Телеграм: {safe_tg}",
                f"• Род деятельности: {card['position']}",
                f"• Запрос: {card['request']}",
                f"• ID: `{card['id']}`",
            ]
            text_blocks.append("\n".join(card_lines))

        result_text = f"🔍 **Найдено сделок ({len(deals_list)}):**\n\n" + "\n\n---\n\n".join(text_blocks)
        return {
            "success": True,
            "count": len(deals_list),
            "text": result_text,
            "deals": deals_list,
        }

    async def get_funnel_summary(self) -> Dict[str, Any]:
        """Fetch all columns and count tasks on the configured board."""
        columns = await self.get_columns()
        if not columns:
            return {"success": False, "error": "Не удалось загрузить колонки воронки YouGile"}

        lines = [f"📊 **Воронка «{self.funnel_name}» (YouGile CRM):**\n"]
        total_deals = 0

        for col in columns:
            col_id = col.get("id")
            title = col.get("title", "")
            stage_display = self.stage_names.get(col_id, f"• {title}")

            tasks = await self.get_tasks(col_id)
            count = len(tasks)
            total_deals += count

            if count > 0:
                task_names = [f"_{t.get('title')}_" for t in tasks[:3]]
                names_str = f" ({', '.join(task_names)}{'...' if count > 3 else ''})"
            else:
                names_str = ""

            lines.append(f"**{stage_display}**: **{count}** {names_str}")

        lines.append(f"\nВсего активных контактов в воронке: **{total_deals}**")
        lines.append("\n_Для поиска по сделке напишите:_ *«Найди сделку [Имя]»*")
        lines.append("_Для создания сделки напишите:_ *«Заведи сделку [Имя], [Телефон], [Телеграм]»*")

        return {
            "success": True,
            "total_deals": total_deals,
            "text": "\n".join(lines),
        }

    # -------------------------------------------------------------
    # MCP Compatibility Layer
    # -------------------------------------------------------------
    async def list_tools(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """Return available tool schemas for AI Agent function calling."""
        return [
            {
                "name": "create_deal",
                "description": f"Создать новую сделку и контактное лицо в YouGile CRM «{self.funnel_name}». Контакт автоматически регистрируется в базе контактов CRM и привязывается к сделке.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": "Имя или ФИО клиента / организации (обязательно)",
                        },
                        "phone": {
                            "type": "string",
                            "description": "Номер телефона клиента",
                        },
                        "telegram": {
                            "type": "string",
                            "description": "Юзернейм в Telegram (например, @username) или ссылка",
                        },
                        "position": {
                            "type": "string",
                            "description": "Род деятельности, сфера бизнеса, должность или компания клиента",
                        },
                        "request": {
                            "type": "string",
                            "description": "Суть запроса клиента, его боли, цели или задачи",
                        },
                        "stage": {
                            "type": "string",
                            "description": "Этап воронки: " + ", ".join(self.stage_names.values()),
                        },
                        "notes": {
                            "type": "string",
                            "description": "Дополнительные заметки или комментарии",
                        },
                        "email": {
                            "type": "string",
                            "description": "Email клиента",
                        },
                    },
                    "required": ["name"],
                },
            },
            {
                "name": "search_deals",
                "description": "Поиск сделок и контактов в YouGile CRM по имени клиента, телефону, Telegram или сути запроса. Возвращает полную карточку сделки: контакты, этап воронки, запрос клиента, род деятельности и заметки.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "Поисковый запрос (имя клиента, фамилия, телефон, юзернейм в телеграм или ключевые слова запроса)",
                        },
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "get_deal_details",
                "description": "Получить детальную карточку сделки из YouGile по ее ID или имени клиента: телефон, Telegram, этап воронки, запрос клиента, заметки и привязанный контакт в CRM.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "task_id": {
                            "type": "string",
                            "description": "ID сделки (UUID или CRM-XX) либо точное имя клиента",
                        },
                    },
                    "required": ["task_id"],
                },
            },
            {
                "name": "crm_list_funnels",
                "description": f"Получить актуальную сводку по воронке «{self.funnel_name}»: этапы, количество сделок и имена клиентов на каждом этапе.",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "get_project_tree",
                "description": "Получить список проектов и досок YouGile.",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "move_deal",
                "description": "Переместить сделку или задачу в другой этап воронки YouGile.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "task_id": {"type": "string", "description": "ID сделки/задачи"},
                        "stage": {"type": "string", "description": "Название нового этапа воронки"},
                    },
                    "required": ["task_id", "stage"],
                },
            },
        ]

    async def call_tool(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Execute a tool via direct REST API v2."""
        args = arguments or {}

        if tool_name in ("create_deal", "crm_write_deal", "manage_tasks", "add_task_without_board"):
            name = args.get("name") or args.get("title") or args.get("task_name") or "Новая сделка"
            phone = args.get("phone")
            telegram = args.get("telegram") or args.get("tg") or args.get("username")
            email = args.get("email")
            position = args.get("position") or args.get("business") or args.get("role") or args.get("company")
            stage = args.get("stage") or args.get("column_name") or args.get("columnTitle")
            notes = args.get("notes")
            request_text = args.get("request") or args.get("description")
            return await self.create_deal(
                name=name,
                phone=phone,
                telegram=telegram,
                email=email,
                position=position,
                stage=stage,
                notes=notes,
                request=request_text,
            )

        elif tool_name in ("search_deals", "find_deal", "search_deal", "crm_find_deals"):
            query = args.get("query") or args.get("name") or args.get("title") or ""
            return await self.search_deals(query=query)

        elif tool_name in ("get_deal_details", "get_deal", "get_task", "crm_read_deal"):
            task_id = args.get("task_id") or args.get("id") or args.get("deal_id") or args.get("name") or ""
            return await self.get_deal_details(task_id_or_name=task_id)

        elif tool_name in ("crm_list_funnels", "get_crm_funnel"):
            return await self.get_funnel_summary()

        elif tool_name in ("get_project_tree", "get_current_ui_state"):
            projects = await self.get_projects()
            boards = await self.get_boards()
            p_names = [f"• {p.get('title')}" for p in projects]
            b_names = [f"  - Доска: {b.get('title')}" for b in boards]
            text = "📋 **Проекты и доски YouGile:**\n" + "\n".join(p_names + b_names)
            return {"success": True, "text": text}

        elif tool_name == "move_deal":
            task_id = args.get("task_id", "")
            stage = args.get("stage", "")
            col_id = self.resolve_stage_id(stage)
            res = await self.update_task(task_id=task_id, column_id=col_id)
            if "error" in res:
                return {"success": False, "error": res["error"]}
            stage_title = self.stage_names.get(col_id, stage)
            return {
                "success": True,
                "text": f"✅ Сделка {task_id} успешно перемещена на этап «{stage_title}».",
            }

        elif tool_name == "kb_list_pages":
            return {
                "success": True,
                "text": "📖 **База знаний YouGile**\nДоска «База знаний» подключена в CRM.",
            }

        logger.warning(f"Unknown tool requested: {tool_name}, falling back to CRM funnel")
        return await self.get_funnel_summary()
