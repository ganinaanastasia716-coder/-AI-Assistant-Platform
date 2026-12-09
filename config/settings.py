

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    openai_api_key: str
    openai_model: str
    gemini_api_key: str
    gemini_model: str
    mem0_api_key: str
    mem0_enabled: bool
    telegram_bot_token: str
    app_env: str
    debug: bool
    database_path: Path


settings = Settings(
    openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
    openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
    gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
    gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
    mem0_api_key=os.getenv("MEM0_API_KEY", "").strip(),
    mem0_enabled=os.getenv("MEM0_ENABLED", "false").lower() == "true",
    telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
    app_env=os.getenv("APP_ENV", "development").strip(),
    debug=os.getenv("DEBUG", "false").lower() == "true",
    database_path=BASE_DIR / "data" / "memory.json",
)

OPENAI_API_KEY = settings.openai_api_key
GEMINI_API_KEY = settings.gemini_api_key
GEMINI_MODEL = settings.gemini_model
MEM0_API_KEY = settings.mem0_api_key
MEM0_ENABLED = settings.mem0_enabled
TELEGRAM_BOT_TOKEN = settings.telegram_bot_token
OPENAI_MODEL = settings.openai_model
DATABASE_PATH = settings.database_path
DEBUG = settings.debug
