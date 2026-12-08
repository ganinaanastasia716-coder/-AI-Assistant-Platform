
import os
from pathlib import Path

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class TelegramBot:

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.token = os.getenv("TELEGRAM_BOT_TOKEN")

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "Привет! Я AI Platform.\n"
            "Напиши, чем могу помочь."
        )

    async def handle_message(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE
    ):
        if not update.message or not update.message.text:
            return

        user_id = str(update.effective_user.id if update.effective_user else "telegram")
        result = self.coordinator.process_request(
            update.message.text,
            user_id=user_id,
        )
        text = str(result.get("response", "")) if isinstance(result, dict) else str(result)

        for start in range(0, len(text) or 1, 4096):
            await update.message.reply_text(text[start:start + 4096])

    def run(self):
        if not self.token:
            raise ValueError("TELEGRAM_BOT_TOKEN не найден")

        app = Application.builder().token(self.token).build()

        app.add_handler(CommandHandler("start", self.start))

        app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_message)
        )

        print("Telegram bot is running...")

        app.run_polling()
