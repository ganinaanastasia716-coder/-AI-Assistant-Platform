import os
import hmac
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from dotenv import load_dotenv
from fastapi import (
    FastAPI,
    File as FastAPIFile,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from coordinator import Coordinator
from config import GEMINI_API_KEY
from file_storage import (
    FileAccessError,
    FileManager,
    FileManagerError,
    FileNotFoundError,
    FileProcessingError,
    FileValidationError,
)
from integrations.plugin_manager import PluginError


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

app = FastAPI(
    title="АгентПульс API",
    description="AI Assistant Platform web interface",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

coordinator = Coordinator()
from tasks_api import create_tasks_router
app.include_router(create_tasks_router(coordinator))
from automation import create_automation_router, start_scheduler
app.include_router(create_automation_router(coordinator))
from auth import create_auth_router
app.include_router(create_auth_router())
from learning_api import create_learning_router
app.include_router(create_learning_router(coordinator))
from control_api import create_control_router
app.include_router(create_control_router(coordinator))
from plugins_api import create_plugins_router
app.include_router(create_plugins_router(lambda: _plugin_manager()))
from voice_api import create_voice_router
app.include_router(create_voice_router())
from telegram_link import create_link_router
app.include_router(create_link_router())
start_scheduler(coordinator)
file_manager = FileManager(
    knowledge_base=coordinator.training.knowledge,
    memory=coordinator.memory,
)
from vault_api import create_vault_router
app.include_router(create_vault_router(file_manager, coordinator.ai_service))

STATIC_DIR = BASE_DIR / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.on_event("shutdown")
def close_plugin_connections():
    _plugin_manager().close()
    file_manager.close()


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    user_id: Optional[str] = Field(default="web")
    chat_id: Optional[str] = Field(default=None, max_length=128)
    file_ids: List[str] = Field(default_factory=list, max_length=8)


class FileActionRequest(BaseModel):
    user_id: str = Field(default="web", min_length=1, max_length=128)
    agent_id: Optional[str] = Field(default=None, max_length=64)
    save_facts_to_mem0: bool = False


class FileAttachRequest(BaseModel):
    user_id: str = Field(default="web", min_length=1, max_length=128)
    chat_id: str = Field(..., min_length=1, max_length=128)


class SkillCreateRequest(BaseModel):
    agent: str = Field(..., min_length=1, max_length=64)
    category: str = Field(..., min_length=1, max_length=80)
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(..., min_length=1, max_length=500)
    instruction: str = Field(..., min_length=1, max_length=12000)
    keywords: List[str] = Field(default_factory=list)


class SkillUpdateRequest(BaseModel):
    id: str = Field(..., min_length=1, max_length=160)
    name: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    instruction: Optional[str] = Field(default=None, max_length=12000)
    enabled: Optional[bool] = None
    keywords: Optional[List[str]] = None


class PluginCreateRequest(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(..., min_length=1, max_length=1000)
    protocol: str = Field(..., min_length=1, max_length=32)
    auth_type: str = Field(default="none", max_length=20)
    agents: List[str] = Field(default_factory=list)
    config: Dict[str, Any] = Field(default_factory=dict)
    auth: Dict[str, Any] = Field(default_factory=dict)


class PluginUpdateRequest(BaseModel):
    agents: Optional[List[str]] = None
    enabled: Optional[bool] = None


class PluginSecretRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    value: str = Field(..., min_length=1, max_length=10000)


class PluginConfirmRequest(BaseModel):
    pending_id: str = Field(..., min_length=20, max_length=128)
    user_id: str = Field(default="web", min_length=1, max_length=128)
    approve: bool


AGENT_DETAILS = {
    "sales": ("Sales Agent", "Продажи и поиск клиентов"),
    "travel": ("Travel Agent", "Поездки, маршруты и билеты"),
    "business": ("Business Agent", "Бизнес-идеи и стратегия"),
    "job": ("Job Agent", "Вакансии и карьера"),
    "life": ("Life Agent", "Цели и личная эффективность"),
    "logistics": ("Logistics Agent", "Доставка и перевозки"),
    "finance": ("Finance Agent", "Бюджет и финансовое планирование"),
    "education": ("Education Agent", "Обучение и подготовка"),
    "health": ("Health Agent", "Здоровый образ жизни"),
    "fitness_coach": ("Fitness Coach", "Планы тренировок"),
    "product_manager": ("Product Manager", "Продуктовая стратегия"),
}


def _plugin_manager():
    return coordinator.plugin_manager


def _require_plugin_admin(request: Request) -> None:
    expected = os.getenv("PLUGIN_ADMIN_TOKEN", "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail=(
                "Управление плагинами выключено. Задайте PLUGIN_ADMIN_TOKEN "
                "в окружении сервера."
            ),
        )
    provided = request.headers.get("X-Plugin-Admin-Token", "")
    if not hmac.compare_digest(expected, provided):
        raise HTTPException(
            status_code=401,
            detail="Требуется действительный токен администратора плагинов.",
        )


def _plugin_error(exc: Exception) -> HTTPException:
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, PluginError):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=500, detail="Ошибка операции с плагином.")


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(STATIC_DIR / "home.html")


@app.get("/control", include_in_schema=False)
async def control_center():
    return FileResponse(STATIC_DIR / "control.html")


@app.get("/app", include_in_schema=False)
async def classic_app():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "agents": len(coordinator.list_agents()),
        "gemini_configured": bool(GEMINI_API_KEY),
    }


@app.get("/api/agents")
async def get_agents():
    agents = []
    for name in coordinator.list_agents():
        title, description = AGENT_DETAILS.get(
            name,
            (name, "Специализированный AI-агент"),
        )
        agents.append({
            "name": name,
            "title": title,
            "description": description,
        })
    return {"agents": agents}


def _file_http_error(exc: FileManagerError) -> HTTPException:
    if isinstance(exc, FileNotFoundError):
        status_code = 404
    elif isinstance(exc, FileAccessError):
        status_code = 403
    elif isinstance(exc, FileValidationError):
        status_code = 400
    elif isinstance(exc, FileProcessingError):
        status_code = 422
    else:
        status_code = 500
    return HTTPException(status_code=status_code, detail=str(exc))


@app.post("/api/files", status_code=201)
async def upload_files(
    files: List[UploadFile] = FastAPIFile(...),
    user_id: str = Form("web"),
    purpose: str = Form("chat"),
    category: str = Form("general"),
    chat_id: Optional[str] = Form(None),
    project_id: Optional[str] = Form(None),
    agent_id: Optional[str] = Form(None),
    allow_mem0: bool = Form(False),
):
    if not files:
        raise HTTPException(status_code=400, detail="Прикрепите хотя бы один файл.")
    if len(files) > 8:
        raise HTTPException(
            status_code=400,
            detail="За один раз можно загрузить не более 8 файлов.",
        )
    saved_files = []
    upload_errors = []
    for upload in files:
        try:
            record = file_manager.save_upload(
                user_id=user_id,
                filename=upload.filename or "",
                file_obj=upload.file,
                purpose=purpose,
                category=category,
                chat_id=chat_id,
                project_id=project_id,
                agent_id=agent_id,
                allow_mem0=allow_mem0,
            )
            item = FileManager.public_file(record)
            if purpose == "knowledge":
                try:
                    item = file_manager.add_to_knowledge(
                        user_id,
                        record["id"],
                        agent_id=agent_id,
                        ai_service=coordinator.ai_service,
                    )
                except (FileManagerError, RuntimeError) as exc:
                    item["knowledge_error"] = str(exc)
            saved_files.append(item)
        except FileManagerError as exc:
            upload_errors.append({
                "filename": upload.filename or "",
                "error": str(exc),
            })
        finally:
            await upload.close()
    if not saved_files:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Файлы не загружены.",
                "errors": upload_errors,
            },
        )
    return {"files": saved_files, "errors": upload_errors}


@app.get("/api/files")
def list_files(
    user_id: str = "web",
    query: str = "",
    category: Optional[str] = None,
    purpose: Optional[str] = None,
    project_id: Optional[str] = None,
    chat_id: Optional[str] = None,
    agent_id: Optional[str] = None,
):
    try:
        if query.strip():
            files = file_manager.search(user_id, query, agent_id=agent_id)
            if category:
                files = [item for item in files if item["category"] == category]
            if purpose:
                files = [item for item in files if item["purpose"] == purpose]
            if project_id:
                files = [item for item in files if item["project_id"] == project_id]
            if chat_id:
                files = [item for item in files if item["chat_id"] == chat_id]
        else:
            files = file_manager.list_files(
                user_id,
                category=category,
                purpose=purpose,
                project_id=project_id,
                chat_id=chat_id,
            )
            if agent_id:
                files = [
                    item for item in files
                    if item.get("agent_id") in (None, agent_id)
                ]
    except FileManagerError as exc:
        raise _file_http_error(exc) from exc
    return {"files": files}


@app.get("/api/files/{file_id}/preview")
def preview_file(file_id: str, user_id: str = "web"):
    try:
        record = file_manager.get_file(user_id, file_id)
        extension = record["extension"]
        if extension in {".txt", ".md", ".csv", ".docx", ".xlsx", ".pptx"}:
            content = file_manager.extract_text(user_id, file_id)
            return PlainTextResponse(
                content,
                headers={"Content-Security-Policy": "default-src 'none';"},
            )
        return FileResponse(
            record["path"],
            media_type=record["mime_type"],
            headers={
                "Content-Disposition": (
                    "inline; filename*=UTF-8''"
                    + quote(record["display_name"])
                ),
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "sandbox; default-src 'none';",
            },
        )
    except FileManagerError as exc:
        raise _file_http_error(exc) from exc


@app.get("/api/files/{file_id}/download")
def download_file(file_id: str, user_id: str = "web"):
    try:
        record = file_manager.get_file(user_id, file_id)
        return FileResponse(
            record["path"],
            media_type=record["mime_type"],
            filename=record["display_name"],
            headers={"X-Content-Type-Options": "nosniff"},
        )
    except FileManagerError as exc:
        raise _file_http_error(exc) from exc


@app.post("/api/files/{file_id}/attach")
def attach_file(file_id: str, request: FileAttachRequest):
    try:
        record = file_manager.attach_to_chat(
            request.user_id,
            file_id,
            request.chat_id,
        )
    except FileManagerError as exc:
        raise _file_http_error(exc) from exc
    return {"file": record}


@app.post("/api/files/{file_id}/detach")
def detach_file(file_id: str, request: FileAttachRequest):
    try:
        record = file_manager.detach_from_chat(
            request.user_id,
            file_id,
            request.chat_id,
        )
    except FileManagerError as exc:
        raise _file_http_error(exc) from exc
    return {"file": record}


@app.post("/api/files/{file_id}/knowledge")
def index_file(file_id: str, request: FileActionRequest):
    try:
        record = file_manager.add_to_knowledge(
            request.user_id,
            file_id,
            agent_id=request.agent_id,
            ai_service=coordinator.ai_service,
        )
    except FileManagerError as exc:
        raise _file_http_error(exc) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"file": record}


@app.post("/api/files/{file_id}/analyze")
def analyze_file(file_id: str, request: FileActionRequest):
    try:
        return file_manager.analyze_file(
            request.user_id,
            file_id,
            coordinator.ai_service,
            save_facts=request.save_facts_to_mem0,
            memory_user_id=f"web:{request.user_id}",
        )
    except FileManagerError as exc:
        raise _file_http_error(exc) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.delete("/api/files/{file_id}")
def delete_file(file_id: str, user_id: str = "web"):
    try:
        file_manager.delete_file(user_id, file_id)
    except FileManagerError as exc:
        raise _file_http_error(exc) from exc
    return {"deleted": True, "id": file_id}


@app.get("/api/skills")
async def get_skills(agent: Optional[str] = None):
    return {"skills": coordinator.skills_manager.list_skills(agent=agent)}


@app.get("/api/plugins")
def get_plugins():
    return {"plugins": _plugin_manager().list_plugins()}


@app.post("/api/plugins", status_code=201)
def create_plugin(payload: PluginCreateRequest, request: Request):
    _require_plugin_admin(request)
    try:
        plugin = _plugin_manager().create_plugin(payload.model_dump())
    except (KeyError, ValueError, PluginError) as exc:
        raise _plugin_error(exc) from exc
    return {
        "plugin": next(
            item for item in _plugin_manager().list_plugins()
            if item["id"] == plugin["id"]
        )
    }


@app.put("/api/plugins/{plugin_id}")
def update_plugin(
    plugin_id: str,
    payload: PluginUpdateRequest,
    request: Request,
):
    _require_plugin_admin(request)
    try:
        _plugin_manager().update_plugin(
            plugin_id,
            agents=payload.agents,
            enabled=payload.enabled,
        )
        plugin = next(
            item for item in _plugin_manager().list_plugins()
            if item["id"] == plugin_id
        )
    except (KeyError, ValueError, PluginError) as exc:
        raise _plugin_error(exc) from exc
    return {"plugin": plugin}


@app.delete("/api/plugins/{plugin_id}")
def delete_plugin(plugin_id: str, request: Request):
    _require_plugin_admin(request)
    try:
        _plugin_manager().delete_plugin(plugin_id)
    except (KeyError, ValueError, PluginError) as exc:
        raise _plugin_error(exc) from exc
    return {"deleted": True, "id": plugin_id}


@app.post("/api/plugins/{plugin_id}/connect")
def connect_plugin(plugin_id: str, request: Request):
    _require_plugin_admin(request)
    try:
        return _plugin_manager().connect_plugin(plugin_id)
    except (KeyError, ValueError, PluginError) as exc:
        raise _plugin_error(exc) from exc


@app.post("/api/plugins/{plugin_id}/disconnect")
def disconnect_plugin(plugin_id: str, request: Request):
    _require_plugin_admin(request)
    try:
        plugin = _plugin_manager().disconnect_plugin(plugin_id)
    except (KeyError, ValueError, PluginError) as exc:
        raise _plugin_error(exc) from exc
    return {"plugin": plugin}


@app.post("/api/plugins/{plugin_id}/check")
def check_plugin(plugin_id: str, request: Request):
    _require_plugin_admin(request)
    try:
        return _plugin_manager().check_plugin(plugin_id)
    except (KeyError, ValueError, PluginError) as exc:
        raise _plugin_error(exc) from exc


@app.put("/api/plugins/{plugin_id}/secret")
def set_plugin_secret(
    plugin_id: str,
    payload: PluginSecretRequest,
    request: Request,
):
    _require_plugin_admin(request)
    try:
        _plugin_manager().set_secret(
            plugin_id,
            payload.name,
            payload.value,
        )
    except (KeyError, ValueError, PluginError) as exc:
        raise _plugin_error(exc) from exc
    return {"stored": True, "name": payload.name}


@app.post("/api/plugins/{plugin_id}/oauth/start")
def start_plugin_oauth(plugin_id: str, request: Request):
    _require_plugin_admin(request)
    redirect_uri = str(request.base_url).rstrip("/") + "/api/plugins/oauth/callback"
    try:
        authorization_url = _plugin_manager().begin_oauth(
            plugin_id,
            redirect_uri,
        )
    except (KeyError, ValueError, PluginError) as exc:
        raise _plugin_error(exc) from exc
    return {"authorization_url": authorization_url}


@app.get("/api/plugins/oauth/callback")
def plugin_oauth_callback(
    state: Optional[str] = None,
    code: Optional[str] = None,
    error: Optional[str] = None,
):
    if error or not state or not code:
        return RedirectResponse("/?plugin_oauth=failed", status_code=303)
    try:
        plugin_id = _plugin_manager().complete_oauth(state, code)
        _plugin_manager().connect_plugin(plugin_id)
    except (KeyError, ValueError, PluginError):
        return RedirectResponse("/?plugin_oauth=failed", status_code=303)
    return RedirectResponse("/?plugin_oauth=connected", status_code=303)


@app.get("/api/plugins/calls")
def get_plugin_calls(request: Request, limit: int = 50):
    _require_plugin_admin(request)
    return {"calls": _plugin_manager().list_tool_calls(limit)}


@app.post("/api/plugins/confirm")
def confirm_plugin_action(payload: PluginConfirmRequest):
    user_id = str(payload.user_id or "web").strip()
    if not user_id:
        raise HTTPException(status_code=400, detail="Не указан пользователь.")
    try:
        return _plugin_manager().confirm_pending_action(
            payload.pending_id,
            user_id=f"web:{user_id}",
            approve=payload.approve,
        )
    except (KeyError, ValueError, PluginError) as exc:
        raise _plugin_error(exc) from exc


@app.post("/api/skills", status_code=201)
async def create_skill(request: SkillCreateRequest):
    try:
        skill = coordinator.skills_manager.create_skill(
            agent=request.agent,
            category=request.category,
            name=request.name,
            description=request.description,
            instruction=request.instruction,
            keywords=request.keywords,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"skill": skill}


@app.put("/api/skills")
async def update_skill(request: SkillUpdateRequest):
    try:
        skill = coordinator.skills_manager.update_skill(
            skill_id=request.id,
            name=request.name,
            description=request.description,
            instruction=request.instruction,
            enabled=request.enabled,
            keywords=request.keywords,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"skill": skill}


@app.post("/api/chat")
async def chat(request: ChatRequest):
    message = request.message.strip()
    if not message:
        raise HTTPException(
            status_code=400,
            detail="Сообщение не может быть пустым.",
        )

    user_id = str(request.user_id or "web").strip() or "web"
    file_context = ""
    media_parts = []
    agent_hint = None

    if request.file_ids:
        if not request.chat_id:
            raise HTTPException(
                status_code=400,
                detail="Укажите чат, к которому прикреплены файлы.",
            )
        try:
            prepared = file_manager.prepare_for_chat(
                user_id,
                request.file_ids,
                request.chat_id,
                agent_id=coordinator.detect_agent(message),
            )
            file_context = prepared["text_context"]
            media_parts = prepared["media_parts"]
            agent_hint = prepared.get("agent_hint")
        except FileManagerError as exc:
            raise _file_http_error(exc) from exc

    detected_agent = coordinator.detect_agent(message) or agent_hint
    knowledge_context = file_manager.search_knowledge_context(
        user_id,
        message,
        detected_agent,
    )
    if knowledge_context:
        file_context = "\n\n".join(
            part for part in (file_context, knowledge_context) if part
        )

    try:
        result = coordinator.process_request(
            message,
            user_id=f"web:{user_id}",
            file_context=file_context,
            media_parts=media_parts,
            agent_hint=agent_hint,
        )
        if not isinstance(result, dict):
            raise RuntimeError("Coordinator вернул неверный формат ответа.")
        return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Не удалось обработать сообщение.",
        ) from exc
