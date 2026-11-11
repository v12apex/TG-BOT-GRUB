"""Runtime media classification, deletion, and one-hour ban enforcement."""
import logging
from datetime import datetime, timedelta, timezone

from telegram import Update
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes

from .database import Database
from .utils import group_chat

logger = logging.getLogger(__name__)
MAX_MEDIA_BYTES = 20 * 1024 * 1024
SUPPORTED_DOCUMENT_TYPES = {"image/jpeg", "image/png", "image/webp", "video/mp4", "video/quicktime"}


def get_media(message):
    """Return only supported image/video media, never arbitrary documents or audio."""
    if message.photo:
        return message.photo[-1].file_id, "image/jpeg"
    for attr, default_type in (("video", "video/mp4"), ("animation", "video/mp4")):
        item = getattr(message, attr, None)
        if item:
            mime = getattr(item, "mime_type", None) or default_type
            return (item.file_id, mime) if mime in SUPPORTED_DOCUMENT_TYPES else (None, None)
    item = message.document
    if item:
        mime = getattr(item, "mime_type", None)
        if mime in SUPPORTED_DOCUMENT_TYPES:
            return item.file_id, mime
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
            logger.warning("+18 koruması yetkileri eksik; sohbet %s için işlem uygulanmadı", chat.id)
            return
        tg_file = await context.bot.get_file(file_id)
        if tg_file.file_size is not None and tg_file.file_size > MAX_MEDIA_BYTES:
            logger.warning("Analiz sınırını aşan medya için otomatik işlem yapılmadı")
            return
        content = bytes(await tg_file.download_as_bytearray())
        if len(content) > MAX_MEDIA_BYTES:
            logger.warning("Analiz sınırını aşan medya için otomatik işlem yapılmadı")
            return
        result = await classifier.classify(content, content_type)
    except Exception:
        logger.exception("Medya analizi başarısız; otomatik yaptırım uygulanmadı")
        return
    if result is None or not result.is_nsfw or result.confidence < 0.90:
        return

    deleted = False
    banned = False
    try:
        await message.delete()
        deleted = True
    except Exception:
        logger.exception("+18 içeriği mesajı silinemedi")
    try:
        until = datetime.now(timezone.utc) + timedelta(seconds=3600)
        await context.bot.ban_chat_member(chat.id, user.id, until_date=until, revoke_messages=False)
        banned = True
    except Exception:
        logger.exception("+18 içeriği göndereni yasaklanamadı")

    actions = []
    if deleted:
        actions.append("message_deleted")
    if banned:
        actions.append("user_banned_3600_seconds")
    if not actions:
        actions.append("moderation_failed")
    for action in actions:
        try:
            database.log_moderation_event(chat.id, user.id, message.message_id, action,
                                          f"NSFW provider; confidence={result.confidence:.3f}")
        except Exception:
            logger.exception("Moderasyon denetim kaydı yazılamadı: %s", action)

    if deleted and banned:
        notice = "🔞 Açık cinsel içerik tespit edildi. Mesaj silindi ve gönderen 1 saatliğine yasaklandı."
    elif deleted:
        notice = "🔞 Açık cinsel içerik tespit edildi. Mesaj silindi; kullanıcı yasaklanamadı (bot izinlerini kontrol edin)."
    elif banned:
        notice = "🔞 Açık cinsel içerik tespit edildi. Gönderen 1 saatliğine yasaklandı; mesaj silinemedi (bot izinlerini kontrol edin)."
    else:
        notice = "⚠️ Açık içerik doğrulandı ancak mesaj silinemedi ve kullanıcı yasaklanamadı. Bot izinlerini kontrol edin."
    try:
        await context.bot.send_message(chat.id, notice)
    except Exception:
        logger.exception("Moderasyon sonucu gruba bildirilemedi")
