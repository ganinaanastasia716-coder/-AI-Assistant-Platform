
from .base_agent import BaseAgent


class BusinessAgent(BaseAgent):

    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.name = "Business Agent"

    def analyze_idea(self, idea):
        return {
            "agent": self.name,
            "idea": idea,
            "tasks": [
                "Анализ рынка",
                "Определение целевой аудитории",
                "Поиск потенциальных клиентов",
                "Оценка способов монетизации",
                "Разработка стратегии продаж"
            ]
        }

    def find_opportunities(self, niche):
        return {
            "agent": self.name,
            "niche": niche,
            "opportunities": [
                "Поиск потенциальных покупателей",
                "Поиск партнёров",
                "Анализ конкурентов",
                "Поиск каналов продаж"
            ]
        }

    def process(self, request):
        system_instruction = (
            "Ты бизнес-консультант. Анализируй нишу, аудиторию, монетизацию "
            "и давай последовательный план запуска."
        )
        return self.ai_service.generate_text(request, system_instruction)
