"""
utils/flight_schedule.py
────────────────────────
Получение расписания рейсов.

MVP: заглушка — запрашивает у GigaChat красиво отформатированный ответ
на основе данных FlightInfo. В продакшне замените _fetch_real_schedule()
на вызов реального API (например, aviasales, AviationStack, собственная CRM).
"""

from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)


async def get_schedule_message(flight_ref: str) -> str:
    """
    Возвращает текстовое сообщение с расписанием для отправки клиенту.
    flight_ref — нормализованный номер рейса ('DP-123') или исходный текст.
    """
    real_result = await _fetch_real_schedule(flight_ref)
    if real_result:
        return real_result

    return (
        "✈️ К сожалению, я не могу получить актуальное расписание рейса "
        "в реальном времени.\n\n"
        "Вы можете проверить расписание на сайте [azurair.ru](https://azurair.ru) "
        "или позвонить в контактный центр: **+7(495)374-55-14**. "
        "Операторы помогут уточнить информацию о рейсе 😊"
    )


async def _fetch_real_schedule(flight_ref: str) -> Optional[str]:
    """
    *** ЗАГЛУШКА ***
    Здесь должен быть вызов реального API расписания.

    Пример интеграции (AviationStack):
    ─────────────────────────────────
    import aiohttp
    params = {
        "access_key": AVIATIONSTACK_KEY,
        "flight_iata": info.flight_number,
        "flight_date": parsed_date,
    }
    async with aiohttp.ClientSession() as session:
        async with session.get("http://api.aviationstack.com/v1/flights", params=params) as r:
            data = await r.json()
            ...форматируем и возвращаем строку...

    Пример интеграции (собственная БД/CRM через REST):
    ───────────────────────────────────────────────────
    async with aiohttp.ClientSession() as session:
        async with session.get(
            f"{INTERNAL_API}/schedule",
            params={"flight": info.flight_number, "date": info.date_str},
            headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"}
        ) as r:
            ...

    Пока возвращаем None → fallback в get_schedule_message().
    """
    return None
