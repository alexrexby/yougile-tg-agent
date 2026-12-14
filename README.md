# YouGile Telegram Agent

Сотрудник пишет боту обычным языком: «найди сделку Ивана», «заведи на квалификации», «что на воронке». Бот ходит в YouGile сам. Роль проверяет код до вызова API, а не текст промпта.

В том же процессе живёт админка. Владелец открывает её из Telegram и заводит людей, роли, инвайты и рассылку. Логина и пароля нет: Telegram подписывает `initData`, сервер проверяет HMAC.

Название CRM, доска и колонки воронки в код не зашиты. Их задают `.env` и `funnel.json`, поэтому один и тот же сервис садится на другую доску YouGile без правки исходников.

Сборка считается готовой, когда `curl -s http://127.0.0.1:8195/healthz` возвращает `"ready": true`. Пока в `missing` что-то есть, бот поднят, но команды в CRM не выполняются.

## Сборка с нуля

Нужны Python 3.12, бот от [@BotFather](https://t.me/BotFather) и ключ YouGile с правом читать доску и создавать задачи.

1. Клонировать репозиторий и поставить зависимости.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp env.template .env
```

2. Вписать в `.env` обязательное. Без этих значений `ready` не станет `true`.

| Переменная | Откуда |
|---|---|
| `BOT_TOKEN` | BotFather |
| `ADMIN_TG_ID` | Telegram ID владельца. Его пишет бот [@userinfobot](https://t.me/userinfobot) |
| `ADMIN_TOKEN` | Любая длинная случайная строка. Это пароль админки в браузере |
| `YOUGILE_API_KEY` | YouGile → настройки компании → API |
| `YOUGILE_PROJECT_ID` | id проекта CRM |
| `YOUGILE_BOARD_ID` | id доски-воронки |
| `POLZA_API_KEY` | Ключ OpenAI-совместимого API. По умолчанию endpoint `https://api.polza.ai/v1` |
| `CRM_PROJECT_NAME`, `FUNNEL_NAME` | Как бот называет проект и воронку в ответах |

Id проекта и доски видны в URL YouGile и в ответах `GET /api-v2/projects` и `GET /api-v2/boards?projectId=...` с заголовком `Authorization: Bearer <YOUGILE_API_KEY>`.

3. Снять реальные колонки доски. Скрипт пишет `funnel.json` рядом с репозиторием. Этот файл в git не входит.

```bash
python scripts/export_funnel.py
```

Пока вместо него лежит `funnel.example.json`, создание сделки останавливается с текстом ошибки. Примерные UUID в живую доску не отправляются.

4. Запустить и проверить.

```bash
python -m unittest discover -s tests
python -m src.main
```

В другом окне:

```bash
curl -s http://127.0.0.1:8195/healthz
```

Дальше напишите боту в Telegram с аккаунта `ADMIN_TG_ID`. Первое сообщение регистрирует владельца. Фраза вроде «покажи сводку воронки» должна вернуть колонки из `funnel.json`, а не пример «Новая заявка / Встреча / Успех», если у вашей доски другие названия.

Docker повторяет тот же процесс. Сначала `.env` и `python scripts/export_funnel.py`, потом compose: он монтирует уже готовый `funnel.json`. Если запустить compose до экспорта, Docker создаст каталог с именем `funnel.json`. Удалите этот каталог, выполните экспорт и поднимите контейнер снова.

```bash
docker compose up -d --build
curl -s http://127.0.0.1:8195/healthz
```

Каталог `~/.gemini` для запуска не нужен. Модель ходит в `POLZA_BASE_URL`. Локальный CLI Antigravity включается только строкой `AGENT_BACKEND=agy` и бинарником `~/.gemini/bin/agy`. Этот режим не вызывает инструменты YouGile из репозитория, для обычной сборки его не используйте.

Админка из кнопки Telegram открывается только если `WEBAPP_BASE_URL` — публичный HTTPS. На localhost кнопка не заработает. Сам чат с ботом от этого не зависит: в `/healthz` поле `webapp` будет `false`, а `ready` может быть `true`.

Поиск по ИНН заработает после `DADATA_API_KEY`. Рассылка с личного аккаунта — после `TELEGRAM_API_ID` и `TELEGRAM_API_HASH` с [my.telegram.org](https://my.telegram.org) и входа в админке. Оба пункта в `ready` не входят.

## Как устроено

```mermaid
flowchart LR
  tg[Telegram]
  bot[aiogram]
  gate[RBAC]
  agent[Агент]
  yg[YouGile REST]
  web[FastAPI и WebApp]
  db[(SQLite)]

  tg --> bot
  bot --> gate
  gate --> agent
  agent --> yg
  tg --> web
  web --> db
  bot --> db
  web --> yg
```

Один процесс Python поднимает и бота, и HTTP. Сообщение проходит так:

1. Middleware смотрит Telegram ID в SQLite. Незнакомого человека бот не пускает к модели.
2. Агент собирает системный промпт под роль и список этапов из `funnel.json`.
3. Модель с ключом `POLZA_API_KEY` вызывает инструменты YouGile из этого репозитория. CLI Antigravity в эту цепочку не входит, пока в `.env` не стоит `AGENT_BACKEND=agy`.
4. Перед вызовом инструмента `SecurityGate` ещё раз сверяет роль. Стажёр не создаёт сделки. Менеджер не удаляет доски и колонки.

Голосовое сообщение сначала уходит в Whisper (`openai/whisper-large-v3` через тот же Polza), потом обрабатывается как текст.

## Что умеет бот

- Ищет сделку по имени, телефону или Telegram и возвращает карточку: этап, контакты, род деятельности, запрос.
- Создаёт сделку и сразу заводит контакт в справочнике YouGile, затем привязывает его к задаче.
- Двигает сделку по этапам. Название этапа можно сказать словами: алиасы лежат в `funnel.json`.
- Показывает сводку воронки: колонки и число задач.
- Ищет компанию или ИП по ИНН через DaData, если задан `DADATA_API_KEY`.
- Приглашает сотрудника одноразовой ссылкой `t.me/<бот>?start=inv_...`. Ссылка живёт 48 часов.

## Роли

| | owner | manager | intern |
|---|:---:|:---:|:---:|
| Админка и блокировка сотрудника | да | нет | нет |
| Инвайт | да | нет | нет |
| Чтение сделок, задач, базы знаний | да | да | да |
| Создание сделки и смена этапа | да | да | нет |
| Комментарий в чат сделки | да | да | да |
| Удаление досок, колонок, объектов | да | нет | нет |

`ADMIN_TG_ID` и список `ADMIN_TG_IDS` при старте получают права владельца. Остальных заводят инвайтом или из админки.

## Админка

Кнопка в боте открывает WebApp. В браузере та же страница пускает по `ADMIN_TOKEN`.

Внутри:

- сотрудники: роль, отключение в один клик, удаление;
- инвайт-ссылки;
- журнал действий;
- юзербот для рассылки: телефон, код Telegram, пароль 2FA;
- кампания по колонке воронки, подстановка `{name}` и `{stage}`, паузы между сообщениями.

Сессия юзербота хранится в SQLite, не в репозитории. `TELEGRAM_API_ID` и `TELEGRAM_API_HASH` берутся на [my.telegram.org](https://my.telegram.org). Без них рассылка просто не включается, остальной бот работает.

## Конфигурация

| Переменная | Зачем |
|---|---|
| `BOT_TOKEN` | Токен BotFather |
| `BOT_USERNAME` | Имя бота без `@`, для инвайт-ссылок |
| `ADMIN_TG_ID` | Telegram ID владельца |
| `ADMIN_TG_IDS` | Дополнительные владельцы через запятую |
| `ADMIN_TOKEN` | Вход в админку из браузера |
| `YOUGILE_API_KEY` | Ключ REST API v2 |
| `YOUGILE_API_URL` | По умолчанию `https://ru.yougile.com/api-v2` |
| `YOUGILE_PROJECT_ID` | Проект CRM |
| `YOUGILE_BOARD_ID` | Доска-воронка |
| `YOUGILE_ENDPOINT` | URL MCP, если пользуетесь MCP-клиентом |
| `YOUGILE_AUTH_TOKEN` | Bearer-токен MCP |
| `CRM_PROJECT_NAME` | Как проект называется в ответах бота |
| `FUNNEL_NAME` | Как называется воронка |
| `FUNNEL_FILE` | Путь к `funnel.json` |
| `DADATA_API_KEY` | Поиск по ИНН. Пусто — команда молчит |
| `POLZA_API_KEY` | Модель и распознавание голоса. Без ключа чат не вызывает YouGile |
| `POLZA_BASE_URL` | По умолчанию `https://api.polza.ai/v1` |
| `LLM_MODEL` | Имя модели. По умолчанию `google/gemini-2.5-flash` |
| `AGENT_BACKEND` | `tools` или `agy`. Для сборки с нуля оставляйте `tools` |
| `GEMINI_MODEL` | Модель для CLI Antigravity, только при `AGENT_BACKEND=agy` |
| `TELEGRAM_API_ID` | MTProto для рассылки |
| `TELEGRAM_API_HASH` | Пара к api id |
| `WEBAPP_BASE_URL` | Публичный HTTPS адрес админки |
| `HOST` | По умолчанию `0.0.0.0` |
| `PORT` | По умолчанию `8195` |
| `DB_PATH` | Файл SQLite, по умолчанию `data/admin.db` |

`.env`, `funnel.json`, `data/` и файлы сессий в git не входят.

Пример воронки — шесть колонок от «Новая заявка» до «Успех» и «Отказ». Это заглушка для тестов и пустого клона. `python scripts/export_funnel.py` заменяет её колонками вашей доски. Алиас — слово, по которому бот узнаёт этап.

## Деплой

Push в `main` только гоняет тесты. Выкладка на сервер запускается вручную: Actions → Deploy → Run workflow. Так форк не пытается зайти по SSH на чужой хост.

Workflow [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml) после ручного запуска синхронизирует код на сервер.

Секреты репозитория:

- `DEPLOY_HOST` — адрес сервера
- `DEPLOY_SSH_KEY` — приватный ключ

На сервере заранее должны лежать `/opt/yougile-tg-agent/.env`, `funnel.json` и каталог `data/`. Workflow их не копирует и не затирает. Контейнер слушает `127.0.0.1:8195`; снаружи его отдаёт ваш прокси.

Без этих секретов workflow упадёт на шаге SSH. Для локального запуска они не нужны.

## Каталог

```
src/main.py            бот и FastAPI в одном процессе
scripts/export_funnel.py  колонки доски YouGile в funnel.json
src/agent.py           промпт, выбор модели, вызов инструментов
src/yougile_client.py  YouGile REST API v2
src/mcp_client.py      клиент MCP
src/rbac.py            матрица прав
src/broadcast.py       Telethon: вход и рассылка
src/db.py              пользователи, инвайты, аудит, кампании
src/dadata_client.py   поиск по ИНН
src/transcribe.py      голос в текст
src/bot/               хендлеры, клавиатуры, middleware
src/web/               API админки и проверка initData
static/                WebApp
funnel.example.json    пример колонок
tests/                 unittest
```

Тесты не ходят в YouGile и Telegram. Они проверяют разбор карточки, роли, схему базы, авторизацию админки и извлечение контакта из заголовка сделки.
