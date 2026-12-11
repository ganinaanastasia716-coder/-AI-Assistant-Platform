
import json
import logging
import os
from pathlib import Path
from datetime import datetime
from threading import RLock
from typing import Any, Dict, List, Optional

from config import MEM0_API_KEY, MEM0_ENABLED, OPENAI_API_KEY

logger = logging.getLogger(__name__)


class AgentMemory:
    """
    Единая долговременная память AI Assistant Platform.

    Возможности:
    - сохранение истории диалогов;
    - хранение фактов о пользователе;
    - общая память для всех агентов;
    - получение контекста;
    - удаление истории.
    """

    def __init__(self, storage_path: Optional[str] = None):
        self.storage_path = (
            Path(storage_path)
            if storage_path
            else Path(__file__).resolve().parent / "memory.json"
        )

        self.storage_path.parent.mkdir(
            parents=True, exist_ok=True
        )

        self.lock = RLock()
        self.data = self._load()
        self.mem0 = None
        self.mem0_mode = None
        self._init_mem0()
        self._migrate_json_to_mem0()

    def _init_mem0(self) -> None:
        if not MEM0_ENABLED:
            return

        try:
            from mem0 import Memory, MemoryClient

            if MEM0_API_KEY:
                self.mem0 = MemoryClient(api_key=MEM0_API_KEY)
                self.mem0_mode = "cloud"
            elif OPENAI_API_KEY:
                os.environ.setdefault("OPENAI_API_KEY", OPENAI_API_KEY)
                self.mem0 = Memory()
                self.mem0_mode = "local"
            else:
                logger.warning(
                    "Mem0 включён, но нет OPENAI_API_KEY и MEM0_API_KEY; "
                    "используется локальный JSON fallback."
                )
        except Exception:
            logger.exception(
                "Не удалось инициализировать Mem0; используется локальный JSON fallback."
            )
            self.mem0 = None
            self.mem0_mode = None

    def _mem0_add(
        self,
        user_id: str,
        role: str,
        content: str,
        metadata: Dict[str, Any],
    ) -> bool:
        if self.mem0 is None:
            return False

        messages = [{"role": role, "content": content}]
        try:
            if self.mem0_mode == "cloud":
                self.mem0.add(
                    messages,
                    user_id=user_id,
                    metadata=metadata,
                )
            else:
                self.mem0.add(
                    messages,
                    user_id=user_id,
                    metadata=metadata,
                )
            return True
        except Exception:
            logger.exception(
                "Ошибка записи в Mem0 для пользователя %s; используется JSON.",
                user_id,
            )
            return False

    @staticmethod
    def _extract_results(response: Any) -> List[Dict[str, Any]]:
        if isinstance(response, list):
            return [item for item in response if isinstance(item, dict)]
        if isinstance(response, dict):
            results = response.get("results")
            if isinstance(results, list):
                return [item for item in results if isinstance(item, dict)]
            if isinstance(response.get("memories"), list):
                return [
                    item for item in response["memories"]
                    if isinstance(item, dict)
                ]
        return []

    def _mem0_get_all(
        self,
        user_id: str,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        if self.mem0 is None:
            return []

        try:
            if self.mem0_mode == "cloud":
                response = self.mem0.get_all(
                    filters={"user_id": user_id},
                    page_size=limit,
                )
            else:
                response = self.mem0.get_all(
                    filters={"user_id": user_id},
                    top_k=limit,
                )
            return self._extract_results(response)[:limit]
        except Exception:
            logger.exception(
                "Ошибка чтения Mem0 для пользователя %s; используется JSON.",
                user_id,
            )
            return []

    def _mem0_search(
        self,
        user_id: str,
        query: str,
        limit: int = 20,
    ) -> List[Dict[str, Any]]:
        if self.mem0 is None:
            return []

        try:
            if self.mem0_mode == "cloud":
                response = self.mem0.search(
                    query,
                    filters={"user_id": user_id},
                    top_k=limit,
                )
            else:
                response = self.mem0.search(
                    query,
                    filters={"user_id": user_id},
                    top_k=limit,
                )
            return self._extract_results(response)[:limit]
        except Exception:
            logger.exception(
                "Ошибка поиска в Mem0 для пользователя %s; используется JSON.",
                user_id,
            )
            return []

    def _mem0_delete_all(self, user_id: str) -> bool:
        if self.mem0 is None:
            return False

        try:
            if self.mem0_mode == "cloud":
                self.mem0.delete_all(user_id=user_id)
            else:
                self.mem0.delete_all(user_id=user_id)
            return True
        except Exception:
            logger.exception(
                "Ошибка удаления Mem0 памяти пользователя %s.",
                user_id,
            )
            return False

    def _migrate_json_to_mem0(self) -> None:
        if self.mem0 is None:
            return

        migrated = set(self.data.get("_mem0_migrated_users", []))
        migrated_any = False
        user_ids = set(self.data.get("facts", {}).keys())
        user_ids.update(
            str(item.get("user_id"))
            for item in self.data.get("history", [])
            if item.get("user_id") is not None
        )

        for user_id in user_ids:
            if str(user_id) in migrated:
                continue

            success = True
            for key, value in self.data.get("facts", {}).get(str(user_id), {}).items():
                success = self._mem0_add(
                    str(user_id),
                    "system",
                    f"{key}: {value}",
                    {
                        "source": "agent_memory_migration",
                        "type": "fact",
                        "key": str(key),
                    },
                ) and success

            for item in self.data.get("history", []):
                if str(item.get("user_id")) != str(user_id):
                    continue
                success = self._mem0_add(
                    str(user_id),
                    item.get("role", "user"),
                    str(item.get("content", "")),
                    {
                        "source": "agent_memory_migration",
                        "type": "history",
                        "agent": str(item.get("agent", "")),
                        "timestamp": str(item.get("timestamp", "")),
                    },
                ) and success

            if success:
                migrated.add(str(user_id))
                migrated_any = True

        if migrated_any:
            with self.lock:
                self.data["_mem0_migrated_users"] = sorted(migrated)
            self.save()

    def _load(self) -> Dict[str, Any]:
        if not self.storage_path.exists():
            return {
                "users": {},
                "facts": {},
                "history": []
            }

        try:
            with open(self.storage_path, "r", encoding="utf-8") as file:
                return json.load(file)

        except (json.JSONDecodeError, OSError):
            logger.exception("Ошибка загрузки памяти")
            return {
                "users": {},
                "facts": {},
                "history": []
            }

    def save(self):
        with self.lock:
            try:
                temp_path = self.storage_path.with_suffix(".tmp")

                with open(temp_path, "w", encoding="utf-8") as file:
                    json.dump(
                        self.data,
                        file,
                        ensure_ascii=False,
                        indent=4,
                        default=str
                    )

                temp_path.replace(self.storage_path)

            except OSError:
                logger.exception("Ошибка сохранения памяти")

    def add_message(
        self,
        user_id: str,
        agent_name: str,
        role: str,
        content: str,
        persist_to_mem0: bool = True,
    ):
        record = {
            "user_id": str(user_id),
            "agent": agent_name,
            "role": role,
            "content": content,
            "timestamp": datetime.now().isoformat()
        }

        with self.lock:
            self.data["history"].append(record)

        self.save()
        if persist_to_mem0:
            self._mem0_add(
                str(user_id),
                role,
                content,
                {
                    "source": "agent_memory",
                    "type": "history",
                    "agent": agent_name,
                },
            )

    def add_fact(
        self,
        user_id: str,
        key: str,
        value: Any
    ):
        with self.lock:
            user_id = str(user_id)

            if user_id not in self.data["facts"]:
                self.data["facts"][user_id] = {}

            self.data["facts"][user_id][key] = value

        self.save()
        self._mem0_add(
            str(user_id),
            "system",
            f"{key}: {value}",
            {
                "source": "agent_memory",
                "type": "fact",
                "key": str(key),
            },
        )

    def get_facts(self, user_id: str) -> Dict[str, Any]:
        with self.lock:
            return self.data["facts"].get(str(user_id), {}).copy()

    def get_history(
        self,
        user_id: str,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        with self.lock:
            history = [
                item for item in self.data["history"]
                if item["user_id"] == str(user_id)
            ]

            return history[-limit:]

    def get_context(
        self,
        user_id: str,
        query: Optional[str] = None,
    ) -> Dict[str, Any]:
        mem0_memories = (
            self._mem0_search(user_id, query)
            if query
            else self._mem0_get_all(user_id)
        )
        return {
            "facts": self.get_facts(user_id),
            "history": self.get_history(user_id),
            "mem0": mem0_memories,
        }

    def clear_history(self, user_id: str):
        with self.lock:
            self.data["history"] = [
                item for item in self.data["history"]
                if item["user_id"] != str(user_id)
            ]

        self.save()

    def clear_user_memory(self, user_id: str):
        with self.lock:
            user_id = str(user_id)

            self.data["history"] = [
                item for item in self.data["history"]
                if item["user_id"] != user_id
            ]

            self.data["facts"].pop(user_id, None)

        self.save()
        self._mem0_delete_all(user_id)

        with self.lock:
            migrated = set(self.data.get("_mem0_migrated_users", []))
            migrated.discard(user_id)
            self.data["_mem0_migrated_users"] = sorted(migrated)
        self.save()

