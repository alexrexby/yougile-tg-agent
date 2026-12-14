#!/usr/bin/env python3
"""Write funnel.json from the columns of YOUGILE_BOARD_ID.

Requires YOUGILE_API_KEY and YOUGILE_BOARD_ID in .env.
"""
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Config
from src.yougile_client import YouGileClient, build_funnel_payload


def main() -> int:
    config = Config.from_env()
    missing = [
        name
        for name, value in (
            ("YOUGILE_API_KEY", config.YOUGILE_API_KEY),
            ("YOUGILE_BOARD_ID", config.YOUGILE_BOARD_ID),
        )
        if not value
    ]
    if missing:
        print("Не хватает: " + ", ".join(missing), file=sys.stderr)
        print("Заполните .env по env.template и запустите скрипт снова.", file=sys.stderr)
        return 1

    client = YouGileClient(
        api_key=config.YOUGILE_API_KEY,
        base_url=config.YOUGILE_API_URL,
        project_id=config.YOUGILE_PROJECT_ID,
        board_id=config.YOUGILE_BOARD_ID,
        funnel_name=config.FUNNEL_NAME,
    )
    columns = asyncio.run(client.get_columns())
    payload = build_funnel_payload(columns, config.FUNNEL_NAME)
    if not payload["stages"]:
        print(
            "Колонки не найдены. Проверьте YOUGILE_API_KEY и YOUGILE_BOARD_ID.",
            file=sys.stderr,
        )
        return 1

    out = ROOT / "funnel.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Записано колонок: {len(payload['stages'])}")
    print(f"Файл: {out}")
    print("Перезапустите сервис, чтобы он прочитал funnel.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
