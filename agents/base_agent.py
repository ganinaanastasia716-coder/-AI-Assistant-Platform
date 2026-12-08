import logging
from abc import ABC, abstractmethod
from typing import Any, Optional

from services.ai import AIService

logger = logging.getLogger(__name__)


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

        try:
            result = self.process(request)
            if not isinstance(result, str):
                raise TypeError("Агент должен возвращать строку.")
            return result
        except Exception:
            logger.exception("Ошибка при работе агента %s", self.__class__.__name__)
            return "Не удалось обработать запрос. Попробуйте позже."