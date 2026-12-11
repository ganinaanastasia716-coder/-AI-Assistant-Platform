import unittest
import tempfile
from pathlib import Path

from agents.base_agent import BaseAgent
from coordinator import Coordinator
from memory.agent_memory import AgentMemory
from learning.skills_manager import SkillsManager
from integrations.plugin_manager import PluginManager


class MockAIService:
    def generate_text(self, prompt, system_instruction=None):
        self.last_prompt = prompt
        return "mock-response"


class FakeMem0:
    def __init__(self):
        self.rows = []

    def add(self, messages, **kwargs):
        self.rows.append({
            "user_id": kwargs["user_id"],
            "memory": messages[0]["content"],
        })
        return {"ok": True}

    def search(self, query, **kwargs):
        user_id = kwargs.get("filters", {}).get("user_id")
        results = [
            row for row in self.rows
            if row["user_id"] == user_id
        ]
        return {"results": results}

    def get_all(self, **kwargs):
        user_id = kwargs.get("filters", {}).get("user_id")
        results = [
            row for row in self.rows
            if row["user_id"] == user_id
        ]
        return {"results": results}

    def delete_all(self, user_id=None, **kwargs):
        self.rows = [
            row for row in self.rows
            if row["user_id"] != user_id
        ]


class FailingAgent:
    def __init__(self, ai_service=None):
        self.ai_service = ai_service

    def run(self, request):
        raise RuntimeError("agent failed")


class FailingBaseAgent(BaseAgent):
    def process(self, request):
        raise RuntimeError("AI provider unavailable")


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.memory = AgentMemory(
            storage_path=str(Path(self.temp_dir.name) / "memory.json")
        )
        self.skills = SkillsManager(
            str(Path(self.temp_dir.name) / "skills")
        )
        self.plugins = PluginManager(
            str(Path(self.temp_dir.name) / "plugins.sqlite3")
        )
        self.skills.create_skill(
            agent="sales",
            category="sales_strategy",
            name="Стратегия продаж",
            description="План продаж.",
            instruction="Составь измеримую воронку продаж.",
            keywords=["план продаж", "воронк"],
        )
        self.skills.create_skill(
            agent="sales",
            category="negotiation",
            name="Переговоры",
            description="Подготовка переговоров.",
            instruction="Подготовь вопросы для переговоров.",
            keywords=["переговор"],
        )
        self.skills.create_skill(
            agent="product_manager",
            category="product_development",
            name="Развитие продукта",
            description="Планирование продукта.",
            instruction="Опиши roadmap и критерии приёмки.",
            keywords=["roadmap", "бэклог"],
        )
        self.ai = MockAIService()
        self.coordinator = Coordinator(
            ai_service=self.ai,
            memory=self.memory,
            skills_manager=self.skills,
            plugin_manager=self.plugins,
        )

    def tearDown(self):
        self.plugins.close()
        self.temp_dir.cleanup()

    def test_registers_all_agents(self):
        expected = {
            "travel", "sales", "business", "job", "life",
            "logistics", "finance", "education", "health",
            "fitness_coach", "product_manager",
        }
        self.assertEqual(set(self.coordinator.list_agents()), expected)

    def test_routes_all_supported_categories(self):
        probes = {
            "купить билет": "travel",
            "продать товар": "sales",
            "развить бизнес": "business",
            "найти работу": "job",
            "составить план": "life",
            "организовать доставку": "logistics",
            "составить бюджет": "finance",
            "подготовиться к экзамену": "education",
            "улучшить сон": "health",
            "составить программу тренировок": "fitness_coach",
            "разработать roadmap продукта": "product_manager",
        }
        for request, agent in probes.items():
            with self.subTest(request=request):
                result = self.coordinator.process_request(request)
                self.assertTrue(result["success"])
                self.assertEqual(result["agent"], agent)

    def test_unknown_request_uses_general_fallback(self):
        result = self.coordinator.process_request("расскажи интересный факт")
        self.assertTrue(result["success"])
        self.assertEqual(result["agent"], "general")
        self.assertEqual(result["response"], "mock-response")

    def test_invalid_requests(self):
        self.assertFalse(self.coordinator.process_request("")["success"])
        self.assertFalse(self.coordinator.process_request(None)["success"])

    def test_user_memory_is_isolated(self):
        self.coordinator.remember("user-a", "city", "Москва")
        self.coordinator.remember("user-b", "city", "Токио")

        self.assertEqual(
            self.coordinator.recall("user-a")["facts"]["city"],
            "Москва",
        )
        self.assertEqual(
            self.coordinator.recall("user-b")["facts"]["city"],
            "Токио",
        )

    def test_context_is_passed_and_interaction_is_saved(self):
        self.coordinator.remember("user-a", "city", "Москва")

        result = self.coordinator.process_request(
            "найти билеты",
            user_id="user-a",
        )

        self.assertTrue(result["success"])
        self.assertIn("Известные факты:", self.ai.last_prompt)
        self.assertIn("Москва", self.ai.last_prompt)
        self.assertIn("найти билеты", self.ai.last_prompt)
        history = self.memory.get_history("user-a")
        self.assertEqual(history[-2]["role"], "user")
        self.assertEqual(history[-2]["content"], "найти билеты")
        self.assertEqual(history[-1]["role"], "assistant")
        self.assertEqual(history[-1]["content"], result["response"])

    def test_sales_and_product_agents_receive_only_relevant_skills(self):
        sales_result = self.coordinator.process_request(
            "составить план продаж",
            user_id="sales-user",
        )
        self.assertTrue(sales_result["success"])
        self.assertIn("измеримую воронку продаж", self.ai.last_prompt)
        self.assertNotIn("вопросы для переговоров", self.ai.last_prompt)
        sales_trace = sales_result["trace"]
        selected_skills = next(
            event for event in sales_trace if event["stage"] == "skills"
        )
        self.assertEqual(selected_skills["skill_ids"], ["sales/sales_strategy"])
        self.assertEqual(
            next(
                event for event in sales_trace
                if event["stage"] == "training"
            )["status"],
            "idle",
        )

        product_result = self.coordinator.process_request(
            "составить roadmap продукта",
            user_id="product-user",
        )
        self.assertTrue(product_result["success"])
        self.assertIn("roadmap и критерии приёмки", self.ai.last_prompt)
        self.assertNotIn("измеримую воронку продаж", self.ai.last_prompt)

    def test_travel_agent_receives_selected_travel_skill(self):
        self.skills.create_skill(
            agent="travel",
            category="visa_entry_requirements",
            name="Визы и правила въезда",
            description="Проверка виз и транзита.",
            instruction="Проверь визу и транзит по официальным источникам.",
            keywords=["виза", "транзит"],
        )

        result = self.coordinator.process_request(
            "Нужна виза, проверь транзит через аэропорт.",
            user_id="travel-user",
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["agent"], "travel")
        self.assertIn(
            "Проверь визу и транзит по официальным источникам.",
            self.ai.last_prompt,
        )
        skills_event = next(
            event for event in result["trace"]
            if event["stage"] == "skills"
        )
        self.assertEqual(
            skills_event["skill_ids"],
            ["travel/visa_entry_requirements"],
        )

    def test_life_agent_receives_only_skill_matching_the_request(self):
        life_skills = SkillsManager().list_skills(agent="life")
        for skill in life_skills:
            self.skills.create_skill(
                agent=skill["agent"],
                category=skill["category"],
                name=skill["name"],
                description=skill["description"],
                instruction=skill["instruction"],
                keywords=skill["keywords"],
            )

        scenarios = [
            (
                "Помоги поставить цель на месяц.",
                "life/goal_setting",
            ),
            (
                "Составить план на день.",
                "life/daily_planning",
            ),
            (
                "Расставить приоритеты задач.",
                "life/task_prioritization",
            ),
            (
                "Хочу создать новую привычку.",
                "life/habit_building",
            ),
            (
                "Разбери хаотичный список дел, заметок и мыслей.",
                "life/inbox_triage",
            ),
            (
                "Составь ADHD-friendly план, мне трудно начать.",
                "life/focus_friendly_support",
            ),
        ]

        for index, (request, expected_skill_id) in enumerate(scenarios):
            with self.subTest(skill=expected_skill_id):
                result = self.coordinator.process_request(
                    request,
                    user_id=f"life-user-{index}",
                )
                self.assertTrue(result["success"])
                self.assertEqual(result["agent"], "life")
                skills_event = next(
                    event for event in result["trace"]
                    if event["stage"] == "skills"
                )
                self.assertEqual(
                    skills_event["skill_ids"],
                    [expected_skill_id],
                )
                expected_skill = self.skills.get_skill(expected_skill_id)
                self.assertIn(expected_skill["instruction"], self.ai.last_prompt)
                for skill in life_skills:
                    if skill["id"] != expected_skill_id:
                        self.assertNotIn(skill["instruction"], self.ai.last_prompt)

    def test_fitness_agent_receives_only_matching_skill_for_each_domain(self):
        fitness_skills = SkillsManager().list_skills(agent="fitness_coach")
        for skill in fitness_skills:
            self.skills.create_skill(
                agent=skill["agent"],
                category=skill["category"],
                name=skill["name"],
                description=skill["description"],
                instruction=skill["instruction"],
                keywords=skill["keywords"],
            )

        scenarios = [
            (
                "Оцени мою физическую подготовку.",
                "fitness_coach/fitness-assessment",
            ),
            (
                "Составить программу тренировок на два дня.",
                "fitness_coach/training-programming",
            ),
            (
                "Хочу силовые тренировки для увеличения силы.",
                "fitness_coach/strength-training",
            ),
            (
                "Функциональный тренинг дома.",
                "fitness_coach/functional-training",
            ),
            (
                "Развитие выносливости в беге.",
                "fitness_coach/endurance-training",
            ),
            (
                "Подготовка к HYROX.",
                "fitness_coach/hyrox-training",
            ),
            (
                "Улучшить гибкость.",
                "fitness_coach/mobility-flexibility",
            ),
            (
                "Техника приседания.",
                "fitness_coach/exercise-technique",
            ),
            (
                "Восстановление после тренировки.",
                "fitness_coach/recovery-management",
            ),
            (
                "Performance analysis of my training log.",
                "fitness_coach/performance-analysis",
            ),
        ]

        for index, (request, expected_skill_id) in enumerate(scenarios):
            with self.subTest(skill=expected_skill_id):
                result = self.coordinator.process_request(
                    request,
                    user_id=f"fitness-user-{index}",
                )
                self.assertTrue(result["success"])
                self.assertEqual(result["agent"], "fitness_coach")
                skills_event = next(
                    event for event in result["trace"]
                    if event["stage"] == "skills"
                )
                self.assertEqual(
                    skills_event["skill_ids"],
                    [expected_skill_id],
                )
                expected_skill = self.skills.get_skill(expected_skill_id)
                self.assertIn(expected_skill["instruction"], self.ai.last_prompt)
                for skill in fitness_skills:
                    if skill["category"] != expected_skill["category"]:
                        self.assertNotIn(skill["instruction"], self.ai.last_prompt)

    def test_business_agent_receives_only_matching_skill_for_ten_scenarios(self):
        business_skills = SkillsManager().list_skills(agent="business")
        for skill in business_skills:
            self.skills.create_skill(
                agent=skill["agent"],
                category=skill["category"],
                name=skill["name"],
                description=skill["description"],
                instruction=skill["instruction"],
                keywords=skill["keywords"],
            )

        scenarios = [
            (
                "Проверить идею стартапа.",
                "business/idea-validation",
            ),
            (
                "Провести исследование рынка для бизнеса.",
                "business/market-research",
            ),
            (
                "Провести customer discovery для стартапа.",
                "business/customer-discovery",
            ),
            (
                "Сделай бизнес-модель для запуска стартапа.",
                "business/business-model-design",
            ),
            (
                "Рассчитать unit economics бизнеса.",
                "business/unit-economics",
            ),
            (
                "Подготовить бизнес-план стартапа.",
                "business/business-plan",
            ),
            (
                "Стратегия выхода на рынок для стартапа.",
                "business/go-to-market-strategy",
            ),
            (
                "Анализ конкурентов для бизнеса.",
                "business/competitor-analysis",
            ),
            (
                "Описать операционные процессы компании.",
                "business/operations-planning",
            ),
            (
                "Оценить бизнес-риски запуска.",
                "business/business-risk-assessment",
            ),
        ]

        for index, (request, expected_skill_id) in enumerate(scenarios):
            with self.subTest(skill=expected_skill_id):
                result = self.coordinator.process_request(
                    request,
                    user_id=f"business-user-{index}",
                )
                self.assertTrue(result["success"])
                self.assertEqual(result["agent"], "business")
                skills_event = next(
                    event for event in result["trace"]
                    if event["stage"] == "skills"
                )
                self.assertEqual(
                    skills_event["skill_ids"],
                    [expected_skill_id],
                )
                expected_skill = self.skills.get_skill(expected_skill_id)
                self.assertIn(expected_skill["instruction"], self.ai.last_prompt)
                for skill in business_skills:
                    if skill["category"] != expected_skill["category"]:
                        self.assertNotIn(skill["instruction"], self.ai.last_prompt)

    def test_logistics_agent_receives_relevant_skill_for_five_scenarios(self):
        repository_skills = SkillsManager().list_skills(agent="logistics")
        for skill in repository_skills:
            self.skills.create_skill(
                agent=skill["agent"],
                category=skill["category"],
                name=skill["name"],
                description=skill["description"],
                instruction=skill["instruction"],
                keywords=skill["keywords"],
            )

        scenarios = [
            (
                "Организовать международную отправку груза из Китая в Казахстан.",
                "logistics/international_customs",
            ),
            (
                "Рассчитать стоимость доставки груза 100 кг по тарифу перевозчика.",
                "logistics/shipping_cost",
            ),
            (
                "Сравнить двух перевозчиков для груза по цене и сроку.",
                "logistics/carrier_comparison",
            ),
            (
                "Подготовить таможенное оформление груза при импорте и список документов.",
                "logistics/international_customs",
            ),
            (
                "Логистический вопрос: груз задержался, нет новых событий отслеживания; "
                "подготовить план претензии.",
                "logistics/delivery_claims",
            ),
        ]

        for index, (request, expected_skill_id) in enumerate(scenarios):
            with self.subTest(scenario=index + 1):
                result = self.coordinator.process_request(
                    request,
                    user_id=f"logistics-scenario-{index}",
                )
                self.assertTrue(result["success"])
                self.assertEqual(result["agent"], "logistics")
                skills_event = next(
                    event for event in result["trace"]
                    if event["stage"] == "skills"
                )
                self.assertIn(expected_skill_id, skills_event["skill_ids"])
                expected_skill = self.skills.get_skill(expected_skill_id)
                self.assertIn(expected_skill["instruction"], self.ai.last_prompt)
                self.assertLessEqual(len(skills_event["skill_ids"]), 2)
                selected_ids = set(skills_event["skill_ids"])
                for skill in repository_skills:
                    if skill["id"] not in selected_ids:
                        self.assertNotIn(
                            skill["instruction"],
                            self.ai.last_prompt,
                        )

    def test_coordinator_selects_and_executes_only_allowed_read_only_tool(self):
        class ToolAIService:
            def __init__(self):
                self.prompts = []
                self.responses = [
                    (
                        '<PLUGIN_CALL>{"plugin_id":"travel_test",'
                        '"tool_name":"lookup_weather",'
                        '"arguments":{"city":"Tokyo"}}</PLUGIN_CALL>'
                    ),
                    "В Токио сейчас 20 градусов.",
                ]

            def generate_text(self, prompt, system_instruction=None):
                self.prompts.append(prompt)
                return self.responses.pop(0)

        class ToolManager:
            def __init__(self):
                self.calls = []
                self.tools = [{
                    "plugin_id": "travel_test",
                    "name": "lookup_weather",
                    "description": "Получить текущую погоду.",
                    "input_schema": {
                        "type": "object",
                        "properties": {"city": {"type": "string"}},
                        "required": ["city"],
                    },
                    "keywords": ["погод"],
                    "read_only": True,
                }]

            def select_tools_for_request(self, agent, request):
                return self.tools if agent == "travel" else []

            def build_tool_instructions(self, tools):
                return PluginManager.build_tool_instructions(tools)

            def parse_tool_call(self, response):
                return PluginManager.parse_tool_call(response)

            def call_tool(self, *args, **kwargs):
                self.calls.append((args, kwargs))
                return {"content": [{"type": "text", "text": "20 C"}]}

            def create_pending_action(self, *args, **kwargs):
                raise AssertionError("Read-only call must not require confirmation.")

        ai = ToolAIService()
        plugins = ToolManager()
        coordinator = Coordinator(
            ai_service=ai,
            memory=self.memory,
            training=self.coordinator.training,
            feedback=self.coordinator.feedback,
            skills_manager=self.skills,
            plugin_manager=plugins,
        )

        result = coordinator.process_request(
            "Путешествие: проверь погоду в Токио.",
            user_id="travel-tool-user",
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["agent"], "travel")
        self.assertEqual(result["response"], "В Токио сейчас 20 градусов.")
        self.assertEqual(len(plugins.calls), 1)
        self.assertIn("20 C", ai.prompts[-1])
        plugin_event = next(
            event for event in result["trace"]
            if event["stage"] == "plugins"
        )
        self.assertEqual(
            plugin_event["tool_ids"],
            ["travel_test/lookup_weather"],
        )
        self.assertEqual(plugin_event["status"], "complete")

    def test_feedback_is_linked_to_relevant_skills(self):
        class CapturingFeedback:
            def add_feedback(self, *args, **kwargs):
                return kwargs.get("skill_ids", [])

        self.coordinator.feedback = CapturingFeedback()
        skill_ids = self.coordinator.submit_feedback(
            "sales",
            "составить план продаж",
            "Ответ",
            4,
        )
        self.assertEqual(skill_ids, ["sales/sales_strategy"])

    def test_mem0_adapter_isolated_by_user_and_can_clear(self):
        fake_mem0 = FakeMem0()
        self.memory.mem0 = fake_mem0
        self.memory.mem0_mode = "local"

        self.memory.add_fact("mem0-a", "city", "Москва")
        self.memory.add_fact("mem0-b", "city", "Токио")

        context_a = self.memory.get_context("mem0-a")
        context_b = self.memory.get_context("mem0-b")
        self.assertEqual(context_a["mem0"][0]["memory"], "city: Москва")
        self.assertEqual(context_b["mem0"][0]["memory"], "city: Токио")

        self.memory.clear_user_memory("mem0-a")
        self.assertEqual(self.memory.get_context("mem0-a")["mem0"], [])
        self.assertEqual(len(self.memory.get_context("mem0-b")["mem0"]), 1)

    def test_agent_failure_uses_general_fallback(self):
        failing_coordinator = Coordinator(
            ai_service=self.ai,
            memory=self.memory,
            agent_classes={"travel": FailingAgent},
        )

        result = failing_coordinator.process_request(
            "найти билеты",
            user_id="fallback-user",
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["agent"], "general")
        self.assertTrue(result["fallback_used"])
        self.assertIn("fallback", [event["stage"] for event in result["trace"]])

    def test_base_agent_failure_reaches_coordinator_fallback(self):
        failing_coordinator = Coordinator(
            ai_service=self.ai,
            memory=self.memory,
            agent_classes={"travel": FailingBaseAgent},
        )

        result = failing_coordinator.process_request(
            "найти билеты",
            user_id="fallback-user",
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["agent"], "general")
        self.assertTrue(result["fallback_used"])
        self.assertEqual(result["response"], "mock-response")
        trace = result["trace"]
        self.assertEqual(
            next(event for event in trace if event["stage"] == "agent")["status"],
            "failed",
        )
        self.assertEqual(
            next(event for event in trace if event["stage"] == "fallback")["status"],
            "complete",
        )

    def test_registration_errors_are_reported(self):
        class InvalidAgent:
            def __init__(self):
                pass

        coordinator = Coordinator(
            ai_service=self.ai,
            memory=self.memory,
            agent_classes={"invalid": InvalidAgent},
        )

        self.assertNotIn("invalid", coordinator.list_agents())
        self.assertIn("invalid", coordinator.registration_errors)


if __name__ == "__main__":
    unittest.main()
