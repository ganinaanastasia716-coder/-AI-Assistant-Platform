"""Сохранение задач пользователя и результатов агентов в SQLite."""
import json
import logging
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from auth import current_user_id
from tools.context import run_as_user
from fastapi.concurrency import run_in_threadpool
from typing import Optional

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
DB_PATH = Path(__file__).resolve().parent / "database" / "tasks.sqlite3"


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            text TEXT NOT NULL,
            agent TEXT,
            status TEXT NOT NULL,
            success INTEGER,
            response TEXT,
            trace TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            agent TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )"""
    )
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
    if "chat_id" not in columns:
        conn.execute("ALTER TABLE tasks ADD COLUMN chat_id TEXT")
    conn.commit()
    return conn


def _to_dict(row):
    d = dict(row)
    d["success"] = None if d["success"] is None else bool(d["success"])
    d["trace"] = json.loads(d["trace"]) if d.get("trace") else []
    return d


class TaskCreate(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    agent: Optional[str] = Field(default=None, max_length=64)
    chat_id: Optional[str] = Field(default=None, max_length=64)


class ChatCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=120)
    agent: Optional[str] = Field(default=None, max_length=64)


HISTORY_MESSAGES = 6


def _history_prompt(conn, chat_id, text):
    rows = conn.execute(
        "SELECT text, response FROM tasks WHERE chat_id = ? AND response IS NOT NULL "
        "ORDER BY created_at DESC LIMIT ?", (chat_id, HISTORY_MESSAGES),
    ).fetchall()
    if not rows:
        return text
    lines = []
    for r in reversed(rows):
        lines.append(f"Пользователь: {r['text']}")
        lines.append(f"Агент: {r['response']}")
    return "Предыдущая переписка в этом чате:\n" + "\n".join(lines) + "\n\nНовый запрос пользователя: " + text


def _mirror_to_telegram(account_id, chat_id, user_text, agent_response):
    """Если чат — «Telegram», то сообщение с сайта и ответ агента уходят и в Telegram-бота."""
    if not chat_id:
        return
    with closing(_connect()) as conn:
        chat = conn.execute("SELECT title FROM chats WHERE id = ?", (chat_id,)).fetchone()
    if chat is None or chat["title"] != "Telegram":
        return
    import telegram_link
    from automation import send_telegram

    tg_user = telegram_link.telegram_user_for(account_id)
    if not tg_user:
        return
    send_telegram(tg_user, f"🖥 Вы (сайт): {user_text}")
    if agent_response:
        send_telegram(tg_user, f"🤖 Ответ: {agent_response}")


def telegram_thread_add(conn, account_id, text, response, success, agent=None):
    """Записывает сообщение в чат «Telegram» аккаунта (создаёт чат при необходимости)."""
    now = time.time()
    row = conn.execute(
        "SELECT id FROM chats WHERE user_id = ? AND title = ? ORDER BY updated_at DESC LIMIT 1",
        (account_id, "Telegram"),
    ).fetchone()
    if row:
        chat_id = row["id"]
    else:
        chat_id = uuid.uuid4().hex
        conn.execute(
            "INSERT INTO chats (id, user_id, title, agent, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (chat_id, account_id, "Telegram", None, now, now),
        )
    conn.execute(
        "INSERT INTO tasks (id, user_id, text, agent, chat_id, status, success, response, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (uuid.uuid4().hex, account_id, text, agent, chat_id,
         "готово" if success else "ошибка", int(success), response, now, now),
    )
    conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
    return chat_id


def create_tasks_router(coordinator):
    router = APIRouter(prefix="/api/tasks", tags=["tasks"])

    @router.get("")
    async def list_tasks(limit: int = 200, chat_id: Optional[str] = None,
                         user_id: str = Depends(current_user_id)):
        with closing(_connect()) as conn:
            if chat_id:
                rows = conn.execute(
                    "SELECT * FROM tasks WHERE user_id = ? AND chat_id = ? ORDER BY created_at ASC LIMIT 500",
                    (user_id, chat_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM tasks WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
                    (user_id, max(1, min(limit, 500))),
                ).fetchall()
        return {"tasks": [_to_dict(r) for r in rows]}

    @router.get("/chats")
    async def list_chats(user_id: str = Depends(current_user_id)):
        with closing(_connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM chats WHERE user_id = ? ORDER BY updated_at DESC", (user_id,)
            ).fetchall()
        return {"chats": [dict(r) for r in rows]}

    @router.post("/chats", status_code=201)
    async def create_chat(body: ChatCreate, user_id: str = Depends(current_user_id)):
        now = time.time()
        chat_id = uuid.uuid4().hex
        with closing(_connect()) as conn:
            conn.execute(
                "INSERT INTO chats (id, user_id, title, agent, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (chat_id, user_id, (body.title or "Новый чат").strip()[:120], body.agent, now, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM chats WHERE id = ?", (chat_id,)).fetchone()
        return dict(row)

    @router.delete("/chats/{chat_id}", status_code=204)
    async def delete_chat(chat_id: str, user_id: str = Depends(current_user_id)):
        with closing(_connect()) as conn:
            conn.execute("DELETE FROM tasks WHERE chat_id = ? AND user_id = ?", (chat_id, user_id))
            conn.execute("DELETE FROM chats WHERE id = ? AND user_id = ?", (chat_id, user_id))
            conn.commit()

    @router.post("", status_code=201)
    async def create_task(body: TaskCreate, user_id: str = Depends(current_user_id)):
        task_id = uuid.uuid4().hex
        now = time.time()
        with closing(_connect()) as conn:
            chat_id = body.chat_id
            agent = body.agent
            if chat_id:
                chat = conn.execute("SELECT * FROM chats WHERE id = ? AND user_id = ?", (chat_id, user_id)).fetchone()
                if chat is None:
                    raise HTTPException(status_code=404, detail="Чат не найден.")
                agent = agent or chat["agent"]
                history_text = _history_prompt(conn, chat_id, body.text)
                if chat["title"] == "Новый чат":
                    conn.execute("UPDATE chats SET title = ? WHERE id = ?", (body.text.strip()[:60], chat_id))
            else:
                chat_id = uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO chats (id, user_id, title, agent, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (chat_id, user_id, body.text.strip()[:60], agent, now, now),
                )
                history_text = body.text
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            conn.execute(
                "INSERT INTO tasks (id, user_id, text, agent, chat_id, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (task_id, user_id, body.text, agent, chat_id, "в работе", now, now),
            )
            conn.commit()

        try:
            result = await run_in_threadpool(
                run_as_user,
                user_id,
                coordinator.process_request,
                history_text,
                user_id=f"web:{user_id}",
                agent_hint=agent,
            )
            success = bool(result.get("success"))
            agent = result.get("agent")
            response = result.get("response") or ""
            trace = result.get("trace") or []
        except Exception:
            logger.exception("Ошибка обработки задачи %s", task_id)
            success, agent, response, trace = False, None, "Не удалось обработать задачу.", []

        with closing(_connect()) as conn:
            conn.execute(
                "UPDATE tasks SET agent = ?, status = ?, success = ?, response = ?, "
                "trace = ?, updated_at = ? WHERE id = ?",
                (agent, "готово" if success else "ошибка", int(success), response,
                 json.dumps(trace, ensure_ascii=False, default=str), time.time(), task_id),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=500, detail="Задача не сохранилась.")
        _mirror_to_telegram(user_id, row["chat_id"], body.text, response)
        return _to_dict(row)

    @router.delete("/{task_id}", status_code=204)
    async def delete_task(task_id: str, user_id: str = Depends(current_user_id)):
        with closing(_connect()) as conn:
            conn.execute("DELETE FROM tasks WHERE id = ? AND user_id = ?", (task_id, user_id))
            conn.commit()

    return router
