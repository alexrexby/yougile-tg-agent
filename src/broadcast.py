"""
Userbot Management and Broadcast Engine for Telegram via Telethon MTProto.
Provides safe, personalized broadcasts by CRM segments with spam-block protection.
"""
import asyncio
import logging
import random
import re
import time
import uuid
from typing import Any, Dict, List, Optional, Set

from telethon import TelegramClient
from telethon.errors import (
    FloodWaitError,
    PeerFloodError,
    PhoneNumberInvalidError,
    PhonePasswordFloodError,
    SessionPasswordNeededError,
    UserPrivacyRestrictedError,
)
from telethon.sessions import StringSession
from telethon.tl.functions.contacts import ImportContactsRequest
from telethon.tl.types import InputPhoneContact

from src import db
from src.config import Config
from src.yougile_client import STAGE_NAMES_BY_ID, STAGES_MAP, YouGileClient

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Contact Extraction Helpers
# ---------------------------------------------------------------------------
def normalize_phone(raw: str) -> Optional[str]:
    """Clean and normalize Russian/CIS phone numbers to +7XXXXXXXXXX format."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11:
        if digits.startswith("8"):
            digits = "7" + digits[1:]
        if digits.startswith("7"):
            return f"+{digits}"
    elif len(digits) == 10:
        if digits.startswith("7"):
            return f"+{digits}"
        return f"+7{digits}"
    elif len(digits) > 10 and digits.startswith("7"):
        return f"+{digits[:11]}"
    return None


def extract_contact_info(title: str, description: Optional[str] = None) -> Dict[str, Any]:
    """
    Extract contact name, phone, and telegram username from deal title and description.
    Example title: "Мария (+79000000000) @client_name"
    """
    text_corpus = f"{title}\n{description or ''}"

    # 1. Search for phone number
    phone = None
    phone_match = re.search(r"(?:\+?7|8)?[\s\-\(]*(\d{3})[\s\-\)]*(\d{2,3})[\s\-]*(\d{2})[\s\-]*(\d{2})", text_corpus)
    if not phone_match:
        phone_match = re.search(r"\+?\d{10,12}", text_corpus)

    if phone_match:
        phone = normalize_phone(phone_match.group(0))

    # 2. Search for Telegram username
    username = None
    # match @username or t.me/username
    user_match = re.search(r"(?:@|t\.me/)([a-zA-Z0-9_]{4,32})", text_corpus)
    if user_match:
        username = f"@{user_match.group(1).lstrip('@')}"

    # 3. Clean Name from Title
    clean_name = title
    if user_match:
        clean_name = clean_name.replace(user_match.group(0), "")
    if phone_match:
        clean_name = clean_name.replace(phone_match.group(0), "")

    # Strip any leftover standalone phone digit chunks from name
    clean_name = re.sub(r"\+?\d[\d\s\-\(\)]{6,}\d", "", clean_name)
    # Strip symbols, parentheses, quotes
    clean_name = re.sub(r"[\(\)\[\]\{\}\<\>\"\'\|\:\,\-\+]", " ", clean_name)
    clean_name = re.sub(r"\s+", " ", clean_name).strip()
    if not clean_name:
        clean_name = "Друг"

    target = username or phone
    target_type = "username" if username else ("phone" if phone else None)

    return {
        "name": clean_name,
        "phone": phone,
        "username": username,
        "target": target,
        "target_type": target_type,
    }


# ---------------------------------------------------------------------------
# Userbot Auth Manager
# ---------------------------------------------------------------------------
class UserbotAuthManager:
    """Manages Telethon phone authorization flow and sessions."""

    def __init__(self):
        # Temporary storage for clients during 2-step auth
        self._pending_clients: Dict[str, Dict[str, Any]] = {}

    def get_api_credentials(self, config: Config, db_path: str) -> tuple[Optional[int], Optional[str]]:
        """Get Telegram API credentials from SQLite settings or config fallback."""
        settings = db.get_userbot_settings(db_path)
        api_id_val = settings.get("telegram_api_id")
        api_hash_val = settings.get("telegram_api_hash")

        api_id = int(api_id_val) if api_id_val and str(api_id_val).isdigit() else config.TELEGRAM_API_ID
        api_hash = str(api_hash_val).strip() if api_hash_val else config.TELEGRAM_API_HASH
        return api_id, api_hash

    async def send_code(self, phone: str, config: Config, db_path: str) -> Dict[str, Any]:
        """Request Telegram confirmation code via MTProto."""
        clean_phone = normalize_phone(phone)
        if not clean_phone:
            raise ValueError(f"Некорректный номер телефона: {phone}. Формат: +79991234567")

        api_id, api_hash = self.get_api_credentials(config, db_path)
        if not api_id or not api_hash:
            raise ValueError(
                "Не настроены TELEGRAM_API_ID и TELEGRAM_API_HASH. "
                "Получите их на https://my.telegram.org и сохраните в настройках рассылок."
            )

        # Create temporary Telethon client with in-memory string session
        client = TelegramClient(StringSession(), api_id, api_hash)
        await client.connect()

        try:
            code_req = await client.send_code_request(clean_phone)
            self._pending_clients[clean_phone] = {
                "client": client,
                "phone_code_hash": code_req.phone_code_hash,
                "created_at": time.time(),
            }
            logger.info(f"Userbot code sent to {clean_phone}")
            return {
                "success": True,
                "phone": clean_phone,
                "phone_code_hash": code_req.phone_code_hash,
                "message": f"Код подтверждения отправлен в Telegram на номер {clean_phone}",
            }
        except PhoneNumberInvalidError:
            await client.disconnect()
            raise ValueError(f"Номер {clean_phone} не зарегистрирован в Telegram")
        except FloodWaitError as e:
            await client.disconnect()
            raise ValueError(f"Telegram FloodWait: повторите попытку через {e.seconds} секунд")
        except Exception as e:
            await client.disconnect()
            logger.error(f"Failed to send code to {clean_phone}: {e}")
            raise ValueError(f"Ошибка отправки кода: {str(e)}")

    async def sign_in(
        self,
        phone: str,
        code: str,
        phone_code_hash: str,
        password: Optional[str],
        config: Config,
        db_path: str,
    ) -> Dict[str, Any]:
        """Verify confirmation code and optional 2FA password, save active session."""
        clean_phone = normalize_phone(phone) or phone.strip()
        pending = self._pending_clients.get(clean_phone)

        api_id, api_hash = self.get_api_credentials(config, db_path)
        if not api_id or not api_hash:
            raise ValueError("TELEGRAM_API_ID и TELEGRAM_API_HASH не настроены")

        if pending and pending.get("client"):
            client = pending["client"]
            if not client.is_connected():
                await client.connect()
        else:
            client = TelegramClient(StringSession(), api_id, api_hash)
            await client.connect()

        try:
            try:
                # 1. Sign in with code
                await client.sign_in(phone=clean_phone, code=code.strip(), phone_code_hash=phone_code_hash)
            except SessionPasswordNeededError:
                if not password:
                    # Save client for subsequent 2FA step
                    self._pending_clients[clean_phone] = {
                        "client": client,
                        "phone_code_hash": phone_code_hash,
                        "created_at": time.time(),
                    }
                    return {
                        "success": False,
                        "needs_2fa": True,
                        "message": "Для аккаунта включена двухфакторная аутентификация. Введите 2FA-пароль.",
                    }
                # 2. Complete 2FA password sign-in
                await client.sign_in(password=password.strip())

            # Signed in successfully
            me = await client.get_me()
            session_str = client.session.save()

            # Save in SQLite database
            db.save_userbot_session(
                db_path=db_path,
                telegram_id=me.id,
                phone=clean_phone,
                session_string=session_str,
                first_name=me.first_name,
                username=me.username,
            )

            # Cleanup pending
            self._pending_clients.pop(clean_phone, None)
            await client.disconnect()

            logger.info(f"Userbot successfully authorized: @{me.username} ({me.id})")
            return {
                "success": True,
                "needs_2fa": False,
                "user": {
                    "id": me.id,
                    "first_name": me.first_name,
                    "username": me.username,
                    "phone": clean_phone,
                },
                "message": f"Юзербот @{me.username or me.first_name} успешно подключен!",
            }
        except PhonePasswordFloodError:
            raise ValueError("Слишком много неверных попыток ввода 2FA пароля. Подождите некоторое время.")
        except Exception as e:
            logger.error(f"Sign-in failed for {clean_phone}: {e}")
            raise ValueError(f"Ошибка входа: {str(e)}")

    def get_status(self, db_path: str) -> Dict[str, Any]:
        """Return userbot connection status and account details."""
        session = db.get_userbot_session(db_path)
        if not session or not session.get("session_string"):
            return {"connected": False}
        return {
            "connected": True,
            "telegram_id": session["telegram_id"],
            "phone": session["phone"],
            "first_name": session["first_name"],
            "username": session["username"],
            "updated_at": session["updated_at"],
        }

    def disconnect(self, db_path: str) -> bool:
        """Disconnect and remove userbot session."""
        return db.delete_userbot_session(db_path)


# ---------------------------------------------------------------------------
# Broadcast Engine
# ---------------------------------------------------------------------------
class BroadcastEngine:
    """Orchestrates sending messages to CRM segments via Telethon MTProto."""

    def __init__(self, auth_manager: UserbotAuthManager):
        self.auth_manager = auth_manager
        self._cancelled_campaigns: Set[str] = set()
        self._active_tasks: Dict[str, asyncio.Task] = {}

    async def get_segments_summary(self, yougile: YouGileClient) -> List[Dict[str, Any]]:
        """Fetch all stages and compute total & contactable deals count."""
        columns = await yougile.get_columns()
        segments = []

        for col in columns:
            col_id = col.get("id")
            title = col.get("title", "")
            stage_name = STAGE_NAMES_BY_ID.get(col_id, title)

            tasks = await yougile.get_tasks(col_id, limit=200)
            valid_contacts = 0
            username_count = 0
            phone_count = 0

            for t in tasks:
                c = extract_contact_info(t.get("title", ""), t.get("description", ""))
                if c.get("target"):
                    valid_contacts += 1
                    if c["target_type"] == "username":
                        username_count += 1
                    elif c["target_type"] == "phone":
                        phone_count += 1

            segments.append({
                "id": col_id,
                "title": title,
                "display_name": stage_name,
                "total_tasks": len(tasks),
                "valid_contacts": valid_contacts,
                "username_count": username_count,
                "phone_count": phone_count,
            })

        return segments

    async def get_recipients(
        self,
        yougile: YouGileClient,
        stage_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Extract deduplicated list of recipients from a stage or entire board."""
        tasks: List[Dict[str, Any]] = []

        if stage_id and stage_id != "all":
            col_tasks = await yougile.get_tasks(stage_id, limit=200)
            stage_title = STAGE_NAMES_BY_ID.get(stage_id, "Выбранный этап")
            for t in col_tasks:
                t["_stage_id"] = stage_id
                t["_stage_name"] = stage_title
            tasks.extend(col_tasks)
        else:
            columns = await yougile.get_columns()
            for col in columns:
                cid = col.get("id")
                stitle = STAGE_NAMES_BY_ID.get(cid, col.get("title", ""))
                col_tasks = await yougile.get_tasks(cid, limit=200)
                for t in col_tasks:
                    t["_stage_id"] = cid
                    t["_stage_name"] = stitle
                tasks.extend(col_tasks)

        recipients = []
        seen_targets = set()

        for t in tasks:
            info = extract_contact_info(t.get("title", ""), t.get("description", ""))
            target = info.get("target")
            if not target or target in seen_targets:
                continue

            seen_targets.add(target)
            recipients.append({
                "task_id": t.get("id"),
                "task_title": t.get("title"),
                "name": info["name"],
                "target": target,
                "target_type": info["target_type"],
                "phone": info["phone"],
                "username": info["username"],
                "stage_id": t.get("_stage_id"),
                "stage_name": t.get("_stage_name"),
            })

        return recipients

    def cancel_campaign(self, campaign_id: str) -> bool:
        """Mark campaign as cancelled to stop execution loop."""
        self._cancelled_campaigns.add(campaign_id)
        if campaign_id in self._active_tasks:
            self._active_tasks[campaign_id].cancel()
            return True
        return False

    async def run_broadcast_job(
        self,
        campaign_id: str,
        yougile: YouGileClient,
        config: Config,
        db_path: str,
        stage_id: Optional[str],
        stage_name: Optional[str],
        template: str,
        delay_min: int = 15,
        delay_max: int = 35,
        max_batch_size: int = 30,
    ) -> None:
        """Background execution worker for broadcating via Telethon."""
        logger.info(f"Starting broadcast campaign {campaign_id} (stage: {stage_name})")

        session_row = db.get_userbot_session(db_path)
        if not session_row:
            db.update_broadcast_campaign_progress(
                db_path, campaign_id, 0, 0, 0, status="failed", completed=True
            )
            logger.error(f"Campaign {campaign_id} aborted: Userbot is not connected")
            return

        api_id, api_hash = self.auth_manager.get_api_credentials(config, db_path)
        if not api_id or not api_hash:
            db.update_broadcast_campaign_progress(
                db_path, campaign_id, 0, 0, 0, status="failed", completed=True
            )
            logger.error(f"Campaign {campaign_id} aborted: API ID/Hash missing")
            return

        # Fetch recipients
        all_recipients = await self.get_recipients(yougile, stage_id)
        # Limit batch size to protect user's account from spam block
        recipients = all_recipients[:max_batch_size]

        db.update_broadcast_campaign_progress(
            db_path, campaign_id, 0, 0, 0, status="in_progress"
        )

        client = TelegramClient(StringSession(session_row["session_string"]), api_id, api_hash)
        await client.connect()

        if not await client.is_user_authorized():
            logger.error(f"Campaign {campaign_id}: Userbot session is invalid or expired")
            db.update_broadcast_campaign_progress(
                db_path, campaign_id, 0, 0, 0, status="failed", completed=True
            )
            await client.disconnect()
            return

        sent_count = 0
        failed_count = 0
        skipped_count = 0

        try:
            for i, r in enumerate(recipients):
                # Check for user cancellation
                if campaign_id in self._cancelled_campaigns:
                    logger.info(f"Campaign {campaign_id} cancelled by user")
                    db.update_broadcast_campaign_progress(
                        db_path,
                        campaign_id,
                        sent_count,
                        failed_count,
                        skipped_count,
                        status="cancelled",
                        completed=True,
                    )
                    break

                target = r["target"]
                name = r["name"]
                target_type = r["target_type"]

                # Personalize template
                personalized_text = template.replace("{name}", name).replace("{stage}", r.get("stage_name", ""))

                try:
                    # Send message
                    if target_type == "username":
                        await client.send_message(target, personalized_text)
                    elif target_type == "phone":
                        # Import phone contact to resolve Telegram entity
                        contact = InputPhoneContact(
                            client_id=random.randint(10000, 99999),
                            phone=target,
                            first_name=name or "Контакт",
                            last_name="",
                        )
                        imported = await client(ImportContactsRequest([contact]))
                        if imported.users:
                            await client.send_message(imported.users[0], personalized_text)
                        else:
                            raise ValueError(f"Номер {target} не найден в Telegram")
                    else:
                        raise ValueError("Отсутствует @username или телефон")

                    sent_count += 1
                    db.log_broadcast_entry(
                        db_path, campaign_id, recipient_target=target, recipient_name=name, status="sent"
                    )
                    logger.info(f"[{i+1}/{len(recipients)}] Message sent to {target} ({name})")

                except PeerFloodError:
                    # Telegram warns of spam flood: STOP IMMEDIATELY TO PROTECT ACCOUNT!
                    logger.critical(
                        f"CRITICAL: PeerFloodError received from Telegram for userbot! Aborting campaign {campaign_id}."
                    )
                    failed_count += 1
                    db.log_broadcast_entry(
                        db_path,
                        campaign_id,
                        recipient_target=target,
                        recipient_name=name,
                        status="failed",
                        error_text="Telegram PeerFlood: лимит отправки сообщений. Кампания остановлена для защиты аккаунта.",
                    )
                    db.update_broadcast_campaign_progress(
                        db_path,
                        campaign_id,
                        sent_count,
                        failed_count,
                        skipped_count,
                        status="stopped_by_telegram_limit",
                        completed=True,
                    )
                    break

                except UserPrivacyRestrictedError:
                    skipped_count += 1
                    db.log_broadcast_entry(
                        db_path,
                        campaign_id,
                        recipient_target=target,
                        recipient_name=name,
                        status="skipped",
                        error_text="Приватность пользователя запрещает входящие сообщения",
                    )
                    logger.warning(f"User {target} restricted incoming messages (skipped)")

                except FloodWaitError as fe:
                    logger.warning(f"FloodWaitError: {fe.seconds}s on {target}")
                    if fe.seconds > 60:
                        failed_count += 1
                        db.log_broadcast_entry(
                            db_path,
                            campaign_id,
                            recipient_target=target,
                            recipient_name=name,
                            status="failed",
                            error_text=f"FloodWait {fe.seconds}s: пауза слишком велика",
                        )
                        break
                    else:
                        await asyncio.sleep(fe.seconds + 2)
                        # retry once
                        try:
                            await client.send_message(target, personalized_text)
                            sent_count += 1
                            db.log_broadcast_entry(
                                db_path, campaign_id, recipient_target=target, recipient_name=name, status="sent"
                            )
                        except Exception as retry_err:
                            failed_count += 1
                            db.log_broadcast_entry(
                                db_path,
                                campaign_id,
                                recipient_target=target,
                                recipient_name=name,
                                status="failed",
                                error_text=str(retry_err),
                            )

                except Exception as err:
                    failed_count += 1
                    db.log_broadcast_entry(
                        db_path,
                        campaign_id,
                        recipient_target=target,
                        recipient_name=name,
                        status="failed",
                        error_text=str(err),
                    )
                    logger.error(f"Failed to send to {target}: {err}")

                # Update live stats in DB
                db.update_broadcast_campaign_progress(
                    db_path, campaign_id, sent_count, failed_count, skipped_count, status="in_progress"
                )

                # Delay before next message (flood prevention)
                if i < len(recipients) - 1:
                    sleep_time = random.uniform(delay_min, delay_max)
                    logger.debug(f"Sleeping {sleep_time:.1f}s before next recipient")
                    await asyncio.sleep(sleep_time)

            # Campaign complete if not cancelled or broken early
            if campaign_id not in self._cancelled_campaigns:
                db.update_broadcast_campaign_progress(
                    db_path,
                    campaign_id,
                    sent_count,
                    failed_count,
                    skipped_count,
                    status="completed",
                    completed=True,
                )
                logger.info(
                    f"Campaign {campaign_id} finished: {sent_count} sent, {failed_count} failed, {skipped_count} skipped."
                )

        except asyncio.CancelledError:
            logger.info(f"Campaign {campaign_id} background task was cancelled")
            db.update_broadcast_campaign_progress(
                db_path, campaign_id, sent_count, failed_count, skipped_count, status="cancelled", completed=True
            )
        finally:
            self._active_tasks.pop(campaign_id, None)
            self._cancelled_campaigns.discard(campaign_id)
            await client.disconnect()


# Global Singleton instances
auth_manager = UserbotAuthManager()
broadcast_engine = BroadcastEngine(auth_manager)
