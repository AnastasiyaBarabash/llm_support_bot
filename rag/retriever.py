"""
rag/retriever.py
────────────────
Векторная БД на ChromaDB + sentence-transformers (multilingual).
При первом запуске индексирует базу знаний и сохраняет на диск.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

from config import cfg
from rag.loader import Chunk, load_knowledge_base

logger = logging.getLogger(__name__)

# Флаг-файл, означающий что индекс уже построен
_INDEX_FLAG = ".indexed"


class RAGRetriever:
    def __init__(self) -> None:
        self._model: Optional[SentenceTransformer] = None
        self._collection = None
        self._client = None

    def _get_model(self) -> SentenceTransformer:
        if self._model is None:
            logger.info("Loading embedding model: %s", cfg.EMBEDDING_MODEL)
            self._model = SentenceTransformer(cfg.EMBEDDING_MODEL)
        return self._model

    def _get_collection(self):
        if self._collection is None:
            self._client = chromadb.PersistentClient(
                path=cfg.CHROMA_PATH,
                settings=Settings(anonymized_telemetry=False),
            )
            self._collection = self._client.get_or_create_collection(
                name=cfg.CHROMA_COLLECTION,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collection

    def build_index(self, force: bool = False) -> None:
        """
        Загружает базу знаний и строит индекс.
        Повторно не строит, если флаг-файл уже существует (если не force=True).
        """
        flag_path = Path(cfg.CHROMA_PATH) / _INDEX_FLAG
        if flag_path.exists() and not force:
            logger.info("Index already built, skipping. Use force=True to rebuild.")
            return

        chunks: list[Chunk] = load_knowledge_base(cfg.KB_PATH)
        if not chunks:
            logger.warning("No chunks to index!")
            return

        collection = self._get_collection()
        model = self._get_model()

        # Очищаем коллекцию перед переиндексацией
        if force:
            self._client.delete_collection(cfg.CHROMA_COLLECTION)
            self._collection = self._client.get_or_create_collection(
                name=cfg.CHROMA_COLLECTION,
                metadata={"hnsw:space": "cosine"},
            )
            collection = self._collection

        logger.info("Embedding %d chunks...", len(chunks))
        texts = [c.text for c in chunks]
        embeddings = model.encode(texts, batch_size=32, show_progress_bar=True).tolist()

        ids = [f"chunk_{i}" for i in range(len(chunks))]
        metadatas = [{"source": c.source, "heading": c.heading} for c in chunks]

        # ChromaDB принимает батчи до 5461 документов
        batch_size = 500
        for start in range(0, len(chunks), batch_size):
            end = start + batch_size
            collection.add(
                ids=ids[start:end],
                embeddings=embeddings[start:end],
                documents=texts[start:end],
                metadatas=metadatas[start:end],
            )

        flag_path.parent.mkdir(parents=True, exist_ok=True)
        flag_path.touch()
        logger.info("Index built successfully: %d chunks indexed.", len(chunks))

    def retrieve(self, query: str, top_k: int | None = None) -> list[str]:
        """
        Возвращает список текстовых чанков, релевантных запросу.
        Фильтрует по порогу схожести cfg.RAG_SCORE_THRESHOLD.
        """
        top_k = top_k or cfg.RAG_TOP_K
        collection = self._get_collection()
        model = self._get_model()

        query_embedding = model.encode([query]).tolist()
        results = collection.query(
            query_embeddings=query_embedding,
            n_results=top_k,
            include=["documents", "distances"],
        )

        docs = results.get("documents", [[]])[0]
        distances = results.get("distances", [[]])[0]

        # distances в ChromaDB cosine = 1 - cosine_similarity, поэтому:
        # similarity = 1 - distance; отбираем документы выше порога
        threshold = 1.0 - cfg.RAG_SCORE_THRESHOLD
        filtered = [
            doc for doc, dist in zip(docs, distances) if dist <= threshold
        ]

        logger.debug(
            "Query: %r | Retrieved %d/%d chunks above threshold", query, len(filtered), top_k
        )
        return filtered


# Глобальный синглтон
retriever = RAGRetriever()
