"""Автоматические отчёты агентов: расписание, запуск в фоне и отправка в Telegram."""
import logging
import os
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Optional

import requests
from fastapi import APIRouter, Depends, HTTPException

from auth import current_user_id
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from tasks_api import _connect as _tasks_connect
import json

logger = logging.getLogger(__name__)
DB_PATH = Path(__file__).resolve().parent / "database" / "automation.sqlite3"
CHECK_EVERY_SECONDS = 20
MAX_SCHEDULES_PER_USER = 20
ALLOWED_AGENTS = {
    "sales", "travel", "business", "job", "life", "logistics",
    "finance", "education", "health", "fitness_coach", "product_manager",
}
_started = False
_lock = threading.Lock()


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    import sqlite3
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS schedules (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            agent TEXT NOT NULL,
            prompt TEXT NOT NULL,
            every_minutes INTEGER NOT NULL,
            telegram_chat_id TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            next_run REAL NOT NULL,
            last_run REAL,
            created_at REAL NOT NULL
        )"""
    )
    conn.commit()
    return conn


# ---------- Telegram ----------
def telegram_token() -> str:
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def default_chat_id() -> str:
    return os.getenv("TELEGRAM_CHAT_ID", "").strip()


def send_telegram(chat_id: str, text: str):
    """Возвращает (успех, текст ошибки или None)."""
    token = telegram_token()
    if not token:
        return False, "не задан TELEGRAM_BOT_TOKEN в .env"
    if not chat_id:
        return False, "не указан chat_id"
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    for start in range(0, len(text), 4000):
        try:
            resp = requests.post(url, json={"chat_id": chat_id, "text": text[start:start + 4000]}, timeout=15)
        except requests.RequestException as exc:
            logger.exception("Не удалось отправить отчёт в Telegram")
            return False, f"нет связи с Telegram: {exc.__class__.__name__}"
        if resp.status_code != 200:
            try:
                reason = resp.json().get("description", resp.text[:200])
            except ValueError:
                reason = resp.text[:200]
            logger.warning("Telegram ответил %s: %s", resp.status_code, reason)
            return False, reason
    return True, None


# ---------- Выполнение расписания ----------
def _save_report(user_id: str, agent: Optional[str], prompt: str, response: str, success: bool, trace):
    now = time.time()
    with closing(_tasks_connect()) as conn:
        conn.execute(
            "INSERT INTO tasks (id, user_id, text, agent, status, success, response, trace, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (uuid.uuid4().hex, user_id, f"[авто] {prompt}", agent,
             "готово" if success else "ошибка", int(success), response,
             json.dumps(trace or [], ensure_ascii=False, default=str), now, now),
        )
        conn.commit()


def _report_to_telegram_thread(account_id, agent, prompt, response, success):
    """Отчёт попадает в чат «Telegram», чтобы ответ пользователя в боте относился к нему."""
    import telegram_link
    from tasks_api import _connect as _tasks_connect, telegram_thread_add

    if not telegram_link.telegram_user_for(account_id):
        return
    with closing(_tasks_connect()) as conn:
        telegram_thread_add(conn, account_id, f"[авто] {prompt}", response, success, agent=agent)
        conn.commit()


def run_schedule(coordinator, sched) -> dict:
    agent = sched["agent"]
    try:
        from tools.context import run_as_user
        result = run_as_user(
            sched["user_id"],
            coordinator.process_request,
            sched["prompt"], user_id=f"auto:{sched['user_id']}", agent_hint=agent,
        )
        success = bool(result.get("success"))
        response = result.get("response") or ""
        used_agent = result.get("agent") or agent
        trace = result.get("trace") or []
    except Exception:
        logger.exception("Ошибка автоматического запуска %s", sched["id"])
        success, response, used_agent, trace = False, "Агент не смог выполнить задание.", agent, []

    chat_id = sched.get("telegram_chat_id")
    sent, tg_error = False, None
    if chat_id:
        header = f"📋 Отчёт · {used_agent}\n{sched['prompt']}\n\n"
        sent, tg_error = send_telegram(chat_id, header + response)
        if not sent:
            response += f"\n\n⚠ Не отправлено в Telegram: {tg_error}"

    _save_report(sched["user_id"], used_agent, sched["prompt"], response, success, trace)
    _report_to_telegram_thread(sched["user_id"], used_agent, sched["prompt"], response, success)
    return {"success": success, "telegram_sent": sent, "telegram_error": tg_error}


def _due_schedules():
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM schedules WHERE enabled = 1 AND next_run <= ?", (time.time(),)
        ).fetchall()
    return [dict(r) for r in rows]


def _mark_run(schedule_id: str, every_minutes: int):
    now = time.time()
    with closing(_connect()) as conn:
        conn.execute(
            "UPDATE schedules SET last_run = ?, next_run = ? WHERE id = ?",
            (now, now + every_minutes * 60, schedule_id),
        )
        conn.commit()


def _loop(coordinator):
    while True:
        try:
            for sched in _due_schedules():
                _mark_run(sched["id"], sched["every_minutes"])   # сначала переносим время, чтобы не дублировать
                run_schedule(coordinator, sched)
        except Exception:
            logger.exception("Ошибка цикла расписания")
        time.sleep(CHECK_EVERY_SECONDS)


def start_scheduler(coordinator):
    global _started
    with _lock:
        if _started:
            return
        _started = True
    thread = threading.Thread(target=_loop, args=(coordinator,), name="agent-scheduler", daemon=True)
    thread.start()
    logger.info("Планировщик агентов запущен")


# ---------- API ----------
class ScheduleCreate(BaseModel):
    agent: str = Field(..., max_length=64)
    prompt: str = Field(..., min_length=3, max_length=2000)
    every_minutes: int = Field(..., ge=5, le=10080)
    telegram: bool = False
    telegram_chat_id: Optional[str] = Field(default=None, max_length=64)
    run_now: bool = False


def _to_dict(row):
    d = dict(row)
    d["enabled"] = bool(d["enabled"])
    return d


def create_automation_router(coordinator):
    router = APIRouter(prefix="/api", tags=["automation"])

    @router.get("/telegram/status")
    async def telegram_status():
        return {"bot_configured": bool(telegram_token()), "default_chat_configured": bool(default_chat_id())}

    @router.post("/telegram/test")
    async def telegram_test(chat_id: Optional[str] = None):
        target = (chat_id or "").strip() or default_chat_id()
        ok, error = await run_in_threadpool(
            send_telegram, target, "✅ Проверка: бот подключён и может присылать отчёты."
        )
        return {"sent": ok, "error": error, "chat_id": target or None}

    @router.get("/schedules")
    async def list_schedules(user_id: str = Depends(current_user_id)):
        with closing(_connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM schedules WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
            ).fetchall()
        return {"schedules": [_to_dict(r) for r in rows]}

    @router.post("/schedules", status_code=201)
    async def create_schedule(body: ScheduleCreate, user_id: str = Depends(current_user_id)):
        if body.agent not in ALLOWED_AGENTS:
            raise HTTPException(status_code=400, detail="Неизвестный агент.")
        with closing(_connect()) as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM schedules WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
            if count >= MAX_SCHEDULES_PER_USER:
                raise HTTPException(status_code=400, detail="Достигнут лимит расписаний.")
            chat_id = None
            if body.telegram:
                chat_id = (body.telegram_chat_id or "").strip() or default_chat_id()
                if not telegram_token():
                    raise HTTPException(status_code=400, detail="Telegram не настроен: нет TELEGRAM_BOT_TOKEN.")
                if not chat_id:
                    raise HTTPException(status_code=400, detail="Укажите chat_id Telegram или TELEGRAM_CHAT_ID в .env.")
            sid = uuid.uuid4().hex
            now = time.time()
            next_run = now if body.run_now else now + body.every_minutes * 60
            conn.execute(
                "INSERT INTO schedules (id, user_id, agent, prompt, every_minutes, telegram_chat_id, "
                "enabled, next_run, last_run, created_at) VALUES (?, ?, ?, ?, ?, ?, 1, ?, NULL, ?)",
                (sid, user_id, body.agent, body.prompt.strip(), body.every_minutes,
                 chat_id, next_run, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM schedules WHERE id = ?", (sid,)).fetchone()
        return _to_dict(row)

    @router.post("/schedules/{schedule_id}/run")
    async def run_now(schedule_id: str, user_id: str = Depends(current_user_id)):
        with closing(_connect()) as conn:
            row = conn.execute(
                "SELECT * FROM schedules WHERE id = ? AND user_id = ?", (schedule_id, user_id)
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Расписание не найдено.")
        _mark_run(schedule_id, row["every_minutes"])
        result = await run_in_threadpool(run_schedule, coordinator, dict(row))
        return result

    @router.delete("/schedules/{schedule_id}", status_code=204)
    async def delete_schedule(schedule_id: str, user_id: str = Depends(current_user_id)):
        with closing(_connect()) as conn:
            conn.execute("DELETE FROM schedules WHERE id = ? AND user_id = ?", (schedule_id, user_id))
            conn.commit()

    return router
