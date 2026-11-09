import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from deep4c_bot.database import Database
from deep4c_bot.utils import has_link, parse_duration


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


if __name__ == "__main__":
    unittest.main()
