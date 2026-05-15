"""
scripts/rebuild_index.py
────────────────────────
Утилита для принудительной пересборки RAG-индекса.
Запуск: python scripts/rebuild_index.py [--force]

Используйте после обновления базы знаний.
"""

import argparse
import logging
import sys
from pathlib import Path

# Добавляем корень проекта в sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from rag.retriever import retriever

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rebuild RAG index from knowledge base")
    parser.add_argument(
        "--force", action="store_true", help="Force rebuild even if index exists"
    )
    args = parser.parse_args()

    retriever.build_index(force=args.force)
    print("✅ Done.")
