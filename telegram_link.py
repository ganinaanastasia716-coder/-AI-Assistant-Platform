"""Привязка Telegram к аккаунту: код на сайте, /link КОД в боте."""
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, Depends

from auth import current_user_id

DB_PATH = Path(__file__).resolve().parent / "database" / "telegram_link.sqlite3"
CODE_TTL = 600  # секунд, код действует 10 минут


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE IF NOT EXISTS link_codes (code TEXT PRIMARY KEY, account_id TEXT NOT NULL, expires_at REAL NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS links (telegram_user_id TEXT PRIMARY KEY, account_id TEXT NOT NULL, linked_at REAL NOT NULL)")
    conn.commit()
    return conn


def create_code(account_id: str) -> str:
    code = f"{secrets.randbelow(10 ** 6):06d}"
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM link_codes WHERE account_id = ?", (account_id,))
        conn.execute("INSERT INTO link_codes (code, account_id, expires_at) VALUES (?, ?, ?)",
                     (code, account_id, time.time() + CODE_TTL))
        conn.commit()
    return code


def consume_code(code: str, telegram_user_id: str):
    """Возвращает id аккаунта, если код верный и не истёк; иначе None."""
    code = (code or "").strip()
    with closing(_connect()) as conn:
        row = conn.execute("SELECT account_id, expires_at FROM link_codes WHERE code = ?", (code,)).fetchone()
        if row is None or row["expires_at"] < time.time():
            return None
        conn.execute("DELETE FROM link_codes WHERE code = ?", (code,))
        conn.execute("INSERT OR REPLACE INTO links (telegram_user_id, account_id, linked_at) VALUES (?, ?, ?)",
                     (str(telegram_user_id), row["account_id"], time.time()))
        conn.commit()
        return row["account_id"]


def account_for(telegram_user_id) -> "str | None":
    with closing(_connect()) as conn:
        row = conn.execute("SELECT account_id FROM links WHERE telegram_user_id = ?", (str(telegram_user_id),)).fetchone()
    return row["account_id"] if row else None


def link_account(telegram_user_id, account_id: str) -> bool:
    """Associate a verified Telegram identity with an existing site account."""
    telegram_user_id = str(telegram_user_id)
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT account_id FROM links WHERE telegram_user_id = ?",
            (telegram_user_id,),
        ).fetchone()
        if row and row["account_id"] != account_id:
            return False
        conn.execute(
            "INSERT OR REPLACE INTO links (telegram_user_id, account_id, linked_at) VALUES (?, ?, ?)",
            (telegram_user_id, account_id, time.time()),
        )
        conn.commit()
    return True


def telegram_user_for(account_id: str) -> "str | None":
    with closing(_connect()) as conn:
        row = conn.execute("SELECT telegram_user_id FROM links WHERE account_id = ?", (account_id,)).fetchone()
    return row["telegram_user_id"] if row else None


def create_link_router():
    router = APIRouter(prefix="/api/telegram", tags=["telegram"])

    @router.post("/link-code")
    async def link_code(user_id: str = Depends(current_user_id)):
        return {"code": create_code(user_id), "ttl_minutes": CODE_TTL // 60}

    @router.get("/link")
    async def link_status(user_id: str = Depends(current_user_id)):
        with closing(_connect()) as conn:
            row = conn.execute("SELECT telegram_user_id FROM links WHERE account_id = ?", (user_id,)).fetchone()
        return {"linked": row is not None, "telegram_user_id": row["telegram_user_id"] if row else None}

    @router.delete("/link", status_code=204)
    async def unlink(user_id: str = Depends(current_user_id)):
        with closing(_connect()) as conn:
            conn.execute("DELETE FROM links WHERE account_id = ?", (user_id,))
            conn.commit()

    return router
