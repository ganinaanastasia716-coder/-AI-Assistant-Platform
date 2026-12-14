"""Инструменты агентов. Каждый инструмент доступен только тем агентам, которым он назначен."""
import logging
import os
import time
import uuid
from contextlib import closing
from typing import Callable, Dict, List

import requests

logger = logging.getLogger(__name__)

# Какие инструменты разрешены каждому агенту (по имени класса).
AGENT_TOOLS: Dict[str, List[str]] = {
    "SalesAgent": ["search_web"],
    "TravelAgent": ["search_web"],
    "BusinessAgent": ["search_web"],
    "FinanceAgent": ["search_web"],
    "LogisticsAgent": ["search_web", "calc_shipping_weight"],
    "EducationAgent": ["search_web"],
    "ProductManagerAgent": ["search_web"],
    "JobAgent": ["search_web"],
    "LifeAgent": ["create_schedule", "send_telegram_report"],
    "FitnessCoachAgent": ["create_schedule", "send_telegram_report"],
    "HealthAgent": ["create_schedule", "send_telegram_report"],
}


def _search_web_impl(query: str) -> str:
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if not key:
        return "Поиск в интернете не настроен: добавьте TAVILY_API_KEY в .env."
    try:
        resp = requests.post(
            "https://api.tavily.com/search",
            json={"api_key": key, "query": query, "max_results": 5, "search_depth": "basic"},
            timeout=20,
        )
        resp.raise_for_status()
        results = resp.json().get("results", [])
    except requests.RequestException as exc:
        logger.warning("Поиск не удался: %s", exc)
        return "Поиск временно недоступен."
    if not results:
        return "По этому запросу ничего не найдено."
    lines = []
    for item in results:
        lines.append(f"- {item.get('title', '')}\n  {item.get('url', '')}\n  {item.get('content', '')[:300]}")
    return "Результаты поиска:\n" + "\n".join(lines)


def build_tools(account_id: str, agent_class_name: str) -> List[Callable]:
    """Инструменты для конкретного аккаунта и агента."""
    names = AGENT_TOOLS.get(agent_class_name, [])
    if not names or not account_id:
        return []

    def search_web(query: str) -> str:
        """Ищет актуальную информацию в интернете. Используй, когда нужны свежие цены, новости, расписания или факты, которых нет в запросе.

        Args:
            query: короткий поисковый запрос на языке, на котором нужна информация.
        """
        return _search_web_impl(query)

    def create_schedule(agent: str, prompt: str, every_minutes: int) -> str:
        """Создаёт автоматическое задание: агент будет выполнять его по расписанию и сохранять отчёт в ленту.

        Args:
            agent: ключ агента, например health или fitness_coach.
            prompt: что нужно делать в каждом запуске.
            every_minutes: период в минутах, от 5 до 10080.
        """
        from automation import ALLOWED_AGENTS, _connect
        if agent not in ALLOWED_AGENTS:
            return f"Агент «{agent}» не поддерживает расписания."
        if not 5 <= every_minutes <= 10080:
            return "Период должен быть от 5 минут до 7 дней."
        if len(prompt.strip()) < 3:
            return "Опишите задание подробнее."
        now = time.time()
        with closing(_connect()) as conn:
            conn.execute(
                "INSERT INTO schedules (id, user_id, agent, prompt, every_minutes, telegram_chat_id, "
                "enabled, next_run, last_run, created_at) VALUES (?, ?, ?, ?, ?, NULL, 1, ?, NULL, ?)",
                (uuid.uuid4().hex, account_id, agent, prompt.strip(), every_minutes, now, now),
            )
            conn.commit()
        return "Расписание создано. Первый отчёт появится в ленте в ближайшие минуты."

    def send_telegram_report(text: str) -> str:
        """Отправляет текст в Telegram пользователя. Используй, когда пользователь просит прислать результат в Telegram.

        Args:
            text: текст отчёта.
        """
        from automation import default_chat_id, send_telegram
        chat = default_chat_id()
        if not chat:
            return "Telegram не настроен: нет TELEGRAM_CHAT_ID в .env."
        ok, error = send_telegram(chat, text)
        return "Отправлено в Telegram." if ok else f"Не отправлено: {error}"

    def calc_shipping_weight(length_cm: float, width_cm: float, height_cm: float, actual_kg: float, volumetric_divisor: int = 5000) -> str:
        """Считает оплачиваемый вес посылки: больший из фактического и объёмного веса.

        Args:
            length_cm: длина места в сантиметрах.
            width_cm: ширина места в сантиметрах.
            height_cm: высота места в сантиметрах.
            actual_kg: фактический вес места в килограммах.
            volumetric_divisor: делитель перевозчика, обычно 5000 (или 6000 у некоторых служб).
        """
        dims = [length_cm, width_cm, height_cm, actual_kg]
        if any(v <= 0 for v in dims) or volumetric_divisor <= 0:
            return "Все размеры и вес должны быть больше нуля."
        volumetric = length_cm * width_cm * height_cm / volumetric_divisor
        chargeable = max(actual_kg, volumetric)
        basis = "объёмный" if volumetric > actual_kg else "фактический"
        return (
            f"Объёмный вес: {volumetric:.2f} кг (делитель {volumetric_divisor}). "
            f"Фактический: {actual_kg:.2f} кг. "
            f"Оплачиваемый вес: {chargeable:.2f} кг ({basis} больше). "
            "Проверьте делитель в тарифах выбранной службы."
        )

    available = {
        "calc_shipping_weight": calc_shipping_weight,
        "search_web": search_web,
        "create_schedule": create_schedule,
        "send_telegram_report": send_telegram_report,
    }
    return [available[n] for n in names if n in available]
