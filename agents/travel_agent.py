
from .base_agent import BaseAgent


class TravelAgent(BaseAgent):

    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.name = "TravelAgent"

        self.preferences = {
            "currency": "USD",
            "travel_style": "flexible",
            "transport": ["plane", "train", "bus", "car"],
            "accommodation": ["hotel", "hostel", "apartment"]
        }

    def search_flights(self, origin, destination, date):
        """
        Поиск авиабилетов.
        """

        return {
            "type": "flight",
            "origin": origin,
            "destination": destination,
            "date": date,
            "status": "search_api_required"
        }

    def search_hotels(self, city, check_in, check_out):
        """
        Поиск гостиниц и апартаментов.
        """

        return {
            "type": "accommodation",
            "city": city,
            "check_in": check_in,
            "check_out": check_out,
            "status": "search_api_required"
        }

    def plan_route(self, origin, destination):
        """
        Планирование маршрута.
        """

        return {
            "origin": origin,
            "destination": destination,
            "transport_options": self.preferences["transport"],
            "status": "route_calculation_required"
        }

    def calculate_budget(self, expenses):
        """
        Расчёт бюджета путешествия.
        """

        total = sum(expenses.values())

        return {
            "expenses": expenses,
            "total": total,
            "currency": self.preferences["currency"]
        }

    def visa_information(self, country, nationality):
        """
        Подготовка запроса для проверки визовых требований.
        """

        return {
            "country": country,
            "nationality": nationality,
            "status": "official_source_check_required"
        }

    def create_itinerary(self, destination, days, interests):
        """
        Создание плана путешествия.
        """

        return {
            "destination": destination,
            "days": days,
            "interests": interests,
            "status": "itinerary_generation_required"
        }

    def process(self, task):
        system_instruction = (
            "Ты агент по путешествиям. Давай практичные рекомендации "
            "по маршруту, транспорту, размещению, бюджету и визам."
        )
        return self.ai_service.generate_text(task, system_instruction)


if __name__ == "__main__":

    agent = TravelAgent()

    print(agent.plan_route("Phuket", "Singapore"))

    print(
        agent.calculate_budget({
            "flights": 200,
            "hotel": 150,
            "food": 80,
            "transport": 30
        })
    )
