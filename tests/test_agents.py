import unittest

from agents.base_agent import BaseAgent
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


class MockAIService:
    def generate_text(self, prompt, system_instruction=None):
        return "mock-agent-response"


class AgentTests(unittest.TestCase):
    def test_all_agents_have_unified_run_contract(self):
        classes = (
            SalesAgent, TravelAgent, BusinessAgent, JobAgent, LifeAgent,
            LogisticsAgent, FinanceAgent, EducationAgent, HealthAgent,
            FitnessCoachAgent, ProductManagerAgent,
        )
        for agent_class in classes:
            with self.subTest(agent=agent_class.__name__):
                agent = agent_class(ai_service=MockAIService())
                self.assertTrue(callable(agent.run))
                self.assertTrue(issubclass(agent_class, BaseAgent))
                self.assertEqual(agent.run("тестовый запрос"), "mock-agent-response")

    def test_base_agent_rejects_empty_request(self):
        class ConcreteAgent(BaseAgent):
            def process(self, request):
                return request

        agent = ConcreteAgent(ai_service=MockAIService())
        self.assertEqual(agent.run(""), "Пожалуйста, введите запрос.")
        self.assertEqual(agent.run(None), "Ошибка: запрос должен быть текстом.")

    def test_base_agent_propagates_processing_errors(self):
        class FailingAgent(BaseAgent):
            def process(self, request):
                raise RuntimeError("AI provider unavailable")

        agent = FailingAgent(ai_service=MockAIService())
        with self.assertRaisesRegex(RuntimeError, "AI provider unavailable"):
            agent.run("тестовый запрос")


if __name__ == "__main__":
    unittest.main()
