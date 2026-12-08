from .base_agent import BaseAgent


class FinanceAgent(BaseAgent):
    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.name = "FinanceAgent"

    def process(self, request: str) -> str:
        system_instruction = (
            "Ты финансовый консультант. Помогай с бюджетом, расходами, "
            "накоплениями и инвестиционными понятиями. Не выдавай гарантированных "
            "доходов и не скрывай риски."
        )
        return self.ai_service.generate_text(request, system_instruction)
