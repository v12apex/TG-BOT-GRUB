"""SQLite persistence layer for bot settings, moderation and user activity."""
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
import sqlite3
from typing import Iterator
import unicodedata


def normalize_trigger(trigger: str) -> str:
    return unicodedata.normalize("NFKC", trigger).casefold().strip()


def utc_period_bounds(period: str, now: datetime | None = None) -> tuple[str | None, str | None]:
    """Return inclusive UTC start and exclusive UTC end dates for a leaderboard period."""
    if period == "all":
        return None, None
    if period not in {"daily", "weekly", "monthly", "yearly"}:
        raise ValueError("Dönem daily, weekly, monthly, yearly veya all olmalı.")
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
    if period == "daily":
        start = current
        end = start + timedelta(days=1)
    elif period == "weekly":
        start = current - timedelta(days=current.weekday())
        end = start + timedelta(days=7)
    elif period == "monthly":
        start = current.replace(day=1)
        end = date(start.year + (start.month == 12), 1 if start.month == 12 else start.month + 1, 1)
    else:
        start = date(current.year, 1, 1)
        end = date(current.year + 1, 1, 1)
    return start.isoformat(), end.isoformat()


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
        """Create new tables idempotently; keep legacy stats and its data untouched."""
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

                CREATE TABLE IF NOT EXISTS user_stats (
                    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                    total_messages INTEGER NOT NULL DEFAULT 0 CHECK(total_messages >= 0),
                    total_xp INTEGER NOT NULL DEFAULT 0 CHECK(total_xp >= 0),
                    last_xp_at TEXT,
                    PRIMARY KEY(chat_id,user_id));
                CREATE INDEX IF NOT EXISTS idx_user_stats_chat_messages
                    ON user_stats(chat_id,total_messages DESC,user_id ASC);
                CREATE INDEX IF NOT EXISTS idx_user_stats_chat_xp
                    ON user_stats(chat_id,total_xp DESC,user_id ASC);
                CREATE TABLE IF NOT EXISTS user_daily_stats (
                    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, utc_day TEXT NOT NULL,
                    messages INTEGER NOT NULL DEFAULT 0 CHECK(messages >= 0),
                    xp INTEGER NOT NULL DEFAULT 0 CHECK(xp >= 0),
                    PRIMARY KEY(chat_id,user_id,utc_day));
                CREATE INDEX IF NOT EXISTS idx_user_daily_chat_day_messages
                    ON user_daily_stats(chat_id,utc_day,messages DESC,user_id ASC);
                CREATE INDEX IF NOT EXISTS idx_user_daily_chat_day_xp
                    ON user_daily_stats(chat_id,utc_day,xp DESC,user_id ASC);
                CREATE INDEX IF NOT EXISTS idx_user_daily_chat_user_day
                    ON user_daily_stats(chat_id,user_id,utc_day);
                CREATE TABLE IF NOT EXISTS xp_seen_fingerprints (
                    chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, fingerprint TEXT NOT NULL,
                    seen_at TEXT NOT NULL,
                    PRIMARY KEY(chat_id,user_id,fingerprint));
                CREATE INDEX IF NOT EXISTS idx_xp_fingerprints_seen_at
                    ON xp_seen_fingerprints(seen_at);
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
                               "UNION SELECT chat_id FROM user_stats UNION SELECT chat_id FROM user_daily_stats "
                               "ORDER BY chat_id").fetchall()
            return [int(row[0]) for row in rows]

    def record_user_message(self, chat_id: int, user_id: int, *, now: datetime | None = None,
                            xp_eligible: bool = True, fingerprint: str | None = None,
                            xp_per_message: int = 10, daily_xp_cap: int = 1000,
                            cooldown_seconds: int = 60) -> dict[str, int]:
        """Atomically count a user message and optionally award capped, cooldown XP.

        The caller decides which Telegram updates qualify as normal messages. Fingerprints
        should be a one-way digest of normalized content and are only recorded on awards.
        A matching digest cannot earn XP again during the following 24 hours.
        """
        if xp_per_message < 0 or daily_xp_cap < 0 or cooldown_seconds < 0:
            raise ValueError("XP, günlük sınır ve bekleme süresi negatif olamaz.")
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        utc_day = current.date().isoformat()
        current_iso = current.isoformat(timespec="seconds")
        day_start = datetime.combine(current.date(), time.min, tzinfo=timezone.utc)
        fingerprint = (fingerprint or "").strip()
        eligible = bool(xp_eligible and fingerprint and xp_per_message > 0 and daily_xp_cap > 0)
        gained = 0

        with self._connect() as con:
            # Serialize read/check/write so simultaneous messages cannot bypass cooldown/cap.
            con.execute("BEGIN IMMEDIATE")
            con.execute("INSERT INTO user_stats(chat_id,user_id) VALUES(?,?) "
                        "ON CONFLICT(chat_id,user_id) DO NOTHING", (chat_id, user_id))
            con.execute("INSERT INTO user_daily_stats(chat_id,user_id,utc_day) VALUES(?,?,?) "
                        "ON CONFLICT(chat_id,user_id,utc_day) DO NOTHING", (chat_id, user_id, utc_day))
            con.execute("UPDATE user_stats SET total_messages=total_messages+1 WHERE chat_id=? AND user_id=?",
                        (chat_id, user_id))
            con.execute("UPDATE user_daily_stats SET messages=messages+1 WHERE chat_id=? AND user_id=? AND utc_day=?",
                        (chat_id, user_id, utc_day))

            if eligible:
                # Keep duplicate-message suppression bounded to a rolling 24-hour window.
                cutoff = (current - timedelta(hours=24)).isoformat(timespec="seconds")
                con.execute("DELETE FROM xp_seen_fingerprints WHERE seen_at < ?", (cutoff,))
                user_row = con.execute("SELECT last_xp_at FROM user_stats WHERE chat_id=? AND user_id=?",
                                       (chat_id, user_id)).fetchone()
                daily_row = con.execute("SELECT xp FROM user_daily_stats WHERE chat_id=? AND user_id=? AND utc_day=?",
                                        (chat_id, user_id, utc_day)).fetchone()
                repeated = con.execute("SELECT 1 FROM xp_seen_fingerprints WHERE chat_id=? AND user_id=? AND fingerprint=?",
                                       (chat_id, user_id, fingerprint)).fetchone() is not None
                last_xp = datetime.fromisoformat(user_row["last_xp_at"]) if user_row["last_xp_at"] else None
                cooled_down = last_xp is None or (current - last_xp).total_seconds() >= cooldown_seconds
                remaining = max(0, daily_xp_cap - int(daily_row["xp"]))
                if not repeated and cooled_down and remaining > 0:
                    gained = min(xp_per_message, remaining)
                    con.execute("UPDATE user_stats SET total_xp=total_xp+?, last_xp_at=? WHERE chat_id=? AND user_id=?",
                                (gained, current_iso, chat_id, user_id))
                    con.execute("UPDATE user_daily_stats SET xp=xp+? WHERE chat_id=? AND user_id=? AND utc_day=?",
                                (gained, chat_id, user_id, utc_day))
                    con.execute("INSERT INTO xp_seen_fingerprints(chat_id,user_id,fingerprint,seen_at) VALUES(?,?,?,?)",
                                (chat_id, user_id, fingerprint, current_iso))

            totals = con.execute("SELECT total_messages,total_xp FROM user_stats WHERE chat_id=? AND user_id=?",
                                 (chat_id, user_id)).fetchone()
            daily = con.execute("SELECT messages,xp FROM user_daily_stats WHERE chat_id=? AND user_id=? AND utc_day=?",
                                (chat_id, user_id, utc_day)).fetchone()
            return {"total_messages": int(totals["total_messages"]), "total_xp": int(totals["total_xp"]),
                    "daily_messages": int(daily["messages"]), "daily_xp": int(daily["xp"]), "xp_gained": gained}

    def get_user_stats(self, chat_id: int, user_id: int, period: str = "all", *,
                       start_day: str | None = None, end_day: str | None = None) -> dict[str, int]:
        if period == "all":
            with self._connect() as con:
                row = con.execute("SELECT total_messages,total_xp FROM user_stats WHERE chat_id=? AND user_id=?",
                                  (chat_id, user_id)).fetchone()
            return ({"messages": int(row["total_messages"]), "xp": int(row["total_xp"])} if row
                    else {"messages": 0, "xp": 0})
        start_day, end_day = self._date_range(period, start_day, end_day)
        with self._connect() as con:
            row = con.execute("SELECT COALESCE(SUM(messages),0) AS messages, COALESCE(SUM(xp),0) AS xp "
                              "FROM user_daily_stats WHERE chat_id=? AND user_id=? AND utc_day>=? AND utc_day<?",
                              (chat_id, user_id, start_day, end_day)).fetchone()
        return {"messages": int(row["messages"]), "xp": int(row["xp"])}

    def get_leaderboard(self, chat_id: int, *, period: str = "all", metric: str = "messages",
                        limit: int = 10, start_day: str | None = None,
                        end_day: str | None = None) -> list[dict[str, int]]:
        if metric not in {"messages", "xp"}:
            raise ValueError("Sıralama alanı messages veya xp olmalı.")
        if limit not in {10, 50, 100}:
            raise ValueError("Sıralama limiti 10, 50 veya 100 olmalı.")
        if period == "all":
            sql = ("SELECT user_id, total_messages AS messages, total_xp AS xp FROM user_stats "
                   "WHERE chat_id=? ORDER BY " + ("total_messages" if metric == "messages" else "total_xp") +
                   " DESC, user_id ASC LIMIT ?")
            params = (chat_id, limit)
        else:
            start_day, end_day = self._date_range(period, start_day, end_day)
            sql = ("SELECT user_id, SUM(messages) AS messages, SUM(xp) AS xp FROM user_daily_stats "
                   "WHERE chat_id=? AND utc_day>=? AND utc_day<? GROUP BY user_id ORDER BY " + metric +
                   " DESC, user_id ASC LIMIT ?")
            params = (chat_id, start_day, end_day, limit)
        with self._connect() as con:
            rows = con.execute(sql, params).fetchall()
        return [{"user_id": int(row["user_id"]), "messages": int(row["messages"]), "xp": int(row["xp"])}
                for row in rows]

    def get_user_profile(self, chat_id: int, user_id: int, *, period: str = "all",
                         metric: str = "messages", start_day: str | None = None,
                         end_day: str | None = None) -> dict[str, int]:
        if metric not in {"messages", "xp"}:
            raise ValueError("Sıralama alanı messages veya xp olmalı.")
        if period == "all":
            scores = ("SELECT user_id,total_messages AS messages,total_xp AS xp FROM user_stats WHERE chat_id=?")
            params: tuple = (chat_id,)
        else:
            start_day, end_day = self._date_range(period, start_day, end_day)
            scores = ("SELECT user_id,SUM(messages) AS messages,SUM(xp) AS xp FROM user_daily_stats "
                      "WHERE chat_id=? AND utc_day>=? AND utc_day<? GROUP BY user_id")
            params = (chat_id, start_day, end_day)
        value_col = metric
        query = (f"WITH scores AS ({scores}) SELECT s.user_id,s.messages,s.xp, "
                 f"(SELECT COUNT(*)+1 FROM scores other WHERE other.{value_col}>s.{value_col} "
                 f"OR (other.{value_col}=s.{value_col} AND other.user_id<s.user_id)) AS rank "
                 "FROM scores s WHERE s.user_id=?")
        with self._connect() as con:
            row = con.execute(query, (*params, user_id)).fetchone()
        if row is None:
            return {"user_id": user_id, "messages": 0, "xp": 0, "rank": 0}
        return {"user_id": int(row["user_id"]), "messages": int(row["messages"]),
                "xp": int(row["xp"]), "rank": int(row["rank"])}

    @staticmethod
    def _date_range(period: str, start_day: str | None, end_day: str | None) -> tuple[str, str]:
        if start_day is None or end_day is None:
            derived_start, derived_end = utc_period_bounds(period)
            start_day = start_day or derived_start
            end_day = end_day or derived_end
        if not start_day or not end_day or start_day >= end_day:
            raise ValueError("Tarih aralığı başlangıcı bitiş tarihinden önce olmalı.")
        try:
            date.fromisoformat(start_day)
            date.fromisoformat(end_day)
        except ValueError as exc:
            raise ValueError("Tarihler YYYY-MM-DD biçiminde UTC günü olmalı.") from exc
        return start_day, end_day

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
        if amount < 0:
            raise ValueError("İstatistik artışı negatif olamaz")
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
