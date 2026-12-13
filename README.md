# YouGile Telegram Agent

Сотрудник пишет боту обычным языком: «найди сделку Ивана», «заведи на квалификации», «что на воронке». Бот ходит в YouGile сам. Роль проверяет код до вызова API, а не текст промпта.

В том же процессе живёт админка. Владелец открывает её из Telegram и заводит людей, роли, инвайты и рассылку. Логина и пароля нет: Telegram подписывает `initData`, сервер проверяет HMAC.

Название CRM, доска и колонки воронки в код не зашиты. Их задают `.env` и `funnel.json`, поэтому один и тот же сервис садится на другую доску YouGile без правки исходников.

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
3. Если на машине есть CLI Antigravity (`~/.gemini/bin/agy`), запрос идёт туда. Иначе — в OpenAI-совместимый endpoint, ключ `POLZA_API_KEY`.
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

## Запуск

Нужны Python 3.12, токен бота от BotFather и API-ключ YouGile.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp env.template .env
cp funnel.example.json funnel.json
```

В `.env` обязательны `BOT_TOKEN`, `ADMIN_TG_ID`, `ADMIN_TOKEN`, `YOUGILE_API_KEY`, `YOUGILE_PROJECT_ID`, `YOUGILE_BOARD_ID`. В `funnel.json` замените примерные UUID на id колонок своей доски. Алиас — это слово, по которому бот узнаёт этап: «квалификация», «встреча», «отказ».

```bash
python -m unittest discover -s tests
python -m src.main
```

Сервис слушает порт `8195`. Проверка: [http://127.0.0.1:8195/healthz](http://127.0.0.1:8195/healthz).

Docker делает то же самое. Файл `funnel.json` должен уже лежать рядом с `docker-compose.yml`: compose монтирует его в контейнер.

```bash
docker compose up -d --build
```

Каталог `~/.gemini` монтируется только ради CLI Antigravity. Нет CLI и нет `POLZA_API_KEY` — бот поднимется, а ответы модели не появятся.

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
| `POLZA_API_KEY` | Модель и распознавание голоса |
| `POLZA_BASE_URL` | По умолчанию `https://api.polza.ai/v1` |
| `LLM_MODEL` | Имя модели на этом endpoint |
| `GEMINI_MODEL` | Модель для CLI Antigravity |
| `TELEGRAM_API_ID` | MTProto для рассылки |
| `TELEGRAM_API_HASH` | Пара к api id |
| `WEBAPP_BASE_URL` | Публичный HTTPS адрес админки |
| `HOST` | По умолчанию `0.0.0.0` |
| `PORT` | По умолчанию `8195` |
| `DB_PATH` | Файл SQLite, по умолчанию `data/admin.db` |

`.env`, `funnel.json`, `data/` и файлы сессий в git не входят.

Пример воронки — шесть колонок от «Новая заявка» до «Успех» и «Отказ». Это заглушка, чтобы тесты и пустой клон поднимались. На живой доске id другие, и пока их не подставить, сделки уедут не туда.

## Деплой

Workflow [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml) на push в `main` гоняет тесты и по SSH синхронизирует код на сервер.

Секреты репозитория:

- `DEPLOY_HOST` — адрес сервера
- `DEPLOY_SSH_KEY` — приватный ключ

На сервере заранее должны лежать `/opt/yougile-tg-agent/.env`, `funnel.json` и каталог `data/`. Workflow их не копирует и не затирает. Контейнер слушает `127.0.0.1:8195`; снаружи его отдаёт ваш прокси.

Без этих секретов workflow упадёт на шаге SSH. Для локального запуска они не нужны.

## Каталог

```
src/main.py            бот и FastAPI в одном процессе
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
