"""Turkish inline control panels with per-callback authorization."""
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ChatType
from telegram.ext import ContextTypes

from . import moderation
from .database import Database

logger = logging.getLogger(__name__)
GUARDS = {
    "spam": "📛 Spam", "flood": "🌊 Flood", "links": "🔗 Link",
    "block_bots": "🤖 Bot hesapları", "verification": "✅ Üye doğrulama",
    "adult_media_protection": "🔞 +18 medya",
}


def db(context: ContextTypes.DEFAULT_TYPE) -> Database:
    return context.application.bot_data["database"]


def owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    return context.application.bot_data.get("owner_id")


async def is_owner(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    return owner_id(context) is not None and user_id == owner_id(context)


async def group_admin(user_id: int, chat_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if await is_owner(user_id, context):
        return True
    try:
        member = await context.bot.get_chat_member(chat_id, user_id)
        return member.status in {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER}
    except Exception:
        return False


def group_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton("🛡️ Koruma Sistemleri", callback_data=f"p:guard:{chat_id}"),
             InlineKeyboardButton("👋 Karşılama Sistemi", callback_data=f"p:greet:{chat_id}")],
            [InlineKeyboardButton("🚫 Ban Yönetimi", callback_data=f"p:info:ban:{chat_id}"),
             InlineKeyboardButton("🔇 Susturma Yönetimi", callback_data=f"p:info:mute:{chat_id}")],
            [InlineKeyboardButton("🔗 Link Koruması", callback_data=f"p:toggle:links:{chat_id}"),
             InlineKeyboardButton("📛 Spam Koruması", callback_data=f"p:toggle:spam:{chat_id}")],
            [InlineKeyboardButton("🔞 +18 Medya Koruması", callback_data=f"p:adult:{chat_id}"),
             InlineKeyboardButton("⚙️ Bot Ayarları", callback_data=f"p:settings:{chat_id}")],
            [InlineKeyboardButton("📊 İstatistikler", callback_data=f"p:stats:{chat_id}"),
             InlineKeyboardButton("❌ Paneli Kapat", callback_data="p:close")]]
    return InlineKeyboardMarkup(rows)


async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = update.effective_chat
    if not chat or chat.type not in {ChatType.GROUP, ChatType.SUPERGROUP}:
        await update.effective_message.reply_text("Grup panelini açmak için grupta /panel yazın.")
        return
    if not await group_admin(update.effective_user.id, chat.id, context):
        await update.effective_message.reply_text("Bu paneli yalnızca grup yöneticileri kullanabilir.")
        return
    await update.effective_message.reply_text("DEEP4C YÖNETİM PANELİ", reply_markup=group_keyboard(chat.id))


async def owner_panel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_chat.type != ChatType.PRIVATE or not await is_owner(update.effective_user.id, context):
        await update.effective_message.reply_text("Bu panel yalnızca bot sahibine özel mesajdan açıktır.")
        return
    chats = db(context).known_chats()
    buttons = [[InlineKeyboardButton(f"Grup {chat_id}", callback_data=f"p:ownerchat:{chat_id}")]
               for chat_id in chats[:50]]
    buttons += [[InlineKeyboardButton("📊 Genel istatistik", callback_data="p:ownerstats")],
                [InlineKeyboardButton("❌ Kapat", callback_data="p:close")]]
    await update.effective_message.reply_text(
        f"👑 DEEP4C SAHİP PANELİ\nKayıtlı grup: {len(chats)}\nKoruma kayıtları: {db(context).moderation_event_count()}",
        reply_markup=InlineKeyboardMarkup(buttons))


def toggle(value: str) -> str:
    return "off" if value.lower() in {"on", "true", "1"} else "on"


async def panel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    try:
        parts = query.data.split(":")
        if parts[0] != "p":
            return
        action = parts[1]
        if action == "close":
            if not (await is_owner(query.from_user.id, context) or
                    (query.message and await group_admin(query.from_user.id, query.message.chat.id, context))):
                await query.answer("Yetkiniz yok.", show_alert=True)
                return
            await query.answer()
            await query.delete_message()
            return
        if action in {"ownerchat", "ownerstats"}:
            if not await is_owner(query.from_user.id, context) or query.message.chat.type != ChatType.PRIVATE:
                await query.answer("Sahip paneli erişim izniniz yok.", show_alert=True)
                return
            if action == "ownerstats":
                await query.answer()
                await query.edit_message_text(f"📊 Grup: {len(db(context).known_chats())}\n"
                                              f"Moderasyon kaydı: {db(context).moderation_event_count()}")
                return
            chat_id = int(parts[2])
            await query.answer()
            await query.edit_message_text(f"👑 {chat_id} grup ayarları", reply_markup=group_keyboard(chat_id))
            return
        chat_id = int(parts[-1])
        if not await group_admin(query.from_user.id, chat_id, context):
            await query.answer("Bu ayarı değiştirmek için grup yöneticisi olmalısınız.", show_alert=True)
            return
        database = db(context)
        if action == "guard":
            buttons = [[InlineKeyboardButton(f"{label}: {'Açık' if database.get_setting(chat_id,key,'off') == 'on' else 'Kapalı'}",
                                              callback_data=f"p:toggle:{key}:{chat_id}")]
                       for key, label in GUARDS.items()]
            buttons += [[InlineKeyboardButton("↩️ Geri", callback_data=f"p:home:{chat_id}")]]
            await query.answer()
            await query.edit_message_text("🛡️ Koruma Sistemleri", reply_markup=InlineKeyboardMarkup(buttons))
            return
        if action == "home":
            await query.answer()
            await query.edit_message_text("DEEP4C YÖNETİM PANELİ", reply_markup=group_keyboard(chat_id))
            return
        if action == "toggle":
            key = parts[2]
            if key == "adult_media_protection" and not context.application.bot_data.get("media_classifier"):
                await query.answer("Analiz servisi yapılandırılmadı; bu koruma açılamaz.", show_alert=True)
                return
            value = toggle(database.get_setting(chat_id, key, "off"))
            database.set_setting(chat_id, key, value)
            await query.answer(f"{'Açıldı' if value == 'on' else 'Kapatıldı'}: {GUARDS.get(key, key)}")
            if key == "adult_media_protection":
                await query.edit_message_text(adult_status(database, chat_id), reply_markup=adult_keyboard(chat_id, value))
            else:
                await query.edit_message_reply_markup(reply_markup=group_keyboard(chat_id))
            return
        if action == "adult":
            await query.answer()
            await query.edit_message_text(adult_status(database, chat_id),
                                          reply_markup=adult_keyboard(chat_id, database.get_setting(chat_id,"adult_media_protection","off")))
            return
        if action == "greet":
            triggers = database.greeting_triggers(chat_id)
            text = "\n".join(f"• {r['trigger']} → {r['response']}" for r in triggers) or "Henüz özel tetikleyici yok."
            buttons = [[InlineKeyboardButton("➕ Tetikleyici ekle/düzenle", callback_data=f"p:gadd:{chat_id}")],
                       [InlineKeyboardButton("➖ Tetikleyici sil", callback_data=f"p:gdel:{chat_id}")],
                       [InlineKeyboardButton("Karşılamayı aç/kapat", callback_data=f"p:gtoggle:{chat_id}")],
                       [InlineKeyboardButton("↩️ Geri", callback_data=f"p:home:{chat_id}")]]
            enabled = database.get_setting(chat_id, "greetings_enabled", "on") == "on"
            await query.answer()
            await query.edit_message_text(f"👋 Karşılama: {'Açık' if enabled else 'Kapalı'}\n{text}", reply_markup=InlineKeyboardMarkup(buttons))
            return
        if action in {"gadd", "gdel"}:
            context.user_data["panel_input"] = {"action": action, "chat_id": chat_id}
            await query.answer()
            prompt = "Kelime => cevap biçiminde gönderin (ör. sa => as, hoş geldin!)." if action == "gadd" else "Silinecek tetikleyici kelimeyi gönderin."
            await query.message.reply_text(prompt)
            return
        if action == "gtoggle":
            value = toggle(database.get_setting(chat_id,"greetings_enabled","on"))
            database.set_setting(chat_id,"greetings_enabled",value)
            await query.answer(f"Karşılama {'açık' if value == 'on' else 'kapalı'}")
            await query.edit_message_reply_markup(reply_markup=group_keyboard(chat_id))
            return
        if action == "stats":
            stats = database.get_stats(chat_id)
            await query.answer()
            await query.edit_message_text(f"📊 Mesajlar: {stats['messages']} | Katılanlar: {stats['joins']} | Ayrılanlar: {stats['leaves']}\n"
                                          f"Moderasyon kayıtları: {database.moderation_event_count(chat_id)}",
                                          reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("↩️ Geri",callback_data=f"p:home:{chat_id}")]]))
            return
        if action == "settings":
            await query.answer()
            await query.edit_message_text("Bot ayarları panelden yönetilir. Özellikler grup bazında saklanır.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("↩️ Geri",callback_data=f"p:home:{chat_id}")]]))
            return
        if action == "info":
            await query.answer("Bu yönetim eylemi mevcut komutlarla da kullanılabilir.", show_alert=True)
            return
        await query.answer("Bilinmeyen panel işlemi.", show_alert=True)
    except (ValueError, IndexError):
        logger.exception("Hatalı panel callback verisi")
        try: await query.answer("Panel işlemi geçersiz.", show_alert=True)
        except Exception: pass
    except Exception:
        logger.exception("Panel callback işlemi başarısız")
        try: await query.answer("İşlem tamamlanamadı. Bot izinlerini kontrol edin.", show_alert=True)
        except Exception: pass


def adult_status(database: Database, chat_id: int) -> str:
    configured = bool(database.get_setting(chat_id, "adult_media_provider_configured", "off") == "on")
    enabled = database.get_setting(chat_id, "adult_media_protection", "off") == "on"
    return (f"🔞 +18 medya koruması: {'Açık' if enabled else 'Kapalı'}\n"
            f"İçerik analiz servisi: {'Yapılandırıldı' if configured else 'Devre dışı (API URL/anahtarı eksik)'}\n"
            "Doğrulanmış yetişkin içerik silinir ve gönderen tam 1 saat yasaklanır. Belirsiz analizde ban uygulanmaz.")


def adult_keyboard(chat_id: int, enabled: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("✅ Sistemi Aç", callback_data=f"p:toggle:adult_media_protection:{chat_id}"),
                                  InlineKeyboardButton("⛔ Sistemi Kapat", callback_data=f"p:adultoff:{chat_id}")],
                                 [InlineKeyboardButton("⏱️ Ban süresi: 1 saat", callback_data=f"p:duration:{chat_id}")],
                                 [InlineKeyboardButton("👥 İzinli kullanıcılar", callback_data=f"p:allowlist:{chat_id}")],
                                 [InlineKeyboardButton("ℹ️ Durum bilgisi", callback_data=f"p:adult:{chat_id}"),
                                  InlineKeyboardButton("↩️ Geri", callback_data=f"p:home:{chat_id}")]])
