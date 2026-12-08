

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
    telegram_bot_token: str
    app_env: str
    debug: bool
    database_path: Path


settings = Settings(
    openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
    openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
    telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
    app_env=os.getenv("APP_ENV", "development").strip(),
    debug=os.getenv("DEBUG", "false").lower() == "true",
    database_path=BASE_DIR / "data" / "memory.json",
)

OPENAI_API_KEY = settings.openai_api_key
TELEGRAM_BOT_TOKEN = settings.telegram_bot_token
OPENAI_MODEL = settings.openai_model
DATABASE_PATH = settings.database_path
DEBUG = settings.debug
