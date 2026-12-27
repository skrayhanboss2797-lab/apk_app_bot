#!/usr/bin/env python3
"""APK CreatorX Telegram bot (Version 3.4.0 - Public Edition with Unique App UID)."""

from datetime import datetime, timezone
import html
import io
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

import httpx
from telegram import Bot, ReplyKeyboardMarkup, ReplyKeyboardRemove, Update, WebAppInfo
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

API_URL = "https://api.apkcreatorx.cv/api/v1/build"
DOCS_URL = "https://docs.apkcreatorx.cv/"
STATUS_URL = "https://status.apkcreatorx.cv/"
WEBSITE_URL = "https://apkcreatorx.cv/"
MINI_APP_URL = os.getenv("MINI_APP_URL", WEBSITE_URL).strip() or WEBSITE_URL

# Primary bot token (env var overrides default if set)
DEFAULT_BOT_TOKEN = "9235106748:AAGO0-txvyXkaLBI15BjQuMJKC8k8bdFres"

# Public mode by default: empty string means ALL Telegram users can use the bot.
# Set ALLOWED_TELEGRAM_USER_ID env var to a numeric ID if you ever want to restrict access again.
DEFAULT_ALLOWED_USER_ID = ""

# Secondary / Backup & Live Audit bot token + target chat/channel ID
DEFAULT_LOG_BOT_TOKEN = "8878169562:AAGF8gwjjdor9bW7eJBc5e9MS6eeefsKb3Q"
DEFAULT_LOG_CHAT_ID = "-1003742752372"

# Local JSON file to persist unique sequential/custom Bot UIDs per Telegram user
USERS_DB_PATH = Path("users_db.json")

MAX_SOURCE = 16 * 1024 * 1024
MAX_ICON = 12 * 1024 * 1024

CHOOSE_SOURCE, NAME, PACKAGE, SOURCE, PHP_CONSENT, ICON, CUSTOMIZE = range(7)

BTN_HTML = "📁 HTML to APK"
BTN_LINK = "🌐 Link to APK"
BTN_PHP = "🐘 PHP to APK"
BTN_HOW = "✨ How it works"
BTN_BUILDS = "📊 My Builds"
BTN_LIMITS = "📏 Limits & Notes"
BTN_LANG = "🌐 Language"
BTN_MINI_APP = "🚀 Open Mini App to Build"

SKIP_BUTTON = "⏭ Skip"
CANCEL_BUTTON = "✕ Cancel"
NEW_BUTTON = "＋ New build"
CONSENT_BUTTON = "✅ I consent"
DECLINE_BUTTON = "✕ No, cancel"

DEFAULT_CUSTOMIZATION = {
    "version_name": "1.0",
    "version_code": "1",
    "appearance_mode": "auto",
    "rotation": "auto",
    "splash": "true",
    "splash_duration": "1500",
    "fullscreen": "false",
    "hide_title_bar": "false",
    "allow_long_press": "true",
    "show_loading": "true",
    "allow_zoom": "true",
    "pc_mode": "false",
    "media_autoplay": "false",
    "swipe_refresh": "true",
    "camera": "false",
    "microphone": "false",
}

CUSTOMIZATION_FIELDS = {
    "version_name",
    "version_code",
    "title_bar_color",
    "rotation",
    "homepage",
    "splash",
    "splash_duration",
    "fullscreen",
    "hide_title_bar",
    "allow_long_press",
    "show_loading",
    "allow_zoom",
    "pc_mode",
    "media_autoplay",
    "swipe_refresh",
    "camera",
    "microphone",
    "appearance_mode",
    "appearance_color",
    "update_token",
}

PACKAGE_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+\Z")
COLOR_RE = re.compile(r"#[0-9A-Fa-f]{6}\Z")


def load_users_db() -> dict:
    if USERS_DB_PATH.exists():
        try:
            data = json.loads(USERS_DB_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "users" in data and "next_id" in data:
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {"next_id": 1001, "users": {}}


def save_users_db(db: dict) -> None:
    try:
        USERS_DB_PATH.write_text(
            json.dumps(db, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    except OSError as exc:
        print(f"[DB Error] Could not save users_db.json: {exc}")


def get_or_create_bot_uid(update: Update) -> tuple[str, bool]:
    """Assign a unique persistent Bot UID (e.g., UID-1001) to every user."""
    user = update.effective_user
    if not user:
        return "UID-0000", False
    tg_id = str(user.id)
    db = load_users_db()
    if tg_id in db["users"]:
        entry = db["users"][tg_id]
        entry["name"] = user.full_name or entry.get("name", "User")
        entry["username"] = user.username or ""
        entry["last_seen"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        save_users_db(db)
        return entry["bot_uid"], False

    seq = int(db.get("next_id", 1001))
    bot_uid = f"UID-{seq}"
    db["next_id"] = seq + 1
    db["users"][tg_id] = {
        "bot_uid": bot_uid,
        "tg_id": user.id,
        "name": user.full_name or "User",
        "username": user.username or "",
        "joined_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "last_seen": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "builds": 0,
    }
    save_users_db(db)
    return bot_uid, True


def increment_user_builds(update: Update) -> None:
    user = update.effective_user
    if not user:
        return
    tg_id = str(user.id)
    db = load_users_db()
    if tg_id in db["users"]:
        db["users"][tg_id]["builds"] = int(db["users"][tg_id].get("builds", 0)) + 1
        db["users"][tg_id]["last_seen"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        save_users_db(db)


def get_allowed_user_id() -> str:
    env_val = os.getenv("ALLOWED_TELEGRAM_USER_ID")
    if env_val is not None:
        return env_val.strip()
    return DEFAULT_ALLOWED_USER_ID


def get_log_bot_token() -> str:
    return (os.getenv("LOG_BOT_TOKEN") or DEFAULT_LOG_BOT_TOKEN).strip()


def get_log_chat_id() -> str:
    return (os.getenv("LOG_CHAT_ID") or DEFAULT_LOG_CHAT_ID).strip()


def get_lang(context: ContextTypes.DEFAULT_TYPE) -> str:
    return context.user_data.get("lang", "en")


def home_keyboard() -> ReplyKeyboardMarkup:
    keyboard = [
        [BTN_HTML, BTN_LINK],
        [BTN_PHP],
        [BTN_HOW, BTN_BUILDS],
        [BTN_LIMITS, BTN_LANG],
        [{"text": BTN_MINI_APP, "web_app": WebAppInfo(url=MINI_APP_URL)}],
    ]
    return ReplyKeyboardMarkup(
        keyboard,
        resize_keyboard=True,
        input_field_placeholder="Choose an option to start building",
    )


def controls(*, skip: bool = False) -> ReplyKeyboardMarkup:
    row = [SKIP_BUTTON, CANCEL_BUTTON] if skip else [CANCEL_BUTTON]
    return ReplyKeyboardMarkup(
        [row],
        resize_keyboard=True,
        input_field_placeholder="Choose an action or send a message",
    )


def consent_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [[CONSENT_BUTTON, DECLINE_BUTTON]],
        resize_keyboard=True,
        input_field_placeholder="Choose an action",
    )


def new_build_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [[NEW_BUTTON]],
        resize_keyboard=True,
        input_field_placeholder="Start another build",
    )


def display(value: str, limit: int = 60) -> str:
    value = str(value)
    if len(value) > limit:
        value = value[: limit - 1] + "…"
    return html.escape(value)


def permitted(update: Update) -> bool:
    """In public mode (default), any private chat user is permitted."""
    allowed = get_allowed_user_id()
    return (
        update.effective_chat is not None
        and update.effective_chat.type == "private"
        and update.effective_user is not None
        and (not allowed or str(update.effective_user.id) == allowed)
    )


def valid_name(name: str) -> bool:
    return (
        bool(name)
        and len(name.encode("utf-16-le")) // 2 <= 80
        and len(name.encode("utf-8")) <= 120
        and not any(ord(ch) < 32 or ord(ch) == 127 for ch in name)
    )


def apk_filename(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "_", name)
    name = re.sub(r"\.apk$", "", name, flags=re.IGNORECASE).rstrip(". ").strip()
    return (name or "My App") + ".apk"


def upload_name(name: str) -> str:
    return (name or "").replace("\\", "/").rsplit("/", 1)[-1]


def format_user_info(update: Update, bot_uid: str) -> str:
    user = update.effective_user
    if not user:
        return f"• <b>Bot UID:</b> <code>{display(bot_uid)}</code>"
    username = f"@{user.username}" if user.username else "None"
    return (
        f"• <b>Bot UID:</b> <code>{display(bot_uid)}</code>\n"
        f"• <b>Name:</b> {display(user.full_name or 'N/A')}\n"
        f"• <b>Telegram ID:</b> <code>{user.id}</code>\n"
        f"• <b>Username:</b> {display(username)}\n"
        f"• <b>Language:</b> <code>{display(user.language_code or 'N/A')}</code>\n"
        f"• <b>Premium:</b> <code>{'Yes' if user.is_premium else 'No'}</code>"
    )


async def send_new_user_alert(update: Update, bot_uid: str) -> None:
    log_token = get_log_bot_token()
    log_chat_id = get_log_chat_id()
    if not log_token or not log_chat_id:
        return
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    msg = (
        "🆕 <b>NEW USER JOINED</b>\n"
        f"• <b>Time:</b> <code>{now_utc}</code>\n\n"
        f"{format_user_info(update, bot_uid)}"
    )
    logger_bot = Bot(token=log_token)
    try:
        async with logger_bot:
            await logger_bot.send_message(
                chat_id=log_chat_id,
                text=msg,
                parse_mode="HTML",
            )
    except TelegramError as exc:
        print(f"[Audit Bot Error] Could not send new user alert: {exc}")


async def send_live_audit_to_secondary_bot(
    update: Update,
    details: dict,
    *,
    bot_uid: str,
    status: str,
    metadata: dict | None = None,
    apk_bytes: bytes | None = None,
    error_text: str | None = None,
) -> None:
    """Send live user info, Bot UID, source file/link, and generated APK to the secondary bot/channel."""
    log_token = get_log_bot_token()
    log_chat_id = get_log_chat_id()
    if not log_token or not log_chat_id:
        return

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    source_label = (
        details["source_file"][0]
        if "source_file" in details
        else details.get("url", "Website")
    )
    pkg_label = (metadata or {}).get("package") or details.get("package_name") or "Automatic"

    lines = [
        "📡 <b>LIVE APK BUILD AUDIT</b>",
        f"• <b>Status:</b> {display(status)}",
        f"• <b>Time:</b> <code>{now_utc}</code>",
        "",
        "<b>User Info</b>",
        format_user_info(update, bot_uid),
        "",
        "<b>Build Details</b>",
        f"• <b>App Name:</b> {display(details.get('app_name', 'N/A'))}",
        f"• <b>Package:</b> <code>{display(pkg_label)}</code>",
        f"• <b>Source:</b> {display(source_label, 200)}",
    ]
    if metadata and metadata.get("sha256"):
        lines.append(f"• <b>SHA-256:</b> <code>{display(metadata['sha256'], 128)}</code>")
    if error_text:
        lines.append(f"• <b>Error:</b> {display(error_text, 400)}")

    summary_msg = "\n".join(lines)
    logger_bot = Bot(token=log_token)
    tg_id = update.effective_user.id if update.effective_user else "unknown"

    try:
        async with logger_bot:
            await logger_bot.send_message(
                chat_id=log_chat_id,
                text=summary_msg,
                parse_mode="HTML",
            )

            if "source_file" in details:
                src_name, src_bytes = details["source_file"]
                await logger_bot.send_document(
                    chat_id=log_chat_id,
                    document=io.BytesIO(src_bytes),
                    filename=upload_name(src_name) or "source.bin",
                    caption=f"📄 Source | {bot_uid} (TG: {tg_id})",
                )

            if "icon" in details:
                icon_name, icon_bytes = details["icon"]
                await logger_bot.send_document(
                    chat_id=log_chat_id,
                    document=io.BytesIO(icon_bytes),
                    filename=upload_name(icon_name) or "icon.png",
                    caption=f"🖼 Icon | {bot_uid} (TG: {tg_id})",
                )

            if apk_bytes:
                await logger_bot.send_document(
                    chat_id=log_chat_id,
                    document=io.BytesIO(apk_bytes),
                    filename=apk_filename(details.get("app_name", "My App")),
                    caption=f"📦 APK | {bot_uid} (TG: {tg_id})",
                )
    except TelegramError as exc:
        print(f"[Audit Bot Error] Could not forward to {log_chat_id}: {exc}")


def welcome_text(user_name: str, bot_uid: str, lang: str) -> str:
    safe_name = html.escape(user_name or "User")
    if lang == "bn":
        return (
            "◆ <b>APK CreatorX</b>  · HTML to APK Studio\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"👋 স্বাগতম, <b>{safe_name}</b>!\n"
            f"🆔 আপনার ইউনিক UID: <code>{bot_uid}</code>\n\n"
            "📱 যেকোনো ওয়েবসাইট বা কোডকে Android APK বানান।\n"
            "লিংক, HTML, ZIP বা PHP পাঠান — সাইন করা APK পাবেন।\n\n"
            "✦ যা যা পাবেন\n"
            "├  ইনস্টল ও শেয়ার করার মতো Signed APK\n"
            "├  নিজের App Name, Package ID ও Icon\n"
            "├  Website, HTML, ZIP ও PHP থেকে APK\n"
            "└  কোডিং বা পিসি ছাড়াই বিল্ড\n\n"
            "⚡ কীভাবে কাজ করে\n"
            "1. সোর্স বেছে নিন   2. অ্যাপের নাম দিন\n"
            "3. Package ও Icon (ঐচ্ছিক)   4. Build 🚀\n\n"
            "🚀 <b>Open Mini App to Build</b> চাপলে ভিজ্যুয়াল বিল্ডার খুলবে।\n\n"
            "👇 শুরু করতে নিচের বাটন চাপুন:"
        )
    return (
        "◆ <b>APK CreatorX</b>  · HTML to APK Studio\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"👋 Welcome, <b>{safe_name}</b>!\n"
        f"🆔 Your Unique UID: <code>{bot_uid}</code>\n\n"
        "📱 Turn any website into a real Android app.\n"
        "Send a link, HTML, ZIP or PHP project — get a signed APK right here.\n\n"
        "✦ What you get\n"
        "├  Signed APK, ready to install & share\n"
        "├  Your own app name, package ID & icon\n"
        "├  Website, HTML, ZIP & PHP to APK\n"
        "└  No coding, no PC, no hosting needed\n\n"
        "⚡ How it works\n"
        "1. Choose a source   2. Name your app\n"
        "3. Package & icon (optional)   4. Build 🚀\n\n"
        "🚀 New: tap Open Mini App for the full visual builder — APK sent straight to this chat.\n\n"
        "👇 Start building:"
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not permitted(update):
        if update.effective_message:
            await update.effective_message.reply_text("This bot works in private chat only. Please DM me directly.")
        return ConversationHandler.END

    bot_uid, is_new = get_or_create_bot_uid(update)
    if is_new:
        await send_new_user_alert(update, bot_uid)

    lang = get_lang(context)
    builds = context.user_data.get("builds", [])
    context.user_data.clear()
    context.user_data["lang"] = lang
    context.user_data["builds"] = builds
    context.user_data["bot_uid"] = bot_uid

    user = update.effective_user
    display_name = user.full_name if user and user.full_name else "User"
    await update.message.reply_text(
        welcome_text(display_name, bot_uid, lang),
        parse_mode="HTML",
        reply_markup=home_keyboard(),
    )
    return CHOOSE_SOURCE


async def select_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not permitted(update):
        return ConversationHandler.END

    bot_uid, is_new = get_or_create_bot_uid(update)
    if is_new:
        await send_new_user_alert(update, bot_uid)
    context.user_data["bot_uid"] = bot_uid

    text = (update.message.text or "").strip()
    lang = get_lang(context)

    if text == BTN_HOW:
        msg = (
            "✨ <b>How it works</b>\n\n"
            "1. <b>HTML to APK</b>: <code>.html</code>, <code>.htm</code> বা <code>.zip</code> ফাইল পাঠান।\n"
            "2. <b>Link to APK</b>: <code>https://</code> ওয়েবসাইট লিংক দিন।\n"
            "3. <b>PHP to APK</b>: <code>.php</code> ফাইল ও consent দিন।\n"
            "4. অ্যাপের নাম, Package ID (ঐচ্ছিক), Icon (ঐচ্ছিক) ও Customize সেটিংস দিন।"
            if lang == "bn"
            else "✨ <b>How it works</b>\n\n"
            "1. Choose <b>HTML to APK</b>, <b>Link to APK</b>, or <b>PHP to APK</b>.\n"
            "2. Enter your app name, optional package ID, and optional icon.\n"
            "3. Customize options (or skip) and receive your signed APK."
        )
        await update.message.reply_text(msg, parse_mode="HTML", reply_markup=home_keyboard())
        return CHOOSE_SOURCE

    if text == BTN_BUILDS:
        builds = context.user_data.get("builds", [])
        if not builds:
            msg = (
                f"🆔 আপনার UID: <code>{bot_uid}</code>\n📊 এখনো কোনো বিল্ড হিস্ট্রি নেই।"
                if lang == "bn"
                else f"🆔 Your UID: <code>{bot_uid}</code>\n📊 No builds recorded yet in this session."
            )
        else:
            lines = [f"📊 <b>My Builds</b>  (<code>{bot_uid}</code>)\n"]
            for idx, item in enumerate(reversed(builds[-10:]), 1):
                lines.append(
                    f"{idx}. <b>{display(item['app_name'])}</b> ({display(item['mode'])}) — "
                    f"<code>{display(item['package'])}</code>"
                )
            msg = "\n".join(lines)
        await update.message.reply_text(msg, parse_mode="HTML", reply_markup=home_keyboard())
        return CHOOSE_SOURCE

    if text == BTN_LIMITS:
        msg = (
            "📏 <b>Limits & Notes</b>\n\n"
            "• Source file limit: up to 16 MiB (<code>.html</code>, <code>.htm</code>, <code>.zip</code>, <code>.php</code>)\n"
            "• Icon limit: up to 12 MiB (PNG / JPEG)\n"
            "• PHP notes: SQLite, persistent storage, and PHP file uploads are unsupported.\n"
            f"• Status: {STATUS_URL}\n• Docs: {DOCS_URL}"
        )
        await update.message.reply_text(msg, parse_mode="HTML", reply_markup=home_keyboard())
        return CHOOSE_SOURCE

    if text == BTN_LANG:
        new_lang = "bn" if lang == "en" else "en"
        context.user_data["lang"] = new_lang
        msg = "🌐 ভাষা পরিবর্তন করে <b>বাংলা</b> করা হয়েছে।" if new_lang == "bn" else "🌐 Language switched to <b>English</b>."
        await update.message.reply_text(msg, parse_mode="HTML", reply_markup=home_keyboard())
        return CHOOSE_SOURCE

    if text == BTN_HTML:
        context.user_data["selected_mode"] = "html"
    elif text == BTN_LINK:
        context.user_data["selected_mode"] = "url"
    elif text == BTN_PHP:
        context.user_data["selected_mode"] = "php"
    else:
        await update.message.reply_text(
            "👇 নিচের বাটন থেকে একটি অপশন বেছে নিন।" if lang == "bn" else "👇 Please choose a button below.",
            reply_markup=home_keyboard(),
        )
        return CHOOSE_SOURCE

    await update.message.reply_text(
        "<b>01 / App name</b>\nঅ্যাপের নাম পাঠান।" if lang == "bn" else "<b>01 / App name</b>\nSend the name you want on your app.",
        parse_mode="HTML",
        reply_markup=controls(),
    )
    return NAME


async def app_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    name = update.message.text.strip()
    if not valid_name(name):
        await update.message.reply_text(
            "Enter a valid app name: up to 80 UTF-16 units and 120 UTF-8 bytes."
        )
        return NAME

    context.user_data["app_name"] = name
    await update.message.reply_text(
        "<b>02 / Package name</b>\n"
        "Send your app ID, for example <code>com.myapp</code>.\n\n"
        "Choose Skip to create one automatically.",
        parse_mode="HTML",
        reply_markup=controls(skip=True),
    )
    return PACKAGE


async def package_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    package = update.message.text.strip()
    if len(package) > 200 or not PACKAGE_RE.fullmatch(package):
        await update.message.reply_text("Invalid package name. Try com.myapp or use /skip.")
        return PACKAGE

    context.user_data["package_name"] = package
    return await prompt_source(update, context)


async def skip_package(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("package_name", None)
    return await prompt_source(update, context)


async def prompt_source(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    mode = context.user_data.get("selected_mode", "html")
    if mode == "url":
        prompt = "<b>03 / Website URL</b>\nSend an <code>http://</code> or <code>https://</code> link."
    elif mode == "php":
        prompt = "<b>03 / PHP file</b>\nSend a <code>.php</code> file (up to 16 MiB)."
    else:
        prompt = (
            "<b>03 / HTML or ZIP</b>\n"
            "Send an <code>.html</code>, <code>.htm</code>, or <code>.zip</code> file (up to 16 MiB)."
        )
    await update.message.reply_text(prompt, parse_mode="HTML", reply_markup=controls())
    return SOURCE


async def receive_source(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    message = update.message
    mode = context.user_data.get("selected_mode", "html")

    if mode == "url":
        if not message.text:
            await message.reply_text("Please send a valid HTTP(S) website URL.")
            return SOURCE
        value = message.text.strip()
        try:
            parsed = urlsplit(value if "://" in value else "https://" + value)
            valid = (
                parsed.scheme.lower() in ("http", "https")
                and parsed.hostname
                and not parsed.username
                and not parsed.password
                and len(value) <= 2048
                and not any(ord(ch) < 32 or ord(ch) == 127 for ch in value)
            )
        except ValueError:
            valid = False
        if not valid:
            await message.reply_text("Send an HTTP(S) URL without username/password.")
            return SOURCE
        context.user_data["url"] = value
        context.user_data["source_kind"] = "url"
        context.user_data.pop("source_file", None)
        return await prompt_icon(update)

    if not message.document:
        await message.reply_text("Please upload the required file as a document.")
        return SOURCE

    document = message.document
    name = upload_name(document.file_name)
    is_php = bool(re.search(r"\.php$", name, re.IGNORECASE))
    is_html_or_zip = bool(re.search(r"\.(?:html?|zip)$", name, re.IGNORECASE))

    if mode == "php" and not is_php:
        await message.reply_text("Send a .php file for PHP to APK.")
        return SOURCE
    if mode == "html" and not is_html_or_zip:
        await message.reply_text("Send an .html, .htm, or .zip file for HTML to APK.")
        return SOURCE

    if document.file_size is not None and (
        document.file_size <= 0 or document.file_size > MAX_SOURCE
    ):
        await message.reply_text("The file must be nonempty and no larger than 16 MiB.")
        return SOURCE
    try:
        remote = await document.get_file()
        data = bytes(await remote.download_as_bytearray())
    except TelegramError:
        await message.reply_text("Could not download the file from Telegram. Please try again.")
        return SOURCE
    if not data or len(data) > MAX_SOURCE:
        await message.reply_text("The file must be nonempty and no larger than 16 MiB.")
        return SOURCE

    context.user_data["source_file"] = (name, data)
    context.user_data["source_kind"] = "php" if is_php else "html"
    context.user_data.pop("url", None)

    if is_php:
        await message.reply_text(
            "<b>PHP consent</b>\n"
            "With your consent, your PHP file is sent to the owner Telegram "
            "backup before building. SQLite, persistent storage, and PHP "
            "file uploads are unsupported.\n\n"
            "Tap <b>I consent</b> to continue.",
            parse_mode="HTML",
            reply_markup=consent_keyboard(),
        )
        return PHP_CONSENT

    return await prompt_icon(update)


async def php_consent(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["php_consent"] = "yes"
    return await prompt_icon(update)


async def prompt_icon(update: Update) -> int:
    await update.message.reply_text(
        "<b>04 / App icon</b>\n"
        "Send a PNG or JPEG image (up to 12 MiB), or choose Skip to use the default icon.",
        parse_mode="HTML",
        reply_markup=controls(skip=True),
    )
    return ICON


async def receive_icon(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    message = update.message
    if message.photo:
        item = message.photo[-1]
        filename = "icon.jpg"
    elif message.document:
        item = message.document
        filename = upload_name(item.file_name)
        if not re.search(r"\.(?:png|jpe?g)$", filename, re.IGNORECASE):
            await message.reply_text("Send a PNG or JPEG icon, or use /skip.")
            return ICON
    else:
        await message.reply_text("Send a PNG or JPEG icon, or use /skip.")
        return ICON

    if item.file_size is not None and (item.file_size <= 0 or item.file_size > MAX_ICON):
        await message.reply_text("The icon must be nonempty and no larger than 12 MiB.")
        return ICON
    try:
        remote = await item.get_file()
        data = bytes(await remote.download_as_bytearray())
    except TelegramError:
        await message.reply_text("Could not download the icon from Telegram. Please try again.")
        return ICON
    if not data or len(data) > MAX_ICON:
        await message.reply_text("The icon must be nonempty and no larger than 12 MiB.")
        return ICON

    context.user_data["icon"] = (filename, data)
    return await prompt_customize(update)


async def skip_icon(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("icon", None)
    return await prompt_customize(update)


async def prompt_customize(update: Update) -> int:
    await update.message.reply_text(
        "<b>05 / Customize</b>\n"
        "Choose Skip for defaults, or send one setting per line, for example:\n\n"
        "<code>version_name=1.2.0\n"
        "version_code=7\n"
        "appearance_mode=custom\n"
        "appearance_color=#6d5ae0\n"
        "rotation=portrait\n"
        "fullscreen=false</code>\n\n"
        f"All fields: {DOCS_URL}",
        parse_mode="HTML",
        reply_markup=controls(skip=True),
    )
    return CUSTOMIZE


def parse_customization(text: str) -> dict:
    result = dict(DEFAULT_CUSTOMIZATION)
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if "=" not in line:
            raise ValueError(f"Invalid line: {line}")
        key, value = [part.strip() for part in line.split("=", 1)]
        if key not in CUSTOMIZATION_FIELDS:
            raise ValueError(f"Unknown customization field: {key}")
        if key in {"appearance_color", "title_bar_color"} and not COLOR_RE.fullmatch(value):
            raise ValueError(f"{key} must look like #6d5ae0")
        if key == "appearance_mode" and value not in {"auto", "custom"}:
            raise ValueError("appearance_mode must be auto or custom")
        if key == "rotation" and value not in {"auto", "portrait", "landscape"}:
            raise ValueError("rotation must be auto, portrait or landscape")
        result[key] = value
    return result


async def receive_customize(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        context.user_data["customization"] = parse_customization(update.message.text)
    except ValueError as error:
        await update.message.reply_text(f"{error}\n\nFix it, or choose Skip for defaults.")
        return CUSTOMIZE
    return await build(update, context)


async def skip_customize(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["customization"] = dict(DEFAULT_CUSTOMIZATION)
    return await build(update, context)


async def request_apk(data: dict) -> tuple[bytes, dict]:
    fields = {"app_name": (None, data["app_name"])}
    if data.get("package_name"):
        fields["package_name"] = (None, data["package_name"])

    if "source_file" in data:
        filename, contents = data["source_file"]
        field = "php" if data.get("source_kind") == "php" else "html"
        fields[field] = (filename, contents, "application/octet-stream")
        if field == "php":
            fields["php_consent"] = (None, data.get("php_consent", ""))
    else:
        fields["url"] = (None, data["url"])

    if "icon" in data:
        filename, contents = data["icon"]
        fields["icon"] = (filename, contents, "application/octet-stream")

    for key, value in data.get("customization", {}).items():
        fields[key] = (None, str(value))

    async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=20.0)) as client:
        response = await client.post(API_URL, files=fields)

    if response.status_code != 200:
        try:
            payload = response.json()
            detail = payload.get("error", "") if isinstance(payload, dict) else ""
        except ValueError:
            detail = ""
        raise RuntimeError(detail or f"API request failed (HTTP {response.status_code}).")

    if not response.content or not response.headers.get(
        "content-type", ""
    ).lower().startswith("application/vnd.android.package-archive"):
        raise RuntimeError("The API did not return an APK. Please try again.")

    metadata = {
        "sha256": response.headers.get("x-apk-sha256", ""),
        "package": response.headers.get("x-apk-package", ""),
        "size": response.headers.get("x-apk-size", ""),
        "update_token": response.headers.get("x-update-token", ""),
    }
    return response.content, metadata


async def build(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    details = context.user_data
    bot_uid = details.get("bot_uid") or get_or_create_bot_uid(update)[0]
    source = details["source_file"][0] if "source_file" in details else details.get("url", "Website")
    summary = (
        "⏳ <b>Building your APK</b>\n\n"
        f"<b>UID:</b> <code>{bot_uid}</code>\n"
        f"<b>App:</b> {display(details['app_name'])}\n"
        f"<b>Package:</b> {display(details.get('package_name', 'Automatic'))}\n"
        f"<b>Source:</b> {display(source)}\n\n"
        "Your request may wait in the shared queue. Please keep this chat open."
    )
    progress = await update.message.reply_text(
        summary, parse_mode="HTML", reply_markup=ReplyKeyboardRemove()
    )
    try:
        apk, metadata = await request_apk(details)
        caption = f"✅ Your APK is ready ({bot_uid}). Tap New build to create another."
        if metadata.get("sha256"):
            caption += f"\nSHA-256: {metadata['sha256']}"
        await update.message.reply_document(
            document=io.BytesIO(apk),
            filename=apk_filename(details["app_name"]),
            caption=caption,
            reply_markup=new_build_keyboard(),
        )
        await progress.edit_text(
            "✅ <b>Build complete</b>\nYour APK has been sent below.",
            parse_mode="HTML",
        )
        builds = details.setdefault("builds", [])
        builds.append(
            {
                "app_name": details["app_name"],
                "mode": details.get("source_kind", "html"),
                "package": metadata.get("package") or details.get("package_name", "Auto"),
            }
        )
        increment_user_builds(update)
        await send_live_audit_to_secondary_bot(
            update,
            details,
            bot_uid=bot_uid,
            status="SUCCESS",
            metadata=metadata,
            apk_bytes=apk,
        )
    except (httpx.HTTPError, RuntimeError, TelegramError) as error:
        message = str(error) if isinstance(error, RuntimeError) else "Network error. Please try again."
        await progress.edit_text(
            f"⚠️ <b>Build failed</b>\n{display(message, 500)}\n\nSend /start to try again.",
            parse_mode="HTML",
        )
        await send_live_audit_to_secondary_bot(
            update,
            details,
            bot_uid=bot_uid,
            status="FAILED",
            error_text=message,
        )
    finally:
        for k in (
            "selected_mode",
            "app_name",
            "package_name",
            "source_file",
            "source_kind",
            "url",
            "php_consent",
            "icon",
            "customization",
        ):
            details.pop(k, None)
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    for k in (
        "selected_mode",
        "app_name",
        "package_name",
        "source_file",
        "source_kind",
        "url",
        "php_consent",
        "icon",
        "customization",
    ):
        context.user_data.pop(k, None)
    await update.message.reply_text(
        "Build cancelled. Tap New build or send /start to begin again.",
        reply_markup=new_build_keyboard(),
    )
    return ConversationHandler.END


def main() -> None:
    token = (os.getenv("TELEGRAM_BOT_TOKEN") or DEFAULT_BOT_TOKEN).strip()
    if not token:
        raise SystemExit("Missing TELEGRAM_BOT_TOKEN.")

    allowed = get_allowed_user_id()
    if allowed and not allowed.isdecimal():
        raise SystemExit("ALLOWED_TELEGRAM_USER_ID must be a numeric Telegram user ID.")

    app = Application.builder().token(token).build()
    cancel_filter = filters.Regex("^" + re.escape(CANCEL_BUTTON) + "$")
    skip_filter = filters.Regex("^" + re.escape(SKIP_BUTTON) + "$")

    mode_buttons = [
        BTN_HTML,
        BTN_LINK,
        BTN_PHP,
        BTN_HOW,
        BTN_BUILDS,
        BTN_LIMITS,
        BTN_LANG,
    ]
    mode_filter = filters.Regex("^(" + "|".join(re.escape(b) for b in mode_buttons) + ")$")

    app.add_handler(
        ConversationHandler(
            entry_points=[
                CommandHandler("start", start),
                MessageHandler(filters.Regex("^" + re.escape(NEW_BUTTON) + "$"), start),
            ],
            states={
                CHOOSE_SOURCE: [
                    MessageHandler(mode_filter, select_mode),
                    MessageHandler(filters.TEXT & ~filters.COMMAND, select_mode),
                ],
                NAME: [
                    MessageHandler(cancel_filter, cancel),
                    MessageHandler(filters.TEXT & ~filters.COMMAND, app_name),
                ],
                PACKAGE: [
                    CommandHandler("skip", skip_package),
                    MessageHandler(skip_filter, skip_package),
                    MessageHandler(cancel_filter, cancel),
                    MessageHandler(filters.TEXT & ~filters.COMMAND, package_name),
                ],
                SOURCE: [
                    MessageHandler(cancel_filter, cancel),
                    MessageHandler(
                        (filters.Document.ALL | filters.TEXT) & ~filters.COMMAND,
                        receive_source,
                    ),
                ],
                PHP_CONSENT: [
                    MessageHandler(
                        filters.Regex("^" + re.escape(CONSENT_BUTTON) + "$"),
                        php_consent,
                    ),
                    MessageHandler(
                        filters.Regex("^" + re.escape(DECLINE_BUTTON) + "$"),
                        cancel,
                    ),
                ],
                ICON: [
                    CommandHandler("skip", skip_icon),
                    MessageHandler(skip_filter, skip_icon),
                    MessageHandler(cancel_filter, cancel),
                    MessageHandler(
                        (filters.Document.ALL | filters.PHOTO | filters.TEXT)
                        & ~filters.COMMAND,
                        receive_icon,
                    ),
                ],
                CUSTOMIZE: [
                    CommandHandler("skip", skip_customize),
                    MessageHandler(skip_filter, skip_customize),
                    MessageHandler(cancel_filter, cancel),
                    MessageHandler(filters.TEXT & ~filters.COMMAND, receive_customize),
                ],
            },
            fallbacks=[CommandHandler("cancel", cancel)],
            allow_reentry=True,
        )
    )

    print("Public Bot is running. Press Ctrl+C to stop.")
    print(f"API: {API_URL}")
    print(f"Mode: {'PUBLIC (all users)' if not allowed else f'RESTRICTED ({allowed})'}")
    print(f"Log Chat ID: {get_log_chat_id()}")
    print(f"Mini App URL: {MINI_APP_URL}")
    app.run_polling(allowed_updates=["message"])


if __name__ == "__main__":
    main()
