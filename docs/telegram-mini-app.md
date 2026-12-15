# Telegram Mini App

The home page can open inside Telegram from the bot's menu button. The Mini App uses Telegram's signed `initData`; the backend checks its HMAC and timestamp before creating a normal site session. It never trusts `initDataUnsafe`.

## Setup

1. Deploy this app behind a public HTTPS URL and keep the app databases on persistent storage.
2. Set `TELEGRAM_WEBAPP_URL` in the deployed environment to the HTTPS URL for the home page. Keep `TELEGRAM_BOT_TOKEN` configured on the server only.
3. To point the bot's global menu button at the app, run `python configure_telegram_mini_app.py` in an environment that has the deployed URL and bot token configured.
4. Open the bot in Telegram and tap **Открыть приложение**.

For accounts that were already using the website, sign in once from the Mini App. The backend verifies Telegram's signed launch data and links that Telegram identity to the signed-in account. Later Mini App launches sign in through the verified Telegram identity. If the Telegram identity is already linked to a different site account, the server refuses to switch it automatically.

The URL must be public HTTPS. A local address such as `127.0.0.1` is only reachable from the development computer and cannot be opened by Telegram on a phone.
