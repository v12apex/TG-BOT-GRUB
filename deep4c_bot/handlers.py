"""Kullanıcı komutları, karşılama ve otomatik grup korumaları."""
import logging
import random
import time
from telegram import ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes

from .database import Database, level_for_xp, total_xp_for_level
from .utils import all_send_permissions, display_name, group_chat, has_link

logger = logging.getLogger(__name__)


def db(context: ContextTypes.DEFAULT_TYPE) -> Database:
    return context.application.bot_data["database"]


def enabled(database: Database, chat_id: int, key: str) -> bool:
    return database.get_setting(chat_id, key, "off").lower() in {"on", "true", "1"}


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("Merhaba! Ben deep4c BOT. Grup yönetimi için gruba ekleyip yönetici yapın. Komutlar: /help")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "📚 deep4c BOT komutları\n\nModerasyon: /ban /unban /kick /mute /unmute /warn /unwarn /warns /purge /pin /unpin /admin\n"
        "Ayarlar (yönetici): /guard /filterword /setwelcome /setrules /setwarnlimit\n"
        "Bilgi: /id /info /rules /kurallar /ping /istatistik\n\n"
        "Hedef kullanıcı: mesajına yanıt verin veya sayısal kullanıcı ID'si yazın. Süre örnekleri: 30m, 2h, 1d.\n"
        "Koruma varsayılan olarak kapalıdır. /guard media_filter on tüm fotoğraf, video ve animasyonları siler; bu, içerik tanıyan bir +18 sınıflandırıcısı değildir.")


async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    started = time.monotonic()
    message = await update.effective_message.reply_text("🏓 Pong!")
    await message.edit_text(f"🏓 Pong! Telegram API yanıtı: {(time.monotonic()-started)*1000:.0f} ms")


async def id_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = message.reply_to_message.from_user if message.reply_to_message and message.reply_to_message.from_user else update.effective_user
    text = f"Kullanıcı ID: {user.id}"
    if update.effective_chat: text += f"\nSohbet ID: {update.effective_chat.id}"
    if message.reply_to_message: text += f"\nMesaj ID: {message.reply_to_message.message_id}"
    await message.reply_text(text)


async def info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = message.reply_to_message.from_user if message.reply_to_message and message.reply_to_message.from_user else update.effective_user
    lines = [f"👤 {display_name(user)}", f"ID: {user.id}"]
    if user.username: lines.append(f"Kullanıcı adı: @{user.username}")
    if user.is_bot: lines.append("Hesap türü: Bot")
    if group_chat(update.effective_chat):
        try:
            member = await context.bot.get_chat_member(update.effective_chat.id, user.id)
            lines.append(f"Grup durumu: {member.status}")
        except Exception:
            lines.append("Grup durumu alınamadı.")
    await message.reply_text("\n".join(lines))


async def rules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not group_chat(update.effective_chat):
        await update.effective_message.reply_text("Grup kuralları yalnızca grupta görüntülenebilir."); return
    await update.effective_message.reply_text("📜 Grup kuralları\n\n" + db(context).get_setting(
        update.effective_chat.id, "rules", "Henüz grup kuralı belirlenmemiş."))


async def statistics(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not group_chat(update.effective_chat):
        await update.effective_message.reply_text("İstatistikler gruplarda kullanılabilir."); return
    values = db(context).get_stats(update.effective_chat.id)
    await update.effective_message.reply_text(f"📊 {update.effective_chat.title or 'Grup'} istatistikleri\n"
        f"Mesajlar: {values['messages']}\nKatılımlar: {values['joins']}\nAyrılmalar: {values['leaves']}")


async def welcome_new_members(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, chat = update.effective_message, update.effective_chat
    if not message or not message.new_chat_members: return
    database = db(context)
    for user in message.new_chat_members:
        if user.id == context.bot.id: continue
        database.increment_stat(chat.id, "joins")
        if user.is_bot and enabled(database, chat.id, "block_bots"):
            try:
                await context.bot.ban_chat_member(chat.id, user.id)
                await message.reply_text(f"🤖 Bot hesaplarının katılımı kapalı: {display_name(user)} çıkarıldı.")
            except Exception: logger.exception("Bot hesabı gruptan çıkarılamadı")
            continue
        if enabled(database, chat.id, "verification"):
            try:
                await context.bot.restrict_chat_member(chat.id, user.id,
                    permissions=ChatPermissions(can_send_messages=False))
                keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Doğrulamayı tamamla",
                    callback_data=f"verify:{user.id}")]])
                sent = await message.reply_text(f"Hoş geldin {display_name(user)}! 60 saniye içinde düğmeye bas.",
                                                reply_markup=keyboard)
                if context.job_queue:
                    context.job_queue.run_once(verification_timeout, 60,
                        data={"chat_id": chat.id, "user_id": user.id, "message_id": sent.message_id},
                        name=f"verify-{chat.id}-{user.id}")
            except Exception: logger.exception("Yeni üye doğrulaması başlatılamadı")
            continue
        template = database.get_setting(chat.id, "welcome_text", "Hoş geldin {name}! 👋")
        await message.reply_text(template.replace("{name}", display_name(user)))


async def verification_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data or not query.data.startswith("verify:"): return
    try:
        expected_id = int(query.data.split(":", 1)[1])
        if query.from_user.id != expected_id:
            await query.answer("Bu doğrulama başka bir üyeye ait.", show_alert=True); return
        await query.answer()
        chat_id = query.message.chat.id
        await context.bot.restrict_chat_member(chat_id, expected_id, permissions=all_send_permissions())
        await query.edit_message_text(f"✅ {display_name(query.from_user)} doğrulandı. Gruba hoş geldin!")
        if context.job_queue:
            for job in context.job_queue.get_jobs_by_name(f"verify-{chat_id}-{expected_id}"):
                job.schedule_removal()
    except Exception:
        logger.exception("Üye doğrulaması başarısız")
        try: await query.answer("Doğrulama başarısız oldu. Yöneticiden yardım isteyin.", show_alert=True)
        except Exception: pass


async def verification_timeout(context: ContextTypes.DEFAULT_TYPE) -> None:
    data = context.job.data
    try:
        await context.bot.ban_chat_member(data["chat_id"], data["user_id"])
        await context.bot.unban_chat_member(data["chat_id"], data["user_id"], only_if_banned=True)
        await context.bot.delete_message(data["chat_id"], data["message_id"])
    except Exception: logger.exception("Doğrulama süresi dolduğunda üye çıkarılamadı")


async def track_left_members(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    member = update.effective_message.left_chat_member
    if member and member.id != context.bot.id:
        db(context).increment_stat(update.effective_chat.id, "leaves")


async def protect_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if not message or not user or user.is_bot or not group_chat(chat):
        return
    database = db(context)
    database.increment_stat(chat.id, "messages")

    # Yöneticiler moderasyon filtrelerinden muaftır; ancak XP kazanabilir.
    is_admin = False
    try:
        member = await context.bot.get_chat_member(chat.id, user.id)
        is_admin = member.status in {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER}
    except Exception:
        logger.debug("Üye durumu okunamadı; filtreler sürdürülüyor")

    reason = None
    if not is_admin:
        if enabled(database, chat.id, "media_filter") and (message.photo or message.video or message.animation):
            reason = "+18/medya filtresi (fotoğraf, video ve animasyon engeli)"
        elif enabled(database, chat.id, "links") and has_link(message):
            reason = "Bağlantı filtresi"
        elif enabled(database, chat.id, "spam"):
            words = [word.lower() for word in database.get_setting(chat.id, "blocked_words", "").split("|") if word]
            content = (message.text or message.caption or "").lower()
            if any(word in content for word in words):
                reason = "Yasaklı kelime filtresi"
            else:
                now = time.monotonic()
                key = f"spam:{chat.id}:{user.id}"
                recent = context.application.bot_data.setdefault("recent_text", {})
                previous, count = recent.get(key, ("", 0, 0))[:2]
                count = count + 1 if content and content == previous else 1
                recent[key] = (content, count, now)
                if content and count >= 3:
                    reason = "Tekrarlanan spam mesajı"

        now = time.monotonic()
        key = f"flood:{chat.id}:{user.id}"
        history = context.application.bot_data.setdefault("message_times", {})
        times = [stamp for stamp in history.get(key, []) if now - stamp < 8]
        times.append(now)
        history[key] = times
        if reason is None and enabled(database, chat.id, "flood") and len(times) >= 6:
            reason, history[key] = "Flood koruması", []

    if reason:
        try:
            await message.delete()
            await message.reply_text(f"🚫 {display_name(user)}: {reason} nedeniyle mesaj silindi.")
        except Exception:
            logger.exception("Koruma mesajı silinemedi; botun mesaj silme yetkisini kontrol edin")
        return

    # Komutlar ayrı handler'da; yalnızca içerik taşıyan normal grup mesajları XP alır.
    has_content = bool(message.text or message.caption or message.photo or message.video or message.animation
        or message.document or message.audio or message.voice or message.video_note
        or message.sticker or message.contact or message.location or message.poll or message.dice)
    if not has_content:
        return
    try:
        award = database.award_xp(chat.id, user.id, random.randint(5, 15), user.username or "",
                                  display_name(user), time.time())
        if award is None:
            return
        for level in award["milestones"]:
            await message.reply_text(
                f"🎉 Tebrikler {display_name(user)}! {level}. seviyeye ulaştın! "
                f"Toplam XP: {award['total_xp']} ⭐"
            )
    except Exception:
        logger.exception("Mesaj için XP kaydedilemedi")


async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, chat = update.effective_message, update.effective_chat
    if not group_chat(chat):
        await message.reply_text("Profil komutu gruplarda kullanılabilir.")
        return
    target = None
    if message.reply_to_message and message.reply_to_message.from_user:
        target = db(context).get_xp_profile(chat.id, message.reply_to_message.from_user.id)
    elif context.args:
        username = context.args[0].lstrip("@")
        target = db(context).find_xp_profile_by_username(chat.id, username) if username else None
        if target is None:
            await message.reply_text("Bu kullanıcı için henüz XP kaydı bulunamadı. Kullanıcı grupta mesaj yazdıktan sonra tekrar deneyin.")
            return
    else:
        target = db(context).get_xp_profile(chat.id, update.effective_user.id)
    total = int(target["total_xp"])
    level = level_for_xp(total)
    current_level_xp = total_xp_for_level(level)
    remaining = total_xp_for_level(level + 1) - total
    name = target.get("display_name") or str(target["user_id"])
    username = f" (@{target['username']})" if target.get("username") else ""
    await message.reply_text(
        f"👤 {name}{username} profili\n"
        f"🏅 Seviye: {level}\n"
        f"⭐ Toplam XP: {total}\n"
        f"📈 Sonraki seviyeye kalan: {remaining} XP ({total - current_level_xp}/{level * 100})"
    )


async def top(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not group_chat(chat):
        await update.effective_message.reply_text("Sıralama komutu gruplarda kullanılabilir.")
        return
    rows = db(context).top_xp_profiles(chat.id, 10)
    if not rows:
        await update.effective_message.reply_text("Bu grupta henüz XP sıralaması yok.")
        return
    lines = []
    for index, row in enumerate(rows, 1):
        name = row["display_name"] or str(row["user_id"])
        if row["username"]:
            name += f" (@{row['username']})"
        lines.append(f"{index}. {name} · Seviye {level_for_xp(int(row['total_xp']))} · {row['total_xp']} XP")
    await update.effective_message.reply_text("🏆 Grup XP sıralaması\n" + "\n".join(lines))

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("İşlenmeyen Telegram güncelleme hatası", exc_info=context.error)
