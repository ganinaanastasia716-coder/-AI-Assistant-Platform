
from learning.knowledge_base import KnowledgeBase
from learning.examples_manager import ExamplesManager
from learning.feedback_manager import FeedbackManager
from services.ai import AIService
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class TrainingManager:
    """
    Управление обучением и системными инструкциями AI-агентов.
    """

    def __init__(
        self,
        ai_service=None,
        knowledge=None,
        examples=None,
        feedback=None,
    ):
        self.ai_service = ai_service or AIService()
        self.knowledge = knowledge or KnowledgeBase()
        self.examples = examples or ExamplesManager()
        self.feedback = feedback or FeedbackManager()
        self.examples.knowledge = self.knowledge
        self.feedback.knowledge = self.knowledge

    def set_instructions(
        self,
        agent_name,
        instructions,
        title="System Instructions"
    ):
        existing = self.knowledge.search_knowledge(
            agent_name,
            title
        )

        for item in existing:
            if item["title"] == title:
                self.knowledge.update_knowledge(
                    item["id"],
                    instructions
                )
                return item["id"]

        return self.knowledge.add_knowledge(
            agent_name=agent_name,
            title=title,
            content=instructions,
            category="instructions"
        )

    def get_instructions(self, agent_name):
        records = self.knowledge.get_knowledge(
            agent_name,
            category="instructions"
        )

        return [
            item["content"]
            for item in records
        ]

    def add_rule(self, agent_name, rule):
        return self.knowledge.add_knowledge(
            agent_name=agent_name,
            title="Agent Rule",
            content=rule,
            category="rules"
        )

    def get_rules(self, agent_name):
        records = self.knowledge.get_knowledge(
            agent_name,
            category="rules"
        )

        return [
            item["content"]
            for item in records
        ]

    def build_training_context(self, agent_name):
        """
        Собирает инструкции и правила
        для передачи агенту перед запросом.
        """

        instructions = self.get_instructions(agent_name)
        rules = self.get_rules(agent_name)

        context = []

        if instructions:
            context.append(
                "SYSTEM INSTRUCTIONS:\n" +
                "\n".join(instructions)
            )

        if rules:
            context.append(
                "AGENT RULES:\n" +
                "\n".join(f"- {rule}" for rule in rules)
            )

        return "\n\n".join(context)

    def build_semantic_training_context(
        self,
        agent_name,
        query,
        limit=5,
    ):
        records = self.knowledge.search_knowledge(
            agent_name,
            query,
        )[:limit]

        if not records:
            return ""

        lines = ["KNOWLEDGE BASE CONTEXT:"]
        for record in records:
            title = record.get("title", "")
            content = record.get("content", "")
            category = record.get("category", "")
            lines.append(
                f"- [{category}] {title}: {content}"
            )

        return "\n".join(lines)

    def save_training_result(
        self,
        agent_name,
        instructions,
        rules=None,
        metadata=None,
    ) -> int:
        result_metadata = {
            "rules": rules or [],
            "status": "generated",
            **(metadata or {}),
        }
        return self.knowledge.add_knowledge(
            agent_name=agent_name,
            title="Training Result",
            content=instructions,
            category="training_results",
            metadata=result_metadata,
        )

    def generate_improved_instructions(
        self,
        agent_name,
        request=None,
        examples_limit=5,
        feedback_limit=10,
    ) -> Dict[str, Any]:
        try:
            search_examples = getattr(
                self.examples,
                "search_examples",
                None,
            )
            if request and callable(search_examples):
                examples = search_examples(
                    agent_name,
                    request,
                )[:examples_limit]
            else:
                examples = self.examples.get_examples(agent_name)[:examples_limit]
            feedback = self.feedback.get_feedback(agent_name)[:feedback_limit]
            current_instructions = self.get_instructions(agent_name)
            rules = self.get_rules(agent_name)

            semantic_context = ""
            if request:
                semantic_context = self.build_semantic_training_context(
                    agent_name,
                    request,
                )

            prompt = (
                f"Агент: {agent_name}\n"
                f"Текущие инструкции:\n"
                f"{chr(10).join(current_instructions) or 'Нет'}\n\n"
                f"Текущие правила:\n"
                f"{chr(10).join(rules) or 'Нет'}\n\n"
                f"Эталонные примеры:\n"
                f"{examples or 'Нет'}\n\n"
                f"Обратная связь:\n"
                f"{feedback or 'Нет'}\n\n"
                f"Контекст базы знаний:\n"
                f"{semantic_context or 'Нет'}\n\n"
                "Сформируй улучшенные системные инструкции для агента.\n"
                "Верни строго JSON в формате:\n"
                "{\n"
                '  "instructions": "текст инструкций",\n'
                '  "rules": ["правило 1", "правило 2"]\n'
                "}\n"
                "Не добавляй пояснения вне JSON."
            )

            result = self.ai_service.generate_text(
                prompt=prompt,
                system_instruction=(
                    "Ты senior software architect и специалист по улучшению "
                    "поведения AI-агентов. Следуй обратной связи и сохраняй "
                    "безопасность ответов."
                ),
            )

            import json

            try:
                parsed = json.loads(result)
            except json.JSONDecodeError:
                start = result.find("{")
                end = result.rfind("}")
                if start == -1 or end == -1:
                    raise
                parsed = json.loads(result[start:end + 1])

            instructions = str(parsed.get("instructions", "")).strip()
            generated_rules = parsed.get("rules", [])
            if not isinstance(generated_rules, list):
                generated_rules = []
            generated_rules = [
                str(rule).strip()
                for rule in generated_rules
                if str(rule).strip()
            ]

            if not instructions:
                raise ValueError("AI-сервис не вернул инструкции.")

            return {
                "success": True,
                "instructions": instructions,
                "rules": generated_rules,
                "error": None,
            }
        except Exception as exc:
            logger.exception(
                "Ошибка генерации улучшенных инструкций для агента %s",
                agent_name,
            )
            return {
                "success": False,
                "instructions": "",
                "rules": [],
                "error": str(exc),
            }

    def improve_agent(
        self,
        agent_name,
        request=None,
        examples_limit=5,
        feedback_limit=10,
        apply=False,
    ) -> Dict[str, Any]:
        generated = self.generate_improved_instructions(
            agent_name=agent_name,
            request=request,
            examples_limit=examples_limit,
            feedback_limit=feedback_limit,
        )
        if not generated["success"]:
            return generated

        training_id = self.save_training_result(
            agent_name=agent_name,
            instructions=generated["instructions"],
            rules=generated["rules"],
            metadata={
                "source": "openai",
                "request": request,
            },
        )

        if apply:
            self.set_instructions(
                agent_name,
                generated["instructions"],
            )
            existing_rules = set(self.get_rules(agent_name))
            for rule in generated["rules"]:
                if rule not in existing_rules:
                    self.add_rule(agent_name, rule)

        return {
            **generated,
            "training_id": training_id,
            "applied": bool(apply),
        }

    def train_agent(
        self,
        agent_name,
        request=None,
        apply=False,
    ) -> Dict[str, Any]:
        return self.improve_agent(
            agent_name=agent_name,
            request=request,
            apply=apply,
        )

