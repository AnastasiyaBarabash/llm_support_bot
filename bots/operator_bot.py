"""
bots/operator_bot.py
────────────────────
Операторский Telegram-бот.

Флоу оператора:
  /start                → запрашивает логин
  <логин>               → запрашивает пароль
  <пароль>              → аутентификация → показывает ожидающих клиентов
  /list                 → список ожидающих клиентов
  /accept <user_id>     → принять сессию клиента
  <любое сообщение>     → если в сессии — пересылает клиенту
  /end                  → завершить текущую сессию
  /logout               → выйти из системы

Сообщения оператора форвардятся клиенту через customer_app.bot.
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import cfg
from session_manager import OperatorState, UserState, session_manager

logger = logging.getLogger(__name__)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _pending_list_text() -> str:
    sessions = session_manager.pending_sessions()
    if not sessions:
        return "Нет клиентов в очереди ✅"
    lines = ["*Клиенты в очереди:*"]
    for s in sessions:
        name = f"@{s.username}" if s.username else f"ID {s.user_id}"
        lines.append(f"• {name} — `/accept {s.user_id}`")
    return "\n".join(lines)


# ── Command handlers ──────────────────────────────────────────────────────────


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    op_id = update.effective_user.id
    op = session_manager.get_operator(op_id)
    op.state = OperatorState.AWAITING_LOGIN
    op.pending_login = None
    op.active_user_id = None

    await update.message.reply_text(
        "👋 Добро пожаловать в операторскую панель AZUR air.\n"
        "Пожалуйста, введите ваш *логин*:",
        parse_mode=ParseMode.MARKDOWN,
    )


async def cmd_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    op_id = update.effective_user.id
    op = session_manager.get_operator(op_id)

    if op.state not in (OperatorState.AUTHENTICATED, OperatorState.IN_SESSION):
        await update.message.reply_text("Сначала войдите в систему (/start).")
        return

    await update.message.reply_text(_pending_list_text(), parse_mode=ParseMode.MARKDOWN)


async def cmd_accept(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    op_id = update.effective_user.id
    op = session_manager.get_operator(op_id)

    if op.state not in (OperatorState.AUTHENTICATED, OperatorState.IN_SESSION):
        await update.message.reply_text("Сначала войдите в систему (/start).")
        return

    if op.state == OperatorState.IN_SESSION:
        await update.message.reply_text(
            f"Вы уже ведёте сессию с клиентом {op.active_user_id}. "
            "Завершите её командой /end, чтобы принять нового."
        )
        return

    args = context.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("Укажите ID клиента: /accept <user_id>")
        return

    user_id = int(args[0])
    success = await session_manager.operator_accept(op_id, user_id)

    if not success:
        await update.message.reply_text(
            f"Клиент {user_id} не найден в очереди. Возможно, другой оператор уже принял сессию."
        )
        return

    user_session = session_manager.get_user(user_id)
    await update.message.reply_text(
        f"✅ Вы подключены к клиенту @{user_session.username or user_id}.\n\n"
        f"*История переписки:*\n{user_session.format_history_text()[-3000:]}\n\n"
        f"Напишите ответ клиенту. Для завершения сессии — /end",
        parse_mode=ParseMode.MARKDOWN,
    )

    # Уведомляем клиента
    customer_app: Application = context.application.bot_data.get("customer_app")
    if customer_app:
        try:
            await customer_app.bot.send_message(
                chat_id=user_id,
                text="✅ Оператор подключился и готов вам помочь! 😊",
            )
        except Exception as e:
            logger.error("Failed to notify customer %s: %s", user_id, e)


async def cmd_end(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    op_id = update.effective_user.id
    op = session_manager.get_operator(op_id)

    if op.state != OperatorState.IN_SESSION:
        await update.message.reply_text("У вас нет активной сессии.")
        return

    user_id = await session_manager.operator_end_session(op_id)

    await update.message.reply_text(
        f"✅ Сессия с клиентом {user_id} завершена.\n"
        "Используйте /list чтобы принять следующего клиента."
    )

    # Уведомляем клиента
    customer_app: Application = context.application.bot_data.get("customer_app")
    if customer_app and user_id:
        try:
            await customer_app.bot.send_message(
                chat_id=user_id,
                text=(
                    "Оператор завершил сессию. Если у вас появятся новые вопросы — "
                    "я снова готова помочь! 😊✈️"
                ),
            )
        except Exception as e:
            logger.error("Failed to notify customer %s of session end: %s", user_id, e)


async def cmd_logout(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    op_id = update.effective_user.id
    op = session_manager.get_operator(op_id)

    if op.state == OperatorState.IN_SESSION:
        await session_manager.operator_end_session(op_id)

    op.state = OperatorState.IDLE
    op.pending_login = None
    await update.message.reply_text("Вы вышли из системы. До свидания! 👋")


# ── Message handler ───────────────────────────────────────────────────────────


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    op_id = update.effective_user.id
    text = update.message.text or ""
    op = session_manager.get_operator(op_id)

    # ── Авторизация: ввод логина ─────────────────────────────────────────────
    if op.state == OperatorState.AWAITING_LOGIN:
        op.pending_login = text.strip()
        op.state = OperatorState.AWAITING_PASSWORD
        await update.message.reply_text(
            f"Логин: `{op.pending_login}`\nТеперь введите *пароль*:",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    # ── Авторизация: ввод пароля ─────────────────────────────────────────────
    if op.state == OperatorState.AWAITING_PASSWORD:
        login = op.pending_login or ""
        expected_pass = cfg.OPERATORS.get(login)

        if expected_pass and text.strip() == expected_pass:
            op.state = OperatorState.AUTHENTICATED
            op.pending_login = None
            pending = _pending_list_text()
            await update.message.reply_text(
                f"✅ Вы вошли как *{login}*.\n\n{pending}",
                parse_mode=ParseMode.MARKDOWN,
            )
        else:
            op.state = OperatorState.AWAITING_LOGIN
            op.pending_login = None
            await update.message.reply_text(
                "❌ Неверный логин или пароль. Попробуйте снова.\nВведите *логин*:",
                parse_mode=ParseMode.MARKDOWN,
            )
        return

    # ── Не авторизован ───────────────────────────────────────────────────────
    if op.state == OperatorState.IDLE:
        await update.message.reply_text(
            "Пожалуйста, войдите в систему командой /start"
        )
        return

    # ── Авторизован, но без активной сессии ─────────────────────────────────
    if op.state == OperatorState.AUTHENTICATED:
        await update.message.reply_text(
            "У вас нет активной сессии. Используйте /list и /accept <user_id>."
        )
        return

    # ── В активной сессии — пересылаем клиенту ──────────────────────────────
    if op.state == OperatorState.IN_SESSION and op.active_user_id:
        customer_app: Application = context.application.bot_data.get("customer_app")
        if customer_app:
            try:
                await customer_app.bot.send_message(
                    chat_id=op.active_user_id,
                    text=f"👨‍💼 *Оператор*:\n{text}",
                    parse_mode=ParseMode.MARKDOWN,
                )
                # Логируем в историю сессии клиента
                user_session = session_manager.get_user(op.active_user_id)
                user_session.add_message("assistant", f"[Оператор]: {text}")
                await update.message.reply_text("✉️ Отправлено клиенту.")
            except Exception as e:
                logger.error("Failed to send operator message to customer: %s", e)
                await update.message.reply_text(f"Ошибка отправки: {e}")


# ── Application factory ───────────────────────────────────────────────────────


def create_operator_app() -> Application:
    app = (
        Application.builder()
        .token(cfg.OPERATOR_BOT_TOKEN)
        .build()
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("accept", cmd_accept))
    app.add_handler(CommandHandler("end", cmd_end))
    app.add_handler(CommandHandler("logout", cmd_logout))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    return app
