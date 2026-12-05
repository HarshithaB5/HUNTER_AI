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

    def test_attempt_thresholds_determine_stars_and_rewards(self) -> None:
        self.progression.start_level_attempt(1)
        self.progression.start_level_attempt(1)
        reward = self.progression.complete_level(1, 150, 2, 3)

        self.assertIsNotNone(reward)
        assert reward is not None
        self.assertEqual(reward.stars_earned, 4)
        self.assertEqual(reward.attempts, 2)
        self.assertEqual(reward.time_bonus, 5)
        self.assertEqual(reward.stealth_bonus, 0)
        self.assertEqual(reward.coins_earned, 98)

        slow = PlayerProgression(Path(self.temporary_directory.name) / "slow.json")
        for _ in range(5):
            slow.start_level_attempt(1)
        slow_reward = slow.complete_level(1, 181, 3, 2, alarms_triggered=3)
        self.assertIsNotNone(slow_reward)
        assert slow_reward is not None
        self.assertEqual(slow_reward.stars_earned, 1)

    def test_attempt_star_tiers_cover_all_five_ratings(self) -> None:
        self.assertEqual(
            [PlayerProgression.calculate_stars(attempt) for attempt in range(1, 6)],
            [5, 4, 3, 2, 1],
        )
        with self.assertRaises(ValueError):
            PlayerProgression.calculate_stars(0)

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
        self.assertEqual(loaded.best_stars_per_level, {1: 5})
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

    def test_existing_version_one_save_loads_without_attempt_history(self) -> None:
        self.path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "unlocked_level": 2,
                    "current_level": 2,
                    "highest_completed_level": 1,
                    "first_completion_rewarded_through": 1,
                    "total_coins": 50,
                    "total_stars": 3,
                    "best_stars_per_level": {"1": 3},
                    "tutorial_completed": True,
                    "story_watched": True,
                    "unlocked_districts": ["Training Warehouse"],
                }
            ),
            encoding="utf-8",
        )

        loaded = PlayerProgression(self.path)

        self.assertEqual(loaded.unlocked_level, 2)
        self.assertEqual(loaded.best_stars_per_level, {1: 3})
        self.assertEqual(loaded.attempts_per_level, {})
        self.assertEqual(loaded.level_completion_history, {})
        self.assertTrue(loaded.story_watched)

    def test_current_unlocked_level_can_be_resumed_after_reload(self) -> None:
        self.progression.complete_level(1, 120, 1, 3)
        self.progression.set_current_level(1)

        loaded = PlayerProgression(self.path)

        self.assertEqual(loaded.unlocked_level, 2)
        self.assertEqual(loaded.current_level, 1)

    def test_attempt_counts_persist_and_drive_each_star_tier(self) -> None:
        for attempts, expected_stars in enumerate((5, 4, 3, 2, 1), start=1):
            path = Path(self.temporary_directory.name) / f"attempt-{attempts}.json"
            progression = PlayerProgression(path)
            for _ in range(attempts):
                progression.start_level_attempt(1)
            loaded = PlayerProgression(path)

            self.assertEqual(loaded.attempts_per_level, {1: attempts})
            reward = loaded.complete_level(1, 60, 0, 3)
            self.assertIsNotNone(reward)
            assert reward is not None
            self.assertEqual(reward.stars_earned, expected_stars)
            self.assertEqual(reward.attempts, attempts)

    def test_replay_preserves_best_stars_and_cannot_duplicate_completion_coins(self) -> None:
        self.progression.start_level_attempt(1)
        first_reward = self.progression.complete_level(1, 60, 0, 3)
        self.assertIsNotNone(first_reward)
        original_coins = self.progression.total_coins
        original_total_stars = self.progression.total_stars

        self.progression.start_level_attempt(1)
        replay_reward = self.progression.complete_level(1, 60, 0, 3)
        duplicate_reward = self.progression.complete_level(1, 60, 0, 3)

        self.assertIsNotNone(replay_reward)
        assert replay_reward is not None
        self.assertEqual(replay_reward.stars_earned, 4)
        self.assertEqual(replay_reward.best_stars, 5)
        self.assertEqual(replay_reward.coins_earned, 0)
        self.assertFalse(replay_reward.is_first_completion)
        self.assertIsNone(duplicate_reward)
        self.assertEqual(self.progression.total_coins, original_coins)
        self.assertEqual(self.progression.total_stars, original_total_stars)
        self.assertEqual(self.progression.best_stars_per_level, {1: 5})
        self.assertEqual(
            self.progression.level_completion_history[1]["completion_count"],
            2,
        )

    def test_optional_objective_coins_are_first_completion_only(self) -> None:
        first = self.progression.complete_level(1, 60, 0, 3, bonus_objectives=2)
        self.assertIsNotNone(first)
        assert first is not None
        self.assertEqual(first.objective_bonus, 10)
        self.assertEqual(first.bonus_objectives, 2)
        original_balance = self.progression.total_coins

        self.progression.start_level_attempt(1)
        replay = self.progression.complete_level(1, 60, 0, 3, bonus_objectives=4)

        self.assertIsNotNone(replay)
        assert replay is not None
        self.assertEqual(replay.bonus_objectives, 4)
        self.assertEqual(replay.objective_bonus, 0)
        self.assertEqual(self.progression.total_coins, original_balance)

    def test_testing_reset_persists_new_player_state_and_replays_story(self) -> None:
        self.progression.complete_level(1, 60, 0, 3)
        self.progression.complete_level(2, 60, 0, 3)
        self.progression.mark_tutorial_completed()
        self.progression.mark_story_watched()
        self.progression.unlock_district("Underground Metro")
        learning_path = Path(self.temporary_directory.name) / "monster_learning.json"
        learning_path.write_bytes(b'{"learned": true}')
        learning_before = learning_path.read_bytes()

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
        self.assertEqual(loaded.attempts_per_level, {})
        self.assertEqual(loaded.level_completion_history, {})
        self.assertEqual(loaded.unlocked_districts, {"Training Warehouse"})
        self.assertFalse(loaded.tutorial_completed)
        self.assertFalse(loaded.story_watched)
        self.assertEqual(learning_path.read_bytes(), learning_before)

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
