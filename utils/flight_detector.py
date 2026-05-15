"""
utils/flight_detector.py
────────────────────────
Определяет, содержит ли сообщение пользователя данные о рейсе:
— номер рейса (например: DP-123, 6R 456, A4-789, ZF1234)
— дата вылета (25.06, 25.06.2025, 25 июня, июнь 2025 и т.д.)

Если оба признака присутствуют → запрос считается запросом расписания.
Если только один — агент может уточнить, но в MVP засчитываем как расписание.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

# ── Паттерны ────────────────────────────────────────────────────────────────

# Номер рейса: IATA-код (2 символа) + опциональный разделитель + 1-4 цифры
_FLIGHT_RE = re.compile(
    r"\b([A-ZА-Я][A-ZА-Я0-9]?[-\s]?\d{1,4})\b",
    re.IGNORECASE | re.UNICODE,
)

# Дата: ДД.ММ, ДД.ММ.ГГГГ, ДД месяца, месяц ГГГГ
_MONTHS_RU = (
    "январ[яь]|феврал[яь]|март[аe]?|апрел[яь]|ма[йя]|июн[яь]|"
    "июл[яь]|август[аa]?|сентябр[яь]|октябр[яь]|ноябр[яь]|декабр[яь]"
)
_DATE_RE = re.compile(
    r"\b(\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?)"       # 25.06 / 25.06.2025
    r"|\b(\d{1,2})\s+(?:" + _MONTHS_RU + r")"         # 25 июня
    r"|\b(?:" + _MONTHS_RU + r")\s+\d{4}\b"           # июнь 2025
    r"|\bзавтра\b|\bсегодня\b",                        # завтра / сегодня
    re.IGNORECASE | re.UNICODE,
)

# Маршрутные слова: "из Москвы", "в Сочи", "Москва-Сочи"
_ROUTE_RE = re.compile(
    r"\b(из|в|до|рейс|вылет|маршрут|откуда|куда|летит|летим|полёт|перелёт)\b",
    re.IGNORECASE | re.UNICODE,
)


@dataclass
class FlightInfo:
    flight_number: Optional[str]
    date_str: Optional[str]
    raw_message: str


def detect_flight_query(text: str) -> Optional[FlightInfo]:
    """
    Возвращает FlightInfo если сообщение похоже на запрос о рейсе/расписании,
    иначе None.

    Логика:
      — Есть номер рейса → однозначно запрос о рейсе
      — Есть дата + маршрутное слово → запрос о расписании
    """
    flight_match = _FLIGHT_RE.search(text)
    date_match = _DATE_RE.search(text)
    route_match = _ROUTE_RE.search(text)

    flight_number = flight_match.group(1).upper() if flight_match else None
    date_str = date_match.group(0) if date_match else None

    is_flight_query = bool(flight_number) or bool(date_str and route_match)

    if not is_flight_query:
        return None

    return FlightInfo(
        flight_number=flight_number,
        date_str=date_str,
        raw_message=text,
    )
