import unittest
import uuid

from learning.knowledge_base import KnowledgeBase


class KnowledgeBaseTests(unittest.TestCase):
    def setUp(self):
        self.knowledge = KnowledgeBase()
        self.agent_name = f"test-agent-{uuid.uuid4().hex}"

    def tearDown(self):
        records = self.knowledge.get_knowledge(self.agent_name)
        for record in records:
            self.knowledge.delete_knowledge(record["id"])

    def test_add_get_update_delete(self):
        knowledge_id = self.knowledge.add_knowledge(
            agent_name=self.agent_name,
            title="Тестовая запись",
            content="Исходное описание процесса.",
            category="testing",
            metadata={"source": "unit-test"},
        )

        records = self.knowledge.get_knowledge(
            self.agent_name,
            category="testing",
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["id"], knowledge_id)
        self.assertEqual(records[0]["metadata"]["source"], "unit-test")

        updated = self.knowledge.update_knowledge(
            knowledge_id,
            "Обновлённое описание процесса.",
        )
        self.assertTrue(updated)

        records = self.knowledge.get_knowledge(self.agent_name)
        self.assertEqual(records[0]["content"], "Обновлённое описание процесса.")

        deleted = self.knowledge.delete_knowledge(knowledge_id)
        self.assertTrue(deleted)
        self.assertEqual(self.knowledge.get_knowledge(self.agent_name), [])

    def test_semantic_search_and_agent_filter(self):
        first_id = self.knowledge.add_knowledge(
            agent_name=self.agent_name,
            title="Маршрут путешествия",
            content="Как спланировать поездку и подобрать размещение.",
            category="travel",
        )
        other_agent_id = self.knowledge.add_knowledge(
            agent_name=f"{self.agent_name}-other",
            title="Маршрут другого агента",
            content="Поездка в другую страну.",
            category="travel",
        )

        try:
            results = self.knowledge.search_knowledge(
                self.agent_name,
                "планирование поездки",
            )
            matching_ids = {item["id"] for item in results}
            self.assertIn(first_id, matching_ids)
            self.assertNotIn(other_agent_id, matching_ids)
        finally:
            self.knowledge.delete_knowledge(first_id)
            self.knowledge.delete_knowledge(other_agent_id)


if __name__ == "__main__":
    unittest.main()
