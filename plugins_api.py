"""Подтверждение действий плагинов по аккаунту пользователя."""
import hmac
import json
import os
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from auth import current_user_id
from integrations.plugin_manager import PluginError


class ConfirmIn(BaseModel):
    pending_id: str
    approve: bool


class PluginDefinitionIn(BaseModel):
    """Частичное изменение плагина: передаются только те поля, которые нужно поменять."""
    name: Optional[str] = None
    description: Optional[str] = None
    protocol: Optional[str] = None
    auth_type: Optional[str] = None
    agents: Optional[List[str]] = None
    config: Optional[Dict[str, Any]] = None
    auth: Optional[Dict[str, Any]] = None


def require_plugin_admin(request: Request) -> None:
    expected = os.getenv("PLUGIN_ADMIN_TOKEN", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="Управление плагинами выключено: задайте PLUGIN_ADMIN_TOKEN на сервере.")
    provided = request.headers.get("X-Plugin-Admin-Token", "")
    if not hmac.compare_digest(expected, provided):
        raise HTTPException(status_code=401, detail="Нужен токен администратора плагинов.")


def update_definition(manager, plugin_id: str, changes: Dict[str, Any]) -> Dict[str, Any]:
    """Меняет плагин. Новые настройки сначала проверяются на временном плагине,
    затем записываются в исходную строку. Секреты (plugin_secrets) не трогаются."""
    current = manager.get_plugin(plugin_id)           # KeyError, если плагина нет
    merged = {
        "id": f"tmp-{uuid.uuid4().hex[:12]}",
        "name": changes.get("name") or current["name"],
        "description": changes.get("description") or current["description"],
        "protocol": changes.get("protocol") or current["protocol"],
        "auth_type": changes.get("auth_type") or current["auth_type"],
        "agents": changes["agents"] if changes.get("agents") is not None else current["agents"],
        "config": changes["config"] if changes.get("config") else current["config"],
        "auth": changes["auth"] if changes.get("auth") else current["auth"],
    }
    manager.create_plugin(merged)                     # ValueError, если настройки неверные
    try:
        normalized = manager.get_plugin(merged["id"])
    finally:
        manager.delete_plugin(merged["id"])
    manager._close_client(plugin_id)
    with manager._connect() as connection:
        connection.execute(
            """
            UPDATE plugins SET name = ?, description = ?, protocol = ?, auth_type = ?,
                config_json = ?, agents_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                normalized["name"],
                normalized["description"],
                normalized["protocol"],
                normalized["auth_type"],
                json.dumps({"config": normalized["config"], "auth": normalized["auth"]}, ensure_ascii=False),
                json.dumps(normalized["agents"], ensure_ascii=False),
                manager._timestamp(),
                plugin_id,
            ),
        )
    return manager.get_plugin(plugin_id)


def create_plugins_router(get_manager: Callable):
    router = APIRouter(prefix="/api/control/plugins", tags=["plugins"])

    @router.get("/pending")
    async def list_pending(user_id: str = Depends(current_user_id)):
        """Действия плагинов, которые ждут подтверждения именно этого пользователя."""
        manager = get_manager()
        ref = manager._user_ref(f"web:{user_id}")
        with manager._connect() as connection:
            rows = connection.execute(
                "SELECT id, plugin_id, agent, tool_name, arguments_json, expires_at, created_at "
                "FROM plugin_pending_actions WHERE user_ref = ? AND expires_at > ? "
                "ORDER BY created_at DESC LIMIT 50",
                (ref, time.time()),
            ).fetchall()
        return {"pending": [
            {
                "id": r["id"],
                "plugin_id": r["plugin_id"],
                "agent": r["agent"],
                "tool_name": r["tool_name"],
                "arguments": (r["arguments_json"] or "")[:1500],
                "created_at": r["created_at"],
            }
            for r in rows
        ]}

    @router.post("/confirm")
    async def confirm(body: ConfirmIn, user_id: str = Depends(current_user_id)):
        """Подтвердить или отклонить действие. Чужое действие не выполнится: владелец проверяется."""
        manager = get_manager()
        try:
            return manager.confirm_pending_action(body.pending_id, user_id=f"web:{user_id}", approve=body.approve)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, PluginError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/{plugin_id}/details")
    async def plugin_details(plugin_id: str, request: Request):
        """Полные настройки плагина для формы изменения. Секреты не возвращаются (нужен токен администратора)."""
        require_plugin_admin(request)
        try:
            plugin = get_manager().get_plugin(plugin_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"plugin": plugin}

    @router.put("/{plugin_id}/definition")
    async def edit_plugin(plugin_id: str, body: PluginDefinitionIn, request: Request):
        """Изменить название, описание, протокол, адрес или настройки плагина (нужен токен администратора)."""
        require_plugin_admin(request)
        manager = get_manager()
        changes = body.dict(exclude_none=True)
        try:
            plugin = update_definition(manager, plugin_id, changes)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, PluginError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"plugin": plugin}

    return router
