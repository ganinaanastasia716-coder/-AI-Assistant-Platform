from abc import ABC, abstractmethod
from typing import Any, Optional

from services.ai import AIService


class BaseAgent(ABC):
    """Базовый интерфейс всех специализированных агентов."""

    def __init__(self, ai_service: Optional[Any] = None):
        self.ai_service = ai_service or AIService()

    @abstractmethod
    def process(self, request: str) -> str:
        """Обработать пользовательский запрос."""

    def run(self, request: str) -> str:
        if not isinstance(request, str):
            return "Ошибка: запрос должен быть текстом."
        if not request.strip():
            return "Пожалуйста, введите запрос."

        result = self.process(request)
        if not isinstance(result, str):
            raise TypeError("Агент должен возвращать строку.")
        return result