
from .base_agent import BaseAgent


class LogisticsAgent(BaseAgent):

    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.delivery_services = [
            "СДЭК",
            "Почта России",
            "Курьерская доставка"
        ]

    def calculate_delivery(self, city_from, city_to):
        return {
            "from": city_from,
            "to": city_to,
            "services": self.delivery_services,
            "status": "needs_calculation",
            "message": "Для точной стоимости нужны вес и габариты отправления"
        }

    def compare_delivery(self, city_from, city_to):
        return {
            "route": f"{city_from} — {city_to}",
            "options": self.delivery_services
        }

    def process(self, task):
        system_instruction = (
            "Ты логистический консультант. Помогай сравнивать доставку, "
            "маршруты, сроки и давать практичный план перевозки."
        )
        return self.ai_service.generate_text(task, system_instruction)


if __name__ == "__main__":
    agent = LogisticsAgent()

    result = agent.calculate_delivery(
        "Москва",
        "Санкт-Петербург"
    )

    print(result)
