"""
Main entry point for YouGile Telegram Agent & Admin Service.
Runs FastAPI web application and aiogram bot concurrently in asyncio loop.
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src import db
from src.agent import AIAgent
from src.bot.handlers import router as bot_router
from src.bot.middlewares import AuthAndAuditMiddleware
from src.config import Config
from src.dadata_client import DaDataClient
from src.mcp_client import YouGileMCPClient
from src.web.api import setup_routes
from src.yougile_client import YouGileClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("main")


def create_app(config: Config, mcp: Any) -> FastAPI:
    dadata = DaDataClient(config.DADATA_API_KEY)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("Initializing SQLite database...")
        db.init_db(config.DB_PATH, config.ADMIN_TG_ID)
        logger.info(f"Database initialized at {config.DB_PATH}")

        # Start bot polling in background task if token provided
        bot_task = None
        if config.BOT_TOKEN:
            bot = Bot(
                token=config.BOT_TOKEN,
                default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN),
            )
            dp = Dispatcher()
            dp.message.middleware(AuthAndAuditMiddleware(config.DB_PATH))
            dp.callback_query.middleware(AuthAndAuditMiddleware(config.DB_PATH))

            agent = AIAgent(config, mcp, dadata)
            dp.include_router(bot_router)

            # Inject workflow dependencies into handlers
            workflow_data = {
                "config": config,
                "mcp": mcp,
                "agent": agent,
                "dadata": dadata,
            }

            logger.info("Starting Telegram bot polling...")
            bot_task = asyncio.create_task(dp.start_polling(bot, **workflow_data))
        else:
            logger.warning("BOT_TOKEN is not set. Running in Web/API mode only.")

        yield

        if bot_task:
            bot_task.cancel()
            try:
                await bot_task
            except asyncio.CancelledError:
                pass
            logger.info("Bot polling stopped.")

    app = FastAPI(title="YouGile Telegram Agent & Admin", lifespan=lifespan)

    @app.get("/healthz")
    async def healthz():
        example_funnel = False
        checker = getattr(mcp, "uses_example_funnel", None)
        if callable(checker):
            example_funnel = bool(checker())
        return config.readiness_report(example_funnel)

    # Include REST API
    api_router = setup_routes(config, mcp, dadata)
    app.include_router(api_router)

    # Static assets for WebApp
    static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
    if os.path.exists(static_dir):
        app.mount("/static", StaticFiles(directory=static_dir), name="static")

        @app.get("/")
        async def serve_index():
            return FileResponse(os.path.join(static_dir, "index.html"))

    return app


def main():
    config = Config.from_env()
    # 24/7 direct REST API v2 client
    yougile = YouGileClient(
        api_key=config.YOUGILE_API_KEY,
        base_url=config.YOUGILE_API_URL,
        project_id=config.YOUGILE_PROJECT_ID,
        board_id=config.YOUGILE_BOARD_ID,
        funnel_file=config.FUNNEL_FILE,
        funnel_name=config.FUNNEL_NAME,
    )
    app = create_app(config, yougile)

    report = config.readiness_report(yougile.uses_example_funnel())
    if report["ready"]:
        logger.info("Конфигурация собрана, сервис готов принимать команды.")
    else:
        logger.warning("Сервис поднимется, но сборка ещё не готова: %s", ", ".join(report["missing"]))
        logger.warning("Колонки доски выгружаются так: python scripts/export_funnel.py")
    logger.info(f"Starting server on {config.HOST}:{config.PORT}...")
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="info")


if __name__ == "__main__":
    main()
