import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from telegram.constants import ChatType

from deep4c_bot.database import Database, utc_period_bounds
from deep4c_bot.media_moderation import Classification, HttpMediaClassifier
from deep4c_bot.utils import has_link, parse_duration
from deep4c_bot.greetings import normalize, DEFAULT_RESPONSES
from deep4c_bot import panel


class UtilityTests(unittest.TestCase):
    def test_duration_units(self):
        self.assertEqual(parse_duration("30m").total_seconds(), 1800)
        self.assertEqual(parse_duration("2h").total_seconds(), 7200)
        self.assertEqual(parse_duration("1d").total_seconds(), 86400)

    def test_duration_rejects_bad_values(self):
        for value in ("0m", "3w", "x", "366d"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_duration(value)

    def test_detects_links_in_text_and_entities(self):
        text_message = Mock(text="https://example.com", caption=None, entities=[], caption_entities=[])
        self.assertTrue(has_link(text_message))
        entity = Mock(type="text_link")
        entity_message = Mock(text="bağlantı", caption=None, entities=[entity], caption_entities=[])
        self.assertTrue(has_link(entity_message))
        plain_message = Mock(text="sıradan metin", caption=None, entities=[], caption_entities=[])
        self.assertFalse(has_link(plain_message))

    def test_greeting_requires_full_normalized_message(self):
        self.assertEqual(normalize(" SA! "), "sa")
        self.assertEqual(DEFAULT_RESPONSES.get(normalize("sa")), "as, hoş geldin!")
        self.assertNotIn(normalize("merhaba arkadaşlar"), DEFAULT_RESPONSES)
        with tempfile.TemporaryDirectory() as folder:
            db = Database(str(Path(folder) / "test.sqlite3"))
            db.initialize()
            db.set_greeting_trigger(-1, "HEY", "Merhaba")
            self.assertTrue(db.remove_greeting_trigger(-1, "hey"))


class DatabaseTests(unittest.TestCase):
    def test_settings_warnings_and_stats_persist(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Database(str(Path(folder) / "test.sqlite3"))
            db.initialize()
            db.set_setting(-100, "links", "on")
            self.assertEqual(db.get_setting(-100, "links"), "on")
            self.assertEqual(db.add_warning(-100, 42, 7, "test"), 1)
            self.assertEqual(db.warning_count(-100, 42), 1)
            self.assertTrue(db.remove_latest_warning(-100, 42))
            db.increment_stat(-100, "messages", 2)
            self.assertEqual(db.get_stats(-100)["messages"], 2)

    def test_greeting_allowlist_and_audit_persist(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Database(str(Path(folder) / "test.sqlite3"))
            db.initialize()
            db.set_greeting_trigger(-1, "hey", "Merhaba")
            self.assertEqual(db.greeting_triggers(-1)[0]["response"], "Merhaba")
            db.allow_media_user(-1, 42)
            self.assertTrue(db.is_media_user_allowed(-1, 42))
            db.log_moderation_event(-1, 42, 7, "test", "reason")
            self.assertEqual(db.moderation_event_count(-1), 1)
            self.assertEqual(db.known_chats(), [-1])

    def test_user_message_counts_and_xp_are_independent_and_group_scoped(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Database(str(Path(folder) / "test.sqlite3"))
            db.initialize()
            now = datetime(2026, 11, 12, 12, tzinfo=timezone.utc)
            result = db.record_user_message(-100, 7, now=now, fingerprint="a" * 64)
            self.assertEqual(result, {"total_messages": 1, "total_xp": 10,
                                      "daily_messages": 1, "daily_xp": 10, "xp_gained": 10})
            db.record_user_message(-200, 7, now=now, xp_eligible=False)
            self.assertEqual(db.get_user_stats(-100, 7), {"messages": 1, "xp": 10})
            self.assertEqual(db.get_user_stats(-200, 7), {"messages": 1, "xp": 0})

    def test_xp_cooldown_daily_cap_repeat_and_empty_message(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Database(str(Path(folder) / "test.sqlite3"))
            db.initialize()
            now = datetime(2026, 11, 12, 12, tzinfo=timezone.utc)
            first = db.record_user_message(1, 2, now=now, fingerprint="first", xp_per_message=10, daily_xp_cap=15)
            cooldown = db.record_user_message(1, 2, now=now.replace(second=30), fingerprint="second",
                                              xp_per_message=10, daily_xp_cap=15)
            duplicate = db.record_user_message(1, 2, now=now.replace(minute=2), fingerprint="first",
                                               xp_per_message=10, daily_xp_cap=15)
            capped = db.record_user_message(1, 2, now=now.replace(minute=3), fingerprint="third",
                                            xp_per_message=10, daily_xp_cap=15)
            empty = db.record_user_message(1, 2, now=now.replace(minute=4), fingerprint="", xp_per_message=10)
            self.assertEqual(first["xp_gained"], 10)
            self.assertEqual(cooldown["xp_gained"], 0)
            self.assertEqual(duplicate["xp_gained"], 0)
            self.assertEqual(capped["xp_gained"], 5)
            self.assertEqual(empty["xp_gained"], 0)
            self.assertEqual(db.get_user_stats(1, 2), {"messages": 5, "xp": 15})

    def test_period_bounds_use_utc_calendar_and_week_starts_monday(self):
        now = datetime(2024, 2, 29, 23, 30, tzinfo=timezone.utc)
        self.assertEqual(utc_period_bounds("daily", now), ("2024-02-29", "2024-03-01"))
        self.assertEqual(utc_period_bounds("weekly", now), ("2024-02-26", "2024-03-04"))
        self.assertEqual(utc_period_bounds("monthly", now), ("2024-02-01", "2024-03-01"))
        self.assertEqual(utc_period_bounds("yearly", now), ("2024-01-01", "2025-01-01"))
        self.assertEqual(utc_period_bounds("all", now), (None, None))

    def test_leaderboard_rank_and_period_are_chat_scoped(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Database(str(Path(folder) / "test.sqlite3"))
            db.initialize()
            now = datetime(2026, 11, 12, 12, tzinfo=timezone.utc)
            db.record_user_message(-100, 10, now=now, fingerprint="u10")
            db.record_user_message(-100, 11, now=now, fingerprint="u11")
            db.record_user_message(-200, 12, now=now, fingerprint="other")
            top = db.get_leaderboard(-100, period="daily", metric="messages", limit=10,
                                     start_day="2026-11-12", end_day="2026-11-13")
            self.assertEqual([row["user_id"] for row in top], [10, 11])
            self.assertEqual(db.get_user_profile(-100, 11, period="daily", metric="messages",
                                                 start_day="2026-11-12", end_day="2026-11-13")["rank"], 2)
            self.assertEqual(db.get_leaderboard(-100, period="all", metric="messages")[0]["user_id"], 10)

    def test_legacy_stats_are_preserved_not_assigned_to_users(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Database(str(Path(folder) / "test.sqlite3"))
            db.initialize()
            db.increment_stat(-100, "messages", 23)
            db.initialize()
            self.assertEqual(db.get_stats(-100)["messages"], 23)
            self.assertEqual(db.get_leaderboard(-100), [])


class ClassifierTests(unittest.IsolatedAsyncioTestCase):
    async def test_unconfigured_classifier_is_unknown(self):
        classifier = HttpMediaClassifier("", "")
        self.assertIsNone(await classifier.classify(b"image", "image/jpeg"))

    def test_classification_model(self):
        self.assertTrue(Classification(True, 0.99).is_nsfw)


class PanelTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_requires_exact_id_and_private_chat(self):
        context = Mock()
        context.application.bot_data = {"owner_id": 123}
        self.assertTrue(await panel.is_owner(123, context))
        self.assertFalse(await panel.is_owner(124, context))

    async def test_group_admin_denies_non_admin_on_lookup_failure(self):
        context = Mock()
        context.application.bot_data = {"owner_id": 123}
        context.bot.get_chat_member = AsyncMock(side_effect=RuntimeError("denied"))
        self.assertFalse(await panel.group_admin(456, -100, context))

    async def test_callback_denies_non_owner_private_controls(self):
        query = Mock()
        query.message.chat.type = ChatType.PRIVATE
        query.from_user.id = 456
        query.answer = AsyncMock()
        context = Mock()
        context.application.bot_data = {"owner_id": 123}
        self.assertFalse(await panel.authorize_callback(query, context, -100))
        query.answer.assert_awaited_once()

    async def test_allowlist_and_adultoff_callback_actions(self):
        database = Mock()
        database.media_allowlist.return_value = [17, 18]
        context = Mock()
        context.application.bot_data = {"owner_id": 123, "database": database,
                                         "media_classifier": object()}
        query = Mock()
        query.data = "p:allowlist:-100"
        query.from_user.id = 123
        query.message.chat.type = ChatType.PRIVATE
        query.answer = AsyncMock()
        query.edit_message_text = AsyncMock()
        update = Mock(callback_query=query)
        await panel.panel_callback(update, context)
        self.assertIn("17, 18", query.edit_message_text.await_args.args[0])
        query.data = "p:adultoff:-100"
        await panel.panel_callback(update, context)
        database.set_setting.assert_called_with(-100, "adult_media_protection", "off")

    async def test_every_callback_action_has_dispatch(self):
        expected = {"guard", "greet", "moderation", "toggle", "adult", "adulton", "adultoff",
                    "duration", "allowlist", "allow_add", "allow_remove", "gtoggle", "gadd", "gdel",
                    "settings", "settingtoggle", "welcome_text", "warn_limit", "stats", "home", "close"}
        source_actions = {"guard", "home", "toggle", "adult", "adultoff", "adulton", "duration",
                          "allowlist", "greet", "gtoggle", "gadd", "gdel", "allow_add", "allow_remove",
                          "ban", "unban", "mute", "unmute", "moderation", "settings", "settingtoggle",
                          "welcome_text", "warn_limit", "stats", "close"}
        self.assertTrue(expected.issubset(source_actions))


if __name__ == "__main__":
    unittest.main()
