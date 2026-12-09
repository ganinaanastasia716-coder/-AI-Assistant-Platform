import unittest
import uuid

from learning.feedback_manager import FeedbackManager
from learning.knowledge_base import KnowledgeBase


class MockTrainingManager:
    def __init__(self):
        self.calls = []

    def improve_agent(self, agent_name, request=None, apply=False):
        self.calls.append({
            "agent_name": agent_name,
            "request": request,
            "apply": apply,
        })
        return {
            "success": True,
            "instructions": "Улучши конкретность",
            "rules": ["Указывай конкретные шаги"],
            "training_id": 123,
            "applied": apply,
        }


class FeedbackManagerTests(unittest.TestCase):
    def setUp(self):
        self.knowledge = KnowledgeBase()
        self.feedback = FeedbackManager(knowledge=self.knowledge)
        self.agent_name = f"test-feedback-{uuid.uuid4().hex}"

    def tearDown(self):
        for item in self.feedback.get_feedback(self.agent_name):
            self.feedback.delete_feedback(item["id"])

    def test_add_get_search_update_delete_feedback(self):
        feedback_id = self.feedback.add_feedback(
            self.agent_name,
            "Как продать товар?",
            "Общий ответ.",
            2,
            comment="Ответ недостаточно конкретный",
            corrected_response="Показать конкретные каналы продаж.",
        )

        record = self.feedback.get_feedback_record(feedback_id)
        self.assertEqual(record["rating"], 2)

        search_results = self.feedback.search_feedback(
            self.agent_name,
            query="конкретный",
            max_rating=2,
        )
        self.assertEqual(len(search_results), 1)

        updated = self.feedback.update_feedback(
            feedback_id,
            rating=3,
            comment="Нужны конкретные шаги",
        )
        self.assertTrue(updated)

        record = self.feedback.get_feedback_record(feedback_id)
        self.assertEqual(record["rating"], 3)
        self.assertTrue(self.feedback.delete_feedback(feedback_id))

    def test_average_and_repeated_error_analysis(self):
        for index in range(3):
            self.feedback.add_feedback(
                self.agent_name,
                f"Запрос {index}",
                "Общий ответ.",
                1,
                comment="Ответ недостаточно конкретный",
                corrected_response="Показать конкретные шаги",
            )

        analysis = self.feedback.analyze_feedback(self.agent_name)
        self.assertEqual(analysis["total"], 3)
        self.assertEqual(analysis["average_rating"], 1)
        self.assertEqual(analysis["low_rating_count"], 3)
        self.assertGreaterEqual(len(analysis["repeated_errors"]), 1)

    def test_transfer_to_training_manager(self):
        self.feedback.add_feedback(
            self.agent_name,
            "Как составить план?",
            "Общий ответ.",
            1,
            comment="Нет конкретного плана",
            corrected_response="Разделить ответ на шаги.",
        )

        training = MockTrainingManager()
        result = self.feedback.transfer_to_training(
            self.agent_name,
            training_manager=training,
            apply=True,
        )

        self.assertTrue(result["success"])
        self.assertTrue(result["applied"])
        self.assertEqual(training.calls[0]["agent_name"], self.agent_name)
        self.assertTrue(training.calls[0]["apply"])

    def test_invalid_rating_is_rejected(self):
        with self.assertRaises(ValueError):
            self.feedback.add_feedback(
                self.agent_name,
                "Запрос",
                "Ответ",
                6,
            )

    def test_feedback_is_searchable_and_analyzable_by_skill(self):
        skill_id = "sales/sales_strategy"
        feedback_id = self.feedback.add_feedback(
            self.agent_name,
            "Составь план продаж",
            "Общий ответ.",
            2,
            comment="Не хватает конкретных шагов",
            corrected_response="Добавить конкретные шаги",
            skill_ids=[skill_id],
        )

        record = self.feedback.get_feedback_record(feedback_id)
        self.assertEqual(record["skill_ids"], [skill_id])
        self.assertEqual(
            self.feedback.search_feedback(
                self.agent_name,
                skill_id=skill_id,
            )[0]["id"],
            feedback_id,
        )
        analysis = self.feedback.analyze_skill_feedback(skill_id)
        self.assertEqual(analysis["total"], 1)
        self.assertEqual(analysis["average_rating"], 2)

        self.feedback.update_feedback(feedback_id, rating=3)
        self.assertEqual(
            self.feedback.get_feedback_record(feedback_id)["skill_ids"],
            [skill_id],
        )


if __name__ == "__main__":
    unittest.main()
