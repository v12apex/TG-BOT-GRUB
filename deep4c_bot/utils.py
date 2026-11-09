"""Telegram ve metin yardımcıları."""
import re
from datetime import timedelta
from telegram import ChatPermissions, Message

DURATION_RE = re.compile(r"^(\d+)([mhd])$", re.IGNORECASE)
URL_RE = re.compile(r"(?:https?://|www\.|t\.me/|telegram\.me/)", re.IGNORECASE)


def parse_duration(value: str) -> timedelta:
    match = DURATION_RE.fullmatch(value.strip())
    if not match:
        raise ValueError("Süre biçimi hatalı. Örnek: 30m, 2h veya 1d")
    number, unit = int(match.group(1)), match.group(2).lower()
    if number < 1:
        raise ValueError("Süre sıfırdan büyük olmalı.")
    delta = {"m": timedelta(minutes=number), "h": timedelta(hours=number),
             "d": timedelta(days=number)}[unit]
    if delta > timedelta(days=365):
        raise ValueError("En uzun süre 365 gündür.")
    return delta


def has_link(message: Message) -> bool:
    text = message.text or message.caption or ""
    if URL_RE.search(text):
        return True
    entities = (message.entities or []) + (message.caption_entities or [])
    return any(entity.type in {"url", "text_link"} for entity in entities)


def all_send_permissions() -> ChatPermissions:
    return ChatPermissions(can_send_messages=True, can_send_audios=True, can_send_documents=True,
        can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
        can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True,
        can_add_web_page_previews=True, can_invite_users=True)


def group_chat(chat) -> bool:
    return bool(chat and chat.type in {"group", "supergroup"})


def display_name(user) -> str:
    return user.full_name or str(user.id)
