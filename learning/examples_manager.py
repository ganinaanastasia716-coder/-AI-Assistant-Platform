
from learning.knowledge_base import KnowledgeBase
from datetime import datetime
import json


class ExamplesManager:
    """
    Управление эталонными примерами для обучения AI-агентов.
    """

    def __init__(self, knowledge=None):
        self.knowledge = knowledge or KnowledgeBase()

    def add_example(
        self,
        agent_name,
        user_request,
        ideal_response,
        category="general"
    ):
        agent_name = str(agent_name).strip()
        user_request = str(user_request).strip()
        ideal_response = str(ideal_response).strip()

        if not agent_name:
            raise ValueError("agent_name не может быть пустым.")
        if not user_request:
            raise ValueError("user_request не может быть пустым.")
        if not ideal_response:
            raise ValueError("ideal_response не может быть пустым.")

        return self.knowledge.add_knowledge(
            agent_name=agent_name,
            title="Training Example",
            content=ideal_response,
            category="examples",
            metadata={
                "user_request": user_request,
                "category": category
            }
        )

    def get_examples(self, agent_name):
        records = self.knowledge.get_knowledge(
            agent_name,
            category="examples"
        )

        examples = []

        for item in records:
            metadata = item.get("metadata", {})

            examples.append({
                "id": item["id"],
                "user_request": metadata.get("user_request", ""),
                "ideal_response": item["content"],
                "category": metadata.get("category", "general")
            })

        return examples

    def get_example(self, example_id):
        with self.knowledge.get_connection() as conn:
            row = conn.execute(
                """
                SELECT id, agent_name, content, category, metadata
                FROM agent_knowledge
                WHERE id = ? AND category = 'examples'
                """,
                (example_id,),
            ).fetchone()

        if row is None:
            return None

        metadata = json.loads(row[4]) if row[4] else {}
        return {
            "id": row[0],
            "agent_name": row[1],
            "user_request": metadata.get("user_request", ""),
            "ideal_response": row[2],
            "category": metadata.get("category", "general"),
        }

    def search_examples(
        self,
        agent_name,
        query,
        category=None,
    ):
        agent_name = str(agent_name).strip()
        query = str(query).strip()

        if not agent_name:
            raise ValueError("agent_name не может быть пустым.")
        if not query:
            return self.get_examples(agent_name)

        with self.knowledge.get_connection() as conn:
            if category:
                rows = conn.execute(
                    """
                    SELECT id, agent_name, content, category, metadata
                    FROM agent_knowledge
                    WHERE agent_name = ?
                      AND category = 'examples'
                      AND (
                          content LIKE ?
                          OR metadata LIKE ?
                          OR title LIKE ?
                      )
                    ORDER BY updated_at DESC
                    """,
                    (
                        agent_name,
                        f"%{query}%",
                        f"%{query}%",
                        f"%{query}%",
                    ),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, agent_name, content, category, metadata
                    FROM agent_knowledge
                    WHERE agent_name = ?
                      AND category = 'examples'
                      AND (
                          content LIKE ?
                          OR metadata LIKE ?
                          OR title LIKE ?
                      )
                    ORDER BY updated_at DESC
                    """,
                    (
                        agent_name,
                        f"%{query}%",
                        f"%{query}%",
                        f"%{query}%",
                    ),
                ).fetchall()

        examples = []
        for row in rows:
            metadata = json.loads(row[4]) if row[4] else {}
            if category and metadata.get("category", "general") != category:
                continue

            examples.append({
                "id": row[0],
                "agent_name": row[1],
                "user_request": metadata.get("user_request", ""),
                "ideal_response": row[2],
                "category": metadata.get("category", "general"),
            })

        return examples

    def update_example(
        self,
        example_id,
        user_request=None,
        ideal_response=None,
        category=None,
    ):
        current = self.get_example(example_id)
        if current is None:
            return False

        new_request = (
            str(user_request).strip()
            if user_request is not None
            else current["user_request"]
        )
        new_response = (
            str(ideal_response).strip()
            if ideal_response is not None
            else current["ideal_response"]
        )
        new_category = (
            str(category).strip()
            if category is not None
            else current["category"]
        )

        if not new_request:
            raise ValueError("user_request не может быть пустым.")
        if not new_response:
            raise ValueError("ideal_response не может быть пустым.")

        metadata = {
            "user_request": new_request,
            "category": new_category or "general",
        }

        now = datetime.now().isoformat()
        with self.knowledge.get_connection() as conn:
            cursor = conn.execute(
                """
                UPDATE agent_knowledge
                SET content = ?, metadata = ?, updated_at = ?
                WHERE id = ? AND category = 'examples'
                """,
                (
                    new_response,
                    json.dumps(metadata, ensure_ascii=False),
                    now,
                    example_id,
                ),
            )

        updated = cursor.rowcount > 0
        if updated:
            self.knowledge.update_knowledge(example_id, new_response)
        return updated

    def delete_example(self, example_id):
        return self.knowledge.delete_knowledge(example_id)

    def build_examples_context(self, agent_name, limit=3):
        examples = self.get_examples(agent_name)[:limit]

        if not examples:
            return ""

        context = ["EXAMPLES OF IDEAL RESPONSES:"]

        for index, example in enumerate(examples, 1):
            context.append(
                f"""
Example {index}:
User: {example['user_request']}
Ideal response: {example['ideal_response']}
"""
            )

        return "\n".join(context)


