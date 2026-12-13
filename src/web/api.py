import asyncio
import uuid
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from src import db
from src.broadcast import auth_manager, broadcast_engine
from src.config import Config
from src.dadata_client import DaDataClient
from src.mcp_client import YouGileMCPClient
from src.rbac import Role
from src.web.auth import validate_telegram_init_data
from src.yougile_client import STAGE_NAMES_BY_ID

api_router = APIRouter(prefix="/api")


def verify_admin_request(
    config: Config,
    x_telegram_init_data: Optional[str] = Header(None, alias="X-Telegram-Init-Data"),
    x_admin_token: Optional[str] = Header(None, alias="X-Admin-Token"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
) -> dict:
    # 1. Check direct token (browser login / query param / localStorage)
    token = x_admin_token
    if not token and authorization:
        if authorization.startswith("Bearer "):
            token = authorization[7:].strip()
        else:
            token = authorization.strip()

    if token and config.ADMIN_TOKEN and token == config.ADMIN_TOKEN:
        return {"id": config.ADMIN_TG_ID, "username": "admin", "full_name": "Владелец", "role": "owner"}

    # 2. Check Telegram WebApp initData
    if x_telegram_init_data:
        user = validate_telegram_init_data(x_telegram_init_data, config.BOT_TOKEN)
        if user and config.is_admin(int(user.get("id", 0))):
            user["role"] = "owner"
            return user
        if user:
            raise HTTPException(status_code=403, detail="Forbidden: admin access required")

    raise HTTPException(
        status_code=401,
        detail="Требуется авторизация (Telegram WebApp или Admin Token)"
    )


class AddUserRequest(BaseModel):
    telegram_id: int
    full_name: str
    username: Optional[str] = None
    role: str = Role.MANAGER.value


class UpdateRoleRequest(BaseModel):
    telegram_id: int
    role: str


class UpdateStatusRequest(BaseModel):
    telegram_id: int
    is_active: bool


class CreateInviteRequest(BaseModel):
    role: str = Role.MANAGER.value
    duration_hours: int = 48


class UserbotSettingsRequest(BaseModel):
    api_id: Optional[int] = None
    api_hash: Optional[str] = None


class SendCodeRequest(BaseModel):
    phone: str


class SignInRequest(BaseModel):
    phone: str
    code: str
    phone_code_hash: str
    password: Optional[str] = None


class PreviewBroadcastRequest(BaseModel):
    stage_id: Optional[str] = None
    template: str
    max_count: Optional[int] = 30


class StartBroadcastRequest(BaseModel):
    title: Optional[str] = None
    stage_id: Optional[str] = None
    template: str
    delay_min: int = 15
    delay_max: int = 35
    max_batch_size: int = 30


def setup_routes(config: Config, mcp: YouGileMCPClient, dadata: Optional[Any] = None):
    def get_auth(
        h_init: Optional[str] = Header(None, alias="X-Telegram-Init-Data"),
        h_admin: Optional[str] = Header(None, alias="X-Admin-Token"),
        h_auth: Optional[str] = Header(None, alias="Authorization"),
    ) -> dict:
        return verify_admin_request(config, h_init, h_admin, h_auth)

    @api_router.get("/me")
    async def get_me(auth: dict = Depends(get_auth)):
        return {
            "user": auth,
            "bot_username": config.BOT_USERNAME,
        }

    @api_router.get("/users")
    async def get_users(auth: dict = Depends(get_auth)):
        users = db.list_users(config.DB_PATH)
        return {"users": users}

    @api_router.post("/users/add")
    async def add_user(
        payload: AddUserRequest,
        auth: dict = Depends(get_auth),
    ):
        user = db.add_or_update_user(
            config.DB_PATH,
            telegram_id=payload.telegram_id,
            full_name=payload.full_name,
            username=payload.username,
            role=payload.role,
        )
        return {"success": True, "user": user}

    @api_router.post("/users/role")
    async def change_role(
        payload: UpdateRoleRequest,
        auth: dict = Depends(get_auth),
    ):
        ok = db.update_user_role(config.DB_PATH, payload.telegram_id, payload.role)
        return {"success": ok}

    @api_router.post("/users/status")
    async def change_status(
        payload: UpdateStatusRequest,
        auth: dict = Depends(get_auth),
    ):
        ok = db.set_user_status(config.DB_PATH, payload.telegram_id, payload.is_active)
        return {"success": ok}

    @api_router.delete("/users/{telegram_id}")
    async def remove_user(
        telegram_id: int,
        auth: dict = Depends(get_auth),
    ):
        if telegram_id == config.ADMIN_TG_ID:
            raise HTTPException(status_code=400, detail="Cannot delete owner")
        ok = db.delete_user(config.DB_PATH, telegram_id)
        return {"success": ok}

    @api_router.post("/invites")
    async def make_invite(
        payload: CreateInviteRequest,
        auth: dict = Depends(get_auth),
    ):
        token = db.create_invite(
            config.DB_PATH,
            role=payload.role,
            created_by=config.ADMIN_TG_ID,
            duration_hours=payload.duration_hours,
        )
        bot_username = config.BOT_USERNAME or "bot"
        return {
            "success": True,
            "token": token,
            "invite_param": f"inv_{token}",
            "bot_username": bot_username,
            "invite_url": f"https://t.me/{bot_username}?start=inv_{token}",
        }

    @api_router.get("/audit")
    async def get_audit(auth: dict = Depends(get_auth)):
        logs = db.get_audit_logs(config.DB_PATH, limit=50)
        return {"logs": logs}

    @api_router.get("/yougile/summary")
    async def get_yougile_summary(auth: dict = Depends(get_auth)):
        funnels = await mcp.call_tool("crm_list_funnels", {})
        tree = await mcp.call_tool("get_project_tree", {})
        return {
            "funnels": funnels.get("data", {}),
            "projects": tree.get("data", {}),
        }

    @api_router.get("/dadata/party")
    async def get_dadata_party(query: str, auth: dict = Depends(get_auth)):
        if not dadata:
            raise HTTPException(status_code=500, detail="DaData client not configured")
        party = await dadata.find_first(query)
        if not party:
            return {"found": False, "party": None}
        return {"found": True, "party": party}

    # -------------------------------------------------------------
    # Userbot Auth & Settings Endpoints
    # -------------------------------------------------------------
    @api_router.get("/userbot/settings")
    async def get_userbot_settings(auth: dict = Depends(get_auth)):
        api_id, api_hash = auth_manager.get_api_credentials(config, config.DB_PATH)
        return {
            "api_id": api_id,
            "api_hash_configured": bool(api_hash),
        }

    @api_router.post("/userbot/settings")
    async def save_userbot_settings(payload: UserbotSettingsRequest, auth: dict = Depends(get_auth)):
        db.set_userbot_setting(
            config.DB_PATH, "telegram_api_id", str(payload.api_id) if payload.api_id else None
        )
        db.set_userbot_setting(
            config.DB_PATH, "telegram_api_hash", payload.api_hash.strip() if payload.api_hash else None
        )
        return {"success": True}

    @api_router.get("/userbot/status")
    async def get_userbot_status(auth: dict = Depends(get_auth)):
        status = auth_manager.get_status(config.DB_PATH)
        api_id, api_hash = auth_manager.get_api_credentials(config, config.DB_PATH)
        status["credentials_configured"] = bool(api_id and api_hash)
        return status

    @api_router.post("/userbot/send-code")
    async def userbot_send_code(payload: SendCodeRequest, auth: dict = Depends(get_auth)):
        try:
            res = await auth_manager.send_code(payload.phone, config, config.DB_PATH)
            return res
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

    @api_router.post("/userbot/sign-in")
    async def userbot_sign_in(payload: SignInRequest, auth: dict = Depends(get_auth)):
        try:
            res = await auth_manager.sign_in(
                phone=payload.phone,
                code=payload.code,
                phone_code_hash=payload.phone_code_hash,
                password=payload.password,
                config=config,
                db_path=config.DB_PATH,
            )
            return res
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

    @api_router.post("/userbot/disconnect")
    async def userbot_disconnect(auth: dict = Depends(get_auth)):
        ok = auth_manager.disconnect(config.DB_PATH)
        return {"success": ok}

    # -------------------------------------------------------------
    # Broadcast Campaign Endpoints
    # -------------------------------------------------------------
    @api_router.get("/broadcast/segments")
    async def get_broadcast_segments(auth: dict = Depends(get_auth)):
        try:
            segments = await broadcast_engine.get_segments_summary(mcp)
            return {"segments": segments}
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Ошибка загрузки этапов YouGile: {e}")

    @api_router.post("/broadcast/preview")
    async def preview_broadcast(payload: PreviewBroadcastRequest, auth: dict = Depends(get_auth)):
        try:
            recipients = await broadcast_engine.get_recipients(mcp, payload.stage_id)
            sample_name = recipients[0]["name"] if recipients else "Алексей"
            sample_stage = recipients[0]["stage_name"] if recipients else "Первое касание"
            sample_msg = payload.template.replace("{name}", sample_name).replace("{stage}", sample_stage)
            return {
                "total_count": len(recipients),
                "sample_message": sample_msg,
                "recipients": recipients[: payload.max_count or 30],
            }
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Ошибка предпросмотра: {e}")

    @api_router.post("/broadcast/start")
    async def start_broadcast(payload: StartBroadcastRequest, auth: dict = Depends(get_auth)):
        # Verify userbot is connected
        bot_status = auth_manager.get_status(config.DB_PATH)
        if not bot_status.get("connected"):
            raise HTTPException(
                status_code=400,
                detail="Юзербот не подключен! Сначала авторизуйте Telegram аккаунт вверху вкладки."
            )

        if not payload.template.strip():
            raise HTTPException(status_code=400, detail="Текст шаблона сообщения не может быть пустым")

        stage_id = payload.stage_id if payload.stage_id and payload.stage_id != "all" else None
        stage_name = STAGE_NAMES_BY_ID.get(stage_id, "Все этапы CRM") if stage_id else "Все этапы CRM"

        recipients = await broadcast_engine.get_recipients(mcp, stage_id)
        if not recipients:
            raise HTTPException(status_code=400, detail="В выбранном сегменте нет контактов с @username или телефоном")

        campaign_id = str(uuid.uuid4())[:8]
        title = payload.title or f"Рассылка «{stage_name}» ({len(recipients)} контактов)"

        # Save campaign record
        db.create_broadcast_campaign(
            db_path=config.DB_PATH,
            campaign_id=campaign_id,
            title=title,
            stage_id=stage_id,
            stage_name=stage_name,
            message_template=payload.template,
            total_count=min(len(recipients), payload.max_batch_size),
            created_by=auth.get("id", config.ADMIN_TG_ID),
        )

        # Launch background task
        task = asyncio.create_task(
            broadcast_engine.run_broadcast_job(
                campaign_id=campaign_id,
                yougile=mcp,
                config=config,
                db_path=config.DB_PATH,
                stage_id=stage_id,
                stage_name=stage_name,
                template=payload.template,
                delay_min=payload.delay_min,
                delay_max=payload.delay_max,
                max_batch_size=payload.max_batch_size,
            )
        )
        broadcast_engine._active_tasks[campaign_id] = task

        return {
            "success": True,
            "campaign_id": campaign_id,
            "title": title,
            "total_recipients": min(len(recipients), payload.max_batch_size),
        }

    @api_router.get("/broadcast/campaigns")
    async def list_campaigns(auth: dict = Depends(get_auth)):
        campaigns = db.list_broadcast_campaigns(config.DB_PATH, limit=20)
        return {"campaigns": campaigns}

    @api_router.get("/broadcast/campaigns/{campaign_id}/logs")
    async def get_campaign_logs(campaign_id: str, auth: dict = Depends(get_auth)):
        campaign = db.get_broadcast_campaign(config.DB_PATH, campaign_id)
        if not campaign:
            raise HTTPException(status_code=404, detail="Кампания не найдена")
        logs = db.get_broadcast_campaign_logs(config.DB_PATH, campaign_id, limit=200)
        return {"campaign": campaign, "logs": logs}

    @api_router.post("/broadcast/campaigns/{campaign_id}/cancel")
    async def cancel_campaign(campaign_id: str, auth: dict = Depends(get_auth)):
        ok = broadcast_engine.cancel_campaign(campaign_id)
        return {"success": ok}

    return api_router

