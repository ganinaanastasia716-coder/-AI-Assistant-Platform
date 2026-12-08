import unittest

from learning.training_manager import TrainingManager


class MockAIService:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error

    def generate_text(self, prompt, system_instruction=None):
        if self.error:
            raise self.error
        return self.response


class MockKnowledge:
    def __init__(self):
        self.records = []

    def search_knowledge(self, agent_name, query):
        return [
            record for record in self.records
            if record["agent_name"] == agent_name
        ]

    def get_knowledge(self, agent_name, category=None):
        return [
            record for record in self.records
            if record["agent_name"] == agent_name
            and (category is None or record["category"] == category)
        ]

    def add_knowledge(
        self,
        agent_name,
        title,
        content,
        category="general",
        metadata=None,
    ):
        record = {
            "id": len(self.records) + 1,
            "agent_name": agent_name,
            "title": title,
            "content": content,
            "category": category,
            "metadata": metadata or {},
        }
        self.records.append(record)
        return record["id"]

    def update_knowledge(self, knowledge_id, content):
        for record in self.records:
            if record["id"] == knowledge_id:
                record["content"] = content
                return True
        return False


class MockExamples:
    def get_examples(self, agent_name):
        return [{
            "user_request": "Продать товар",
            "ideal_response": "Предложить конкретный план продаж",
        }]


class MockFeedback:
    def get_feedback(self, agent_name):
        return [{
            "rating": 2,
            "comment": "Ответ недостаточно конкретный",
            "corrected_response": "Добавить конкретные шаги",
        }]


class TrainingManagerTests(unittest.TestCase):
    def test_generate_improved_instructions(self):
        ai = MockAIService(
            response='{"instructions":"Будь конкретнее.","rules":["Дай план"]}'
        )
        manager = TrainingManager(
            ai_service=ai,
            knowledge=MockKnowledge(),
            examples=MockExamples(),
            feedback=MockFeedback(),
        )

        result = manager.generate_improved_instructions(
            "sales",
            request="Как продать товар",
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["instructions"], "Будь конкретнее.")
        self.assertEqual(result["rules"], ["Дай план"])

    def test_ai_error_is_handled(self):
        manager = TrainingManager(
            ai_service=MockAIService(error=RuntimeError("API unavailable")),
            knowledge=MockKnowledge(),
            examples=MockExamples(),
            feedback=MockFeedback(),
        )

        result = manager.improve_agent("sales")
        self.assertFalse(result["success"])
        self.assertIn("API unavailable", result["error"])

    def test_save_training_result(self):
        knowledge = MockKnowledge()
        manager = TrainingManager(
            ai_service=MockAIService(),
            knowledge=knowledge,
            examples=MockExamples(),
            feedback=MockFeedback(),
        )

        training_id = manager.save_training_result(
            "sales",
            "Улучши ответы",
            rules=["Указывай шаги"],
        )

        record = knowledge.records[0]
        self.assertEqual(training_id, 1)
        self.assertEqual(record["category"], "training_results")
        self.assertEqual(record["metadata"]["rules"], ["Указывай шаги"])

    def test_existing_context_methods_still_work(self):
        knowledge = MockKnowledge()
        knowledge.records.extend([
            {
                "id": 1,
                "agent_name": "sales",
                "title": "System Instructions",
                "content": "Отвечай по-русски",
                "category": "instructions",
                "metadata": {},
            },
            {
                "id": 2,
                "agent_name": "sales",
                "title": "Agent Rule",
                "content": "Не выдумывай факты",
                "category": "rules",
                "metadata": {},
            },
        ])
        manager = TrainingManager(
            ai_service=MockAIService(),
            knowledge=knowledge,
            examples=MockExamples(),
            feedback=MockFeedback(),
        )

        context = manager.build_training_context("sales")
        self.assertIn("Отвечай по-русски", context)
        self.assertIn("Не выдумывай факты", context)


if __name__ == "__main__":
    unittest.main()
