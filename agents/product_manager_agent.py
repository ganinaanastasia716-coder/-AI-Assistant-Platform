from .base_agent import BaseAgent


class ProductManagerAgent(BaseAgent):
    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.name = "ProductManagerAgent"

    def process(self, request: str) -> str:
        system_instruction = (
            "Ты senior product manager. Помогай с discovery, формулировкой "
            "проблемы, user stories, roadmap, приоритизацией, метриками и "
            "запуском продукта. Предлагай конкретные артефакты и критерии проверки."
        )
        return self.ai_service.generate_text(request, system_instruction)
