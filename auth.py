"""Аккаунты и входы: один вход на всех устройствах."""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from config import TELEGRAM_BOT_TOKEN

DB_PATH = Path(__file__).resolve().parent / "database" / "auth.sqlite3"
SESSION_DAYS = 30
PBKDF2_ROUNDS = 200_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TELEGRAM_INIT_DATA_MAX_AGE = 60 * 60


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            created_at REAL NOT NULL
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            created_at REAL NOT NULL,
            expires_at REAL NOT NULL
        )"""
    )
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "nickname" not in columns:
        conn.execute("ALTER TABLE users ADD COLUMN nickname TEXT")
    conn.commit()
    return conn


def _hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ROUNDS).hex()


def _new_session(conn, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, user_id, now, now + SESSION_DAYS * 86400),
    )
    conn.commit()
    return token


def current_user_id(authorization: Optional[str] = Header(default=None)) -> str:
    """Зависимость FastAPI: возвращает id пользователя по заголовку Authorization: Bearer <token>."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Войдите в аккаунт.")
    token = authorization[len("Bearer "):].strip()
    with closing(_connect()) as conn:
        row = conn.execute("SELECT user_id, expires_at FROM sessions WHERE token = ?", (token,)).fetchone()
    if row is None or row["expires_at"] < time.time():
        raise HTTPException(status_code=401, detail="Сессия истекла. Войдите снова.")
    return row["user_id"]


class Credentials(BaseModel):
    email: str = Field(..., max_length=200)
    password: str = Field(..., min_length=6, max_length=200)
    nickname: Optional[str] = Field(default=None, max_length=40)


class TelegramMiniAppAuth(BaseModel):
    init_data: str = Field(..., min_length=1, max_length=8192)


def verify_telegram_init_data(init_data: str) -> dict:
    """Verify signed Telegram Mini App data and reject stale launch payloads."""
    if not TELEGRAM_BOT_TOKEN:
        raise HTTPException(status_code=503, detail="Вход через Telegram пока не настроен.")
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise HTTPException(status_code=401, detail="Не удалось проверить данные Telegram.")
    if len({key for key, _ in pairs}) != len(pairs):
        raise HTTPException(status_code=401, detail="Не удалось проверить данные Telegram.")
    fields = dict(pairs)
    received_hash = fields.pop("hash", "")
    if not received_hash:
        raise HTTPException(status_code=401, detail="Нет подписи Telegram Mini App.")

    check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", TELEGRAM_BOT_TOKEN.encode(), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(received_hash, expected_hash):
        raise HTTPException(status_code=401, detail="Подпись Telegram Mini App недействительна.")

    try:
        auth_date = int(fields["auth_date"])
        telegram_user = json.loads(fields["user"])
        telegram_user_id = int(telegram_user["id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=401, detail="В данных Telegram не найден пользователь.")
    now = int(time.time())
    if auth_date > now + 60 or now - auth_date > TELEGRAM_INIT_DATA_MAX_AGE:
        raise HTTPException(status_code=401, detail="Данные запуска Telegram устарели. Откройте Mini App заново.")
    if telegram_user_id <= 0:
        raise HTTPException(status_code=401, detail="Не удалось определить пользователя Telegram.")
    return {"id": str(telegram_user_id), "user": telegram_user}


def create_auth_router():
    router = APIRouter(prefix="/api/auth", tags=["auth"])

    @router.post("/register", status_code=201)
    async def register(body: Credentials):
        email = body.email.strip().lower()
        if not EMAIL_RE.match(email):
            raise HTTPException(status_code=400, detail="Введите корректную почту.")
        with closing(_connect()) as conn:
            if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                raise HTTPException(status_code=409, detail="Такая почта уже зарегистрирована.")
            user_id = secrets.token_hex(16)
            salt = secrets.token_hex(16)
            nickname = (body.nickname or "").strip()[:40] or email.split("@")[0]
            conn.execute(
                "INSERT INTO users (id, email, password_hash, salt, created_at, nickname) VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, email, _hash(body.password, salt), salt, time.time(), nickname),
            )
            conn.commit()
            token = _new_session(conn, user_id)
        return {"token": token, "email": email, "nickname": nickname}

    @router.post("/login")
    async def login(body: Credentials):
        email = body.email.strip().lower()
        with closing(_connect()) as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if row is None or not hmac.compare_digest(row["password_hash"], _hash(body.password, row["salt"])):
                raise HTTPException(status_code=401, detail="Неверная почта или пароль.")
            token = _new_session(conn, row["id"])
        return {"token": token, "email": email, "nickname": row["nickname"] or email.split("@")[0]}

    @router.post("/telegram-webapp")
    async def telegram_webapp_login(body: TelegramMiniAppAuth):
        identity = verify_telegram_init_data(body.init_data)
        import telegram_link

        user_id = telegram_link.account_for(identity["id"])
        if not user_id:
            raise HTTPException(
                status_code=409,
                detail="Войдите в существующий аккаунт один раз — Telegram привяжется автоматически.",
            )
        with closing(_connect()) as conn:
            row = conn.execute("SELECT email, nickname FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=401, detail="Аккаунт не найден. Войдите снова на сайте.")
            token = _new_session(conn, user_id)
        return {"token": token, "email": row["email"], "nickname": row["nickname"] or ""}

    @router.post("/telegram-link")
    async def telegram_webapp_link(
        body: TelegramMiniAppAuth,
        user_id: str = Depends(current_user_id),
    ):
        identity = verify_telegram_init_data(body.init_data)
        import telegram_link

        if not telegram_link.link_account(identity["id"], user_id):
            raise HTTPException(
                status_code=409,
                detail="Этот Telegram уже привязан к другому аккаунту.",
            )
        return {"linked": True}

    @router.get("/me")
    async def me(user_id: str = Depends(current_user_id)):
        with closing(_connect()) as conn:
            row = conn.execute("SELECT email, nickname FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            return {"email": None, "nickname": None}
        return {"email": row["email"], "nickname": row["nickname"] or row["email"].split("@")[0]}

    @router.post("/logout", status_code=204)
    async def logout(authorization: Optional[str] = Header(default=None)):
        if authorization and authorization.startswith("Bearer "):
            with closing(_connect()) as conn:
                conn.execute("DELETE FROM sessions WHERE token = ?", (authorization[7:].strip(),))
                conn.commit()

    return router
