# AZUR air RAG Support Bot — MVP

Клиентский чат-бот поддержки авиакомпании с RAG (Retrieval-Augmented Generation) на базе GigaChat, Telegram Bot API и ChromaDB.

---

## Архитектура

```
┌─────────────────────────────────────────────────────────────────┐
│                         Пользователь                            │
│                      (Telegram-клиент)                          │
└────────────────────────────┬────────────────────────────────────┘
                             │  сообщение
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                    customer_bot.py                              │
│                                                                 │
│  ┌─────────────┐    ┌──────────────────┐    ┌───────────────┐  │
│  │Flight       │    │   RAG Pipeline   │    │Operator relay │  │
│  │Detector     │    │                  │    │               │  │
│  │(regex)      │    │ retriever.py     │    │ session_mgr   │  │
│  └──────┬──────┘    │ ┌─────────────┐ │    └───────┬───────┘  │
│         │           │ │ ChromaDB    │ │            │          │
│  ┌──────▼──────┐    │ │ (vectors)   │ │            │          │
│  │Schedule API │    │ └──────┬──────┘ │            │          │
│  │(stub/real)  │    │        │context │            │          │
│  └─────────────┘    │ ┌──────▼──────┐ │            │          │
│                     │ │ GigaChat   │ │            │          │
│                     │ │ API        │ │            │          │
│                     │ └─────────────┘ │            │          │
│                     └──────────────────┘            │          │
└─────────────────────────────────────────────────────┼──────────┘
                                                      │ relay
                                                      ▼
┌─────────────────────────────────────────────────────────────────┐
│                    operator_bot.py                              │
│                                                                 │
│   /start → логин/пароль → /list → /accept <id> → чат → /end   │
└─────────────────────────────────────────────────────────────────┘
                             │
                             ▼
                      ┌─────────────┐
                      │  Оператор   │
                      │  (Telegram) │
                      └─────────────┘
```

### Компоненты

| Файл | Назначение |
|------|------------|
| `main.py` | Точка входа, запуск обоих ботов |
| `config.py` | Конфигурация из `.env` |
| `session_manager.py` | State machine пользователей и операторов |
| `rag/loader.py` | Парсинг `.md` файлов в чанки |
| `rag/retriever.py` | Векторная БД (ChromaDB + sentence-transformers) |
| `llm/gigachat_client.py` | GigaChat API + системный промпт |
| `bots/customer_bot.py` | Клиентский бот |
| `bots/operator_bot.py` | Операторский бот |
| `utils/flight_detector.py` | Regex-детекция данных о рейсе |
| `utils/flight_schedule.py` | Получение расписания (заглушка → ваш API) |
| `scripts/rebuild_index.py` | CLI для пересборки RAG-индекса |
| `knowledge_base/` | База знаний в `.md` файлах |

---

## Быстрый старт

### 1. Установка зависимостей

```bash
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Настройка окружения

```bash
cp .env.example .env
# Откройте .env и заполните:
```

| Переменная | Где взять |
|---|---|
| `CUSTOMER_BOT_TOKEN` | [@BotFather](https://t.me/BotFather) — создайте бота для клиентов |
| `OPERATOR_BOT_TOKEN` | [@BotFather](https://t.me/BotFather) — создайте бота для операторов |
| `GIGACHAT_CREDENTIALS` | [developers.sber.ru](https://developers.sber.ru/studio) — Base64 от `ClientID:ClientSecret` |
| `GIGACHAT_SCOPE` | `GIGACHAT_API_PERS` / `GIGACHAT_API_B2B` / `GIGACHAT_API_CORP` |
| `OPERATOR_CREDENTIALS` | `login1:pass1;login2:pass2` |
| `OPERATOR_NOTIFY_CHAT_ID` | chat_id Telegram-группы операторов (опционально) |

### 3. База знаний

Поместите `.md` файлы с правилами перевозок в папку `knowledge_base/`.

Структура файлов — произвольная, рекомендуется использовать заголовки `##` для разделения тем:

```markdown
## Нормы провоза багажа
...текст...

## Запрещённые предметы
...текст...
```

### 4. Построение RAG-индекса

```bash
python scripts/rebuild_index.py
# После обновления базы знаний:
python scripts/rebuild_index.py --force
```

### 5. Запуск

```bash
python main.py
```

---

## Флоу клиента

```
Клиент пишет сообщение
        │
        ├─ Содержит номер рейса/дату? ──YES──► Расписание ──► NORMAL
        │
        ├─ Статус WITH_OPERATOR? ──────YES──► Форвардинг оператору
        │
        ├─ Статус AWAITING_OPERATOR? ──YES──► Да/Нет на предложение
        │
        └─ NORMAL: RAG-запрос
                │
                ├─ Контекст найден → GigaChat отвечает → NORMAL
                │
                └─ GigaChat не уверен ([NEED_OPERATOR]) ──►
                        Предлагает оператора
                        │
                        ├─ Клиент: ДА ──► Очередь операторов
                        │
                        └─ Клиент: НЕТ ──► NORMAL
```

## Флоу оператора

```
/start → ввод логина → ввод пароля → авторизован
    │
    ├─ /list ──────────────────► список ожидающих клиентов
    │
    ├─ /accept <user_id> ──────► принять сессию
    │       │
    │       └─ Типовое сообщение ─► клиенту
    │
    └─ /end ───────────────────► завершить сессию
```

---

## Интеграция расписания

В файле `utils/flight_schedule.py` замените заглушку `_fetch_real_schedule()` на вызов вашего API:

```python
async def _fetch_real_schedule(info: FlightInfo) -> Optional[str]:
    import aiohttp
    async with aiohttp.ClientSession() as session:
        async with session.get(
            "https://your-internal-api.com/schedule",
            params={"flight": info.flight_number, "date": info.date_str},
            headers={"Authorization": f"Bearer {YOUR_TOKEN}"}
        ) as r:
            data = await r.json()
            # Форматируйте и возвращайте строку
            return f"✈️ Рейс {data['flight']}: вылет {data['departure']}..."
```

---

## Продакшн-рекомендации

| Тема | Рекомендация |
|------|--------------|
| **State хранилище** | Заменить `session_manager.py` на Redis (`aioredis`) |
| **Логирование** | Добавить Sentry или ELK |
| **БД операторов** | Хранить учётные данные в БД с bcrypt-хешами, не в `.env` |
| **Деплой** | Docker Compose с отдельными сервисами для двух ботов |
| **RAG-индекс** | Вынести ChromaDB в отдельный контейнер/сервис |
| **Расписание** | Подключить реальный API (aviationstack, amadeus, собственная CRM) |
| **Мониторинг** | Логировать все сессии в PostgreSQL для аналитики |

---

## Структура проекта

```
azurair-bot/
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
├── main.py
├── config.py
├── session_manager.py
├── knowledge_base/
│   └── rules.md              ← ваши .md файлы сюда
├── chroma_db/                ← создаётся автоматически
├── bots/
│   ├── customer_bot.py
│   └── operator_bot.py
├── rag/
│   ├── loader.py
│   └── retriever.py
├── llm/
│   └── gigachat_client.py
├── utils/
│   ├── flight_detector.py
│   └── flight_schedule.py
└── scripts/
    └── rebuild_index.py
```
