# План: Контур рассылок через Userbot по сегментам YouGile CRM с авторизацией в WebApp

## Контекст и цель
Владелец запросил контур для персональных рассылок в Telegram через **Userbot** (личный аккаунт менеджера/владельца на базе MTProto), с таргетингом по сегментам и контактам из **YouGile CRM**, с авторизацией личного аккаунта прямо через мобильный **WebApp** и управлением через бота.

---

## Принцип решения
**Безопасность аккаунта и нулевой вендор-лок:** Userbot работает локально на сервере через `Telethon` с хранением `StringSession` в зашифрованном/изолированном SQLite, изолирован от публичных веб-потоков. Рассылка строго соблюдает лимиты Telegram (рандомизированные задержки 15–40 сек, лимит 20–30 контактов в пачке, персонализация `{name}`), предотвращая SpamBlock.

---

## Архитектура решения

```
┌────────────────────────────────────────────────────────┐
│               Telegram WebApp (Frontend)               │
│  - Вкладка «Юзербот & Рассылки»                        │
│  - Авторизация: Телефон → SMS-код → 2FA-пароль         │
│  - Сегментация: выбор этапа YouGile CRM                │
│  - Превью: список получателей + подстановка {name}     │
│  - Запуск и прогресс-бар в реальном времени            │
└───────────────────────────┬────────────────────────────┘
                            │ REST API (X-Admin-Token / initData)
┌───────────────────────────▼────────────────────────────┐
│              FastAPI Backend (src/web/api.py)          │
│  - POST /api/userbot/send-code                         │
│  - POST /api/userbot/sign-in                           │
│  - GET  /api/userbot/status                            │
│  - GET  /api/broadcast/segments                        │
│  - POST /api/broadcast/start (Background Task)         │
└─────────────┬──────────────────────────┬───────────────┘
              │                          │
┌─────────────▼─────────────┐ ┌──────────▼───────────────┐
│     YouGile REST v2       │ │   Telethon MTProto Engine│
│   (src/yougile_client.py) │ │   (src/broadcast.py)     │
│  - Читает задачи/сделки   │ │  - Отправка от личного TG│
│  - Парсит @username/тел   │ │  - Рандомные паузы       │
│  - Сегменты по колонкам   │ │  - Лог в SQLite          │
└───────────────────────────┘ └──────────────────────────┘
```

---

## Схема данных (SQLite)

### Таблица `userbot_sessions`
```sql
CREATE TABLE IF NOT EXISTS userbot_sessions (
    telegram_id INTEGER PRIMARY KEY,
    phone TEXT,
    session_string TEXT NOT NULL,
    first_name TEXT,
    username TEXT,
    is_active INTEGER DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### Таблица `broadcast_campaigns`
```sql
CREATE TABLE IF NOT EXISTS broadcast_campaigns (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    stage_id TEXT,
    stage_name TEXT,
    message_template TEXT NOT NULL,
    total_count INTEGER DEFAULT 0,
    sent_count INTEGER DEFAULT 0,
    failed_count INTEGER DEFAULT 0,
    status TEXT DEFAULT 'pending', -- pending, in_progress, completed, stopped
    created_by INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP
);
```

### Таблица `broadcast_logs`
```sql
CREATE TABLE IF NOT EXISTS broadcast_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id TEXT NOT NULL,
    recipient_target TEXT NOT NULL, -- @username or +7999...
    recipient_name TEXT,
    status TEXT NOT NULL, -- sent, failed, skipped
    error_text TEXT,
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## Шаги реализации

### Шаг 1. Зависимости и конфигурация
- Добавить `telethon>=1.36.0` в `requirements.txt`.
- В `src/config.py` добавить:
  - `TELEGRAM_API_ID: Optional[int]`
  - `TELEGRAM_API_HASH: Optional[str]`
- Срок/исполнитель: Тимлид / implementer.

### Шаг 2. Модуль SQLite для сессий и рассылок (`src/db.py`)
- Добавить функции:
  - `save_userbot_session(db_path, tg_id, phone, session_str, name, username)`
  - `get_userbot_session(db_path, tg_id)`
  - `delete_userbot_session(db_path, tg_id)`
  - `create_broadcast_campaign(...)`, `update_campaign_progress(...)`
  - `log_broadcast_message(...)`, `get_campaign_logs(...)`

### Шаг 3. Движок Userbot и рассылки (`src/broadcast.py`)
- Сервис `UserbotManager`:
  - `send_auth_code(phone)`
  - `sign_in_with_code(phone, code, phone_code_hash, password=None)`
  - `get_client_info()`
- Сервис `BroadcastEngine`:
  - Извлечение контактов из YouGile CRM (`YouGileClient`): поиск телефонов (`+7...`) и `@username` в заголовке, описании или сделках.
  - Персонализация шаблона: `{name}`, `{stage}`.
  - Асинхронный воркер с защитой от флуда (`asyncio.sleep(random.uniform(15, 35))`).
  - Логирование статуса каждой отправки в SQLite.

### Шаг 4. REST API для WebApp (`src/web/api.py`)
- Эндпоинты:
  - `GET /api/userbot/status` — статус подключения.
  - `POST /api/userbot/auth/send-code` — запрос SMS/Telegram кода.
  - `POST /api/userbot/auth/sign-in` — ввод кода + 2FA пароля.
  - `POST /api/userbot/disconnect` — отключение юзербота.
  - `GET /api/broadcast/segments` — список сегментов YouGile CRM с количеством валидных контактов.
  - `POST /api/broadcast/preview` — предпросмотр сообщений.
  - `POST /api/broadcast/start` — запуск кампании.
  - `GET /api/broadcast/campaigns` — история и статус рассылок.

### Шаг 5. Frontend WebApp (`static/index.html` и `static/app.js`)
- Новая вкладка **«Рассылки (Userbot)»**:
  - Карточка подключения Telegram-аккаунта (статус, телефон, кнопка «Подключить/Отключить»).
  - Модальное окно авторизации: Телефон → Ввод кода из Telegram → Пароль 2FA.
  - Форма рассылки:
    - Выпадающий список этапов YouGile CRM (*Первое касание, Квалификация, Все*).
    - Счетчик доступных получателей с номерами/юзернеймами.
    - Текстовое поле шаблона сообщения с подсказкой `{name}`.
    - Слайдер задержки (по умолчанию 15–30 сек).
    - Кнопка «Предпросмотр» и «Запустить рассылку».
  - Таблица журнала рассылок с индикаторами статуса (Отправлено / Ошибка / Пропущено).

### Шаг 6. Команда в Telegram-боте (`src/bot/handlers.py`)
- Добавить команду `/broadcast` или кнопку в клавиатуру:
  - Выдает сводку по подключенному юзерботу и кнопку WebApp для перехода в интерфейс рассылок.

---

## Защита от банов и риски
1. **Telegram Flood / SpamBlock:** Личные аккаунты Telegram банятся при массовой отправке незнакомым контактам по номерам телефонов (чаще 1 сообщения в 3 минуты).
   - *Защита:* 
     1) Рекомендуется писать по `@username` (по ним лимиты мягче).
     2) Задержка между сообщениями: случайная пауза от 20 до 45 секунд.
     3) Ограничение на размер пачки: максимум 25 сообщений за одну кампанию.
     4) Предупреждение прямо в интерфейсе WebApp.
2. **Сессия Telegram:** `StringSession` хранится локально в `/app/data/admin.db`. Никуда наружу не передается.
3. **Откат:** Модуль рассылки полностью изолирован: его отключение или удаление таблицы никак не влияет на работу CRM-бота, YouGile или DaData.

---

## Что НЕ делаем
- Не делаем спам-комбайны с парсингом случайных чатов (только целевые контакты из CRM).
- Не храним открытые пароли двухфакторной аутентификации.
- Не блокируем работу Telegram-бота во время рассылки (рассылка выполняется в фоновом `asyncio`-потоке).

---

## Файлы
- `requirements.txt` — изменить
- `src/config.py` — изменить
- `src/db.py` — изменить
- `src/broadcast.py` — создать
- `src/web/api.py` — изменить
- `src/bot/handlers.py` — изменить
- `src/bot/keyboards.py` — изменить
- `static/index.html` — изменить
- `static/app.js` — изменить
- `tests/test_broadcast.py` — создать
