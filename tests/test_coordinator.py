import unittest
import tempfile
from pathlib import Path

from coordinator import Coordinator
from memory.agent_memory import AgentMemory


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


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.memory = AgentMemory(
            storage_path=str(Path(self.temp_dir.name) / "memory.json")
        )
        self.ai = MockAIService()
        self.coordinator = Coordinator(
            ai_service=self.ai,
            memory=self.memory,
        )

    def tearDown(self):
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
