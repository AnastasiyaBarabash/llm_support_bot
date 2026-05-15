"""config.py — централизованная конфигурация проекта."""
import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


def _parse_operators(raw: str) -> dict[str, str]:
    """Парсит строку 'login:pass;login2:pass2' в словарь."""
    result = {}
    for pair in raw.split(";"):
        pair = pair.strip()
        if ":" in pair:
            login, pwd = pair.split(":", 1)
            result[login.strip()] = pwd.strip()
    return result


@dataclass
class Config:
    # ── Telegram ──────────────────────────────────────────────
    CUSTOMER_BOT_TOKEN: str = field(
        default_factory=lambda: os.getenv("CUSTOMER_BOT_TOKEN", "")
    )
    OPERATOR_BOT_TOKEN: str = field(
        default_factory=lambda: os.getenv("OPERATOR_BOT_TOKEN", "")
    )

    # ── GigaChat ──────────────────────────────────────────────
    GIGACHAT_CREDENTIALS: str = field(
        default_factory=lambda: os.getenv("GIGACHAT_CREDENTIALS", "")
    )
    GIGACHAT_SCOPE: str = field(
        default_factory=lambda: os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_B2B")
    )
    GIGACHAT_MODEL: str = "GigaChat"

    # ── RAG ───────────────────────────────────────────────────
    KB_PATH: str = field(default_factory=lambda: os.getenv("KB_PATH", "knowledge_base/"))
    CHROMA_PATH: str = field(
        default_factory=lambda: os.getenv("CHROMA_PATH", "chroma_db/")
    )
    RAG_TOP_K: int = field(
        default_factory=lambda: int(os.getenv("RAG_TOP_K", "4"))
    )
    # Минимальная косинусная близость для включения чанка в контекст (0..1)
    RAG_SCORE_THRESHOLD: float = field(
        default_factory=lambda: float(os.getenv("RAG_SCORE_THRESHOLD", "0.45"))
    )
    # Имя коллекции ChromaDB
    CHROMA_COLLECTION: str = "azurair_kb"
    # Модель эмбеддингов (поддерживает русский язык)
    EMBEDDING_MODEL: str = "paraphrase-multilingual-MiniLM-L12-v2"

    # ── Operators ─────────────────────────────────────────────
    OPERATORS: dict = field(
        default_factory=lambda: _parse_operators(
            os.getenv("OPERATOR_CREDENTIALS", "operator1:pass1;operator2:pass2")
        )
    )
    # Telegram chat_id для уведомлений об ожидающих сессиях (опционально)
    OPERATOR_NOTIFY_CHAT_ID: str = field(
        default_factory=lambda: os.getenv("OPERATOR_NOTIFY_CHAT_ID", "")
    )

    # ── Поведение агента ──────────────────────────────────────
    # Максимум сообщений истории, передаваемых в GigaChat
    MAX_HISTORY_MESSAGES: int = 10
    # Если True — LLM сама добавляет маркер [NEED_OPERATOR] при неуверенности
    AGENT_UNCERTAINTY_PROMPT: bool = field(
        default_factory=lambda: os.getenv("AGENT_UNCERTAINTY_PROMPT", "true").lower()
        == "true"
    )


# Singleton
cfg = Config()
