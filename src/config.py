"""
Application Configuration.
Secrets and organisation identifiers come only from the environment or .env.
"""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).resolve().parents[1]


def load_env_file(path: Path) -> None:
    """Load KEY=VALUE pairs. Existing process environment wins."""
    if not path.is_file():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


@dataclass
class Config:
    # Telegram Bot & Userbot MTProto
    BOT_TOKEN: str
    ADMIN_TG_ID: int
    ADMIN_TOKEN: str
    BOT_USERNAME: str
    ADMIN_TG_IDS: set
    TELEGRAM_API_ID: Optional[int]
    TELEGRAM_API_HASH: Optional[str]

    # YouGile MCP & REST API v2
    YOUGILE_ENDPOINT: str
    YOUGILE_AUTH_TOKEN: str
    YOUGILE_API_KEY: str
    YOUGILE_API_URL: str
    YOUGILE_PROJECT_ID: str
    YOUGILE_BOARD_ID: str

    # DaData
    DADATA_API_KEY: str

    # Google / Antigravity / Polza LLM
    GEMINI_API_KEY: Optional[str]
    GEMINI_MODEL: str
    POLZA_API_KEY: Optional[str]
    POLZA_BASE_URL: str
    LLM_MODEL: str

    # Web & Database
    HOST: str
    PORT: int
    DB_PATH: str
    WEBAPP_BASE_URL: str

    # Organisation labels. Column IDs live in FUNNEL_FILE, not in code.
    CRM_PROJECT_NAME: str
    FUNNEL_NAME: str
    FUNNEL_FILE: str
    # tools — цикл вызова YouGile из этого репозитория. agy — локальный CLI Antigravity.
    AGENT_BACKEND: str = "tools"

    def is_admin(self, telegram_id: int) -> bool:
        """Check if telegram ID has admin rights."""
        return telegram_id in self.ADMIN_TG_IDS

    def can_create_invites(self, telegram_id: int, role: Optional[str] = None) -> bool:
        """Check if user can generate invite links."""
        return telegram_id in self.ADMIN_TG_IDS or role == "owner"

    @classmethod
    def from_env(cls) -> "Config":
        load_env_file(ROOT_DIR / ".env")

        bot_token = os.getenv("BOT_TOKEN", "").strip()
        admin_tg_id_raw = os.getenv("ADMIN_TG_ID", "").strip()
        admin_tg_id = int(admin_tg_id_raw) if admin_tg_id_raw.isdigit() else 0
        admin_token = os.getenv("ADMIN_TOKEN", "").strip()

        admin_tg_ids_raw = os.getenv("ADMIN_TG_IDS", "").strip()
        admin_tg_ids = set()
        if admin_tg_id:
            admin_tg_ids.add(admin_tg_id)
        for chunk in admin_tg_ids_raw.split(","):
            c = chunk.strip()
            if c.isdigit():
                admin_tg_ids.add(int(c))

        endpoint = os.getenv("YOUGILE_ENDPOINT", "").strip()
        auth_token = os.getenv("YOUGILE_AUTH_TOKEN", "").strip()
        if auth_token and not auth_token.startswith("Bearer "):
            auth_token = f"Bearer {auth_token}"

        gemini_api_key = os.getenv("GEMINI_API_KEY")
        gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash-high")
        polza_api_key = os.getenv("POLZA_API_KEY")
        polza_base_url = os.getenv("POLZA_BASE_URL", "https://api.polza.ai/v1").rstrip("/")
        llm_model = os.getenv("LLM_MODEL", "google/gemini-2.5-flash").strip() or "google/gemini-2.5-flash"
        agent_backend = os.getenv("AGENT_BACKEND", "tools").strip().lower() or "tools"

        host = os.getenv("HOST", "0.0.0.0")
        port = int(os.getenv("PORT", "8195"))
        db_path = os.getenv("DB_PATH", "data/admin.db")
        webapp_base_url = os.getenv("WEBAPP_BASE_URL", "").rstrip("/")
        bot_username = os.getenv("BOT_USERNAME", "").strip().lstrip("@")
        dadata_api_key = os.getenv("DADATA_API_KEY", "").strip()

        yougile_api_key = os.getenv("YOUGILE_API_KEY", "").strip()
        yougile_api_url = os.getenv("YOUGILE_API_URL", "https://ru.yougile.com/api-v2").strip()
        yougile_project_id = os.getenv("YOUGILE_PROJECT_ID", "").strip()
        yougile_board_id = os.getenv("YOUGILE_BOARD_ID", "").strip()
        crm_project_name = os.getenv("CRM_PROJECT_NAME", "CRM").strip() or "CRM"
        funnel_name = os.getenv("FUNNEL_NAME", "Воронка").strip() or "Воронка"
        funnel_file = os.getenv("FUNNEL_FILE", "").strip()
        if not funnel_file:
            local_funnel = ROOT_DIR / "funnel.json"
            example_funnel = ROOT_DIR / "funnel.example.json"
            funnel_file = str(local_funnel if local_funnel.is_file() else example_funnel)

        api_id_raw = os.getenv("TELEGRAM_API_ID", "").strip()
        telegram_api_id = int(api_id_raw) if api_id_raw.isdigit() else None
        telegram_api_hash = os.getenv("TELEGRAM_API_HASH", "").strip() or None

        return cls(
            BOT_TOKEN=bot_token,
            ADMIN_TG_ID=admin_tg_id,
            ADMIN_TOKEN=admin_token,
            BOT_USERNAME=bot_username,
            ADMIN_TG_IDS=admin_tg_ids,
            TELEGRAM_API_ID=telegram_api_id,
            TELEGRAM_API_HASH=telegram_api_hash,
            YOUGILE_ENDPOINT=endpoint,
            YOUGILE_AUTH_TOKEN=auth_token,
            YOUGILE_API_KEY=yougile_api_key,
            YOUGILE_API_URL=yougile_api_url,
            YOUGILE_PROJECT_ID=yougile_project_id,
            YOUGILE_BOARD_ID=yougile_board_id,
            DADATA_API_KEY=dadata_api_key,
            GEMINI_API_KEY=gemini_api_key,
            GEMINI_MODEL=gemini_model,
            POLZA_API_KEY=polza_api_key,
            POLZA_BASE_URL=polza_base_url,
            LLM_MODEL=llm_model,
            HOST=host,
            PORT=port,
            DB_PATH=db_path,
            WEBAPP_BASE_URL=webapp_base_url,
            CRM_PROJECT_NAME=crm_project_name,
            FUNNEL_NAME=funnel_name,
            FUNNEL_FILE=funnel_file,
            AGENT_BACKEND=agent_backend,
        )

    def readiness_report(self, example_funnel: bool) -> dict:
        """What a fresh clone still has to fill in. Secrets are not included."""
        missing = []
        if not self.BOT_TOKEN:
            missing.append("BOT_TOKEN")
        if not self.ADMIN_TG_ID:
            missing.append("ADMIN_TG_ID")
        if not self.ADMIN_TOKEN:
            missing.append("ADMIN_TOKEN")
        if not self.YOUGILE_API_KEY:
            missing.append("YOUGILE_API_KEY")
        if not self.YOUGILE_PROJECT_ID:
            missing.append("YOUGILE_PROJECT_ID")
        if not self.YOUGILE_BOARD_ID:
            missing.append("YOUGILE_BOARD_ID")
        if self.AGENT_BACKEND != "agy" and not self.POLZA_API_KEY:
            missing.append("POLZA_API_KEY")
        if example_funnel:
            missing.append("funnel.json")
        return {
            "status": "ok",
            "ready": not missing,
            "missing": missing,
            "webapp": bool(self.WEBAPP_BASE_URL),
            "dadata": bool(self.DADATA_API_KEY),
            "broadcast": bool(self.TELEGRAM_API_ID and self.TELEGRAM_API_HASH),
            "agent_backend": self.AGENT_BACKEND,
            "app": "yougile-tg-agent",
        }
