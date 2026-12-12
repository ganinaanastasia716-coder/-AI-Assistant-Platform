"""Настройки системы и память пользователя для центра управления."""
import os

from fastapi import APIRouter, Depends

import automation
from auth import current_user_id
from config import GEMINI_API_KEY, GEMINI_MODEL


def create_control_router(coordinator):
    router = APIRouter(prefix="/api/control", tags=["control"])

    @router.get("/settings")
    async def settings(user_id: str = Depends(current_user_id)):
        return {
            "ai": {
                "provider": "Google Gemini",
                "model": GEMINI_MODEL,
                "configured": bool(GEMINI_API_KEY),
            },
            "tools": {
                "web_search": bool(os.getenv("TAVILY_API_KEY", "").strip()),
                "telegram": bool(automation.telegram_token() and automation.default_chat_id()),
                "telegram_bot": bool(automation.telegram_token()),
            },
            "scheduler_running": bool(automation._started),
        }

    @router.get("/memory")
    async def memory(user_id: str = Depends(current_user_id)):
        facts = coordinator.memory.get_facts(f"web:{user_id}") or {}
        return {"facts": facts}

    @router.delete("/memory", status_code=204)
    async def clear_memory(user_id: str = Depends(current_user_id)):
        coordinator.memory.clear_user_memory(f"web:{user_id}")

    return router
