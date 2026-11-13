"""Bot giriş noktası ve Telegram handler kayıtları."""
import logging
from logging.handlers import RotatingFileHandler

from telegram import BotCommand
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters)

from .config import load_config
from .database import Database
from . import handlers, moderation

COMMANDS = {
    "start": handlers.start, "help": handlers.help_command,
    "ban": moderation.ban, "unban": moderation.unban, "kick": moderation.kick,
    "mute": moderation.mute, "unmute": moderation.unmute,
    "warn": moderation.warn, "unwarn": moderation.unwarn, "warns": moderation.warns,
    "purge": moderation.purge, "pin": moderation.pin, "unpin": moderation.unpin,
    "admin": moderation.admin_info, "guard": moderation.set_guard,
    "filterword": moderation.filter_word, "setwelcome": moderation.set_welcome,
    "setrules": moderation.set_rules, "setwarnlimit": moderation.set_warn_limit,
    "id": handlers.id_command, "info": handlers.info, "rules": handlers.rules,
    "kurallar": handlers.rules, "ping": handlers.ping, "istatistik": handlers.statistics,
    "profil": handlers.profile, "top": handlers.top,
}


async def post_init(application: Application) -> None:
    await application.bot.set_my_commands([BotCommand(name, description) for name, description in [
        ("start", "Botu başlat"), ("help", "Komutları ve kullanımı göster"),
        ("ban", "Kullanıcıyı gruptan yasakla"), ("unban", "Kullanıcının yasağını kaldır"),
        ("kick", "Kullanıcıyı gruptan çıkar"), ("mute", "Kullanıcıyı sustur"),
        ("unmute", "Kullanıcının susturmasını kaldır"), ("warn", "Kullanıcıya uyarı ver"),
        ("warns", "Kullanıcı uyarılarını göster"), ("purge", "Mesajları toplu sil"),
        ("pin", "Yanıtlanan mesajı sabitle"), ("unpin", "Sabit mesajı kaldır"),
        ("admin", "Grup yöneticilerini göster"), ("id", "Kullanıcı ve sohbet ID'lerini göster"),
        ("info", "Kullanıcı bilgilerini göster"), ("rules", "Grup kurallarını göster"),
        ("kurallar", "Grup kurallarını göster"), ("ping", "Bot yanıt süresini ölç"),
        ("istatistik", "Grup istatistiklerini göster"),\n        ("profil", "XP ve seviye profilini göster"), ("top", "Grup XP sıralamasını göster")]])


def main() -> None:
    config = load_config()
    logging.basicConfig(level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(), RotatingFileHandler("deep4c-bot.log", maxBytes=2_000_000,
                                                               backupCount=3, encoding="utf-8")])
    database = Database(config.database_path)
    database.initialize()
    application = Application.builder().token(config.token).post_init(post_init).build()
    application.bot_data["database"] = database
    for command, callback in COMMANDS.items():
        application.add_handler(CommandHandler(command, callback))
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, handlers.welcome_new_members))
    application.add_handler(MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER, handlers.track_left_members))
    application.add_handler(CallbackQueryHandler(handlers.verification_callback, pattern=r"^verify:"))
    protected_content = filters.TEXT | filters.PHOTO | filters.VIDEO | filters.ANIMATION | filters.Document.ALL
    application.add_handler(MessageHandler(filters.ChatType.GROUPS & protected_content & ~filters.COMMAND,
                                           handlers.protect_message), group=1)
    application.add_error_handler(handlers.error_handler)
    logging.getLogger(__name__).info("deep4c BOT başlatılıyor")
    application.run_polling(allowed_updates=None, drop_pending_updates=False)


if __name__ == "__main__":
    main()
