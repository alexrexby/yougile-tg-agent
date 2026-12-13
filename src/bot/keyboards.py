"""
Telegram reply and inline keyboards customized per role.
"""
from typing import Optional
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    WebAppInfo,
)

from src.rbac import Role


def get_main_keyboard(
    role: str,
    webapp_url: Optional[str] = None,
    can_create_invite: bool = False,
    is_admin: bool = False,
    admin_token: Optional[str] = None,
) -> ReplyKeyboardMarkup:
    """Build persistent reply keyboard based on user role and permissions."""
    rows = []

    if role == Role.OWNER.value or is_admin:
        target_webapp_url = webapp_url
        if webapp_url and admin_token:
            sep = "&" if "?" in webapp_url else "?"
            target_webapp_url = f"{webapp_url}{sep}token={admin_token}"

        admin_button = (
            KeyboardButton(text="⚙️ Админ-панель", web_app=WebAppInfo(url=target_webapp_url))
            if target_webapp_url
            else KeyboardButton(text="⚙️ Управление командой")
        )
        broadcast_url = f"{target_webapp_url}#tabBroadcast" if target_webapp_url else None
        broadcast_button = (
            KeyboardButton(text="📢 Рассылка (Userbot)", web_app=WebAppInfo(url=broadcast_url))
            if broadcast_url
            else KeyboardButton(text="📢 Рассылка (Userbot)")
        )
        rows.append([admin_button, broadcast_button])
        rows.append([KeyboardButton(text="📊 Сводка CRM"), KeyboardButton(text="🔍 Поиск по ИНН")])
        rows.append([KeyboardButton(text="🔗 Создать инвайт"), KeyboardButton(text="📋 Проекты YouGile")])


    elif role == Role.MANAGER.value:
        rows.append([KeyboardButton(text="📊 Сводка CRM"), KeyboardButton(text="🔍 Поиск по ИНН")])
        if can_create_invite:
            rows.append([KeyboardButton(text="➕ Новая сделка"), KeyboardButton(text="🔗 Создать инвайт")])
            rows.append([KeyboardButton(text="📋 Задачи YouGile"), KeyboardButton(text="📖 База знаний")])
        else:
            rows.append([KeyboardButton(text="➕ Новая сделка"), KeyboardButton(text="📖 База знаний")])
            rows.append([KeyboardButton(text="📋 Задачи YouGile")])

    else:  # intern
        if can_create_invite:
            rows.append([KeyboardButton(text="🔍 Поиск по ИНН"), KeyboardButton(text="🔗 Создать инвайт")])
        else:
            rows.append([KeyboardButton(text="🔍 Поиск по ИНН"), KeyboardButton(text="📋 Просмотр задач")])
        rows.append([KeyboardButton(text="📖 База знаний")])

    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
        is_persistent=True,
    )


def get_party_deal_keyboard(inn: str) -> InlineKeyboardMarkup:
    """Inline keyboard for company card with deal creation action."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Создать сделку в YouGile",
                    callback_data=f"deal_inn:{inn}",
                )
            ]
        ]
    )


def get_confirmation_keyboard(action_id: str) -> InlineKeyboardMarkup:
    """Inline confirmation for destructive actions."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Да, выполнить", callback_data=f"confirm:{action_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Отмена", callback_data=f"cancel:{action_id}"
                ),
            ]
        ]
    )
