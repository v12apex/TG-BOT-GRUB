"""SQLite persistence layer."""
from contextlib import contextmanager
from datetime import datetime, timezone
import sqlite3
from typing import Iterator
import unicodedata


def normalize_trigger(trigger: str) -> str:
    return unicodedata.normalize("NFKC", trigger).casefold().strip()


class Database:
    def __init__(self, path: str) -> None:
        self.path = path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path, timeout=15)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys=ON")
            yield con
            con.commit()
        finally:
            con.close()

    def initialize(self) -> None:
        with self._connect() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript("""
                CREATE TABLE IF NOT EXISTS settings (
                    chat_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
                    PRIMARY KEY(chat_id,key));
                CREATE TABLE IF NOT EXISTS warnings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL, moderator_id INTEGER NOT NULL,
                    reason TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS idx_warnings_chat_user ON warnings(chat_id,user_id);
                CREATE TABLE IF NOT EXISTS stats (
                    chat_id INTEGER PRIMARY KEY, messages INTEGER NOT NULL DEFAULT 0,
                    joins INTEGER NOT NULL DEFAULT 0, leaves INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS greeting_triggers (
                    chat_id INTEGER NOT NULL, trigger TEXT NOT NULL, response TEXT NOT NULL,
                    PRIMARY KEY(chat_id, trigger));
                CREATE TABLE IF NOT EXISTS media_allowlist (
                    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                    PRIMARY KEY(chat_id, user_id));
                CREATE TABLE IF NOT EXISTS moderation_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
                    action TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS idx_moderation_chat ON moderation_events(chat_id);
            """)

    def get_setting(self, chat_id: int, key: str, default: str = "") -> str:
        with self._connect() as con:
            row = con.execute("SELECT value FROM settings WHERE chat_id=? AND key=?", (chat_id, key)).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, chat_id: int, key: str, value: str) -> None:
        with self._connect() as con:
            con.execute("INSERT INTO settings(chat_id,key,value) VALUES(?,?,?) "
                        "ON CONFLICT(chat_id,key) DO UPDATE SET value=excluded.value", (chat_id, key, value))

    def greeting_triggers(self, chat_id: int) -> list[sqlite3.Row]:
        with self._connect() as con:
            return list(con.execute("SELECT trigger,response FROM greeting_triggers WHERE chat_id=? ORDER BY trigger",
                                    (chat_id,)).fetchall())

    def set_greeting_trigger(self, chat_id: int, trigger: str, response: str) -> None:
        trigger = normalize_trigger(trigger)
        with self._connect() as con:
            con.execute("INSERT INTO greeting_triggers(chat_id,trigger,response) VALUES(?,?,?) "
                        "ON CONFLICT(chat_id,trigger) DO UPDATE SET response=excluded.response",
                        (chat_id, trigger, response))

    def remove_greeting_trigger(self, chat_id: int, trigger: str) -> bool:
        trigger = normalize_trigger(trigger)
        with self._connect() as con:
            cur = con.execute("DELETE FROM greeting_triggers WHERE chat_id=? AND trigger=?", (chat_id, trigger))
            return cur.rowcount > 0

    def allow_media_user(self, chat_id: int, user_id: int, allowed: bool = True) -> None:
        with self._connect() as con:
            if allowed:
                con.execute("INSERT OR IGNORE INTO media_allowlist(chat_id,user_id) VALUES(?,?)", (chat_id, user_id))
            else:
                con.execute("DELETE FROM media_allowlist WHERE chat_id=? AND user_id=?", (chat_id, user_id))

    def is_media_user_allowed(self, chat_id: int, user_id: int) -> bool:
        with self._connect() as con:
            return con.execute("SELECT 1 FROM media_allowlist WHERE chat_id=? AND user_id=?",
                               (chat_id, user_id)).fetchone() is not None

    def media_allowlist(self, chat_id: int) -> list[int]:
        with self._connect() as con:
            return [int(row[0]) for row in con.execute("SELECT user_id FROM media_allowlist WHERE chat_id=? ORDER BY user_id",
                                                        (chat_id,)).fetchall()]

    def log_moderation_event(self, chat_id: int, user_id: int, message_id: int,
                             action: str, reason: str) -> None:
        with self._connect() as con:
            con.execute("INSERT INTO moderation_events(chat_id,user_id,message_id,action,reason,created_at) "
                        "VALUES(?,?,?,?,?,?)", (chat_id, user_id, message_id, action, reason,
                        datetime.now(timezone.utc).isoformat(timespec="seconds")))

    def moderation_event_count(self, chat_id: int | None = None) -> int:
        with self._connect() as con:
            if chat_id is None:
                return int(con.execute("SELECT COUNT(*) FROM moderation_events").fetchone()[0])
            return int(con.execute("SELECT COUNT(*) FROM moderation_events WHERE chat_id=?", (chat_id,)).fetchone()[0])

    def known_chats(self) -> list[int]:
        with self._connect() as con:
            rows = con.execute("SELECT chat_id FROM settings UNION SELECT chat_id FROM stats "
                               "UNION SELECT chat_id FROM greeting_triggers UNION SELECT chat_id FROM media_allowlist "
                               "UNION SELECT chat_id FROM moderation_events UNION SELECT chat_id FROM warnings "
                               "ORDER BY chat_id").fetchall()
            return [int(row[0]) for row in rows]

    def add_warning(self, chat_id: int, user_id: int, moderator_id: int, reason: str) -> int:
        with self._connect() as con:
            con.execute("INSERT INTO warnings(chat_id,user_id,moderator_id,reason,created_at) VALUES(?,?,?,?,?)",
                        (chat_id, user_id, moderator_id, reason,
                         datetime.now(timezone.utc).isoformat(timespec="seconds")))
            return int(con.execute("SELECT COUNT(*) FROM warnings WHERE chat_id=? AND user_id=?",
                                   (chat_id, user_id)).fetchone()[0])

    def warning_count(self, chat_id: int, user_id: int) -> int:
        with self._connect() as con:
            return int(con.execute("SELECT COUNT(*) FROM warnings WHERE chat_id=? AND user_id=?",
                                   (chat_id, user_id)).fetchone()[0])

    def list_warnings(self, chat_id: int, user_id: int) -> list[sqlite3.Row]:
        with self._connect() as con:
            return list(con.execute("SELECT reason,created_at FROM warnings WHERE chat_id=? AND user_id=? "
                                    "ORDER BY id DESC LIMIT 20", (chat_id, user_id)).fetchall())

    def remove_latest_warning(self, chat_id: int, user_id: int) -> bool:
        with self._connect() as con:
            row = con.execute("SELECT id FROM warnings WHERE chat_id=? AND user_id=? ORDER BY id DESC LIMIT 1",
                              (chat_id, user_id)).fetchone()
            if row is None:
                return False
            con.execute("DELETE FROM warnings WHERE id=?", (row["id"],))
            return True

    def clear_warnings(self, chat_id: int, user_id: int) -> None:
        with self._connect() as con:
            con.execute("DELETE FROM warnings WHERE chat_id=? AND user_id=?", (chat_id, user_id))

    def increment_stat(self, chat_id: int, field: str, amount: int = 1) -> None:
        if field not in {"messages", "joins", "leaves"}:
            raise ValueError("Geçersiz istatistik alanı")
        # Seed the inserted row with the requested increment too: the previous
        # SQL inserted zeros on a new chat, so its first increment was lost.
        values = {name: amount if name == field else 0 for name in ("messages", "joins", "leaves")}
        with self._connect() as con:
            con.execute("INSERT INTO stats(chat_id,messages,joins,leaves) VALUES(?,?,?,?) "
                        f"ON CONFLICT(chat_id) DO UPDATE SET {field}={field}+excluded.{field}",
                        (chat_id, values["messages"], values["joins"], values["leaves"]))

    def get_stats(self, chat_id: int) -> dict[str, int]:
        with self._connect() as con:
            row = con.execute("SELECT messages,joins,leaves FROM stats WHERE chat_id=?", (chat_id,)).fetchone()
            return ({key: int(row[key]) for key in ("messages", "joins", "leaves")} if row else
                    {"messages": 0, "joins": 0, "leaves": 0})
