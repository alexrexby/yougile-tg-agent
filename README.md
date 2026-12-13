# YouGile Telegram Agent

Telegram-бот и веб-админка для YouGile CRM. Сотрудник пишет боту обычным текстом или голосом, агент вызывает инструменты CRM. Владелец открывает админку из Telegram: вход по подписи `initData` или по токену.

Роли: `owner`, `manager`, `intern`. Запрет опасных действий зашит в коде (`src/rbac.py`).

## Что входит

- Бот на aiogram 3 и HTTP API на FastAPI в одном процессе.
- YouGile REST API v2: сделки, контакты, поиск по карточке.
- Поиск компании по ИНН через DaData (если задан ключ).
- Рассылки с личного аккаунта через Telethon: авторизация в админке, сегмент по этапу воронки.
- Голосовые сообщения через Whisper-совместимый endpoint.
- SQLite: пользователи, инвайты, аудит, сессия юзербота, кампании.

Название проекта, воронка и идентификаторы колонок не зашиты в код. Их задают `.env` и `funnel.json`.

## Запуск

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp env.template .env
cp funnel.example.json funnel.json
```

Заполните `.env`: токен бота, Telegram ID владельца, ключ YouGile, `YOUGILE_PROJECT_ID`, `YOUGILE_BOARD_ID`.

В `funnel.json` замените примеры колонок на реальные id колонок доски YouGile. Алиасы — это слова, по которым бот понимает этап.

```bash
python -m unittest discover -s tests
python -m src.main
```

Healthcheck: `http://127.0.0.1:8195/healthz`

Docker:

```bash
docker compose up -d --build
```

Контейнер читает `.env` и том `./data`. Каталог `~/.gemini` монтируется только если агент должен ходить в локальный CLI Antigravity. Без него агент использует `POLZA_API_KEY`.

## Деплой

Workflow `.github/workflows/deploy.yml` на push в `main` прогоняет тесты и синхронизирует код на сервер.

Секреты репозитория:

- `DEPLOY_HOST` — адрес сервера
- `DEPLOY_SSH_KEY` — приватный ключ SSH

На сервере нужен файл `/opt/yougile-tg-agent/.env` и каталог `data/`. Workflow не копирует `.env` и `funnel.json`: положите их на сервер отдельно. Если `funnel.json` нет, сервис возьмёт `funnel.example.json` с вымышленными id колонок, и CRM не совпадёт с живой доской.

Не публикуйте старую историю git этого проекта: в ней были ключи и идентификаторы живой CRM.
