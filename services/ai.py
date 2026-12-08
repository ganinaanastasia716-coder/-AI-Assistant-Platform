
import os
from typing import Optional

from config import OPENAI_API_KEY, OPENAI_MODEL


class AIService:
    """Единый OpenAI-сервис для всех AI-агентов."""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        self.api_key = api_key or OPENAI_API_KEY
        self.model = model or OPENAI_MODEL
        self.client = None

        if self.api_key:
            try:
                from openai import OpenAI

                self.client = OpenAI(api_key=self.api_key)
            except ImportError as exc:
                raise RuntimeError(
                    "Пакет openai не установлен."
                ) from exc

    def generate_text(self, prompt: str, system_instruction: Optional[str] = None) -> str:
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY не найден в переменных окружения.")

        if self.client is None:
            raise RuntimeError("OpenAI-клиент не инициализирован.")

        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})

        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
        )
        content = response.choices[0].message.content
        return content or ""
