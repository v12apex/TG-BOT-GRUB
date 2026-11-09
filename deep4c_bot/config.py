"""Uygulama ayarlarını ortam değişkenlerinden yükler."""
from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    token: str
    database_path: str
    log_level: str


def load_config() -> Config:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN tanımlı değil. .env dosyanızı kontrol edin.")
    database_path = os.getenv("DATABASE_PATH", "data/deep4c.sqlite3").strip()
    Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    return Config(token, database_path, os.getenv("LOG_LEVEL", "INFO").upper())
