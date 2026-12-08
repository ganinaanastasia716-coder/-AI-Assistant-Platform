import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from coordinator import Coordinator
from config import GEMINI_API_KEY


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
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

coordinator = Coordinator()

STATIC_DIR = BASE_DIR / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    user_id: Optional[str] = Field(default="web")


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


@app.get("/", include_in_schema=False)
async def index():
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


@app.post("/api/chat")
async def chat(request: ChatRequest):
    message = request.message.strip()
    if not message:
        raise HTTPException(
            status_code=400,
            detail="Сообщение не может быть пустым.",
        )

    user_id = str(request.user_id or "web").strip() or "web"

    try:
        result = coordinator.process_request(
            message,
            user_id=f"web:{user_id}",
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
