import unittest
import uuid

from learning.examples_manager import ExamplesManager
from learning.knowledge_base import KnowledgeBase
from learning.training_manager import TrainingManager


class MockAIService:
    def generate_text(self, prompt, system_instruction=None):
        return '{"instructions":"Будь конкретнее.","rules":["Дай план"]}'


class ExamplesManagerTests(unittest.TestCase):
    def setUp(self):
        self.knowledge = KnowledgeBase()
        self.examples = ExamplesManager(knowledge=self.knowledge)
        self.agent_name = f"test-examples-{uuid.uuid4().hex}"

    def tearDown(self):
        for example in self.examples.get_examples(self.agent_name):
            self.examples.delete_example(example["id"])

    def test_add_get_search_update_delete_example(self):
        example_id = self.examples.add_example(
            agent_name=self.agent_name,
            user_request="Как увеличить продажи?",
            ideal_response="Провести аудит каналов и составить план продаж.",
            category="sales",
        )

        example = self.examples.get_example(example_id)
        self.assertEqual(example["user_request"], "Как увеличить продажи?")

        search_results = self.examples.search_examples(
            self.agent_name,
            "увеличить продажи",
            category="sales",
        )
        self.assertEqual(len(search_results), 1)
        self.assertEqual(search_results[0]["id"], example_id)

        updated = self.examples.update_example(
            example_id,
            user_request="Как улучшить продажи?",
            ideal_response="Провести сегментацию аудитории.",
            category="growth",
        )
        self.assertTrue(updated)

        updated_example = self.examples.get_example(example_id)
        self.assertEqual(updated_example["user_request"], "Как улучшить продажи?")
        self.assertEqual(
            updated_example["ideal_response"],
            "Провести сегментацию аудитории.",
        )
        self.assertEqual(updated_example["category"], "growth")

        self.assertTrue(self.examples.delete_example(example_id))
        self.assertIsNone(self.examples.get_example(example_id))

    def test_training_manager_uses_examples(self):
        self.examples.add_example(
            agent_name=self.agent_name,
            user_request="Как подготовить предложение?",
            ideal_response="Указать ценность и следующие шаги.",
            category="sales",
        )

        training = TrainingManager(
            ai_service=MockAIService(),
            knowledge=self.knowledge,
            examples=self.examples,
        )

        result = training.generate_improved_instructions(
            self.agent_name,
            request="подготовить предложение",
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["instructions"], "Будь конкретнее.")

    def test_validation_rejects_empty_fields(self):
        with self.assertRaises(ValueError):
            self.examples.add_example(
                self.agent_name,
                "",
                "Ответ",
            )
        with self.assertRaises(ValueError):
            self.examples.add_example(
                self.agent_name,
                "Запрос",
                "",
            )


if __name__ == "__main__":
    unittest.main()
