import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

from deep4c_bot.database import Database, level_for_xp, total_xp_for_level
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
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.db = Database(str(Path(self.folder.name) / "test.sqlite3"))
        self.db.initialize()

    def tearDown(self):
        self.folder.cleanup()

    def test_settings_warnings_and_stats_persist(self):
        self.db.set_setting(-100, "links", "on")
        self.assertEqual(self.db.get_setting(-100, "links"), "on")
        self.assertEqual(self.db.add_warning(-100, 42, 7, "test"), 1)
        self.assertEqual(self.db.warning_count(-100, 42), 1)
        self.assertTrue(self.db.remove_latest_warning(-100, 42))
        self.db.increment_stat(-100, "messages", 2)
        self.assertEqual(self.db.get_stats(-100)["messages"], 2)

    def test_xp_profile_persists_and_cooldown_is_per_user_and_chat(self):
        first = self.db.award_xp(-100, 42, 10, "Samet", "Samet Duru", 1000)
        self.assertEqual(first["total_xp"], 10)
        self.assertIsNone(self.db.award_xp(-100, 42, 10, "Samet", "Samet Duru", 1059))
        second = self.db.award_xp(-100, 42, 7, "Samet", "Samet Duru", 1060)
        self.assertEqual(second["total_xp"], 17)
        other_chat = self.db.award_xp(-200, 42, 8, "Samet", "Samet Duru", 1001)
        other_user = self.db.award_xp(-100, 43, 9, "elif", "Elif", 1001)
        self.assertEqual(other_chat["total_xp"], 8)
        self.assertEqual(other_user["total_xp"], 9)
        self.assertEqual(self.db.get_xp_profile(-100, 42)["total_xp"], 17)

    def test_xp_validates_award_range(self):
        for amount in (0, 4, 16, 100):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                self.db.award_xp(-100, 1, amount, "", "User", 1000)

    def test_username_lookup_and_group_leaderboard(self):
        self.db.award_xp(-100, 1, 12, "first", "First User", 1000)
        self.db.award_xp(-100, 2, 15, "second", "Second User", 1000)
        self.db.award_xp(-200, 3, 15, "other", "Other Chat", 1000)
        found = self.db.find_xp_profile_by_username(-100, "@FIRST")
        self.assertEqual(found["user_id"], 1)
        self.assertEqual([row["user_id"] for row in self.db.top_xp_profiles(-100, 10)], [2, 1])
        self.assertIsNone(self.db.find_xp_profile_by_username(-100, "missing"))

    def test_cumulative_level_thresholds(self):
        self.assertEqual(level_for_xp(0), 1)
        self.assertEqual(level_for_xp(99), 1)
        self.assertEqual(level_for_xp(100), 2)
        self.assertEqual(level_for_xp(299), 2)
        self.assertEqual(level_for_xp(300), 3)
        self.assertEqual(level_for_xp(600), 4)
        for level in range(1, 20):
            self.assertEqual(level_for_xp(total_xp_for_level(level)), level)
            self.assertEqual(level_for_xp(total_xp_for_level(level + 1) - 1), level)

    def test_milestone_is_claimed_once_and_xp_is_not_consumed(self):
        # 100 awards of 10 XP reach level 5 (1000 cumulative XP).
        result = None
        now = 1000.0
        for _ in range(100):
            result = self.db.award_xp(-100, 42, 10, "samet", "Samet", now)
            now += 61
        self.assertEqual(result["total_xp"], 1000)
        self.assertEqual(result["level"], 5)
        self.assertEqual(result["milestones"], [5])
        self.assertEqual(self.db.get_xp_profile(-100, 42)["total_xp"], 1000)
        next_award = self.db.award_xp(-100, 42, 10, "samet", "Samet", now)
        self.assertEqual(next_award["milestones"], [])

    def test_concurrent_xp_awards_respect_atomic_cooldown(self):
        def award(index):
            return self.db.award_xp(-100, 42, 5 + index % 11, "samet", "Samet", 1000)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(award, range(12)))
        accepted = [result for result in results if result is not None]
        rejected = [result for result in results if result is None]
        self.assertEqual(len(accepted), 1)
        self.assertEqual(len(rejected), 11)
        self.assertEqual(self.db.get_xp_profile(-100, 42)["total_xp"], accepted[0]["awarded"])
    def test_initialize_preserves_existing_tables_and_xp(self):
        self.db.set_setting(-100, "welcome_text", "Merhaba")
        self.db.award_xp(-100, 42, 10, "samet", "Samet", 1000)
        self.db.initialize()
        self.assertEqual(self.db.get_setting(-100, "welcome_text"), "Merhaba")
        self.assertEqual(self.db.get_xp_profile(-100, 42)["total_xp"], 10)
        self.assertEqual(self.db.get_stats(-100)["messages"], 0)


if __name__ == "__main__":
    unittest.main()
