# APK CreatorX Telegram Bot (Public Edition + Unique UID)

## Features
- **Public Mode:** Anyone in private chat can use the bot (no `"This bot is not available in this chat."` block).
- **Unique Bot UID:** Every user automatically receives a persistent unique UID (`UID-1001`, `UID-1002`, ...) saved in `users_db.json`.
- **Live Audit Forwarding:** New user alerts, live user info, Bot UID, source file/icon, and generated APKs are forwarded to the configured secondary bot/channel.

## Run
```bash
pip install -r requirements.txt
python creatorx-telegram-bot.py
```

## Optional Environment Variables
- `TELEGRAM_BOT_TOKEN` — Main bot token
- `ALLOWED_TELEGRAM_USER_ID` — Leave empty (`""`) for public mode, or set a numeric Telegram ID to restrict
- `LOG_BOT_TOKEN` — Secondary audit bot token
- `LOG_CHAT_ID` — Target channel/group ID (secondary bot must be Admin)
- `MINI_APP_URL` — HTTPS URL for the Mini App button
