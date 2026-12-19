"""Set the bot's global Telegram menu button to open this Mini App."""
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from dotenv import load_dotenv


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def main() -> int:
    token = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    app_url = (os.getenv("TELEGRAM_WEBAPP_URL") or "").strip()
    if not token:
        print("В .env не задан TELEGRAM_BOT_TOKEN.", file=sys.stderr)
        return 1
    parsed = urlparse(app_url)
    if parsed.scheme != "https" or not parsed.netloc:
        print("Задайте TELEGRAM_WEBAPP_URL как публичный HTTPS-адрес Mini App.", file=sys.stderr)
        return 1

    payload = {
        "menu_button": {
            "type": "web_app",
            "text": "Открыть приложение",
            "web_app": {"url": app_url},
        }
    }
    request = Request(
        f"https://api.telegram.org/bot{token}/setChatMenuButton",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError) as exc:
        print(f"Не удалось настроить кнопку Telegram: {exc.__class__.__name__}.", file=sys.stderr)
        return 1
    except (UnicodeDecodeError, json.JSONDecodeError):
        print("Telegram вернул неожиданный ответ при настройке кнопки.", file=sys.stderr)
        return 1

    if not result.get("ok"):
        print("Telegram не принял настройки кнопки Mini App.", file=sys.stderr)
        return 1
    print(f"Кнопка бота настроена: {app_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
