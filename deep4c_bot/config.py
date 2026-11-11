"""Configuration loaded from environment variables."""
from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    token: str
    database_path: str
    log_level: str
    owner_id: int | None = None
    moderation_api_url: str = ""
    moderation_api_key: str = ""


def load_config() -> Config:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN tanımlı değil. .env dosyanızı kontrol edin.")
    owner_raw = os.getenv("OWNER_ID", "").strip()
    try:
        owner_id = int(owner_raw) if owner_raw else None
    except ValueError as exc:
        raise RuntimeError("OWNER_ID sayısal bir Telegram kullanıcı ID'si olmalı.") from exc
    database_path = os.getenv("DATABASE_PATH", "data/deep4c.sqlite3").strip()
    Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    return Config(token, database_path, os.getenv("LOG_LEVEL", "INFO").upper(), owner_id,
                  os.getenv("MODERATION_API_URL", "").strip(),
                  os.getenv("MODERATION_API_KEY", "").strip())
