"""
session_manager.py
─────────────────
Центральный state-manager. Хранит состояние сессий клиентов и операторов
в памяти (для production замените на Redis).

Состояния клиентской сессии
────────────────────────────
NORMAL             → агент обрабатывает сообщения через RAG
AWAITING_OPERATOR  → агент предложил оператора, ждёт ответа пользователя (да/нет)
WITH_OPERATOR      → оператор подключён, сообщения релеятся напрямую
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional

logger = logging.getLogger(__name__)


class UserState(Enum):
    NORMAL = auto()
    AWAITING_OPERATOR = auto()
    WITH_OPERATOR = auto()


@dataclass
class Message:
    role: str        # "user" | "assistant"
    content: str


@dataclass
class UserSession:
    user_id: int
    username: Optional[str] = None
    state: UserState = UserState.NORMAL
    history: list[Message] = field(default_factory=list)
    operator_id: Optional[int] = None   # Telegram user_id оператора

    def add_message(self, role: str, content: str) -> None:
        self.history.append(Message(role=role, content=content))

    def history_for_llm(self, max_msgs: int = 10) -> list[dict]:
        """Возвращает историю в формате GigaChat messages."""
        return [
            {"role": m.role, "content": m.content}
            for m in self.history[-max_msgs:]
        ]

    def format_history_text(self) -> str:
        """Текстовый дамп сессии для пересылки оператору."""
        lines = [f"=== Сессия клиента @{self.username or self.user_id} ==="]
        for m in self.history:
            prefix = "👤 Клиент" if m.role == "user" else "🤖 Бот"
            lines.append(f"{prefix}: {m.content}")
        return "\n".join(lines)


class OperatorState(Enum):
    IDLE = auto()           # Не авторизован
    AWAITING_LOGIN = auto()
    AWAITING_PASSWORD = auto()
    AUTHENTICATED = auto()  # Авторизован, без активной сессии
    IN_SESSION = auto()     # Ведёт сессию с клиентом


@dataclass
class OperatorSession:
    operator_id: int
    state: OperatorState = OperatorState.IDLE
    pending_login: Optional[str] = None   # временно хранит логин
    active_user_id: Optional[int] = None  # с каким клиентом сейчас работает


class SessionManager:
    """Синглтон. Управляет всеми сессиями."""

    def __init__(self) -> None:
        self._users: dict[int, UserSession] = {}
        self._operators: dict[int, OperatorSession] = {}
        # Очередь клиентов, ожидающих оператора: {user_id: UserSession}
        self._operator_queue: dict[int, UserSession] = {}
        self._lock = asyncio.Lock()

    # ── User sessions ─────────────────────────────────────────

    def get_user(self, user_id: int, username: str | None = None) -> UserSession:
        if user_id not in self._users:
            self._users[user_id] = UserSession(user_id=user_id, username=username)
        return self._users[user_id]

    async def set_user_state(self, user_id: int, state: UserState) -> None:
        async with self._lock:
            if user_id in self._users:
                self._users[user_id].state = state

    async def request_operator(self, user_id: int) -> None:
        """Перевести клиента в очередь ожидания оператора."""
        async with self._lock:
            session = self._users.get(user_id)
            if session:
                session.state = UserState.AWAITING_OPERATOR
                self._operator_queue[user_id] = session
                logger.info("User %s added to operator queue", user_id)

    async def cancel_operator_request(self, user_id: int) -> None:
        async with self._lock:
            session = self._users.get(user_id)
            if session:
                session.state = UserState.NORMAL
            self._operator_queue.pop(user_id, None)

    def pending_sessions(self) -> list[UserSession]:
        """Список клиентов в очереди (для показа операторам)."""
        return list(self._operator_queue.values())

    # ── Operator sessions ─────────────────────────────────────

    def get_operator(self, operator_id: int) -> OperatorSession:
        if operator_id not in self._operators:
            self._operators[operator_id] = OperatorSession(operator_id=operator_id)
        return self._operators[operator_id]

    async def operator_accept(self, operator_id: int, user_id: int) -> bool:
        """Оператор принимает сессию клиента. Возвращает True при успехе."""
        async with self._lock:
            user_session = self._operator_queue.pop(user_id, None)
            if not user_session:
                return False
            user_session.state = UserState.WITH_OPERATOR
            user_session.operator_id = operator_id

            op = self.get_operator(operator_id)
            op.state = OperatorState.IN_SESSION
            op.active_user_id = user_id
            logger.info("Operator %s accepted user %s", operator_id, user_id)
            return True

    async def operator_end_session(self, operator_id: int) -> Optional[int]:
        """Оператор завершает сессию. Возвращает user_id, если был."""
        async with self._lock:
            op = self._operators.get(operator_id)
            if not op or not op.active_user_id:
                return None
            user_id = op.active_user_id
            user_session = self._users.get(user_id)
            if user_session:
                user_session.state = UserState.NORMAL
                user_session.operator_id = None
            op.state = OperatorState.AUTHENTICATED
            op.active_user_id = None
            logger.info("Operator %s ended session with user %s", operator_id, user_id)
            return user_id

    def find_operator_for_user(self, user_id: int) -> Optional[int]:
        """Найти operator_id, обслуживающего данного клиента."""
        for op_id, op in self._operators.items():
            if op.active_user_id == user_id:
                return op_id
        return None


# Глобальный синглтон
session_manager = SessionManager()
