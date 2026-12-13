"""
Middleware for Telegram Bot.
Enforces authentication, status check, and audit logging.
"""
import logging
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Message, CallbackQuery

from src import db

logger = logging.getLogger(__name__)


class AuthAndAuditMiddleware(BaseMiddleware):
    def __init__(self, db_path: str):
        super().__init__()
        self.db_path = db_path

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        from_user = None
        text_content = ""

        if isinstance(event, Message):
            from_user = event.from_user
            text_content = event.text or ("[Голосовое сообщение]" if event.voice or event.audio else "")
        elif isinstance(event, CallbackQuery):
            from_user = event.from_user
            text_content = event.data or ""

        if not from_user:
            return await handler(event, data)

        tg_id = from_user.id
        user = db.get_user(self.db_path, tg_id)

        # Allow /start with invite token through even if user not yet registered
        if text_content.startswith("/start inv_"):
            data["user"] = None
            return await handler(event, data)

        if not user:
            # Check if this message was sent to private chat
            if isinstance(event, Message):
                await event.answer(
                    "🔒 **Доступ ограничен**\n\n"
                    "Вы не зарегистрированы в корпоративной системе управления YouGile.\n"
                    "Для получения доступа запросите ссылку-приглашение у администратора.",
                    parse_mode="Markdown",
                )
            elif isinstance(event, CallbackQuery):
                await event.answer("🔒 Доступ ограничен. Вы не зарегистрированы.", show_alert=True)
            return

        if not user.get("is_active"):
            if isinstance(event, Message):
                await event.answer(
                    "⛔ **Доступ приостановлен**\n\n"
                    "Ваша учетная запись была отключена администратором.",
                    parse_mode="Markdown",
                )
            elif isinstance(event, CallbackQuery):
                await event.answer("⛔ Учетная запись отключена.", show_alert=True)
            return

        # User is active and authorized
        data["user"] = user

        # Log to audit trail
        if text_content:
            try:
                db.log_audit(
                    self.db_path,
                    telegram_id=tg_id,
                    action="message" if isinstance(event, Message) else "callback",
                    payload=text_content[:200],
                )
            except Exception as e:
                logger.error(f"Audit log error: {e}")

        return await handler(event, data)
