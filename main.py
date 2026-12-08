import argparse
import logging
from pathlib import Path

from dotenv import load_dotenv

from coordinator import Coordinator


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


def run_cli() -> None:
    coordinator = Coordinator()

    print("\n================================")
    print("   AI ASSISTANT PLATFORM")
    print("================================")
    print("Платформа запущена.")
    print("Введите запрос или exit для выхода.\n")

    while True:
        request = input("Вы: ").strip()
        if request.lower() in ("exit", "quit", "выход"):
            print("Завершение работы платформы.")
            break
        if not request:
            continue

        response = coordinator.process_request(request, user_id="cli")
        print("\nAI:", response["response"], "\n")


def run_telegram() -> None:
    from integrations.telegram import TelegramBot

    bot = TelegramBot(Coordinator())
    bot.run()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Assistant Platform")
    parser.add_argument(
        "--telegram",
        action="store_true",
        help="Запустить Telegram polling вместо консольного режима",
    )
    args = parser.parse_args()

    try:
        if args.telegram:
            run_telegram()
        else:
            run_cli()
    except KeyboardInterrupt:
        logger.info("Работа платформы остановлена пользователем.")
    except Exception:
        logger.exception("Ошибка запуска платформы")


if __name__ == "__main__":
    main()
