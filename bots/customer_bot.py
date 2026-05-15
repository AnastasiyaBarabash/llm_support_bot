"""
bots/customer_bot.py
────────────────────
Клиентский Telegram-бот AZUR air.

Машина состояний:
  NORMAL           → RAG-агент обрабатывает вопросы
  AWAITING_OPERATOR→ ждём ответа клиента (да/нет) на предложение оператора
  WITH_OPERATOR    → сообщения клиента форвардятся оператору

Флоу расписания:
  Если в сообщении обнаружены данные о рейсе → ответ с расписанием → NORMAL
"""

from __future__ import annotations

import logging

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import cfg
from llm.gigachat_client import llm
from rag.retriever import retriever
from session_manager import UserState, session_manager
from utils.flight_schedule import get_schedule_message

logger = logging.getLogger(__name__)

# ── Клавиатуры ───────────────────────────────────────────────────────────────

_OPERATOR_KB = InlineKeyboardMarkup(
    [
        [
            InlineKeyboardButton("✅ Да, переключить", callback_data="op_yes"),
            InlineKeyboardButton("❌ Нет, спасибо", callback_data="op_no"),
        ]
    ]
)


# ── Handlers ─────────────────────────────────────────────────────────────────


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    session = session_manager.get_user(user.id, user.username)
    session.add_message("assistant", "start")

    await update.message.reply_text(
        f"Привет, {user.first_name}! 👋 Я Лазурь, цифровой ассистент AZUR air. "
        "Готова ответить на ваши вопросы о правилах перевозок, багаже и многом другом. "
        "Чем могу помочь? ✈️",
        parse_mode=ParseMode.MARKDOWN,
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    text = update.message.text or ""
    session = session_manager.get_user(user.id, user.username)

    logger.info("User %s [%s]: %r", user.id, session.state.name, text[:60])

    # ── Состояние: с оператором — форвардим оператору ────────────────────────
    if session.state == UserState.WITH_OPERATOR:
        await _relay_to_operator(update, context, session, text)
        return

    # ── Состояние: ожидаем ответ на предложение оператора ───────────────────
    if session.state == UserState.AWAITING_OPERATOR:
        await _handle_operator_decision_text(update, context, session, text)
        return

    # ── Нормальный режим ─────────────────────────────────────────────────────
    # 1. Классифицируем намерение через LLM
    intent, flight_number = llm.classify_intent(text)
    if intent == "flight_status":
        await _handle_schedule_request(update, session, flight_number or text)
        return

    # 2. RAG-запрос
    await _handle_rag_query(update, context, session, text)


async def _handle_schedule_request(update, session, flight_ref: str) -> None:
    """Возвращает расписание и сбрасывает состояние."""
    await update.message.reply_text("🔍 Ищу информацию о рейсе...")
    schedule_text = await get_schedule_message(flight_ref)
    await update.message.reply_text(schedule_text, parse_mode=ParseMode.MARKDOWN)
    # Сессия остаётся в NORMAL, история НЕ дополняется (чистый флоу)


async def _handle_rag_query(update, context, session, text: str) -> None:
    """Основной RAG-флоу: поиск → генерация → проверка на неуверенность."""
    # Добавляем сообщение пользователя в историю
    session.add_message("user", text)

    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id, action="typing"
    )

    # Поиск в базе знаний
    chunks = retriever.retrieve(text)
    logger.debug("Retrieved %d chunks for query %r", len(chunks), text[:60])

    # Генерация ответа
    try:
        answer = llm.chat(
            history=session.history_for_llm(cfg.MAX_HISTORY_MESSAGES),
            context_chunks=chunks or None,
        )
    except Exception as e:
        logger.error("LLM error: %s", e)
        await update.message.reply_text(
            "Извините, произошла техническая ошибка. Попробуйте немного позже 😔",
        )
        return

    uncertain = llm.is_uncertain(answer)
    clean = llm.clean_answer(answer)

    session.add_message("assistant", clean)

    if uncertain:
        # Предлагаем оператора
        await update.message.reply_text(clean, parse_mode=ParseMode.MARKDOWN)
        await update.message.reply_text(
            "Хотите, чтобы я переключила вас на оператора? 👨‍💼",
            reply_markup=_OPERATOR_KB,
        )
        await session_manager.request_operator(session.user_id)
    else:
        await update.message.reply_text(clean, parse_mode=ParseMode.MARKDOWN)


async def _handle_operator_decision_text(
    update, context, session, text: str
) -> None:
    """Обработка текстового ответа 'да'/'нет' на предложение оператора."""
    affirmative = any(
        w in text.lower()
        for w in ("да", "хочу", "переключи", "yes", "ок", "окей", "конечно", "пожалуйста")
    )
    if affirmative:
        await _confirm_operator_transfer(update, context, session)
    else:
        await session_manager.cancel_operator_request(session.user_id)
        await update.message.reply_text(
            "Хорошо, продолжим! Задайте ваш следующий вопрос 😊"
        )


async def handle_operator_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Callback для inline-кнопок да/нет оператора."""
    query = update.callback_query
    await query.answer()

    user = query.from_user
    session = session_manager.get_user(user.id, user.username)

    if query.data == "op_yes":
        await _confirm_operator_transfer(query, context, session)
    else:
        await session_manager.cancel_operator_request(session.user_id)
        await query.edit_message_text(
            "Хорошо, продолжим! Задайте ваш следующий вопрос 😊"
        )


async def _confirm_operator_transfer(obj, context, session) -> None:
    """Уведомляем оператора и сообщаем клиенту об ожидании."""
    # Получаем message или edit_message в зависимости от типа obj
    reply = obj.message.reply_text if hasattr(obj, "message") else obj.edit_message_text

    await reply(
        "⏳ Подключаю оператора, пожалуйста, подождите. "
        "Как только оператор освободится, он ответит вам здесь."
    )

    # Уведомляем операторский бот (через shared application data)
    op_app: Application = context.application.bot_data.get("operator_app")
    if op_app and cfg.OPERATOR_NOTIFY_CHAT_ID:
        history_text = session.format_history_text()
        await op_app.bot.send_message(
            chat_id=cfg.OPERATOR_NOTIFY_CHAT_ID,
            text=(
                f"🔔 *Новый клиент ждёт оператора*\n\n"
                f"User ID: `{session.user_id}`\n"
                f"Username: @{session.username or '—'}\n\n"
                f"Для принятия сессии используйте:\n"
                f"`/accept {session.user_id}`\n\n"
                f"*История:*\n{history_text[-3000:]}"
            ),
            parse_mode=ParseMode.MARKDOWN,
        )


async def _relay_to_operator(update, context, session, text: str) -> None:
    """Пересылает сообщение клиента текущему оператору."""
    op_id = session.operator_id
    if not op_id:
        await update.message.reply_text(
            "Оператор ещё не подключился. Пожалуйста, подождите... ⏳"
        )
        return

    op_app: Application = context.application.bot_data.get("operator_app")
    if op_app:
        try:
            await op_app.bot.send_message(
                chat_id=op_id,
                text=f"👤 *Клиент @{session.username or session.user_id}*:\n{text}",
                parse_mode=ParseMode.MARKDOWN,
            )
        except Exception as e:
            logger.error("Failed to relay message to operator %s: %s", op_id, e)
            await update.message.reply_text(
                "Ошибка связи с оператором. Попробуйте позже 😔"
            )


# ── Application factory ───────────────────────────────────────────────────────


def create_customer_app() -> Application:
    app = (
        Application.builder()
        .token(cfg.CUSTOMER_BOT_TOKEN)
        .build()
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(
        CallbackQueryHandler(handle_operator_callback, pattern="^op_(yes|no)$")
    )
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    return app
