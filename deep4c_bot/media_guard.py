"""Runtime media classification, deletion, and one-hour ban enforcement."""
import logging
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes

from . import panel
from .database import Database
from .utils import group_chat

logger = logging.getLogger(__name__)


def get_media(message):
    if message.photo:
        return message.photo[-1].file_id, "image/jpeg"
    for attr, mime in (("video", "video/mp4"), ("animation", "video/mp4"),
                       ("video_note", "video/mp4"), ("voice", "audio/ogg"),
                       ("audio", "audio/mpeg"), ("document", None), ("sticker", "image/webp")):
        item = getattr(message, attr, None)
        if item:
            return item.file_id, getattr(item, "mime_type", None) or mime or "application/octet-stream"
    return None, None


async def inspect_media(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if not message or not chat or not user or user.is_bot or not group_chat(chat):
        return
    database: Database = context.application.bot_data["database"]
    if database.get_setting(chat.id, "adult_media_protection", "off") != "on":
        return
    classifier = context.application.bot_data.get("media_classifier")
    if not classifier:
        return
    file_id, content_type = get_media(message)
    if not file_id:
        return
    if database.is_media_user_allowed(chat.id, user.id):
        return
    try:
        member = await context.bot.get_chat_member(chat.id, user.id)
        if member.status in {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER}:
            return
        bot_member = await context.bot.get_chat_member(chat.id, context.bot.id)
        if bot_member.status != ChatMemberStatus.OWNER and (
            not bot_member.can_delete_messages or not bot_member.can_restrict_members):
            logger.warning("+18 koruması yetkiler eksik; sohbet %s için işlem uygulanmadı", chat.id)
            return
        tg_file = await context.bot.get_file(file_id)
        content = bytes(await tg_file.download_as_bytearray())
        if len(content) > 20 * 1024 * 1024:
            logger.warning("Analiz sınırını aşan medya için otomatik işlem yapılmadı")
            return
        result = await classifier.classify(content, content_type)
        if result is None or not result.is_nsfw or result.confidence < 0.90:
            return
        await message.delete()
        until = datetime.now(timezone.utc) + timedelta(seconds=3600)
        await context.bot.ban_chat_member(chat.id, user.id, until_date=until, revoke_messages=True)
        database.log_moderation_event(chat.id, user.id, message.message_id, "delete_and_1h_ban",
                                      f"NSFW provider; confidence={result.confidence:.3f}")
        await context.bot.send_message(chat.id, "🔞 Açık cinsel içerik tespit edildi. Mesaj silindi ve gönderen 1 saatliğine gruptan yasaklandı.")
    except Exception:
        logger.exception("Medya analizi veya yaptırım başarısız; ban işlemi tamamlanmamış olabilir")
        try:
            await context.bot.send_message(chat.id, "⚠️ Medya kontrolü tamamlanamadı; güvenilir tespit yapılmadığı için otomatik ban uygulanmadı.")
        except Exception:
            logger.exception("Medya kontrolü hata bildirimi gönderilemedi")
