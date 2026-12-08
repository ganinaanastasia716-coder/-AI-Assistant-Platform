
from .base_agent import BaseAgent


class SalesAgent(BaseAgent):
    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.product = "Вязаный шарф ручной работы"
        self.price = 2500
        self.city = "Москва"

    def process(self, request: str) -> str:
        system_instruction = (
            "Ты профессиональный менеджер по продажам. Предлагай конкретные "
            "каналы продаж, план действий и не выдумывай контакты."
        )
        prompt = (
            f"Товар: {self.product}\nЦена: {self.price} рублей\n"
            f"Город: {self.city}\nЗапрос пользователя: {request}"
        )
        return self.ai_service.generate_text(prompt, system_instruction)
