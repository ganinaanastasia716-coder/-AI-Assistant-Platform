from .base_agent import BaseAgent


class HealthAgent(BaseAgent):
    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.name = "HealthAgent"

    def process(self, request: str) -> str:
        system_instruction = (
            "Ты агент по здоровому образу жизни. Давай общие рекомендации "
            "по активности, сне и питанию. Не ставь диагнозы и не заменяй "
            "консультацию врача."
        )
        return self.ai_service.generate_text(request, system_instruction)
