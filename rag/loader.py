"""
rag/loader.py
─────────────
Загружает .md файлы из папки базы знаний и разбивает их на чанки.
Стратегия: делим по заголовкам второго уровня (##), внутри — по абзацам.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import logging

logger = logging.getLogger(__name__)

# Минимальная длина чанка (символов), чтобы не индексировать пустые секции
MIN_CHUNK_LEN = 60
# Максимальная длина чанка (символов) перед принудительным разбиением
MAX_CHUNK_LEN = 1200


@dataclass
class Chunk:
    text: str
    source: str    # имя файла
    heading: str   # заголовок раздела


def _split_by_headings(md_text: str) -> list[tuple[str, str]]:
    """
    Возвращает список (heading, body) по заголовкам ## и ###.
    Всё до первого заголовка попадает в heading=''.
    """
    pattern = re.compile(r"^(#{1,3}\s+.+)$", re.MULTILINE)
    parts: list[tuple[str, str]] = []
    positions = [m.start() for m in pattern.finditer(md_text)]
    headings = [m.group(0).strip() for m in pattern.finditer(md_text)]

    if not positions:
        return [("", md_text)]

    # Текст до первого заголовка
    if positions[0] > 0:
        parts.append(("", md_text[: positions[0]]))

    for i, (pos, heading) in enumerate(zip(positions, headings)):
        end = positions[i + 1] if i + 1 < len(positions) else len(md_text)
        body = md_text[pos:end]
        parts.append((heading, body))

    return parts


def _split_long_chunk(text: str, max_len: int = MAX_CHUNK_LEN) -> list[str]:
    """Режет длинный текст по абзацам, не превышая max_len символов."""
    paragraphs = re.split(r"\n{2,}", text)
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        if len(current) + len(para) + 2 > max_len and current:
            chunks.append(current.strip())
            current = para
        else:
            current = (current + "\n\n" + para).strip() if current else para
    if current:
        chunks.append(current.strip())
    return chunks or [text]


def load_knowledge_base(kb_path: str) -> list[Chunk]:
    """
    Читает все .md файлы из kb_path и возвращает список Chunk.
    """
    kb_dir = Path(kb_path)
    if not kb_dir.exists():
        logger.warning("Knowledge base directory not found: %s", kb_path)
        return []

    chunks: list[Chunk] = []
    md_files = list(kb_dir.rglob("*.md"))
    logger.info("Found %d .md files in %s", len(md_files), kb_path)

    for md_file in md_files:
        try:
            text = md_file.read_text(encoding="utf-8")
        except Exception as e:
            logger.error("Cannot read %s: %s", md_file, e)
            continue

        source = str(md_file.relative_to(kb_dir))
        sections = _split_by_headings(text)

        for heading, body in sections:
            # Убираем markdown-разметку для хранения в векторной БД
            clean_body = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", body)  # links
            clean_body = re.sub(r"[*_`#>]+", "", clean_body)             # formatting
            clean_body = re.sub(r"\s+", " ", clean_body).strip()

            if len(clean_body) < MIN_CHUNK_LEN:
                continue

            sub_chunks = _split_long_chunk(clean_body)
            for sc in sub_chunks:
                if len(sc) >= MIN_CHUNK_LEN:
                    chunks.append(Chunk(text=sc, source=source, heading=heading))

    logger.info("Loaded %d chunks from knowledge base", len(chunks))
    return chunks
