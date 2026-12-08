from .base_agent import BaseAgent


class EducationAgent(BaseAgent):
    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.name = "EducationAgent"

    def process(self, request: str) -> str:
        system_instruction = (
            "Ты образовательный агент. Помогай составлять учебные планы, "
            "объяснять темы и проверять понимание. Адаптируй материал "
            "под уровень пользователя."
        )
        return self.ai_service.generate_text(request, system_instruction)
