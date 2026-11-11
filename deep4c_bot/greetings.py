"""Exact whole-message Turkish greeting triggers."""
import logging
import re
import unicodedata

from telegram import Update
from telegram.ext import ContextTypes

from .database import Database
from .moderation import is_admin

logger = logging.getLogger(__name__)
DEFAULT_RESPONSES = {"sa": "as, hoş geldin!", "selam": "Selam, hoş geldin!",
                     "merhaba": "Merhaba, hoş geldin!", "günaydın": "Günaydın, hoş geldin!"}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().strip()
    return re.sub(r"[!?.,:;]+$", "", text).strip()


async def greeting_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if not message or not message.text or not user or user.is_bot or not chat:
        return
    database: Database = context.application.bot_data["database"]
    if database.get_setting(chat.id, "greetings_enabled", "on").lower() != "on":
        return
    try:
        if await is_admin(update, context):
            return
    except Exception:
        logger.exception("Karşılama yöneticisi kontrol edilemedi")
    text = normalize(message.text)
    custom = {normalize(row["trigger"]): row["response"] for row in database.greeting_triggers(chat.id)}
    response = custom.get(text, DEFAULT_RESPONSES.get(text))
    if response:
        await message.reply_text(response)


async def greeting_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    pending = context.user_data.get("panel_input")
    message = update.effective_message
    if not pending or not message or not message.text or not update.effective_chat:
        return
    if not await is_admin(update, context):
        context.user_data.pop("panel_input", None)
        await message.reply_text("Bu işlemi yalnızca grup yöneticisi yapabilir.")
        return
    target_chat = pending["chat_id"]
    if update.effective_chat.id != target_chat:
        return
    text = message.text.strip()
    database: Database = context.application.bot_data["database"]
    if pending["action"] == "gadd":
        if "=>" not in text:
            await message.reply_text("Biçim hatalı. Kelime => cevap biçiminde gönderin.")
            return
        trigger, response = (part.strip() for part in text.split("=>", 1))
        if not trigger or not response or len(trigger) > 80 or len(response) > 500:
            await message.reply_text("Kelime 1–80, cevap 1–500 karakter olmalı.")
            return
        database.set_greeting_trigger(target_chat, trigger, response)
        await message.reply_text(f"✅ '{trigger}' tetikleyicisi kaydedildi.")
    else:
        removed = database.remove_greeting_trigger(target_chat, normalize(text))
        await message.reply_text("✅ Tetikleyici silindi." if removed else "Bu tetikleyici bulunamadı.")
    context.user_data.pop("panel_input", None)
