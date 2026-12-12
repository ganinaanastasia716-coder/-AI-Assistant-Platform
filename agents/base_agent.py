from abc import ABC
from typing import Any, Optional

from services.ai import AIService

# Общие правила для всех агентов: честность, уточнения, единый формат ответа.
COMMON_RULES = (
    "Отвечай на языке пользователя (по умолчанию по-русски). "
    "Не выдумывай факты, цены, контакты, ссылки и даты: если данных нет, прямо так и скажи. "
    "Если в запросе есть блок «Контекст пользователя», опирайся на его факты о пользователе. "
    "Если нужных данных нет ни в запросе, ни в контексте, задай 1–3 конкретных уточняющих вопроса "
    "в конце ответа. "
    "Формат ответа: сначала главный вывод в 1–2 предложениях, затем пошаговый план или список, "
    "затем раздел «Что уточнить», если нужны данные от пользователя."
)


class BaseAgent(ABC):
    """Базовый класс всех агентов платформы.

    Агенты общие для всех пользователей, поэтому здесь не хранятся личные данные.
    Факты о пользователе координатор передаёт внутри запроса.
    """

    name = "Agent"
    instruction = "Ты полезный ассистент."

    def __init__(self, ai_service: Optional[Any] = None):
        self.ai_service = ai_service or AIService()

    def answer(self, request: str, instruction: Optional[str] = None) -> str:
        """Единая точка вызова модели для всех агентов."""
        system = f"{instruction or self.instruction}\n\n{COMMON_RULES}"
        return self.ai_service.generate_text(request, system)

    def process(self, request: str) -> str:
        return self.answer(request)

    def run(self, request: str) -> str:
        if not isinstance(request, str):
            return "Ошибка: запрос должен быть текстом."
        if not request.strip():
            return "Пожалуйста, введите запрос."
        result = self.process(request)
        if not isinstance(result, str):
            raise TypeError("Агент должен возвращать строку.")
        return result
