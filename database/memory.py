
import json
from pathlib import Path
from datetime import datetime

from config import DATABASE_PATH


class AgentMemory:

    def __init__(self):
        self.path = Path(DATABASE_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)

        if not self.path.exists():
            self.save([])

    def load(self):
        with open(self.path, "r", encoding="utf-8") as file:
            return json.load(file)

    def save(self, data):
        with open(self.path, "w", encoding="utf-8") as file:
            json.dump(
                data,
                file,
                ensure_ascii=False,
                indent=4
            )

    def add_message(self, role, message):
        history = self.load()

        history.append({
            "role": role,
            "message": message,
            "timestamp": datetime.now().isoformat()
        })

        self.save(history)

    def get_history(self):
        return self.load()

    def clear(self):
        self.save([])
