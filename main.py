"""
main.py
───────
Точка входа. Запускает оба бота параллельно через asyncio.

Порядок запуска:
  1. Строит/проверяет RAG-индекс
  2. Создаёт оба Telegram Application
  3. Прокидывает ссылки между ними (cross-reference для relay)
  4. Запускает polling оба бота одновременно
"""

import asyncio
import logging
import sys

from config import cfg
from bots.customer_bot import create_customer_app
from bots.operator_bot import create_operator_app
from rag.retriever import retriever

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)


def build_index() -> None:
    """Строит RAG-индекс при первом запуске."""
    logger.info("Checking RAG index...")
    retriever.build_index(force=False)


async def run_bots() -> None:
    logger.info("Initializing bots...")
    customer_app = create_customer_app()
    operator_app = create_operator_app()

    # Cross-reference: боты могут вызывать методы друг друга через bot_data
    customer_app.bot_data["operator_app"] = operator_app
    operator_app.bot_data["customer_app"] = customer_app

    logger.info("Starting customer bot and operator bot...")

    async with customer_app, operator_app:
        await customer_app.initialize()
        await operator_app.initialize()

        await customer_app.start()
        await operator_app.start()

        logger.info("Both bots are running. Press Ctrl+C to stop.")

        # Запускаем polling параллельно
        await asyncio.gather(
            customer_app.updater.start_polling(drop_pending_updates=True),
            operator_app.updater.start_polling(drop_pending_updates=True),
            # Держим event loop живым
            asyncio.Event().wait(),
        )


def main() -> None:
    # Проверяем конфигурацию
    if not cfg.CUSTOMER_BOT_TOKEN:
        logger.error("CUSTOMER_BOT_TOKEN is not set!")
        sys.exit(1)
    if not cfg.OPERATOR_BOT_TOKEN:
        logger.error("OPERATOR_BOT_TOKEN is not set!")
        sys.exit(1)
    if not cfg.GIGACHAT_CREDENTIALS:
        logger.error("GIGACHAT_CREDENTIALS is not set!")
        sys.exit(1)

    # Строим индекс (синхронно, до запуска event loop)
    build_index()

    try:
        asyncio.run(run_bots())
    except KeyboardInterrupt:
        logger.info("Shutting down...")


if __name__ == "__main__":
    main()
