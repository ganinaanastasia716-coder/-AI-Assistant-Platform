
from learning.knowledge_base import KnowledgeBase
import json
import re
from collections import Counter
from datetime import datetime
from typing import Any, Dict, Iterable, Optional


class FeedbackManager:
    """
    Система обратной связи и контроля качества AI-агентов.
    """

    def __init__(
        self,
        knowledge=None,
        training_manager=None,
    ):
        self.knowledge = knowledge or KnowledgeBase()
        self.training_manager = training_manager

    def add_feedback(
        self,
        agent_name,
        user_request,
        agent_response,
        rating,
        comment="",
        corrected_response="",
        skill_ids=None,
    ):
        agent_name = str(agent_name).strip()
        user_request = str(user_request).strip()
        agent_response = str(agent_response).strip()
        comment = str(comment).strip()
        corrected_response = str(corrected_response).strip()

        if not agent_name:
            raise ValueError("agent_name не может быть пустым.")
        if not user_request:
            raise ValueError("user_request не может быть пустым.")
        if not agent_response:
            raise ValueError("agent_response не может быть пустым.")
        if rating not in (1, 2, 3, 4, 5):
            raise ValueError("Rating must be between 1 and 5")
        if not isinstance(rating, int):
            raise ValueError("Rating must be an integer.")

        return self.knowledge.add_knowledge(
            agent_name=agent_name,
            title="Agent Feedback",
            content=agent_response,
            category="feedback",
            metadata={
                "user_request": user_request,
                "rating": rating,
                "comment": comment,
                "corrected_response": corrected_response,
                "skill_ids": list(skill_ids or []),
            }
        )

    def save_feedback(
        self,
        agent_name,
        user_request,
        agent_response,
        rating,
        comment="",
        corrected_response="",
        skill_ids=None,
    ):
        return self.add_feedback(
            agent_name,
            user_request,
            agent_response,
            rating,
            comment,
            corrected_response,
            skill_ids,
        )

    def get_feedback_record(self, feedback_id):
        with self.knowledge.get_connection() as conn:
            row = conn.execute(
                """
                SELECT id, agent_name, content, metadata
                FROM agent_knowledge
                WHERE id = ? AND category = 'feedback'
                """,
                (feedback_id,),
            ).fetchone()

        if row is None:
            return None

        metadata = json.loads(row[3]) if row[3] else {}
        return {
            "id": row[0],
            "agent_name": row[1],
            "user_request": metadata.get("user_request", ""),
            "agent_response": row[2],
            "rating": metadata.get("rating", 0),
            "comment": metadata.get("comment", ""),
            "corrected_response": metadata.get("corrected_response", ""),
            "skill_ids": metadata.get("skill_ids", []),
        }

    def update_feedback(
        self,
        feedback_id,
        rating=None,
        comment=None,
        corrected_response=None,
    ):
        current = self.get_feedback_record(feedback_id)
        if current is None:
            return False

        new_rating = current["rating"] if rating is None else rating
        new_comment = current["comment"] if comment is None else str(comment).strip()
        new_corrected = (
            current["corrected_response"]
            if corrected_response is None
            else str(corrected_response).strip()
        )

        if new_rating not in (1, 2, 3, 4, 5):
            raise ValueError("Rating must be between 1 and 5")

        metadata = {
            "user_request": current["user_request"],
            "rating": new_rating,
            "comment": new_comment,
            "corrected_response": new_corrected,
            "skill_ids": current["skill_ids"],
        }

        with self.knowledge.get_connection() as conn:
            cursor = conn.execute(
                """
                UPDATE agent_knowledge
                SET metadata = ?, updated_at = ?
                WHERE id = ? AND category = 'feedback'
                """,
                (
                    json.dumps(metadata, ensure_ascii=False),
                    datetime.now().isoformat(),
                    feedback_id,
                ),
            )

        return cursor.rowcount > 0

    def search_feedback(
        self,
        agent_name,
        query=None,
        min_rating=None,
        max_rating=None,
        skill_id=None,
    ):
        feedback = self.get_feedback(agent_name)
        query = str(query).strip().lower() if query else ""

        results = []
        for item in feedback:
            if skill_id and skill_id not in item.get("skill_ids", []):
                continue
            rating = item["rating"]
            if min_rating is not None and rating < min_rating:
                continue
            if max_rating is not None and rating > max_rating:
                continue

            if query:
                searchable = " ".join([
                    item["user_request"],
                    item["agent_response"],
                    item["comment"],
                    item["corrected_response"],
                ]).lower()
                if query not in searchable:
                    continue

            results.append(item)

        return results

    def get_feedback(self, agent_name):
        records = self.knowledge.get_knowledge(
            agent_name,
            category="feedback"
        )

        feedback = []

        for item in records:
            metadata = item.get("metadata", {})

            feedback.append({
                "id": item["id"],
                "user_request": metadata.get("user_request", ""),
                "agent_response": item["content"],
                "rating": metadata.get("rating", 0),
                "comment": metadata.get("comment", ""),
                "corrected_response": metadata.get(
                    "corrected_response", ""
                ),
                "skill_ids": metadata.get("skill_ids", []),
            })

        return feedback

    def get_feedback_for_skill(self, skill_id):
        with self.knowledge.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, agent_name, content, metadata
                FROM agent_knowledge
                WHERE category = 'feedback'
                """
            ).fetchall()

        feedback = []
        for row in rows:
            metadata = json.loads(row[3]) if row[3] else {}
            if skill_id not in metadata.get("skill_ids", []):
                continue
            feedback.append({
                "id": row[0],
                "agent_name": row[1],
                "user_request": metadata.get("user_request", ""),
                "agent_response": row[2],
                "rating": metadata.get("rating", 0),
                "comment": metadata.get("comment", ""),
                "corrected_response": metadata.get("corrected_response", ""),
                "skill_ids": metadata.get("skill_ids", []),
            })
        return feedback

    def analyze_skill_feedback(self, skill_id):
        feedback = self.get_feedback_for_skill(skill_id)
        ratings = [item["rating"] for item in feedback]
        errors = Counter()
        for item in feedback:
            for value in (item["comment"], item["corrected_response"]):
                normalized = self._normalize_error(value)
                if normalized:
                    errors[normalized] += 1

        return {
            "skill_id": skill_id,
            "total": len(feedback),
            "average_rating": (
                round(sum(ratings) / len(ratings), 2) if ratings else 0
            ),
            "low_rating_count": sum(1 for rating in ratings if rating <= 2),
            "repeated_errors": [
                {"error": error, "occurrences": count}
                for error, count in sorted(
                    errors.items(),
                    key=lambda item: (-item[1], item[0]),
                )
                if count >= 2
            ],
        }

    def get_average_rating(self, agent_name):
        feedback = self.get_feedback(agent_name)

        if not feedback:
            return 0

        ratings = [item["rating"] for item in feedback]

        return round(sum(ratings) / len(ratings), 2)

    def get_corrections(self, agent_name):
        feedback = self.get_feedback(agent_name)

        return [
            item for item in feedback
            if item["corrected_response"]
        ]

    @staticmethod
    def _normalize_error(text):
        normalized = re.sub(r"[^a-zа-я0-9]+", " ", str(text).lower())
        words = normalized.split()
        return " ".join(words[:12]).strip()

    def find_repeated_errors(
        self,
        agent_name,
        min_occurrences=2,
    ):
        feedback = self.get_feedback(agent_name)
        candidates = []

        for item in feedback:
            sources = [
                item["comment"],
                item["corrected_response"],
            ]
            for source in sources:
                if source:
                    candidates.append(source)

        counts = Counter()
        for candidate in candidates:
            normalized = self._normalize_error(candidate)
            if normalized:
                counts[normalized] += 1

        repeated = [
            {
                "error": text,
                "occurrences": count,
            }
            for text, count in counts.items()
            if count >= min_occurrences
        ]
        return sorted(
            repeated,
            key=lambda item: (-item["occurrences"], item["error"]),
        )

    def analyze_feedback(self, agent_name):
        feedback = self.get_feedback(agent_name)
        repeated_errors = self.find_repeated_errors(agent_name)
        low_ratings = [
            item for item in feedback
            if item["rating"] <= 2
        ]
        corrections = self.get_corrections(agent_name)

        return {
            "agent_name": agent_name,
            "total": len(feedback),
            "average_rating": self.get_average_rating(agent_name),
            "low_rating_count": len(low_ratings),
            "correction_count": len(corrections),
            "repeated_errors": repeated_errors,
        }

    def prepare_training_data(self, agent_name):
        feedback = self.get_feedback(agent_name)
        corrections = self.get_corrections(agent_name)

        return {
            "examples": [
                {
                    "user_request": item["user_request"],
                    "ideal_response": (
                        item["corrected_response"]
                        if item["corrected_response"]
                        else item["agent_response"]
                    ),
                    "category": "feedback",
                }
                for item in feedback
            ],
            "feedback": feedback,
            "corrections": corrections,
            "analysis": self.analyze_feedback(agent_name),
        }

    def transfer_to_training(
        self,
        agent_name,
        training_manager=None,
        apply=False,
    ):
        manager = training_manager or self.training_manager
        training_data = self.prepare_training_data(agent_name)

        if manager is not None:
            method = getattr(manager, "improve_agent", None)
            if callable(method):
                return method(
                    agent_name,
                    request=training_data["analysis"]["repeated_errors"]
                    and str(training_data["analysis"]["repeated_errors"][0]["error"])
                    or None,
                    apply=apply,
                )

        return {
            "success": False,
            "instructions": "",
            "rules": [],
            "error": "TrainingManager не передан.",
            "training_data": training_data,
        }

    def delete_feedback(self, feedback_id):
        return self.knowledge.delete_knowledge(feedback_id)

