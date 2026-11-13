"""SQLite kalıcılık katmanı."""
from contextlib import contextmanager
from datetime import datetime, timezone
import math
import sqlite3
from typing import Iterator


XP_MILESTONES = (5, 10, 20, 30, 50)


def level_for_xp(total_xp: int) -> int:
    """Return the level reached from cumulative XP (XP is never consumed)."""
    level = 1
    while total_xp >= level * 100:
        total_xp -= level * 100
        level += 1
    return level


def total_xp_for_level(level: int) -> int:
    """Cumulative XP threshold required to reach a level."""
    return 100 * (level - 1) * level // 2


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
                CREATE TABLE IF NOT EXISTS xp_profiles (
                    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                    username TEXT NOT NULL DEFAULT '', display_name TEXT NOT NULL DEFAULT '',
                    total_xp INTEGER NOT NULL DEFAULT 0 CHECK(total_xp >= 0),
                    last_xp_at REAL NOT NULL DEFAULT 0,
                    PRIMARY KEY(chat_id,user_id));
                CREATE INDEX IF NOT EXISTS idx_xp_profiles_chat_xp
                    ON xp_profiles(chat_id,total_xp DESC,user_id ASC);
                CREATE INDEX IF NOT EXISTS idx_xp_profiles_chat_username
                    ON xp_profiles(chat_id,username COLLATE NOCASE);
                CREATE TABLE IF NOT EXISTS xp_milestones (
                    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, level INTEGER NOT NULL,
                    reached_at TEXT NOT NULL,
                    PRIMARY KEY(chat_id,user_id,level));
            """)

    def get_setting(self, chat_id: int, key: str, default: str = "") -> str:
        with self._connect() as con:
            row = con.execute("SELECT value FROM settings WHERE chat_id=? AND key=?", (chat_id, key)).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, chat_id: int, key: str, value: str) -> None:
        with self._connect() as con:
            con.execute("INSERT INTO settings(chat_id,key,value) VALUES(?,?,?) "
                        "ON CONFLICT(chat_id,key) DO UPDATE SET value=excluded.value", (chat_id, key, value))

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
        with self._connect() as con:
            con.execute(f"INSERT INTO stats(chat_id,{field}) VALUES(?,?) "
                        f"ON CONFLICT(chat_id) DO UPDATE SET {field}={field}+excluded.{field}",
                        (chat_id, amount))

    def get_stats(self, chat_id: int) -> dict[str, int]:
        with self._connect() as con:
            row = con.execute("SELECT messages,joins,leaves FROM stats WHERE chat_id=?", (chat_id,)).fetchone()
            return ({key: int(row[key]) for key in ("messages", "joins", "leaves")} if row else
                    {"messages": 0, "joins": 0, "leaves": 0})

    def award_xp(self, chat_id: int, user_id: int, amount: int, username: str,
                 display_name: str, now: float, cooldown: int = 60) -> dict | None:
        """Atomically apply the cooldown, XP award, and one-time milestone claims."""
        if not 5 <= amount <= 15:
            raise ValueError("XP ödülü 5 ile 15 arasında olmalı")
        with self._connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT total_xp,last_xp_at FROM xp_profiles WHERE chat_id=? AND user_id=?",
                              (chat_id, user_id)).fetchone()
            if row and now - float(row["last_xp_at"]) < cooldown:
                return None
            old_xp = int(row["total_xp"]) if row else 0
            old_level = level_for_xp(old_xp)
            new_xp = old_xp + amount
            new_level = level_for_xp(new_xp)
            con.execute("INSERT INTO xp_profiles(chat_id,user_id,username,display_name,total_xp,last_xp_at) "
                        "VALUES(?,?,?,?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET "
                        "username=excluded.username,display_name=excluded.display_name,"
                        "total_xp=excluded.total_xp,last_xp_at=excluded.last_xp_at",
                        (chat_id, user_id, username.lower().lstrip("@"), display_name, new_xp, now))
            milestones = []
            reached_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            for level in XP_MILESTONES:
                if old_level < level <= new_level:
                    cursor = con.execute("INSERT OR IGNORE INTO xp_milestones(chat_id,user_id,level,reached_at) "
                                         "VALUES(?,?,?,?)", (chat_id, user_id, level, reached_at))
                    if cursor.rowcount:
                        milestones.append(level)
            return {"awarded": amount, "total_xp": new_xp, "old_level": old_level,
                    "level": new_level, "milestones": milestones}

    def get_xp_profile(self, chat_id: int, user_id: int) -> dict:
        with self._connect() as con:
            row = con.execute("SELECT user_id,username,display_name,total_xp FROM xp_profiles "
                              "WHERE chat_id=? AND user_id=?", (chat_id, user_id)).fetchone()
            if row is None:
                return {"user_id": user_id, "username": "", "display_name": str(user_id), "total_xp": 0}
            profile = dict(row)
            profile["total_xp"] = int(profile["total_xp"])
            return profile

    def find_xp_profile_by_username(self, chat_id: int, username: str) -> dict | None:
        with self._connect() as con:
            row = con.execute("SELECT user_id,username,display_name,total_xp FROM xp_profiles "
                              "WHERE chat_id=? AND username=? COLLATE NOCASE "
                              "ORDER BY total_xp DESC LIMIT 1", (chat_id, username.lstrip("@"))).fetchone()
            if row is None:
                return None
            profile = dict(row)
            profile["total_xp"] = int(profile["total_xp"])
            return profile

    def top_xp_profiles(self, chat_id: int, limit: int = 10) -> list[dict]:
        with self._connect() as con:
            rows = con.execute("SELECT user_id,username,display_name,total_xp FROM xp_profiles "
                               "WHERE chat_id=? ORDER BY total_xp DESC,user_id ASC LIMIT ?",
                               (chat_id, limit)).fetchall()
            return [dict(row) for row in rows]
