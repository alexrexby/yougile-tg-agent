"""
Telegram Bot message and callback handlers.
"""
import io
import logging
from typing import Any, Dict, Optional

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)

from src import db
from src.agent import AIAgent
from src.bot.formatting import normalize_telegram_markdown
from src.bot.keyboards import (
    get_confirmation_keyboard,
    get_main_keyboard,
    get_party_deal_keyboard,
)
from src.config import Config
from src.dadata_client import DaDataClient
from src.mcp_client import YouGileMCPClient
from src.rbac import Role
from src.transcribe import transcribe_audio

logger = logging.getLogger(__name__)
router = Router()


@router.message(CommandStart())
async def handle_start(
    message: Message,
    config: Config,
    user: Optional[Dict[str, Any]],
):
    tg_user = message.from_user
    if not tg_user:
        return

    text = message.text or ""
    parts = text.split()

    # Handle invite link: /start inv_<token>
    if len(parts) > 1 and parts[1].startswith("inv_"):
        token = parts[1][4:]
        consumed_user = db.consume_invite(
            config.DB_PATH,
            token=token,
            telegram_id=tg_user.id,
            full_name=tg_user.full_name or tg_user.first_name,
            username=tg_user.username,
        )
        if consumed_user:
            role = consumed_user.get("role", "intern")
            can_inv = config.can_create_invites(tg_user.id, role)
            is_adm = config.is_admin(tg_user.id)
            kb = get_main_keyboard(
                role,
                config.WEBAPP_BASE_URL,
                can_create_invite=can_inv,
                is_admin=is_adm,
                admin_token=config.ADMIN_TOKEN if is_adm else None,
            )
            await message.answer(
                f"🎉 **Добро пожаловать в команду!**\n\n"
                f"Вы успешно авторизованы с ролью: **{role.upper()}**.\n"
                f"Вам доступны функции управления YouGile в соответствии с вашими правами.\n\n"
                f"Напишите любой запрос боту текстом или выберите действие в меню внизу.",
                reply_markup=kb,
                parse_mode="Markdown",
            )
            return
        else:
            await message.answer(
                "⚠️ **Ссылка-приглашение недействительна**\n\n"
                "Срок действия ссылки истек или она уже была использована.\n"
                "Обратитесь к администратору за новой ссылкой.",
                parse_mode="Markdown",
            )
            return

    # Regular /start for registered user
    if user:
        role = user.get("role", "intern")
        can_inv = config.can_create_invites(tg_user.id, role)
        is_adm = config.is_admin(tg_user.id)
        kb = get_main_keyboard(
            role,
            config.WEBAPP_BASE_URL,
            can_create_invite=can_inv,
            is_admin=is_adm,
            admin_token=config.ADMIN_TOKEN if is_adm else None,
        )
        await message.answer(
            f"👋 Здравствуйте, **{user.get('full_name')}**!\n\n"
            f"Ваша роль: **{role.upper()}**\n"
            f"Проект YouGile: **{config.CRM_PROJECT_NAME}**\n\n"
            f"Вы можете отправлять текстовые команды (например: *«Покажи сделки на этапе Квалификация»* или *«Создай задачу...»*) "
            f"либо использовать кнопки меню внизу.",
            reply_markup=kb,
            parse_mode="Markdown",
        )


@router.message(F.text == "🔗 Создать инвайт")
@router.message(Command("invite"))
async def handle_create_invite(message: Message, config: Config, user: Dict[str, Any]):
    tg_id = message.from_user.id if message.from_user else 0
    role = user.get("role") if user else None

    if not config.can_create_invites(tg_id, role):
        await message.answer("⛔ У вас нет прав на создание приглашений.")
        return

    bot_info = await message.bot.get_me()
    token = db.create_invite(
        config.DB_PATH, role=Role.MANAGER.value, created_by=tg_id, duration_hours=48
    )
    invite_url = f"https://t.me/{bot_info.username}?start=inv_{token}"

    admin_webapp_url = (
        f"{config.WEBAPP_BASE_URL}/?token={config.ADMIN_TOKEN}"
        if config.WEBAPP_BASE_URL
        else None
    )
    inline_kb = None
    if admin_webapp_url:
        inline_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="📱 Открыть в мини-приложении",
                        web_app=WebAppInfo(url=admin_webapp_url),
                    )
                ]
            ]
        )

    creator_name = (message.from_user.full_name if message.from_user else None) or "Администратор"
    await message.answer(
        f"🔗 **Ссылка-приглашение для нового сотрудника**\n\n"
        f"Роль по умолчанию: **MANAGER**\n"
        f"Создал: **{creator_name}**\n"
        f"Срок действия: **48 часов** (одноразовая)\n\n"
        f"`{invite_url}`\n\n"
        f"Отправьте эту ссылку новому участнику команды.\n"
        f"Также вы можете генерировать инвайты прямо в мини-приложении 👇",
        reply_markup=inline_kb,
        parse_mode="Markdown",
    )


@router.message(Command("admin"))
async def handle_admin_command(message: Message, config: Config, user: Optional[Dict[str, Any]]):
    tg_id = message.from_user.id if message.from_user else 0
    role = user.get("role") if user else None

    if not config.is_admin(tg_id) and role != Role.OWNER.value:
        await message.answer("⛔ У вас нет доступа к панели администратора.")
        return

    admin_webapp_url = (
        f"{config.WEBAPP_BASE_URL}/?token={config.ADMIN_TOKEN}"
        if config.WEBAPP_BASE_URL
        else None
    )

    inline_kb = None
    if admin_webapp_url:
        inline_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="⚙️ Открыть Админ-панель",
                        web_app=WebAppInfo(url=admin_webapp_url),
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="🌐 Открыть в браузере",
                        url=admin_webapp_url,
                    )
                ],
            ]
        )

    await message.answer(
        "⚙️ **Панель управления CRM & Командой**\n\n"
        "• Управление сотрудниками (роли, статус)\n"
        "• Генерация одноразовых инвайт-ссылок\n"
        "• Поиск компаний по ИНН/ОГРН\n"
        "• Журнал аудита действий\n\n"
        "Нажмите кнопку ниже для перехода:",
        reply_markup=inline_kb,
        parse_mode="Markdown",
    )


@router.message(F.text == "📊 Сводка CRM")
async def handle_crm_summary(message: Message, mcp: YouGileMCPClient):
    msg = await message.answer("🔄 Запрашиваю данные по воронке из YouGile...")
    funnels_res = await mcp.call_tool("crm_list_funnels", {})
    if not funnels_res.get("success"):
        err = funnels_res.get("error", "Не удалось получить данные")
        await msg.edit_text(f"⚠️ {err}")
        return

    text = funnels_res.get("text", "") or "⚠️ Нет данных по воронке"
    await msg.edit_text(text, parse_mode="Markdown")


@router.message(F.text.in_({"📋 Проекты YouGile", "📋 Задачи YouGile", "📋 Просмотр задач"}))
async def handle_projects_summary(message: Message, mcp: YouGileMCPClient):
    msg = await message.answer("🔄 Запрашиваю структуру проектов...")
    tree_res = await mcp.call_tool("get_project_tree", {})
    if not tree_res.get("success"):
        err = tree_res.get("error", "Не удалось получить проекты")
        await msg.edit_text(f"⚠️ {err}")
        return

    projects_text = tree_res.get("text", "• Проекты YouGile не найдены")
    await msg.edit_text(
        f"{projects_text}\n\nЧтобы создать новую задачу, напишите: *«Создай задачу [название] в колонку [название]»*.",
        parse_mode="Markdown",
    )


@router.message(F.text == "📖 База знаний")
async def handle_kb_summary(message: Message, mcp: YouGileMCPClient):
    msg = await message.answer("🔄 Проверяю Базу знаний...")
    kb_res = await mcp.call_tool("kb_list_pages", {})
    if not kb_res.get("success"):
        err = kb_res.get("error", "")
        if "Вкладка YouGile" in err or "tab is serving" in err:
            await msg.edit_text(f"⚠️ {err}")
            return
        await msg.edit_text("📖 База знаний пока не содержит страниц, либо создается.")
        return

    await msg.edit_text(
        "📖 **База знаний YouGile:**\n\n"
        "Вы можете запросить статью или создать новую:\n"
        "• *«Создай страницу в базе знаний: Регламент квалификации»*\n"
        "• *«Покажи статью ...»*",
        parse_mode="Markdown",
    )


async def execute_inn_lookup(message: Message, query: str, dadata: DaDataClient):
    """Fetch party details from DaData and send rich card with action button."""
    clean_digits = "".join(filter(str.isdigit, query))
    if not clean_digits or len(clean_digits) not in (10, 12, 13, 15):
        clean_digits = query.strip()

    wait_msg = await message.answer(f"🔍 Запрашиваю данные по `{clean_digits}` в DaData...", parse_mode="Markdown")

    party = await dadata.find_first(clean_digits)
    if not party:
        await wait_msg.edit_text(
            f"❌ Организация или ИП по запросу `{clean_digits}` не найдена в DaData.\n\n"
            f"Проверьте правильность ИНН или ОГРН.",
            parse_mode="Markdown",
        )
        return

    card_text = DaDataClient.format_telegram_card(party)
    inn_val = party.get("inn") or clean_digits
    kb = get_party_deal_keyboard(inn_val)

    await wait_msg.edit_text(card_text, reply_markup=kb, parse_mode="Markdown")


@router.message(Command("inn"))
async def handle_inn_command(message: Message, dadata: DaDataClient):
    """Handle /inn <number> command."""
    text = (message.text or "").strip()
    parts = text.split(maxsplit=1)
    if len(parts) < 2:
        await message.answer(
            "🔍 **Поиск по ИНН / ОГРН (DaData):**\n\n"
            "Отправьте команду вместе с номером, например:\n"
            "`/inn 7707083893` (Сбербанк)\n"
            "`/inn 7736207543` (Яндекс)\n\n"
            "Либо просто отправьте 10 или 12 цифр ИНН в чат.",
            parse_mode="Markdown",
        )
        return

    await execute_inn_lookup(message, parts[1].strip(), dadata)


@router.message(F.text == "🔍 Поиск по ИНН")
async def handle_inn_button(message: Message):
    """Prompt user when pressing INN search menu button."""
    await message.answer(
        "🔍 **Поиск организации или ИП по ИНН**\n\n"
        "Отправьте 10 или 12 цифр ИНН (или ОГРН) прямо в чат, либо используйте команду:\n"
        "`/inn 7707083893`\n\n"
        "Бот покажет реквизиты, статус компании, руководителя, адрес и позволит создать сделку в YouGile в 1 клик.",
        parse_mode="Markdown",
    )


@router.message(F.text.regexp(r"^(?:инн\s*[:\-]?\s*)?(\d{10}|\d{12})$"))
async def handle_plain_inn_message(message: Message, dadata: DaDataClient):
    """Automatically detect 10 or 12 digit numbers as INN."""
    await execute_inn_lookup(message, message.text.strip(), dadata)


@router.callback_query(F.data.startswith("deal_inn:"))
async def handle_deal_inn_callback(
    callback: CallbackQuery,
    dadata: DaDataClient,
    mcp: YouGileMCPClient,
    config: Config,
    user: Dict[str, Any],
):
    """Create a YouGile CRM deal on the first funnel stage from a DaData company card."""
    inn = callback.data.split(":")[1]
    role = user.get("role", Role.INTERN.value)

    if role == Role.INTERN.value:
        await callback.answer("⛔ У стажёров нет прав на создание сделок", show_alert=True)
        return

    party = await dadata.find_first(inn)
    if not party:
        await callback.answer("Организация не найдена", show_alert=True)
        return

    company_name = party.get("value")
    leader = party.get("leader_name") or "Не указан"
    post = party.get("leader_post") or ""
    address = party.get("address") or ""
    status = party.get("status") or ""

    deal_title = f"{company_name} (ИНН {inn})"
    desc = (
        f"🏢 Компания: {company_name}\n"
        f"ИНН: {inn}\n"
        f"Руководитель: {leader} ({post})\n"
        f"Адрес: {address}\n"
        f"Статус: {status}\n"
        f"Источник: Пробивка по ИНН DaData через Telegram-бота"
    )

    stage_id = mcp.resolve_stage_id(None) if hasattr(mcp, "resolve_stage_id") else ""
    stage_title = getattr(mcp, "default_stage_title", "Первый этап")
    deal_payload = {
        "title": deal_title,
        "funnelId": config.YOUGILE_BOARD_ID,
        "stageId": stage_id,
        "description": desc,
    }

    res = await mcp.call_tool("crm_write_deal", deal_payload)
    if res.get("success"):
        await callback.message.answer(
            f"🎉 **Сделка успешно создана в YouGile CRM!**\n\n"
            f"• **Название:** {deal_title}\n"
            f"• **Воронка:** {config.FUNNEL_NAME}\n"
            f"• **Этап:** {stage_title}\n"
            f"• **Руководитель:** {leader}\n"
            f"• **Ответственный:** {user.get('full_name', 'Сотрудник')}\n\n"
            f"Карточка заведена в CRM.",
            parse_mode="Markdown",
        )
        await callback.answer("✅ Сделка создана!")
    else:
        err = res.get("error") or res.get("text") or "Ошибка YouGile"
        await callback.message.answer(f"⚠️ Ошибка создания сделки в YouGile: {err}")
        await callback.answer("Ошибка создания", show_alert=True)


@router.message(F.voice | F.audio)
async def handle_user_voice_query(
    message: Message,
    user: Dict[str, Any],
    config: Config,
    agent: AIAgent,
):
    """Handle voice and audio messages by transcribing via Whisper and passing to AI Agent."""
    voice = message.voice or message.audio
    if not voice:
        return

    wait_msg = await message.answer("🎙️ Распознаю голосовое сообщение...")

    try:
        file = await message.bot.get_file(voice.file_id)
        if not file.file_path:
            await wait_msg.edit_text("⚠️ Не удалось получить файл голосового из Telegram.")
            return

        file_bytes_io = io.BytesIO()
        await message.bot.download_file(file.file_path, file_bytes_io)
        raw_bytes = file_bytes_io.getvalue()

        transcribed_text = await transcribe_audio(
            raw_bytes,
            api_key=config.POLZA_API_KEY or "",
            base_url=config.POLZA_BASE_URL,
        )

        if not transcribed_text:
            await wait_msg.edit_text("⚠️ Не удалось разобрать речь. Попробуйте сказать четче или написать текстом.")
            return

        await wait_msg.edit_text(
            f"🎙️ **Распознано:** *«{transcribed_text}»*\n\n"
            f"⏳ Анализирую запрос через Antigravity...",
            parse_mode="Markdown",
        )

        reply = await agent.process_user_query(user, transcribed_text)
        formatted_reply = normalize_telegram_markdown(reply)
        full_text = f"🎙️ *«{transcribed_text}»*\n\n---\n{formatted_reply}"
        try:
            await wait_msg.edit_text(full_text, parse_mode="Markdown")
        except Exception:
            await wait_msg.edit_text(f"🎙️ *«{transcribed_text}»*\n\n---\n{reply}")

    except Exception as e:
        logger.error(f"Error handling voice message: {e}")
        await wait_msg.edit_text(f"⚠️ Ошибка обработки голосового: {e}")


@router.message(Command("broadcast"))
@router.message(F.text == "📢 Рассылка (Userbot)")
async def handle_broadcast_menu(
    message: Message,
    user: Dict[str, Any],
    config: Config,
):
    tg_user = message.from_user
    if not tg_user:
        return

    is_admin = config.is_admin(tg_user.id) or user.get("role") == Role.OWNER.value
    if not is_admin:
        await message.answer("⛔ Данный раздел доступен только администраторам и владельцу.")
        return

    from src.broadcast import auth_manager

    status = auth_manager.get_status(config.DB_PATH)
    target_url = config.WEBAPP_BASE_URL
    if target_url and config.ADMIN_TOKEN:
        sep = "&" if "?" in target_url else "?"
        target_url = f"{target_url}{sep}token={config.ADMIN_TOKEN}#tabBroadcast"

    if status.get("connected"):
        name = status.get("first_name", "Telegram User")
        uname = f"@{status['username']}" if status.get("username") else "—"
        phone = status.get("phone", "—")
        text = (
            f"📢 **Управление рассылками (Telegram Userbot)**\n\n"
            f"🟢 **Статус:** Подключен\n"
            f"👤 **Аккаунт:** {name} ({uname})\n"
            f"📱 **Телефон:** `{phone}`\n\n"
            f"🎯 Вы можете выбирать сегменты воронки YouGile CRM, настраивать шаблоны с тегом `{{name}}` "
            f"и запускать безопасную отправку сообщений с рандомизированными паузами (15–35 сек).\n\n"
            f"Нажмите кнопку ниже, чтобы открыть панель управления рассылками."
        )
        btn_text = "🚀 Открыть рассылки"
    else:
        text = (
            f"📢 **Управление рассылками (Telegram Userbot)**\n\n"
            f"⚪ **Статус:** Не подключен\n\n"
            f"Для запуска персональных рассылок по сделкам и сегментам CRM необходимо авторизовать "
            f"ваш личный Telegram-аккаунт через WebApp (ввод номера + код из Telegram).\n\n"
            f"Все сессии хранятся изолированно и безопасно на вашем сервере."
        )
        btn_text = "🔑 Подключить Userbot"

    kb = None
    if target_url:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=btn_text, web_app=WebAppInfo(url=target_url))]
            ]
        )

    await message.answer(text, reply_markup=kb, parse_mode="Markdown")


@router.message(F.text)
async def handle_user_text_query(
    message: Message,
    user: Dict[str, Any],
    agent: AIAgent,
):
    """Pass general natural language queries to the AI Agent."""
    prompt = message.text or ""
    wait_msg = await message.answer("⏳ Анализирую запрос через Antigravity...")

    try:
        reply = await agent.process_user_query(user, prompt)
        formatted_reply = normalize_telegram_markdown(reply)
        try:
            await wait_msg.edit_text(formatted_reply, parse_mode="Markdown")
        except Exception as pe:
            logger.warning(f"Telegram Markdown parse failed: {pe}, falling back to plain text")
            await wait_msg.edit_text(reply)
    except Exception as e:
        logger.error(f"Error handling query: {e}")
        await wait_msg.edit_text(f"⚠️ Ошибка обработки запроса: {e}")
