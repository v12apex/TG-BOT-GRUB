import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from deep4c_bot.database import Database
from deep4c_bot.media_moderation import Classification, HttpMediaClassifier
from deep4c_bot.utils import has_link, parse_duration
from deep4c_bot.greetings import normalize, DEFAULT_RESPONSES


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


class ClassifierTests(unittest.IsolatedAsyncioTestCase):
    async def test_unconfigured_classifier_is_unknown(self):
        classifier = HttpMediaClassifier("", "")
        self.assertIsNone(await classifier.classify(b"image", "image/jpeg"))

    def test_classification_model(self):
        self.assertTrue(Classification(True, 0.99).is_nsfw)


if __name__ == "__main__":
    unittest.main()
