from memory.agent_memory import AgentMemory
import logging
from typing import Any, Dict, Optional
import inspect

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
from learning.training_manager import TrainingManager
from learning.feedback_manager import FeedbackManager

logger = logging.getLogger(__name__)


class Coordinator:
    """Центральный координатор специализированных AI-агентов."""

    def __init__(
        self,
        ai_service=None,
        memory=None,
        training=None,
        feedback=None,
        agent_classes=None,
    ):
        self.ai_service = ai_service or AIService()
        self.memory = memory or AgentMemory()
        self.training = training or TrainingManager(ai_service=self.ai_service)
        self.feedback = feedback or FeedbackManager(
            knowledge=self.training.knowledge,
            training_manager=self.training,
        )

        self.agents: Dict[str, Any] = {}
        self.registration_errors: Dict[str, str] = {}
        self.agent_classes = agent_classes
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

    def remember(self, user_id: str, key: str, value: Any) -> None:
        """Сохранить факт о конкретном пользователе."""
        self.memory.add_fact(str(user_id), key, value)

    def recall(self, user_id: str, query: Optional[str] = None) -> Dict[str, Any]:
        """Получить изолированный контекст конкретного пользователя."""
        return self.memory.get_context(str(user_id), query=query)

    def save_interaction(
        self,
        user_id: str,
        agent_name: str,
        request: str,
        response: str,
    ) -> None:
        """Сохранить запрос и ответ в память конкретного пользователя."""
        user_id = str(user_id)
        self.memory.add_message(user_id, agent_name, "user", request)
        self.memory.add_message(user_id, agent_name, "assistant", response)

    def submit_feedback(
        self,
        agent_name,
        user_request,
        agent_response,
        rating,
        comment="",
        corrected_response="",
    ):
        return self.feedback.add_feedback(
            agent_name,
            user_request,
            agent_response,
            rating,
            comment,
            corrected_response,
        )

    def analyze_agent_feedback(self, agent_name):
        return self.feedback.analyze_feedback(agent_name)

    def improve_agent_from_feedback(self, agent_name, apply=False):
        return self.feedback.transfer_to_training(
            agent_name,
            training_manager=self.training,
            apply=apply,
        )

    def _build_context_prompt(
        self,
        user_id: str,
        request: str,
        agent_name: str = "general",
    ) -> str:
        context = self.recall(user_id, query=request)
        facts = context.get("facts", {})
        history = context.get("history", [])
        mem0_memories = context.get("mem0", [])

        lines = ["Контекст пользователя:"]
        if facts:
            lines.append("Известные факты:")
            for key, value in facts.items():
                lines.append(f"- {key}: {value}")
        else:
            lines.append("Известные факты: отсутствуют.")

        if history:
            lines.append("Предыдущие сообщения:")
            for item in history[-10:]:
                role = "Пользователь" if item.get("role") == "user" else "Ассистент"
                agent = item.get("agent")
                suffix = f" ({agent})" if agent else ""
                lines.append(
                    f"- {role}{suffix}: {item.get('content', '')}"
                )

        if mem0_memories:
            lines.append("Релевантные воспоминания Mem0:")
            for item in mem0_memories:
                memory_text = item.get("memory") or item.get("text")
                if memory_text:
                    lines.append(f"- {memory_text}")

        training_context = self.training.build_training_context(agent_name)
        if training_context:
            lines.append(training_context)

        build_semantic_context = getattr(
            self.training,
            "build_semantic_training_context",
            None,
        )
        if callable(build_semantic_context):
            try:
                semantic_context = build_semantic_context(
                    agent_name,
                    request,
                    limit=5,
                )
                if semantic_context:
                    lines.append(semantic_context)
            except Exception:
                logger.exception(
                    "Не удалось получить семантический контекст ChromaDB."
                )

        lines.append(f"Текущий запрос пользователя:\n{request}")
        return "\n".join(lines)

    def register_agent(self, name: str, agent: Any) -> None:
        if not callable(getattr(agent, "run", None)):
            raise TypeError(f"Агент {name} не имеет метода run(request)")
        self.agents[name] = agent
        logger.info("Зарегистрирован агент: %s", name)

    def register_all_agents(self) -> None:
        agent_classes = self.agent_classes or {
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
                constructor = inspect.signature(agent_class)
                accepts_ai_service = (
                    "ai_service" in constructor.parameters
                    or any(
                        parameter.kind == inspect.Parameter.VAR_KEYWORD
                        for parameter in constructor.parameters.values()
                    )
                )
                agent = (
                    agent_class(ai_service=self.ai_service)
                    if accepts_ai_service
                    else agent_class()
                )
                self.register_agent(name, agent)
            except Exception as exc:
                self.registration_errors[name] = str(exc)
                logger.exception("Не удалось зарегистрировать агента %s", name)

    def list_agents(self) -> list:
        return list(self.agents.keys())

    def detect_agent(self, request: str) -> Optional[str]:
        text = request.lower().strip()
        candidates = []
        for agent_name, keywords in self.routes.items():
            if agent_name not in self.agents:
                continue

            score = 0
            for keyword in keywords:
                if keyword in text:
                    score += len(keyword)

            if score:
                candidates.append((score, agent_name))

        if not candidates:
            return None

        candidates.sort(key=lambda item: (-item[0], item[1]))
        return candidates[0][1]
        return None

    def process_request(
        self,
        request: str,
        user_id: str = "default",
    ) -> Dict[str, Any]:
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

        user_id = str(user_id or "default")
        selected_agent = self.detect_agent(request)
        agent_name = selected_agent or "general"
        fallback_used = False

        try:
            contextual_request = self._build_context_prompt(
                user_id,
                request,
                agent_name,
            )

            if selected_agent:
                try:
                    result = self.agents[selected_agent].run(contextual_request)
                    response = str(result).strip()
                    if not response:
                        raise RuntimeError(
                            f"Агент {selected_agent} вернул пустой ответ."
                        )
                except Exception as exc:
                    logger.exception(
                        "Агент %s не обработал запрос; используется fallback.",
                        selected_agent,
                    )
                    fallback_used = True
                    agent_name = "general"
                    result = self._general_fallback(
                        request,
                        user_id,
                        selected_agent,
                        str(exc),
                    )
            else:
                result = self.ai_service.generate_text(
                    prompt=contextual_request,
                    system_instruction=(
                        "Ты универсальный помощник платформы из нескольких "
                        "специализированных AI-агентов. Ответь полезно и конкретно."
                    ),
                )

            response = str(result)
            if not response.strip():
                raise RuntimeError("Платформа не получила ответ от AI-сервиса.")

            self.save_interaction(
                user_id,
                agent_name,
                request,
                response,
            )

            return {
                "success": True,
                "agent": agent_name,
                "response": response,
                "error": None,
                "fallback_used": fallback_used,
            }
        except Exception as exc:
            logger.exception("Ошибка обработки запроса")
            return {
                "success": False,
                "agent": agent_name,
                "response": "Не удалось обработать запрос. Попробуйте ещё раз.",
                "error": "Processing error",
                "fallback_used": fallback_used,
                "details": str(exc),
            }

    def _general_fallback(
        self,
        request,
        user_id,
        failed_agent,
        error,
    ):
        contextual_request = self._build_context_prompt(
            user_id,
            request,
            "general",
        )
        system_instruction = (
            "Ты универсальный резервный помощник платформы. "
            f"Специализированный агент {failed_agent} временно недоступен "
            f"из-за ошибки: {error}. Ответь полезно, честно и конкретно."
        )
        return self.ai_service.generate_text(
            prompt=contextual_request,
            system_instruction=system_instruction,
        )

    def run(self, request: str) -> Dict[str, Any]:
        return self.process_request(request)
