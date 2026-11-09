"""Yönetici yetkisi gerektiren moderasyon komutları."""
import logging
from datetime import datetime, timedelta, timezone
from telegram import ChatPermissions, Update
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes

from .database import Database
from .utils import all_send_permissions, display_name, group_chat, parse_duration

logger = logging.getLogger(__name__)


def database(context: ContextTypes.DEFAULT_TYPE) -> Database:
    return context.application.bot_data["database"]


async def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    try:
        member = await context.bot.get_chat_member(update.effective_chat.id, update.effective_user.id)
        return member.status in {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER}
    except Exception:
        logger.exception("Yönetici kontrolü başarısız")
        return False


async def require_group_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not group_chat(update.effective_chat):
        await update.effective_message.reply_text("Bu komut yalnızca gruplarda kullanılabilir.")
        return False
    if not await is_admin(update, context):
        await update.effective_message.reply_text("Bu komutu yalnızca grup yöneticileri kullanabilir.")
        return False
    return True


async def bot_can(update: Update, context: ContextTypes.DEFAULT_TYPE, permission: str) -> bool:
    try:
        member = await context.bot.get_chat_member(update.effective_chat.id, context.bot.id)
        return member.status == ChatMemberStatus.OWNER or (
            member.status == ChatMemberStatus.ADMINISTRATOR and bool(getattr(member, permission, False)))
    except Exception:
        return False


async def target_and_rest(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Hedefi yanıtlanan kullanıcıdan veya sayısal Telegram ID'sinden alır."""
    message = update.effective_message
    if message.reply_to_message and message.reply_to_message.from_user:
        return message.reply_to_message.from_user.id, context.args
    if context.args and context.args[0].lstrip("-").isdigit():
        return int(context.args[0]), context.args[1:]
    return None, context.args


async def ban(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    if not await bot_can(update, context, "can_restrict_members"):
        await update.effective_message.reply_text("Botta kullanıcıları yasaklama yetkisi yok."); return
    user_id, _ = await target_and_rest(update, context)
    if user_id is None:
        await update.effective_message.reply_text("Kullanıcıya yanıt verin veya /ban KULLANICI_ID yazın."); return
    try:
        await context.bot.ban_chat_member(update.effective_chat.id, user_id)
        await update.effective_message.reply_text(f"🚫 {user_id} gruptan yasaklandı.")
    except Exception:
        logger.exception("Ban işlemi başarısız")
        await update.effective_message.reply_text("Yasaklama başarısız. Bot yetkisini ve hedef kullanıcıyı kontrol edin.")


async def unban(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    if not await bot_can(update, context, "can_restrict_members"):
        await update.effective_message.reply_text("Botta kullanıcıları yönetme yetkisi yok."); return
    user_id, _ = await target_and_rest(update, context)
    if user_id is None:
        await update.effective_message.reply_text("/unban KULLANICI_ID biçiminde kullanın."); return
    try:
        await context.bot.unban_chat_member(update.effective_chat.id, user_id, only_if_banned=True)
        await update.effective_message.reply_text(f"✅ {user_id} yasağı kaldırıldı.")
    except Exception:
        logger.exception("Unban başarısız")
        await update.effective_message.reply_text("Yasak kaldırma başarısız oldu.")


async def kick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    if not await bot_can(update, context, "can_restrict_members"):
        await update.effective_message.reply_text("Botta üyeleri çıkarma yetkisi yok."); return
    user_id, _ = await target_and_rest(update, context)
    if user_id is None:
        await update.effective_message.reply_text("Kullanıcıya yanıt verin veya /kick KULLANICI_ID yazın."); return
    try:
        await context.bot.ban_chat_member(update.effective_chat.id, user_id)
        await context.bot.unban_chat_member(update.effective_chat.id, user_id, only_if_banned=True)
        await update.effective_message.reply_text(f"👢 {user_id} gruptan çıkarıldı.")
    except Exception:
        logger.exception("Kick başarısız")
        await update.effective_message.reply_text("Üye çıkarılamadı. Bot yetkisini kontrol edin.")


async def mute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    if not await bot_can(update, context, "can_restrict_members"):
        await update.effective_message.reply_text("Botta üyeleri kısıtlama yetkisi yok."); return
    user_id, rest = await target_and_rest(update, context)
    if user_id is None:
        await update.effective_message.reply_text("Yanıt verin: /mute 30m [sebep] veya /mute ID 30m [sebep]."); return
    duration = "1h"
    if rest and len(rest[0]) > 1 and rest[0][-1:].lower() in {"m", "h", "d"}:
        duration, rest = rest[0], rest[1:]
    try:
        until = datetime.now(timezone.utc) + parse_duration(duration)
        await context.bot.restrict_chat_member(update.effective_chat.id, user_id,
            permissions=ChatPermissions(can_send_messages=False), until_date=until)
        await update.effective_message.reply_text(f"🔇 {user_id}, {duration} süreyle susturuldu.")
    except ValueError as exc:
        await update.effective_message.reply_text(str(exc))
    except Exception:
        logger.exception("Mute başarısız")
        await update.effective_message.reply_text("Susturma başarısız oldu. Bot yetkisini kontrol edin.")


async def unmute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    if not await bot_can(update, context, "can_restrict_members"):
        await update.effective_message.reply_text("Botta üyeleri kısıtlama yetkisi yok."); return
    user_id, _ = await target_and_rest(update, context)
    if user_id is None:
        await update.effective_message.reply_text("Kullanıcıya yanıt verin veya /unmute KULLANICI_ID yazın."); return
    try:
        await context.bot.restrict_chat_member(update.effective_chat.id, user_id,
                                                permissions=all_send_permissions())
        await update.effective_message.reply_text(f"🔊 {user_id} susturması kaldırıldı.")
    except Exception:
        logger.exception("Unmute başarısız")
        await update.effective_message.reply_text("Susturma kaldırılamadı.")


async def warn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    user_id, rest = await target_and_rest(update, context)
    if user_id is None:
        await update.effective_message.reply_text("Kullanıcıya yanıt verin veya /warn KULLANICI_ID [sebep] yazın."); return
    reason = " ".join(rest).strip() or "Sebep belirtilmedi"
    db = database(context)
    count = db.add_warning(update.effective_chat.id, user_id, update.effective_user.id, reason)
    limit = int(db.get_setting(update.effective_chat.id, "warn_limit", "3"))
    if count >= limit:
        try:
            await context.bot.restrict_chat_member(update.effective_chat.id, user_id,
                permissions=ChatPermissions(can_send_messages=False),
                until_date=datetime.now(timezone.utc) + timedelta(hours=1))
            db.clear_warnings(update.effective_chat.id, user_id)
            await update.effective_message.reply_text(f"⚠️ Uyarı sınırı ({limit}) doldu; {user_id} 1 saat susturuldu ve uyarıları sıfırlandı.")
        except Exception:
            logger.exception("Uyarı sınırı aksiyonu başarısız")
            await update.effective_message.reply_text(f"⚠️ {user_id}: {reason} — {count}/{limit} uyarı. Otomatik susturma için botun kısıtlama yetkisi gerekir.")
    else:
        await update.effective_message.reply_text(f"⚠️ {user_id}: {reason} — {count}/{limit} uyarı.")


async def unwarn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    user_id, _ = await target_and_rest(update, context)
    if user_id is None:
        await update.effective_message.reply_text("Kullanıcıya yanıt verin veya /unwarn KULLANICI_ID yazın."); return
    removed = database(context).remove_latest_warning(update.effective_chat.id, user_id)
    await update.effective_message.reply_text("✅ Son uyarı kaldırıldı." if removed else "Bu kullanıcı için uyarı bulunamadı.")


async def warns(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not group_chat(update.effective_chat):
        await update.effective_message.reply_text("Bu komut gruplarda kullanılabilir."); return
    user_id, _ = await target_and_rest(update, context)
    user_id = user_id or update.effective_user.id
    rows = database(context).list_warnings(update.effective_chat.id, user_id)
    if not rows:
        await update.effective_message.reply_text(f"{user_id} için kayıtlı uyarı yok."); return
    lines = [f"{index}. {row['reason']} ({row['created_at'][:10]})" for index, row in enumerate(rows, 1)]
    await update.effective_message.reply_text(f"⚠️ {user_id} — {len(rows)} uyarı:\n" + "\n".join(lines))


async def purge(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    if not await bot_can(update, context, "can_delete_messages"):
        await update.effective_message.reply_text("Botta mesaj silme yetkisi yok."); return
    message = update.effective_message
    if not message.reply_to_message:
        await message.reply_text("Silinecek ilk mesaja yanıt verip /purge [1-100] yazın."); return
    try:
        count = int(context.args[0]) if context.args else 100
        if not 1 <= count <= 100: raise ValueError
    except ValueError:
        await message.reply_text("Mesaj sayısı 1 ile 100 arasında olmalı."); return
    ids = list(range(message.reply_to_message.message_id,
                     min(message.reply_to_message.message_id + count, message.message_id))) + [message.message_id]
    try:
        await context.bot.delete_messages(message.chat_id, ids)
    except Exception:
        logger.exception("Purge başarısız")
        await message.reply_text("Silinemedi. Bot yetkisini ve mesajların son 48 saat içinde gönderildiğini kontrol edin.")


async def pin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    if not await bot_can(update, context, "can_pin_messages"):
        await update.effective_message.reply_text("Botta mesaj sabitleme yetkisi yok."); return
    if not update.effective_message.reply_to_message:
        await update.effective_message.reply_text("Sabitlemek istediğiniz mesaja yanıt verin."); return
    try:
        await update.effective_message.reply_to_message.pin()
        await update.effective_message.reply_text("📌 Mesaj sabitlendi.")
    except Exception:
        logger.exception("Pin başarısız")
        await update.effective_message.reply_text("Mesaj sabitlenemedi.")


async def unpin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    if not await bot_can(update, context, "can_pin_messages"):
        await update.effective_message.reply_text("Botta sabit mesajları yönetme yetkisi yok."); return
    try:
        if update.effective_message.reply_to_message:
            await update.effective_message.reply_to_message.unpin()
        else:
            await context.bot.unpin_chat_message(update.effective_chat.id)
        await update.effective_message.reply_text("📍 Sabitlenmiş mesaj kaldırıldı.")
    except Exception:
        logger.exception("Unpin başarısız")
        await update.effective_message.reply_text("Mesaj sabitlenemedi veya zaten sabit değil.")


async def admin_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not group_chat(update.effective_chat):
        await update.effective_message.reply_text("Bu komut gruplarda kullanılabilir."); return
    try:
        admins = await context.bot.get_chat_administrators(update.effective_chat.id)
        lines = [f"• {display_name(item.user)}" + (f" (@{item.user.username})" if item.user.username else "")
                 for item in admins]
        await update.effective_message.reply_text("👮 Grup yöneticileri:\n" + "\n".join(lines))
    except Exception:
        logger.exception("Yönetici listesi alınamadı")
        await update.effective_message.reply_text("Yönetici listesi alınamadı.")


async def set_guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    labels = {"spam": "Spam koruması", "flood": "Flood koruması", "links": "Bağlantı filtresi",
              "media_filter": "+18/medya filtresi", "block_bots": "Bot hesaplarını engelleme",
              "verification": "Yeni üye doğrulaması"}
    if len(context.args) != 2 or context.args[0] not in labels or context.args[1].lower() not in {"on", "off", "aç", "kapat"}:
        await update.effective_message.reply_text("Kullanım: /guard spam|flood|links|media_filter|block_bots|verification on|off"); return
    value = "on" if context.args[1].lower() in {"on", "aç"} else "off"
    database(context).set_setting(update.effective_chat.id, context.args[0], value)
    await update.effective_message.reply_text(f"✅ {labels[context.args[0]]}: {'Açık' if value == 'on' else 'Kapalı'}")


async def filter_word(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    if not context.args or context.args[0] not in {"add", "remove", "list"}:
        await update.effective_message.reply_text("Kullanım: /filterword add|remove|list [kelime]"); return
    db, chat_id, action = database(context), update.effective_chat.id, context.args[0]
    words = [word for word in db.get_setting(chat_id, "blocked_words", "").split("|") if word]
    if action == "list":
        await update.effective_message.reply_text("Filtreli kelimeler: " + (", ".join(words) if words else "yok")); return
    if len(context.args) < 2:
        await update.effective_message.reply_text("Bir kelime belirtin."); return
    word = " ".join(context.args[1:]).strip().lower()[:80]
    if action == "add" and word not in words: words.append(word)
    if action == "remove": words = [item for item in words if item != word]
    db.set_setting(chat_id, "blocked_words", "|".join(words))
    await update.effective_message.reply_text("✅ Filtre listesi güncellendi.")


async def set_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    text = " ".join(context.args).strip()
    if not text:
        await update.effective_message.reply_text("Kullanım: /setwelcome Merhaba {name}, grubumuza hoş geldin!"); return
    database(context).set_setting(update.effective_chat.id, "welcome_text", text[:1000])
    await update.effective_message.reply_text("✅ Hoş geldin mesajı kaydedildi. Üye adı için {name} kullanabilirsiniz.")


async def set_rules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    text = " ".join(context.args).strip()
    if not text:
        await update.effective_message.reply_text("Kullanım: /setrules Grup kurallarını buraya yazın"); return
    database(context).set_setting(update.effective_chat.id, "rules", text[:3000])
    await update.effective_message.reply_text("✅ Grup kuralları kaydedildi.")


async def set_warn_limit(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_group_admin(update, context): return
    try:
        limit = int(context.args[0])
        if not 2 <= limit <= 10: raise ValueError
    except (ValueError, IndexError):
        await update.effective_message.reply_text("Kullanım: /setwarnlimit 2-10"); return
    database(context).set_setting(update.effective_chat.id, "warn_limit", str(limit))
    await update.effective_message.reply_text(f"✅ Uyarı sınırı {limit} olarak ayarlandı.")
