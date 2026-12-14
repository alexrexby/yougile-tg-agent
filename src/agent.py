"""
AI Agent Orchestrator.
Integrates with Google Antigravity / Gemini under user Google subscription,
executing YouGile MCP tools within role-based security boundaries.
"""
import asyncio
import json
import logging
import os
import subprocess
from typing import Any, Dict, Optional

from src.config import Config
from src.mcp_client import YouGileMCPClient
from src.rbac import Role, SecurityGate

logger = logging.getLogger(__name__)

SYSTEM_PROMPT_TEMPLATE = """Ты — интеллектуальный ассистент по управлению YouGile для проекта «{project_name}».
Твоя задача — помогать команде быстро находить данные, заводить сделки и контакты, перемещать людей по воронке, вести задачи и наполнять базу знаний.

КОНТЕКСТ КОМПАНИИ:
- Проект CRM: «{project_name}» (projectId: {project_id})
- Воронка: «{funnel_name}» (boardId: {funnel_id})
- Этапы воронки (в строгом порядке):
{stages_block}

ПРАВИЛА РАБОТЫ СО СДЕЛКАМИ И КОНТАКТАМИ:
1. ПОИСК СДЕЛОК И КОНТАКТОВ:
   - Если пользователь спрашивает о сделке, человеке, контактах или запросе клиента (например: *«Найди сделку с Иваном Примером...»*, *«Какие контакты у клиента?»*, *«Какой запрос у этой сделки?»*):
     Ты ОБЯЗАН вызвать инструмент `search_deals(query=...)` или `get_deal_details(task_id=...)`.
   - ❌ КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО отвечать «я вижу только имя и этап» или просить пользователя дать ID сделки. Инструмент `search_deals` сам находит сделку по имени, открывает её карточку и возвращает телефон, Telegram, род деятельности, запрос и заметки.
   - В ответе пользователю всегда выдавай структурированную карточку:
     • ФИО / Название
     • Этап воронки (с соответствующим эмодзи)
     • Телефон
     • Telegram (@юзернейм или ссылка)
     • Род деятельности / Сфера бизнеса
     • Суть запроса клиента
     • ID сделки в YouGile

2. СОЗДАНИЕ СДЕЛОК:
   - При создании сделки (например: *«Занеси в воронку на этап консультация...»*) всегда вызывай `create_deal`, раскладывая данные по параметрам: `name`, `phone`, `telegram`, `position`, `request`, `stage`, `notes`, `email`.
   - Инструмент автоматически регистрирует карточку контакта в справочнике YouGile CRM и привязывает её к сделке.

ПРОФИЛЬ СОТРУДНИКА В ТЕЛЕГРАМ:
- Имя: {user_name}
- Роль: {role_name}

ПРАВИЛА И ОГРАНИЧЕНИЯ РОЛИ:
{role_rules}

ФОРМАТИРОВАНИЕ ДЛЯ TELEGRAM (СТРОГИЕ ПРАВИЛА):
- ❌ КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО использовать markdown-заголовки с решётками (`#`, `##`, `###`). В Telegram они не работают и выводятся сырыми решётками. Для заголовков используй жирный шрифт: `*📋 Карточка клиента: Имя*`.
- ❌ КАТЕГОРИЧЕСКИ ЗАПРЕЩЕНО писать юзернеймы Telegram с нижними подчеркиваниями обычным текстом (например `@client_name`). Всегда оборачивай юзернеймы Telegram в обратные кавычки: `` `@client_name` ``. Иначе Telegram съедает символ `_` как курсив!
- Телефон и ID также оборачивай в моноширинный код: `+7 900 000-00-00`, `00000000-0000-4000-8000-000000000000`.
- Карточку клиента оформляй так:
  *📋 Карточка клиента: Иван Пример*

  *Текущий этап:* 🤝 Встреча

  *Контактные данные:*
  • 📞 Телефон: `+7 900 000-00-00`
  • 💬 Telegram: `@client_name`

  *Бизнес-профиль:*
  • 🏢 Род деятельности: Пример отрасли
  • 🎯 Запрос клиента: Пример запроса клиента

  🆔 ID сделки в YouGile: `00000000-0000-4000-8000-000000000000`
- Отвечай вежливо, структурированно и по делу.
- Если инструмент вернул ошибку, объясни человеческим языком, в чем дело.

ПОИСК ПО ИНН (DaData):
- У тебя есть инструмент `find_party_by_inn(inn)` для мгновенного поиска данных компании или ИП по ИНН/ОГРН через сервис DaData.
- Если в запросе пользователя упоминается ИНН или название компании/ИП, вызови этот инструмент, чтобы получить точные юридические реквизиты, ФИО руководителя, статус и адрес.
"""

ROLE_RULES_MAP = {
    Role.OWNER.value: """- У вас права Владельца: доступны любые операции с CRM, задачами, базой знаний и структурой.
- Если вы просите удалить доску или сделку, предупреди о необратимости действия.""",
    Role.MANAGER.value: """- У вас права Менеджера: создание и ведение сделок, смена этапов воронки, назначение активностей и дел, пополнение Базы знаний.
- ❌ Запрещено удалять проекты, доски, колонки и чужие системные настройки.""",
    Role.INTERN.value: """- У вас права Стажёра: только чтение сделок, задач, базы знаний и отправка сообщений в чат.
- ❌ Запрещено переводить сделки по этапам и удалять данные.""",
}


class AIAgent:
    def __init__(self, config: Config, mcp_client: Any, dadata_client: Optional[Any] = None):
        self.config = config
        self.mcp = mcp_client
        self.dadata = dadata_client
        self._agy_path = os.path.expanduser("~/.gemini/bin/agy")
        self._has_agy = os.path.exists(self._agy_path) and os.access(self._agy_path, os.X_OK)

    def _stages_block(self) -> str:
        names = getattr(self.mcp, "stage_names", None) or {}
        if not names:
            return "  (этапы задаются в funnel.json)"
        lines = []
        for index, (stage_id, title) in enumerate(names.items(), start=1):
            lines.append(f"  {index}. {title} (stageId: {stage_id})")
        return "\n".join(lines)

    def _build_system_prompt(self, user: Dict[str, Any]) -> str:
        role = user.get("role", Role.INTERN.value)
        user_name = user.get("full_name") or user.get("username") or "Сотрудник"
        role_rules = ROLE_RULES_MAP.get(role, ROLE_RULES_MAP[Role.INTERN.value])
        return SYSTEM_PROMPT_TEMPLATE.format(
            project_name=self.config.CRM_PROJECT_NAME,
            project_id=self.config.YOUGILE_PROJECT_ID or "—",
            funnel_name=getattr(self.mcp, "funnel_name", None) or self.config.FUNNEL_NAME,
            funnel_id=self.config.YOUGILE_BOARD_ID or "—",
            stages_block=self._stages_block(),
            user_name=user_name,
            role_name=role,
            role_rules=role_rules,
        )

    async def _run_via_agy(self, prompt: str, system_prompt: str) -> str:
        """Run query using Antigravity CLI under user's Google subscription."""
        full_prompt = f"{system_prompt}\n\nПользователь спрашивает/просит:\n{prompt}"
        cmd = [
            self._agy_path,
            "--print",
            full_prompt,
            "--dangerously-skip-permissions",
            "--model",
            self.config.GEMINI_MODEL,
        ]

        def exec_sync():
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            out, err = proc.communicate(timeout=60)
            if proc.returncode != 0:
                logger.error(f"agy error (code {proc.returncode}): {err}")
                return f"⚠️ Ошибка выполнения запроса: {err.strip() or 'код ошибки ' + str(proc.returncode)}"
            return out.strip()

        try:
            return await asyncio.to_thread(exec_sync)
        except Exception as e:
            logger.error(f"Failed to run agy: {e}")
            return f"⚠️ Ошибка подключения к AI-агенту: {e}"

    async def process_user_query(self, user: Dict[str, Any], prompt: str) -> str:
        """Main agent entrypoint.

        The default backend calls YouGile tools from this repository.
        The Antigravity CLI is used only when AGENT_BACKEND=agy.
        """
        backend = (getattr(self.config, "AGENT_BACKEND", "tools") or "tools").strip().lower()
        if backend == "agy" and self._has_agy:
            system_prompt = self._build_system_prompt(user)
            return await self._run_via_agy(prompt, system_prompt)
        if backend == "agy" and not self._has_agy:
            logger.warning("AGENT_BACKEND=agy, but ~/.gemini/bin/agy is missing. Using the tool loop.")

        if self.config.POLZA_API_KEY:
            system_prompt = self._build_system_prompt(user)
            return await self._run_via_polza(user, prompt, system_prompt)

        prompt_lower = prompt.lower()
        if "ворон" in prompt_lower or "сводк" in prompt_lower or "статус" in prompt_lower:
            funnels_res = await self.mcp.call_tool("crm_list_funnels", {})
            return f"📊 Данные по воронкам CRM:\n\n{funnels_res.get('text', 'Нет данных')}"

        if "задач" in prompt_lower or "проект" in prompt_lower:
            tree_res = await self.mcp.call_tool("get_project_tree", {})
            return f"📋 Дерево проектов:\n\n{tree_res.get('text', 'Нет данных')}"

        return (
            "Модель не подключена, поэтому сделку из этой фразы создать нельзя. "
            "В .env задайте POLZA_API_KEY (OpenAI-совместимый endpoint, "
            f"сейчас {self.config.POLZA_BASE_URL}). "
            "После этого перезапустите сервис. "
            "Проверка: curl -s http://127.0.0.1:8195/healthz — в missing не должно быть POLZA_API_KEY."
        )

    async def _run_via_polza(self, user: Dict[str, Any], prompt: str, system_prompt: str) -> str:
        """Execute agent reasoning loop with tool calling via Polza AI."""
        import urllib.request

        role = user.get("role", Role.INTERN.value)
        all_tools = await self.mcp.list_tools()
        allowed_tools = SecurityGate.filter_tools_for_role(role, all_tools)

        # Convert MCP tools to OpenAI tool definitions format
        openai_tools = []
        for t in allowed_tools:
            openai_tools.append({
                "type": "function",
                "function": {
                    "name": t.get("name"),
                    "description": t.get("description", "")[:1024],
                    "parameters": t.get("inputSchema", {"type": "object", "properties": {}}),
                }
            })

        # Add DaData party lookup tool
        if self.dadata:
            openai_tools.append({
                "type": "function",
                "function": {
                    "name": "find_party_by_inn",
                    "description": "Поиск официальных реквизитов организации или ИП по ИНН/ОГРН через сервис DaData: название компании, ФИО руководителя, статус, КПП, ОГРН, адрес, ОКВЭД",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "inn": {
                                "type": "string",
                                "description": "ИНН или ОГРН организации/ИП (10 или 12 цифр)",
                            }
                        },
                        "required": ["inn"],
                    },
                }
            })

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

        models_to_try = [self.config.LLM_MODEL]
        for alt in ["google/gemini-2.5-flash", "openai/gpt-4o-mini"]:
            if alt not in models_to_try:
                models_to_try.append(alt)

        # Max 5 tool call turns
        for _ in range(5):
            res = None
            last_err = None

            for model_candidate in models_to_try:
                payload = {
                    "model": model_candidate,
                    "messages": messages,
                    "tools": openai_tools if openai_tools else None,
                }
                if not openai_tools:
                    payload.pop("tools", None)

                def make_request(p):
                    req = urllib.request.Request(
                        f"{self.config.POLZA_BASE_URL}/chat/completions",
                        data=json.dumps(p).encode("utf-8"),
                        headers={
                            "Authorization": f"Bearer {self.config.POLZA_API_KEY}",
                            "Content-Type": "application/json",
                        },
                    )
                    with urllib.request.urlopen(req, timeout=45) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                try:
                    res = await asyncio.to_thread(make_request, payload)
                    if "error" in res:
                        raise Exception(res["error"].get("message", "API Error"))
                    break
                except Exception as e:
                    last_err = e
                    logger.warning(f"Model {model_candidate} failed: {e}. Trying fallback...")
                    continue

            if not res:
                logger.error(f"All LLM candidates failed: {last_err}")
                return f"⚠️ Сервис AI временно недоступен ({last_err}). Повторите запрос через несколько секунд."

            choice = res.get("choices", [{}])[0]
            msg = choice.get("message", {})
            tool_calls = msg.get("tool_calls")

            if not tool_calls:
                return msg.get("content", "Действие выполнено.")

            # Append assistant message with tool calls
            messages.append(msg)

            for tc in tool_calls:
                fn = tc.get("function", {})
                fn_name = fn.get("name")
                call_id = tc.get("id")

                try:
                    fn_args = json.loads(fn.get("arguments", "{}"))
                except Exception:
                    fn_args = {}

                # DaData tool execution
                if fn_name == "find_party_by_inn":
                    if self.dadata:
                        inn_q = str(fn_args.get("inn", "")).strip()
                        party = await self.dadata.find_first(inn_q)
                        if party:
                            tool_result_str = json.dumps(party, ensure_ascii=False)
                        else:
                            tool_result_str = f"Организация с ИНН/ОГРН {inn_q} не найдена в DaData."
                    else:
                        tool_result_str = "Модуль DaData не подключен."
                # Security check for MCP tools
                elif not SecurityGate.is_tool_allowed(role, fn_name, fn_args):
                    tool_result_str = f"Permission Denied: tool {fn_name} is not permitted for role {role}."
                else:
                    mcp_res = await self.mcp.call_tool(fn_name, fn_args)
                    if not mcp_res.get("success"):
                        tool_result_str = f"Ошибка YouGile: {mcp_res.get('error')}"
                    else:
                        tool_result_str = mcp_res.get("text") or json.dumps(mcp_res.get("data", {}))

                messages.append({
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": tool_result_str or "OK",
                })

        return "Запрос обработан."
