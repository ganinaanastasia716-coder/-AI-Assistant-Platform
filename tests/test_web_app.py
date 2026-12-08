import unittest

from fastapi.testclient import TestClient

import web_app


class MockCoordinator:
    def list_agents(self):
        return ["sales", "travel", "general"]

    def process_request(self, message, user_id="default"):
        return {
            "success": True,
            "agent": "sales",
            "response": "mock-web-response",
            "error": None,
            "fallback_used": False,
        }


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.original_coordinator = web_app.coordinator
        web_app.coordinator = MockCoordinator()
        self.client = TestClient(web_app.app)

    def tearDown(self):
        web_app.coordinator = self.original_coordinator

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.json()["agents"], 3)

    def test_agents_endpoint(self):
        response = self.client.get("/api/agents")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["agents"]), 3)

    def test_chat_endpoint(self):
        response = self.client.post(
            "/api/chat",
            json={
                "message": "Помоги с продажами",
                "user_id": "test-user",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["response"],
            "mock-web-response",
        )

    def test_empty_chat_message(self):
        response = self.client.post(
            "/api/chat",
            json={"message": "   ", "user_id": "test-user"},
        )
        self.assertEqual(response.status_code, 400)

    def test_index_page(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("АгентПульс", response.text)


if __name__ == "__main__":
    unittest.main()
