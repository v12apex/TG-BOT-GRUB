"""Bot entry point and Telegram handler registration."""
import logging
from logging.handlers import RotatingFileHandler

from telegram import BotCommand
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, MessageHandler, filters)

from .config import load_config
from .database import Database
from .media_moderation import HttpMediaClassifier
from . import handlers, moderation, panel, greetings, media_guard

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
    "panel": panel.admin_panel, "ownerpanel": panel.owner_panel,
}


async def post_init(application: Application) -> None:
    await application.bot.set_my_commands([BotCommand(name, description) for name, description in [
        ("start", "Botu başlat"), ("help", "Komutları ve kullanımı göster"),
        ("panel", "Butonlu grup yönetim paneli"), ("ownerpanel", "Bot sahibi paneli"),
        ("ban", "Kullanıcıyı gruptan yasakla"), ("unban", "Kullanıcının yasağını kaldır"),
        ("kick", "Kullanıcıyı gruptan çıkar"), ("mute", "Kullanıcıyı sustur"),
        ("unmute", "Kullanıcının susturmasını kaldır"), ("warn", "Kullanıcıya uyarı ver"),
        ("warns", "Kullanıcı uyarılarını göster"), ("purge", "Mesajları toplu sil"),
        ("pin", "Yanıtlanan mesajı sabitle"), ("unpin", "Sabit mesajı kaldır"),
        ("admin", "Grup yöneticilerini göster"), ("id", "Kullanıcı ve sohbet ID'lerini göster"),
        ("info", "Kullanıcı bilgilerini göster"), ("rules", "Grup kurallarını göster"),
        ("kurallar", "Grup kurallarını göster"), ("ping", "Bot yanıt süresini ölç"),
        ("istatistik", "Grup istatistiklerini göster")]])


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
    application.bot_data["owner_id"] = config.owner_id
    classifier = HttpMediaClassifier(config.moderation_api_url, config.moderation_api_key) \
        if config.moderation_api_url and config.moderation_api_key else None
    application.bot_data["media_classifier"] = classifier
    for chat_id in database.known_chats():
        database.set_setting(chat_id, "adult_media_provider_configured", "on" if classifier else "off")
    for command, callback in COMMANDS.items():
        application.add_handler(CommandHandler(command, callback))
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, handlers.welcome_new_members))
    application.add_handler(MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER, handlers.track_left_members))
    application.add_handler(CallbackQueryHandler(handlers.verification_callback, pattern=r"^verify:"))
    application.add_handler(CallbackQueryHandler(panel.panel_callback, pattern=r"^p:"))
    media_filter = filters.PHOTO | filters.VIDEO | filters.ANIMATION | filters.Document.ALL
    application.add_handler(MessageHandler(filters.ChatType.GROUPS & media_filter, media_guard.inspect_media), group=0)
    protected_content = filters.TEXT | filters.PHOTO | filters.VIDEO | filters.ANIMATION | filters.Document.ALL
    application.add_handler(MessageHandler(filters.ChatType.GROUPS & protected_content & ~filters.COMMAND,
                                           handlers.protect_message), group=1)
    application.add_handler(MessageHandler(filters.ChatType.GROUPS & filters.TEXT & ~filters.COMMAND,
                                           panel.panel_input), group=2)
    application.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND,
                                           panel.panel_input), group=2)
    application.add_handler(MessageHandler(filters.ChatType.GROUPS & filters.TEXT & ~filters.COMMAND,
                                           greetings.greeting_message), group=3)
    application.add_error_handler(handlers.error_handler)
    logging.getLogger(__name__).info("deep4c BOT başlatılıyor")
    application.run_polling(allowed_updates=None, drop_pending_updates=False)


if __name__ == "__main__":
    main()
