import asyncio
import logging
import os
import time
import uuid
from contextlib import closing

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

import telegram_link
import tasks_api
from tools.context import run_as_user

logger = logging.getLogger(__name__)
TG_CHAT_TITLE = "Telegram"


class TelegramBot:

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.token = os.getenv("TELEGRAM_BOT_TOKEN")

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "Привет! Чтобы я отвечал вам и сохранял переписку в ваш аккаунт, "
            "получите код на сайте в центре управления и отправьте сюда: /link КОД"
        )

    async def link(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        code = " ".join(context.args) if context.args else ""
        if not code:
            await update.message.reply_text("Отправьте: /link КОД (код берётся на сайте).")
            return
        account = telegram_link.consume_code(code, str(update.effective_user.id))
        if not account:
            await update.message.reply_text("Код не подошёл или истёк. Получите новый на сайте.")
            return
        await update.message.reply_text(
            "Готово: аккаунт привязан. Ваши сообщения здесь будут в чате «Telegram» на сайте."
        )

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not update.message or not update.message.text:
            return
        account = telegram_link.account_for(update.effective_user.id)
        if not account:
            await update.message.reply_text(
                "Сначала привяжите аккаунт: получите код на сайте и отправьте /link КОД"
            )
            return
        text = update.message.text.strip()
        chat_id, task_id = await asyncio.to_thread(self._save_pending, account, text)
        try:
            result = await asyncio.to_thread(
                run_as_user, account, self.coordinator.process_request,
                self._history, user_id=f"web:{account}",
            )
            if isinstance(result, dict):
                reply = str(result.get("response", ""))
                success = bool(result.get("success", True))
            else:
                reply, success = str(result), True
        except Exception:
            logger.exception("Ошибка обработки сообщения из Telegram")
            reply, success = "Не удалось обработать сообщение.", False

        await asyncio.to_thread(self._save_result, task_id, chat_id, reply, success)
        for start in range(0, len(reply) or 1, 4096):
            await update.message.reply_text(reply[start:start + 4096] or "—")

    def _save_pending(self, account, text):
        now = time.time()
        with closing(tasks_api._connect()) as conn:
            row = conn.execute(
                "SELECT id FROM chats WHERE user_id = ? AND title = ? ORDER BY updated_at DESC LIMIT 1",
                (account, TG_CHAT_TITLE),
            ).fetchone()
            if row:
                chat_id = row["id"]
            else:
                chat_id = uuid.uuid4().hex
                conn.execute(
                    "INSERT INTO chats (id, user_id, title, agent, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (chat_id, account, TG_CHAT_TITLE, None, now, now),
                )
            self._history = tasks_api._history_prompt(conn, chat_id, text)
            task_id = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO tasks (id, user_id, text, agent, chat_id, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (task_id, account, text, None, chat_id, "в работе", now, now),
            )
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            conn.commit()
        return chat_id, task_id

    def _save_result(self, task_id, chat_id, reply, success):
        now = time.time()
        with closing(tasks_api._connect()) as conn:
            conn.execute(
                "UPDATE tasks SET response = ?, status = ?, success = ?, updated_at = ? WHERE id = ?",
                (reply, "готово" if success else "ошибка", int(success), now, task_id),
            )
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            conn.commit()

    def run(self):
        if not self.token:
            raise ValueError("TELEGRAM_BOT_TOKEN не найден")
        app = Application.builder().token(self.token).build()
        app.add_handler(CommandHandler("start", self.start))
        app.add_handler(CommandHandler("link", self.link))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message))
        print("Telegram bot is running...")
        app.run_polling()
