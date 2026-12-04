"""Persistence and reward rules for player progression."""

import json
from pathlib import Path
import tempfile
import unittest

from game.progression import PlayerProgression


class ProgressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.path = Path(self.temporary_directory.name) / "player_progress.json"
        self.progression = PlayerProgression(self.path)

    def test_completion_awards_documented_speed_and_stealth_rewards_once(self) -> None:
        reward = self.progression.complete_level(1, 60, 0, 3)

        self.assertIsNotNone(reward)
        assert reward is not None
        self.assertEqual(reward.coins_earned, 125)
        self.assertEqual(reward.stars_earned, 5)
        self.assertEqual(reward.key_bonus, 15)
        self.assertEqual(reward.time_bonus, 10)
        self.assertEqual(reward.stealth_bonus, 10)
        self.assertEqual(reward.star_bonus, 60)
        self.assertEqual(reward.alarm_bonus, 10)
        self.assertIsNone(self.progression.complete_level(1, 60, 0, 3))
        self.assertEqual(self.progression.total_coins, 125)
        self.assertEqual(self.progression.total_stars, 5)
        self.assertEqual(self.progression.best_stars_per_level, {1: 5})
        self.assertEqual(self.progression.unlocked_level, 2)

    def test_star_thresholds_and_rewards_use_measured_completion_data(self) -> None:
        reward = self.progression.complete_level(1, 150, 2, 3)

        self.assertIsNotNone(reward)
        assert reward is not None
        self.assertEqual(reward.stars_earned, 4)
        self.assertEqual(reward.time_bonus, 5)
        self.assertEqual(reward.stealth_bonus, 0)
        self.assertEqual(reward.coins_earned, 98)

        slow = PlayerProgression(Path(self.temporary_directory.name) / "slow.json")
        slow_reward = slow.complete_level(1, 181, 3, 2, alarms_triggered=3)
        self.assertIsNotNone(slow_reward)
        assert slow_reward is not None
        self.assertEqual(slow_reward.stars_earned, 1)

    def test_best_rating_records_all_five_measurable_criteria(self) -> None:
        self.assertEqual(
            PlayerProgression.calculate_stars(60, 0, 3, 0),
            5,
        )
        self.assertEqual(
            PlayerProgression.calculate_stars(181, 2, 2, 1),
            1,
        )

    def test_progress_and_tutorial_flag_survive_reload(self) -> None:
        self.progression.complete_level(1, 120, 1, 3)
        self.progression.mark_tutorial_completed()
        self.progression.mark_story_watched()
        self.progression.unlock_district("Downtown Security District")

        loaded = PlayerProgression(self.path)

        self.assertEqual(loaded.unlocked_level, 2)
        self.assertEqual(loaded.current_level, 2)
        self.assertEqual(loaded.highest_completed_level, 1)
        self.assertEqual(loaded.first_completion_rewarded_through, 1)
        self.assertEqual(tuple(loaded.completed_levels), (1,))
        self.assertGreater(loaded.total_coins, 0)
        self.assertGreater(loaded.total_stars, 0)
        self.assertEqual(loaded.best_stars_per_level, {1: 4})
        self.assertEqual(
            loaded.unlocked_districts,
            {"Training Warehouse", "Downtown Security District"},
        )
        self.assertTrue(loaded.tutorial_completed)
        self.assertTrue(loaded.story_watched)

    def test_story_watched_is_saved_once(self) -> None:
        self.progression.mark_story_watched()
        saved = self.path.read_text(encoding="utf-8")
        self.progression.mark_story_watched()

        self.assertEqual(self.path.read_text(encoding="utf-8"), saved)
        self.assertTrue(PlayerProgression(self.path).story_watched)

    def test_current_unlocked_level_can_be_resumed_after_reload(self) -> None:
        self.progression.complete_level(1, 120, 1, 3)
        self.progression.set_current_level(1)

        loaded = PlayerProgression(self.path)

        self.assertEqual(loaded.unlocked_level, 2)
        self.assertEqual(loaded.current_level, 1)

    def test_testing_reset_persists_new_player_state_and_keeps_story_watched(self) -> None:
        self.progression.complete_level(1, 60, 0, 3)
        self.progression.complete_level(2, 60, 0, 3)
        self.progression.mark_tutorial_completed()
        self.progression.mark_story_watched()
        self.progression.unlock_district("Underground Metro")

        self.progression.reset_for_testing()
        loaded = PlayerProgression(self.path)

        self.assertEqual(loaded.current_level, 1)
        self.assertEqual(loaded.unlocked_level, 1)
        self.assertEqual(loaded.highest_completed_level, 0)
        self.assertEqual(loaded.first_completion_rewarded_through, 0)
        self.assertEqual(tuple(loaded.completed_levels), ())
        self.assertEqual(loaded.total_coins, 0)
        self.assertEqual(loaded.total_stars, 0)
        self.assertEqual(loaded.best_stars_per_level, {})
        self.assertEqual(loaded.unlocked_districts, {"Training Warehouse"})
        self.assertFalse(loaded.tutorial_completed)
        self.assertTrue(loaded.story_watched)

        reward = loaded.complete_level(1, 60, 0, 3)
        self.assertIsNotNone(reward)
        saved_again = PlayerProgression(self.path)
        self.assertEqual(saved_again.highest_completed_level, 1)
        self.assertEqual(saved_again.unlocked_level, 2)
        self.assertGreater(saved_again.total_coins, 0)
        self.assertEqual(saved_again.best_stars_per_level, {1: 5})

    def test_corrupted_progress_is_ignored_safely(self) -> None:
        self.path.write_text("{", encoding="utf-8")

        loaded = PlayerProgression(self.path)

        self.assertEqual(loaded.unlocked_level, 1)
        self.assertEqual(loaded.total_coins, 0)
        self.assertFalse(loaded.tutorial_completed)

    def test_nonsequential_completion_and_invalid_statistics_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.progression.complete_level(2, 20, 0, 3)
        with self.assertRaises(ValueError):
            self.progression.complete_level(1, -1, 0, 3)

        self.assertEqual(self.progression.highest_completed_level, 0)

    def test_persistence_keeps_a_compact_contiguous_completion_history(self) -> None:
        for level in range(1, 101):
            self.progression.complete_level(level, 200, 3, 3)

        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(stored["highest_completed_level"], 100)
        self.assertNotIn("completed_levels", stored)
        self.assertEqual(self.progression.unlocked_level, 101)


if __name__ == "__main__":
    unittest.main()
