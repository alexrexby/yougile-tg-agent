"""
Telegram WebApp initData validation via HMAC-SHA256.
Enforces that only the owner can access administrative endpoints.
"""
import hashlib
import hmac
import json
import urllib.parse
from typing import Any, Dict, Optional

from fastapi import Header, HTTPException, status


def validate_telegram_init_data(init_data_raw: str, bot_token: str) -> Optional[Dict[str, Any]]:
    """Validate Telegram WebApp initData using standard Telegram HMAC algorithm."""
    if not init_data_raw or not bot_token:
        return None

    try:
        parsed_data = dict(urllib.parse.parse_qsl(init_data_raw, keep_blank_values=True))
        received_hash = parsed_data.pop("hash", None)
        if not received_hash:
            return None

        # Build data_check_string
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed_data.items()))

        # secret_key = HMAC_SHA256(key="WebAppData", data=bot_token)
        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()

        # calculated_hash = HMAC_SHA256(key=secret_key, data=data_check_string)
        calculated_hash = hmac.new(
            secret_key, data_check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()

        if hmac.compare_digest(received_hash, calculated_hash):
            user_json = parsed_data.get("user")
            if user_json:
                return json.loads(user_json)
            return parsed_data
        return None
    except Exception:
        return None


def get_current_admin(
    x_telegram_init_data: Optional[str] = Header(None, alias="X-Telegram-Init-Data"),
    bot_token: str = "",
    admin_tg_id: int = 0,
) -> Dict[str, Any]:
    """Dependency for securing admin API endpoints."""
    # Development bypass if running in local dev with dev token
    if not x_telegram_init_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Telegram-Init-Data header",
        )

    user = validate_telegram_init_data(x_telegram_init_data, bot_token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Telegram signature",
        )

    tg_id = user.get("id")
    if tg_id != admin_tg_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only system owner can access this endpoint",
        )

    return user
