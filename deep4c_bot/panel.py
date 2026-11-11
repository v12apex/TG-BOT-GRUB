"""Turkish inline control panels with per-callback authorization."""
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatMemberStatus, ChatType
from telegram.ext import ContextTypes

from .database import Database

logger = logging.getLogger(__name__)
GUARDS = {
    "spam": "📛 Spam", "flood": "🌊 Flood", "links": "🔗 Link",
    "block_bots": "🤖 Bot hesapları", "verification": "✅ Üye doğrulama",
    "adult_media_protection": "🔞 +18 medya",
}
SETTINGS = {"block_bots": "🤖 Bot hesaplarını engelle", "verification": "✅ Yeni üye doğrulaması",
            "spam": "📛 Spam koruması", "flood": "🌊 Flood koruması", "links": "🔗 Link koruması"}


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
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛡️ Koruma Sistemleri", callback_data=f"p:guard:{chat_id}"),
         InlineKeyboardButton("👋 Karşılama Sistemi", callback_data=f"p:greet:{chat_id}")],
        [InlineKeyboardButton("🚫 Ban Yönetimi", callback_data=f"p:moderation:ban:{chat_id}"),
         InlineKeyboardButton("🔇 Susturma Yönetimi", callback_data=f"p:moderation:mute:{chat_id}")],
        [InlineKeyboardButton("🔗 Link Koruması", callback_data=f"p:toggle:links:{chat_id}"),
         InlineKeyboardButton("📛 Spam Koruması", callback_data=f"p:toggle:spam:{chat_id}")],
        [InlineKeyboardButton("🔞 +18 Medya Koruması", callback_data=f"p:adult:{chat_id}"),
         InlineKeyboardButton("⚙️ Bot Ayarları", callback_data=f"p:settings:{chat_id}")],
        [InlineKeyboardButton("📊 İstatistikler", callback_data=f"p:stats:{chat_id}"),
         InlineKeyboardButton("❌ Paneli Kapat", callback_data="p:close")],
    ])


def greeting_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Tetikleyici ekle/düzenle", callback_data=f"p:gadd:{chat_id}")],
        [InlineKeyboardButton("➖ Tetikleyici sil", callback_data=f"p:gdel:{chat_id}")],
        [InlineKeyboardButton("Karşılamayı aç/kapat", callback_data=f"p:gtoggle:{chat_id}")],
        [InlineKeyboardButton("↩️ Geri", callback_data=f"p:home:{chat_id}")],
    ])


def adult_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Sistemi Aç", callback_data=f"p:adulton:{chat_id}"),
         InlineKeyboardButton("⛔ Sistemi Kapat", callback_data=f"p:adultoff:{chat_id}")],
        [InlineKeyboardButton("⏱️ Ban süresi: sabit 1 saat", callback_data=f"p:duration:{chat_id}")],
        [InlineKeyboardButton("👥 İzinli kullanıcılar", callback_data=f"p:allowlist:{chat_id}")],
        [InlineKeyboardButton("ℹ️ Durum bilgisi", callback_data=f"p:adult:{chat_id}"),
         InlineKeyboardButton("↩️ Geri", callback_data=f"p:home:{chat_id}")],
    ])


def render_greetings(database: Database, chat_id: int) -> str:
    triggers = database.greeting_triggers(chat_id)
    text = "\n".join(f"• {r['trigger']} → {r['response']}" for r in triggers) or "Henüz özel tetikleyici yok."
    enabled = database.get_setting(chat_id, "greetings_enabled", "on") == "on"
    return f"👋 Karşılama: {'Açık' if enabled else 'Kapalı'}\n{text}"


def adult_status(context: ContextTypes.DEFAULT_TYPE, database: Database, chat_id: int) -> str:
    classifier = context.application.bot_data.get("media_classifier")
    enabled = database.get_setting(chat_id, "adult_media_protection", "off") == "on"
    provider = ("Uç nokta/anahtar yapılandırıldı; erişilebilirlik henüz doğrulanmadı"
                if classifier else "Devre dışı: bu kurulumda harici NSFW sağlayıcısı yapılandırılmadı")
    return (f"🔞 +18 medya koruması: {'Açık' if enabled and classifier else 'Kapalı'}\n"
            f"İçerik analiz servisi: {provider}\n"
            "Yalnızca yüksek güvenli sınıflandırmada mesaj silinir ve 1 saat ban uygulanır. Belirsiz/başarısız analizde yaptırım uygulanmaz.")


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
    chat = update.effective_chat
    if not chat or chat.type != ChatType.PRIVATE or not await is_owner(update.effective_user.id, context):
        await update.effective_message.reply_text("Bu panel yalnızca bot sahibine özel mesajdan açıktır.")
        return
    await show_owner_page(update.effective_message.reply_text, context, 0)


async def show_owner_page(send_or_edit, context: ContextTypes.DEFAULT_TYPE, page: int, edit: bool = False) -> None:
    chats = db(context).known_chats()
    page_size = 8
    page = max(0, min(page, max(0, (len(chats) - 1) // page_size)))
    start = page * page_size
    rows = [[InlineKeyboardButton(f"Grup {chat_id}", callback_data=f"p:ownerchat:{chat_id}")]
            for chat_id in chats[start:start + page_size]]
    nav = []
    if page:
        nav.append(InlineKeyboardButton("⬅️ Önceki", callback_data=f"p:ownerpage:{page-1}"))
    if start + page_size < len(chats):
        nav.append(InlineKeyboardButton("Sonraki ➡️", callback_data=f"p:ownerpage:{page+1}"))
    if nav:
        rows.append(nav)
    rows += [[InlineKeyboardButton("📊 Genel istatistik", callback_data="p:ownerstats")],
             [InlineKeyboardButton("❌ Kapat", callback_data="p:close")]]
    text = (f"👑 DEEP4C SAHİP PANELİ\nGruplar: {len(chats)} | Sayfa {page+1}\n"
            f"Moderasyon kayıtları: {db(context).moderation_event_count()}")
    markup = InlineKeyboardMarkup(rows)
    if edit:
        await send_or_edit.edit_message_text(text, reply_markup=markup)
    else:
        await send_or_edit(text, reply_markup=markup)


async def authorize_callback(query, context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> bool:
    chat = query.message.chat if query.message else None
    if not chat:
        await query.answer("Panel mesajı bulunamadı.", show_alert=True)
        return False
    if chat.type == ChatType.PRIVATE:
        authorized = await is_owner(query.from_user.id, context)
    elif chat.type in {ChatType.GROUP, ChatType.SUPERGROUP}:
        authorized = chat.id == chat_id and await group_admin(query.from_user.id, chat_id, context)
    else:
        authorized = False
    if not authorized:
        await query.answer("Bu işlem için yetkiniz yok.", show_alert=True)
        return False
    return True


def prompt_input(context: ContextTypes.DEFAULT_TYPE, action: str, chat_id: int) -> str:
    context.user_data["panel_input"] = {"action": action, "chat_id": chat_id}
    prompts = {
        "gadd": "Kelime => cevap biçiminde gönderin (ör. sa => as, hoş geldin!).",
        "gdel": "Silinecek tetikleyici kelimeyi gönderin.",
        "allow_add": "İzin verilecek kullanıcının sayısal Telegram ID'sini gönderin.",
        "allow_remove": "İzin listesinden çıkarılacak kullanıcının sayısal Telegram ID'sini gönderin.",
        "ban": "Gruptan yasaklanacak kullanıcının sayısal Telegram ID'sini gönderin.",
        "unban": "Yasağı kaldırılacak kullanıcının sayısal Telegram ID'sini gönderin.",
        "mute": "Kısıtlanacak kullanıcı ID'sini ve isteğe bağlı süreyi gönderin (ör. 123456 30m). Varsayılan 1 saattir.",
        "unmute": "Susturması kaldırılacak kullanıcının sayısal Telegram ID'sini gönderin.",
        "welcome_text": "Yeni üyeler için karşılama metnini gönderin. {name} kullanıcı adının yerine geçer.",
        "warn_limit": "Uyarı sınırını 2 ile 10 arasında bir sayı olarak gönderin.",
    }
    return prompts[action]


async def panel_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query or not query.data:
        return
    try:
        parts = query.data.split(":")
        if len(parts) < 2 or parts[0] != "p":
            await query.answer("Geçersiz panel işlemi.", show_alert=True)
            return
        action = parts[1]
        if action == "close":
            chat = query.message.chat if query.message else None
            allowed = (await is_owner(query.from_user.id, context) if chat and chat.type == ChatType.PRIVATE
                       else bool(chat and chat.type in {ChatType.GROUP, ChatType.SUPERGROUP}
                                 and await group_admin(query.from_user.id, chat.id, context)))
            if not allowed:
                await query.answer("Yetkiniz yok.", show_alert=True)
                return
            await query.answer()
            await query.delete_message()
            return
        if action == "ownerpage" or action == "ownerstats" or action == "ownerchat":
            if not query.message or query.message.chat.type != ChatType.PRIVATE or not await is_owner(query.from_user.id, context):
                await query.answer("Sahip paneli erişim izniniz yok.", show_alert=True)
                return
            if action == "ownerpage":
                await query.answer()
                await show_owner_page(query, context, int(parts[2]), edit=True)
            elif action == "ownerstats":
                await query.answer()
                await query.edit_message_text(f"📊 Grup: {len(db(context).known_chats())}\n"
                                              f"Moderasyon kaydı: {db(context).moderation_event_count()}",
                                              reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("↩️ Gruplar", callback_data="p:ownerpage:0")]]))
            else:
                chat_id = int(parts[2])
                await query.answer()
                await query.edit_message_text(f"👑 {chat_id} grup yönetimi", reply_markup=group_keyboard(chat_id))
            return
        chat_id = int(parts[-1])
        if not await authorize_callback(query, context, chat_id):
            return
        database = db(context)
        if action == "home":
            await query.answer()
            await query.edit_message_text("DEEP4C YÖNETİM PANELİ", reply_markup=group_keyboard(chat_id))
        elif action == "guard":
            rows = [[InlineKeyboardButton(f"{label}: {'Açık' if database.get_setting(chat_id,key,'off') == 'on' else 'Kapalı'}",
                                          callback_data=f"p:toggle:{key}:{chat_id}")]
                    for key, label in GUARDS.items()]
            rows.append([InlineKeyboardButton("↩️ Geri", callback_data=f"p:home:{chat_id}")])
            await query.answer()
            await query.edit_message_text("🛡️ Koruma Sistemleri", reply_markup=InlineKeyboardMarkup(rows))
        elif action == "toggle":
            key = parts[2]
            if key not in SETTINGS and key not in {"adult_media_protection"}:
                await query.answer("Bilinmeyen koruma ayarı.", show_alert=True)
                return
            if key == "adult_media_protection" and not context.application.bot_data.get("media_classifier"):
                await query.answer("NSFW sağlayıcısı yapılandırılmadı; koruma açılamaz.", show_alert=True)
                return
            value = "off" if database.get_setting(chat_id, key, "off").lower() in {"on", "true", "1"} else "on"
            database.set_setting(chat_id, key, value)
            await query.answer(f"{'Açıldı' if value == 'on' else 'Kapatıldı'}: {GUARDS.get(key, key)}")
            await query.edit_message_reply_markup(reply_markup=group_keyboard(chat_id))
        elif action in {"adult", "adultoff", "adulton"}:
            if action == "adultoff":
                database.set_setting(chat_id, "adult_media_protection", "off")
            elif action == "adulton":
                if not context.application.bot_data.get("media_classifier"):
                    await query.answer("NSFW sağlayıcısı yapılandırılmadı; koruma açılamaz.", show_alert=True)
                    return
                database.set_setting(chat_id, "adult_media_protection", "on")
            await query.answer("Koruma kapatıldı." if action == "adultoff" else "Durum bilgisi.")
            await query.edit_message_text(adult_status(context, database, chat_id), reply_markup=adult_keyboard(chat_id))
        elif action == "duration":
            await query.answer("Ban süresi güvenlik gereği sabit 1 saattir; değiştirilemez.", show_alert=True)
        elif action == "allowlist":
            ids = database.media_allowlist(chat_id)
            listing = ", ".join(map(str, ids)) if ids else "Liste boş."
            markup = InlineKeyboardMarkup([
                [InlineKeyboardButton("➕ Kullanıcı ekle", callback_data=f"p:allow_add:{chat_id}"),
                 InlineKeyboardButton("➖ Kullanıcı çıkar", callback_data=f"p:allow_remove:{chat_id}")],
                [InlineKeyboardButton("↩️ +18 koruması", callback_data=f"p:adult:{chat_id}")],
            ])
            await query.answer()
            await query.edit_message_text(f"👥 +18 koruması izinli kullanıcıları\n{listing}", reply_markup=markup)
        elif action in {"greet", "gtoggle"}:
            if action == "gtoggle":
                value = "off" if database.get_setting(chat_id, "greetings_enabled", "on") == "on" else "on"
                database.set_setting(chat_id, "greetings_enabled", value)
                await query.answer(f"Karşılama {'açık' if value == 'on' else 'kapalı'}")
            else:
                await query.answer()
            await query.edit_message_text(render_greetings(database, chat_id), reply_markup=greeting_keyboard(chat_id))
        elif action in {"gadd", "gdel", "allow_add", "allow_remove", "ban", "unban", "mute", "unmute", "welcome_text", "warn_limit"}:
            await query.answer()
            await query.message.reply_text(prompt_input(context, action, chat_id))
        elif action == "moderation":
            kind = parts[2]
            if kind not in {"ban", "mute"}:
                await query.answer("Bilinmeyen moderasyon menüsü.", show_alert=True)
                return
            rows = [[InlineKeyboardButton(f"{label}", callback_data=f"p:{op}:{chat_id}")]
                    for op, label in ((kind, "🚫 Kullanıcıyı yasakla" if kind == "ban" else "🔇 Kullanıcıyı sustur"),
                                      ("un" + kind, "✅ Yasağı kaldır" if kind == "ban" else "🔊 Susturmayı kaldır"))]
            rows.append([InlineKeyboardButton("↩️ Geri", callback_data=f"p:home:{chat_id}")])
            await query.answer()
            await query.edit_message_text("🚫 Ban Yönetimi" if kind == "ban" else "🔇 Susturma Yönetimi",
                                          reply_markup=InlineKeyboardMarkup(rows))
        elif action == "settings":
            rows = [[InlineKeyboardButton(f"{label}: {'Açık' if database.get_setting(chat_id,key,'off') == 'on' else 'Kapalı'}",
                                          callback_data=f"p:settingtoggle:{key}:{chat_id}")]
                    for key, label in SETTINGS.items()]
            rows += [[InlineKeyboardButton("👋 Düzenli karşılama", callback_data=f"p:gtoggle:{chat_id}")],
                     [InlineKeyboardButton("✏️ Hoş geldin mesajı", callback_data=f"p:welcome_text:{chat_id}")],
                     [InlineKeyboardButton("⚠️ Uyarı sınırı", callback_data=f"p:warn_limit:{chat_id}")],
                     [InlineKeyboardButton("↩️ Geri", callback_data=f"p:home:{chat_id}")]]
            await query.answer()
            await query.edit_message_text("⚙️ Bot Ayarları", reply_markup=InlineKeyboardMarkup(rows))
        elif action == "settingtoggle":
            key = parts[2]
            if key not in SETTINGS:
                await query.answer("Bilinmeyen ayar.", show_alert=True)
                return
            value = "off" if database.get_setting(chat_id, key, "off") == "on" else "on"
            database.set_setting(chat_id, key, value)
            await query.answer(f"{'Açıldı' if value == 'on' else 'Kapatıldı'}: {SETTINGS[key]}")
            rows = [[InlineKeyboardButton(f"{label}: {'Açık' if database.get_setting(chat_id,key,'off') == 'on' else 'Kapalı'}",
                                          callback_data=f"p:settingtoggle:{key}:{chat_id}")]
                    for key, label in SETTINGS.items()]
            rows += [[InlineKeyboardButton("👋 Düzenli karşılama", callback_data=f"p:gtoggle:{chat_id}"),
                      InlineKeyboardButton("↩️ Geri", callback_data=f"p:home:{chat_id}")]]
            await query.edit_message_reply_markup(reply_markup=InlineKeyboardMarkup(rows))
        elif action == "stats":
            stats = database.get_stats(chat_id)
            await query.answer()
            await query.edit_message_text(f"📊 Mesajlar: {stats['messages']} | Katılanlar: {stats['joins']} | Ayrılanlar: {stats['leaves']}\n"
                                          f"Moderasyon kayıtları: {database.moderation_event_count(chat_id)}",
                                          reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("↩️ Geri", callback_data=f"p:home:{chat_id}")]]))
        else:
            await query.answer("Bilinmeyen panel işlemi.", show_alert=True)
    except (ValueError, IndexError, KeyError):
        logger.exception("Hatalı panel callback verisi")
        try: await query.answer("Panel işlemi geçersiz.", show_alert=True)
        except Exception: pass
    except Exception:
        logger.exception("Panel callback işlemi başarısız")
        try: await query.answer("İşlem tamamlanamadı. Bot izinlerini kontrol edin.", show_alert=True)
        except Exception: pass


async def panel_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    pending = context.user_data.get("panel_input")
    message, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if not pending or not message or not message.text or not chat or not user:
        return
    target_chat = int(pending["chat_id"])
    if chat.type == ChatType.PRIVATE:
        allowed = await is_owner(user.id, context)
    else:
        allowed = chat.id == target_chat and await group_admin(user.id, target_chat, context)
    if not allowed:
        context.user_data.pop("panel_input", None)
        await message.reply_text("Bu panel işlemi için yetkiniz yok veya yanlış sohbettesiniz.")
        return
    database = db(context)
    action, value = pending["action"], message.text.strip()
    try:
        if action == "gadd":
            if "=>" not in value:
                await message.reply_text("Biçim hatalı. Kelime => cevap biçiminde gönderin.")
                return
            trigger, response = (part.strip() for part in value.split("=>", 1))
            if not trigger or not response or len(trigger) > 80 or len(response) > 500:
                await message.reply_text("Kelime 1–80, cevap 1–500 karakter olmalı.")
                return
            database.set_greeting_trigger(target_chat, trigger, response)
            result = "✅ Tetikleyici kaydedildi."
        elif action == "gdel":
            result = ("✅ Tetikleyici silindi." if database.remove_greeting_trigger(target_chat, value)
                      else "Bu tetikleyici bulunamadı.")
        elif action in {"allow_add", "allow_remove"}:
            user_id = int(value)
            if user_id <= 0:
                raise ValueError
            database.allow_media_user(target_chat, user_id, action == "allow_add")
            result = "✅ İzin listesi güncellendi."
        elif action in {"ban", "unban", "mute", "unmute"}:
            from datetime import datetime, timedelta, timezone
            from telegram import ChatPermissions
            from .utils import all_send_permissions, parse_duration
            args = value.split()
            if not args or not args[0].isdigit():
                raise ValueError
            target_id = int(args[0])
            permission = await context.bot.get_chat_member(target_chat, context.bot.id)
            if permission.status != ChatMemberStatus.OWNER and not getattr(permission, "can_restrict_members", False):
                await message.reply_text("Botta kullanıcıları yasaklama/kısıtlama yetkisi yok.")
                return
            target = await context.bot.get_chat_member(target_chat, target_id)
            if target.status in {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER}:
                await message.reply_text("Yönetici veya grup sahibine bu panelden işlem yapılamaz.")
                return
            if action == "ban":
                await context.bot.ban_chat_member(target_chat, target_id)
                result = f"🚫 {target_id} gruptan yasaklandı."
            elif action == "unban":
                await context.bot.unban_chat_member(target_chat, target_id, only_if_banned=True)
                result = f"✅ {target_id} yasağı kaldırıldı."
            elif action == "mute":
                duration = parse_duration(args[1]) if len(args) > 1 else timedelta(hours=1)
                await context.bot.restrict_chat_member(target_chat, target_id,
                    permissions=ChatPermissions(can_send_messages=False),
                    until_date=datetime.now(timezone.utc) + duration)
                result = f"🔇 {target_id} susturuldu."
            else:
                await context.bot.restrict_chat_member(target_chat, target_id, permissions=all_send_permissions())
                result = f"🔊 {target_id} susturması kaldırıldı."
        elif action == "welcome_text":
            if not value or len(value) > 1000:
                raise ValueError
            database.set_setting(target_chat, "welcome_text", value)
            result = "✅ Karşılama metni kaydedildi."
        elif action == "warn_limit":
            limit = int(value)
            if not 2 <= limit <= 10:
                raise ValueError
            database.set_setting(target_chat, "warn_limit", str(limit))
            result = f"✅ Uyarı sınırı {limit} olarak kaydedildi."
        else:
            await message.reply_text("Bilinmeyen panel işlemi.")
            context.user_data.pop("panel_input", None)
            return
        context.user_data.pop("panel_input", None)
        await message.reply_text(result)
    except (ValueError, IndexError):
        await message.reply_text("Girdi geçersiz. Lütfen istenen kullanıcı ID'si, süre veya değer biçimini kontrol edin.")
    except Exception:
        logger.exception("Panel metin işlemi başarısız")
        await message.reply_text("İşlem başarısız oldu. Bot izinlerini ve girilen kullanıcıyı kontrol edin.")
