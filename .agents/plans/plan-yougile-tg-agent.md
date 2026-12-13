# Архитектурный план: YouGile Telegram Agent с RBAC и WebApp-админкой

## Контекст и цели
Разработка сервиса для управления YouGile через Telegram с интеграцией AI-агента на базе подписки Google Antigravity. Сервис объединяет Telegram-бота для сотрудников с встроенной мобильной Админ-панелью (Telegram WebApp) для владельца, системой разграничения прав (RBAC) и защитой от несанкционированных действий в CRM (название проекта и воронка задаются в `.env` и `funnel.json`).

---

## Принцип решения (First Principles)
1. **Изоляция и Least Privilege**: Каждое действие в Telegram привязано к роли в SQLite (`owner`, `manager`, `intern`). Неавторизованный пользователь не может отправить запрос в LLM и не видит данных.
2. **Двухуровневый предохранитель (Hard Gate)**: Ограничение прав зашито не только в системный промпт модели, но и валидируется кодом на уровне вызова YouGile MCP — запрещенные операции отсекаются сервером гарантированно.
3. **Минимум сущностей**: Чистый Python 3.12, стандартная библиотека `sqlite3` для данных, `aiogram 3` для Telegram, легковесный `FastAPI` для WebApp админки. Никаких избыточных ORM и внешних СУБД.
4. **Безопасная админка без паролей**: Telegram WebApp авторизуется криптографически через проверку HMAC-SHA256 подписи Telegram `initData` с токеном бота.

---

## Архитектура компонентов

```
Telegram Client 
   │
   ├─► Текстовые сообщения ──► aiogram 3 Router
   │                             │
   │                             ├── 1. Проверка Telegram ID в SQLite
   │                             ├── 2. Загрузка роли и матрицы прав
   │                             ├── 3. Antigravity Agent (Gemini 3.8 Flash)
   │                             └── 4. RBAC Gate ──► YouGile MCP Server
   │
   └─► Кнопка «Админка»   ──► Telegram WebApp (FastAPI REST API + HTML/CSS/JS)
                                 │
                                 ├── Валидация initData HMAC (только owner)
                                 ├── Управление сотрудниками (роли, статус)
                                 └── Генерация одноразовых инвайт-ссылок
```

---

## Схема данных (SQLite `data/admin.db`)

```sql
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER UNIQUE NOT NULL,
    username TEXT,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('owner', 'manager', 'intern')),
    is_active INTEGER NOT NULL DEFAULT 1,
    yougile_user_id TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS invites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token TEXT UNIQUE NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('manager', 'intern')),
    created_by INTEGER NOT NULL,
    used_by INTEGER,
    is_used INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    tool_name TEXT,
    payload TEXT,
    result TEXT,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## Матрица прав доступа (RBAC)

| Возможность / Инструмент | `owner` (Владелец) | `manager` (Куратор) | `intern` (Стажёр) |
|---|:---:|:---:|:---:|
| Доступ к WebApp админке | ✅ | ❌ | ❌ |
| Добавление / бан сотрудников | ✅ | ❌ | ❌ |
| Генерация инвайт-ссылок | ✅ | ❌ | ❌ |
| Просмотр всех сделок и задач | ✅ | ✅ | ✅ |
| Создание новой сделки в воронке | ✅ | ✅ | ❌ |
| Перевод сделки по этапам воронки | ✅ | ✅ | ❌ |
| Назначение звонков и дел (`crm_activity`) | ✅ | ✅ | ❌ |
| Добавление комментариев в чат сделки | ✅ | ✅ | ✅ |
| Чтение Базы знаний (`kb_get_page`) | ✅ | ✅ | ✅ |
| Редактирование Базы знаний (`kb_write_page`) | ✅ | ✅ | ❌ |
| Удаление сделок / колонок / досок (`destructiveHint`) | ✅ *(с подтверждением)* | ❌ | ❌ |

---

## Шаги реализации

### Этап 1: Каркас проекта и База данных
- `src/config.py`: типизированная конфигурация из переменных окружения.
- `src/db.py`: модуль работы с SQLite (`init_db`, транзакции, CRUD пользователей, инвайты, аудит).
- Тест схемы БД и автоматического сидинга владельца (`ADMIN_TG_ID`).

### Этап 2: RBAC и YouGile MCP Client
- `src/rbac.py`: матрица разрешений, проверка прав по роли, перехват `destructiveHint`.
- `src/mcp_client.py`: асинхронный клиент YouGile MCP по протоколу JSON-RPC Streamable HTTP с Bearer авторизацией.
- Модульные тесты вызовов MCP с проверкой RBAC.

### Этап 3: AI-Агент (Antigravity & Gemini)
- `src/agent.py`: агентский диспетчер с системным промптом. Название проекта и этапы воронки подставляются из конфигурации.
- Передача отфильтрованных по роли инструментов в контекст модели.
- Форматирование ответов для Telegram (Markdown V2 / HTML).

### Этап 4: Telegram-бот (aiogram 3)
- `src/bot/handlers.py`:
  - Команда `/start` с обработкой инвайт-токенов (`/start inv_...`).
  - Клавиатуры по ролям (для владельца — кнопка вызова WebApp).
  - Обработка текстовых команд и запросов к CRM через AI-агента.
  - Обработка inline-кнопок подтверждения опасных действий.
- `src/bot/middlewares.py`: проверка активности пользователя, логирование аудита.

### Этап 5: WebApp Админ-панель (FastAPI + HTML/CSS/JS)
- `src/web/auth.py`: валидация Telegram `initData` по HMAC-SHA256.
- `src/web/api.py`: REST-эндпоинты сотрудников, ролей, статуса, инвайтов, лога аудита.
- `static/index.html`, `static/app.css`, `static/app.js`: адаптивный мобильный интерфейс админки в темной теме (Vanilla CSS, без фреймворков).

### Этап 6: Сборка, тестирование и деплой
- `src/main.py`: оркестрация запуска FastAPI и aiogram в общем asyncio event loop.
- `Dockerfile`, `docker-compose.yml`, `.env.example`.
- Проверка локального запуска и верификация end-to-end.
- Деплой на сервер из секрета `DEPLOY_HOST` в `/opt/yougile-tg-agent/`.

---

## Риски и откат
* **Случайное удаление сделки**: минимизировано — все деструктивные методы YouGile заблокированы для сотрудников, а для владельца требуют физического подтверждения в Telegram.
* **Потеря базы пользователей**: SQLite хранится на хостовом томе `./data:/app/data` и легко бэкапится одной командой.
* **Откат**: остановка контейнера `docker compose down` без затронутых соседних сервисов на сервере.

---

## Что НЕ делаем
* Не создаем сложный дашборд аналитики в v1 (используем штатные отчеты YouGile и текстовую сводку агента).
* Не подключаем внешние СУБД (PostgreSQL / Redis) — нагрузка команды полностью укладывается в SQLite.
* Не даем доступ к админке вне Telegram WebApp без явного токена владельца.

---

## Файлы
- `src/config.py` — создать
- `src/db.py` — создать
- `src/rbac.py` — создать
- `src/mcp_client.py` — создать
- `src/agent.py` — создать
- `src/bot/__init__.py` — создать
- `src/bot/handlers.py` — создать
- `src/bot/middlewares.py` — создать
- `src/bot/keyboards.py` — создать
- `src/web/__init__.py` — создать
- `src/web/auth.py` — создать
- `src/web/api.py` — создать
- `static/index.html` — создать
- `static/app.css` — создать
- `static/app.js` — создать
- `src/main.py` — создать
- `Dockerfile` — создать
- `docker-compose.yml` — создать
- `.env.example` — создать
- `requirements.txt` — создать
- `tests/test_rbac.py` — создать
- `tests/test_mcp.py` — создать
