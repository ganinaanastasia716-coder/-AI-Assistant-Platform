"""Аккаунты и входы: один вход на всех устройствах."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

DB_PATH = Path(__file__).resolve().parent / "database" / "auth.sqlite3"
SESSION_DAYS = 30
PBKDF2_ROUNDS = 200_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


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
