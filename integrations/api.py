
from typing import Optional

from services.ai import AIService


def generate_text(prompt: str, system_instruction: Optional[str] = None) -> str:
    """Точка API-слоя для вызова общего OpenAI-сервиса."""
    return AIService().generate_text(prompt, system_instruction)
