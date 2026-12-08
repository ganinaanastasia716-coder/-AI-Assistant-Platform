
from .base_agent import BaseAgent


class LifeAgent(BaseAgent):

    def __init__(self, ai_service=None):
        super().__init__(ai_service)
        self.name = "Life Agent"

    def plan_day(self, tasks):
        return {
            "agent": self.name,
            "type": "Планирование дня",
            "tasks": tasks
        }

    def organize_tasks(self, tasks):
        return {
            "agent": self.name,
            "type": "Организация задач",
            "priority": {
                "high": tasks[:2],
                "normal": tasks[2:]
            }
        }

    def create_goal(self, goal):
        return {
            "agent": self.name,
            "goal": goal,
            "steps": [
                "Определить конечный результат",
                "Разделить цель на задачи",
                "Установить сроки",
                "Контролировать выполнение",
                "Оценить результат"
            ]
        }

    def process(self, request):
        system_instruction = (
            "Ты агент личной эффективности. Помогай планировать задачи, "
            "разбивать цели и формировать реальные привычки."
        )
        return self.ai_service.generate_text(request, system_instruction)
