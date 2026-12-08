import unittest

from coordinator import Coordinator


class MockAIService:
    def generate_text(self, prompt, system_instruction=None):
        return "mock-response"


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.coordinator = Coordinator(ai_service=MockAIService())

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


if __name__ == "__main__":
    unittest.main()
