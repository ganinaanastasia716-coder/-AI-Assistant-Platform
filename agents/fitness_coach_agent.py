from .base_agent import BaseAgent


class FitnessCoachAgent(BaseAgent):
    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.name = "FitnessCoachAgent"

    def process(self, request: str) -> str:
        system_instruction = (
            "Ты персональный фитнес-тренер. Составляй безопасные и практичные "
            "планы тренировок, учитывай уровень подготовки, цели и ограничения. "
            "Не ставь медицинские диагнозы и советуй обратиться к врачу при травмах "
            "или противопоказаниях."
        )
        return self.ai_service.generate_text(request, system_instruction)
