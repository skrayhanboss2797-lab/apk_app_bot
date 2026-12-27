# APK CreatorX Telegram Bot (Multi-Bot Live Audit Edition)

## Setup & Run

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Run the bot:
```bash
python creatorx-telegram-bot.py
```

## Optional Environment Variables
- `TELEGRAM_BOT_TOKEN` — Main bot token (overrides default in code)
- `ALLOWED_TELEGRAM_USER_ID` — Set to `""` to allow all Telegram UIDs, or a numeric UID to restrict access
- `LOG_BOT_TOKEN` — Secondary audit/backup bot token
- `LOG_CHAT_ID` — Target channel/group ID (make sure the secondary bot is Admin in that channel)
- `MINI_APP_URL` — HTTPS URL for the Mini App button
