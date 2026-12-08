import logging
from typing import Any, Dict, Optional

from agents.business_agent import BusinessAgent
from agents.education_agent import EducationAgent
from agents.finance_agent import FinanceAgent
from agents.fitness_coach_agent import FitnessCoachAgent
from agents.health_agent import HealthAgent
from agents.job_agent import JobAgent
from agents.life_agent import LifeAgent
from agents.logistics_agent import LogisticsAgent
from agents.product_manager_agent import ProductManagerAgent
from agents.sales_agent import SalesAgent
from agents.travel_agent import TravelAgent
from services.ai import AIService

logger = logging.getLogger(__name__)


class Coordinator:
    """Центральный координатор специализированных AI-агентов."""

    def __init__(self, ai_service=None):
        self.ai_service = ai_service or AIService()
        self.agents: Dict[str, Any] = {}
        self.routes = {
            "travel": (
                "путешествие", "путешествовать", "отель", "билет",
                "авиабилет", "виза", "туризм", "маршрут", "перелет", "поездка",
            ),
            "sales": (
                "продать", "продажа", "клиент", "покупатель", "товар",
                "магазин", "маркетинг", "реклама",
            ),
            "business": (
                "бизнес", "предпринимательство", "заработок", "доход",
                "прибыль", "стартап", "компания",
            ),
            "job": (
                "ищу работу", "найти работу", "поиск работы", "ваканс", "резюме", "зарплат",
                "трудоустройство", "собеседование", "карьера",
            ),
            "life": (
                "план", "расписание", "цель", "привычка",
                "организация", "саморазвитие",
            ),
            "logistics": (
                "достав", "логист", "перевоз", "склад", "груз", "транспорт",
            ),
            "finance": (
                "финанс", "бюджет", "накоп", "расход", "инвести", "кредит", "пенси",
            ),
            "education": (
                "учеб", "обуч", "школ", "университет", "курс", "экзамен", "образован",
            ),
            "fitness_coach": (
                "фитнес", "тренировк", "тренаж", "силов", "кардио",
                "crossfit", "hyrox", "бег", "упражн", "программу трениров",
            ),
            "health": (
                "здоров", "спорт", "сон", "питани", "медицин",
            ),
            "product_manager": (
                "продукт", "product", "roadmap", "бэклог", "backlog",
                "приоритизац", "метрик", "kpi", "продуктов", "discovery",
                "user story", "userstories",
            ),
        }
        self.register_all_agents()

    def register_agent(self, name: str, agent: Any) -> None:
        if not callable(getattr(agent, "run", None)):
            raise TypeError(f"Агент {name} не имеет метода run(request)")
        self.agents[name] = agent
        logger.info("Зарегистрирован агент: %s", name)

    def register_all_agents(self) -> None:
        agent_classes = {
            "sales": SalesAgent,
            "travel": TravelAgent,
            "business": BusinessAgent,
            "job": JobAgent,
            "life": LifeAgent,
            "logistics": LogisticsAgent,
            "finance": FinanceAgent,
            "education": EducationAgent,
            "health": HealthAgent,
            "fitness_coach": FitnessCoachAgent,
            "product_manager": ProductManagerAgent,
        }

        for name, agent_class in agent_classes.items():
            try:
                self.register_agent(name, agent_class(ai_service=self.ai_service))
            except Exception:
                logger.exception("Не удалось зарегистрировать агента %s", name)

    def list_agents(self) -> list:
        return list(self.agents.keys())

    def detect_agent(self, request: str) -> Optional[str]:
        text = request.lower()
        for agent_name, keywords in self.routes.items():
            if agent_name in self.agents and any(word in text for word in keywords):
                return agent_name
        return None

    def process_request(self, request: str) -> Dict[str, Any]:
        if not isinstance(request, str):
            return {
                "success": False,
                "agent": None,
                "response": "Запрос должен быть текстом.",
                "error": "Invalid request type",
            }
        if not request.strip():
            return {
                "success": False,
                "agent": None,
                "response": "Введите запрос.",
                "error": "Empty request",
            }

        agent_name = self.detect_agent(request)
        try:
            if agent_name:
                result = self.agents[agent_name].run(request)
            else:
                agent_name = "general"
                result = self.ai_service.generate_text(
                    prompt=request,
                    system_instruction=(
                        "Ты универсальный помощник платформы из нескольких "
                        "специализированных AI-агентов. Ответь полезно и конкретно."
                    ),
                )

            return {
                "success": True,
                "agent": agent_name,
                "response": str(result),
                "error": None,
            }
        except Exception:
            logger.exception("Ошибка обработки запроса")
            return {
                "success": False,
                "agent": agent_name,
                "response": "Не удалось обработать запрос. Попробуйте ещё раз.",
                "error": "Processing error",
            }

    def run(self, request: str) -> Dict[str, Any]:
        return self.process_request(request)
