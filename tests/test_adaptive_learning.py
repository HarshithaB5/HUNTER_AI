"""Tests for persisted hiding-location learning and adaptive search choices."""

from pathlib import Path
import tempfile
import unittest

import pygame

from ai.adaptive_learning import AdaptiveLearning
from ai.decision_engine import DecisionEngine, MonsterState
from ai.memory import MonsterMemory
from ai.perception import Perception
from game.monster import Monster
from game.world import World


class AdaptiveLearningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.path = Path(self.temporary_directory.name) / "learning.json"
        self.learning = AdaptiveLearning(self.path)

    def test_records_hiding_area_and_increases_priority_on_repeat(self) -> None:
        first = self.learning.record_hiding_location((600, 150), 1, 0.0)
        repeated = self.learning.record_hiding_location((620, 155), 2, 1.1)

        self.assertIsNotNone(first)
        self.assertIsNotNone(repeated)
        self.assertEqual(self.learning.location_count, 1)
        self.assertEqual(repeated.observations, 2)
        self.assertEqual(repeated.score, 2.0)
        self.assertEqual(repeated.label, "eastern corridor")
        self.assertEqual(self.learning.ranked_locations(minimum_score=2.0)[0], repeated)

    def test_duplicate_or_rapid_observations_do_not_inflate_frequency(self) -> None:
        self.learning.record_hiding_location((600, 150), 4, 1.0)
        duplicate = self.learning.record_hiding_location((600, 150), 4, 1.1)
        rapid_repeat = self.learning.record_hiding_location((600, 150), 5, 1.5)

        self.assertIsNone(duplicate)
        self.assertIsNone(rapid_repeat)
        self.assertEqual(self.learning.area_for((600, 150)).observations, 1)

    def test_failed_search_lowers_relative_priority(self) -> None:
        self.learning.record_hiding_location((600, 150), 1, 0.0)
        self.learning.record_hiding_location((600, 150), 2, 1.1)

        area = self.learning.record_unsuccessful_search((620, 155))

        self.assertEqual(area.score, 1.5)
        self.assertEqual(self.learning.ranked_locations(minimum_score=2.0), [])

    def test_saves_and_loads_scores(self) -> None:
        self.learning.record_hiding_location((600, 150), 1, 0.0)
        self.learning.record_hiding_location((600, 150), 2, 1.1)
        loaded = AdaptiveLearning(self.path)

        self.assertEqual(loaded.area_for((600, 150)).score, 2.0)

    def test_missing_empty_and_corrupted_files_are_safe(self) -> None:
        self.assertEqual(self.learning.location_count, 0)
        self.path.write_text("", encoding="utf-8")
        self.assertEqual(AdaptiveLearning(self.path).location_count, 0)
        self.path.write_text("{broken json", encoding="utf-8")

        with self.assertLogs("ai.adaptive_learning", level="WARNING"):
            loaded = AdaptiveLearning(self.path)

        self.assertEqual(loaded.location_count, 0)

    def test_reset_clears_and_removes_persisted_learning(self) -> None:
        self.learning.record_hiding_location((600, 150), 1, 0.0)
        self.assertTrue(self.path.exists())

        self.learning.reset()

        self.assertEqual(self.learning.location_count, 0)
        self.assertFalse(self.path.exists())


class AdaptiveDecisionTests(unittest.TestCase):
    def setUp(self) -> None:
        pygame.init()
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.path = Path(self.temporary_directory.name) / "learning.json"
        self.learning = AdaptiveLearning(self.path)
        self.world = World()
        self.player = pygame.Rect(0, 0, 24, 24)

    def tearDown(self) -> None:
        pygame.quit()

    def test_lost_sight_records_once_across_search_frames(self) -> None:
        memory = MonsterMemory()
        engine = DecisionEngine(
            ((120, 145), (400, 145)),
            memory,
            learning=self.learning,
        )
        engine.update(
            (400, 150),
            (450, 150),
            0.0,
            player_visible=True,
            sound_location=None,
        )
        engine.update(
            (400, 150),
            (700, 550),
            1.1,
            player_visible=False,
            sound_location=None,
        )
        for frame in range(20):
            engine.update(
                (400, 150),
                (700, 550),
                1.2 + frame * 0.05,
                player_visible=False,
                sound_location=None,
            )

        self.assertIs(engine.state, MonsterState.SEARCH)
        self.assertEqual(self.learning.location_count, 1)
        self.assertEqual(self.learning.area_for((450, 150)).observations, 1)

    def test_repeated_location_enters_adapt_and_uses_astar_counter_sweep(self) -> None:
        self.learning.record_hiding_location((600, 150), 1, 0.0)
        self.learning.record_hiding_location((600, 150), 2, 1.1)
        monster = Monster(
            self.world,
            start_position=(400, 150),
            perception=Perception(),
            adaptive_learning=self.learning,
        )
        self.player.center = (420, 150)
        monster.update(0.05, self.player, False, 3.0)
        self.player.center = (700, 550)
        starting_distance = pygame.Vector2(monster.rect.center).distance_to(
            (600, 200)
        )

        monster.update(0.05, self.player, False, 3.1)

        anchor = self.learning.highest_priority_location.position
        self.assertIs(monster.state, MonsterState.ADAPT)
        self.assertEqual(
            monster.target_position,
            (anchor[0], anchor[1] + DecisionEngine.ADAPT_SWEEP_OFFSETS[0][1]),
        )
        self.assertIn("counter-sweep", monster.decision_engine.adaptive_strategy)
        self.assertGreater(monster.pathfinder.find_path_calls, 0)
        self.assertLess(
            pygame.Vector2(monster.rect.center).distance_to((600, 200)),
            starting_distance,
        )
        self.assertTrue(any("entering ADAPT" in entry for entry in monster.decision_log))

    def test_unreachable_adaptive_flank_is_skipped_by_astar(self) -> None:
        self.world.walls.append(pygame.Rect(390, 86, 20, 488))
        self.learning.record_hiding_location((700, 200), 1, 0.0)
        self.learning.record_hiding_location((700, 200), 2, 1.1)
        monster = Monster(
            self.world,
            start_position=(200, 200),
            perception=Perception(vision_radius=1, hearing_radius=0),
            adaptive_learning=self.learning,
        )
        monster.decision_engine.state = MonsterState.CHASE
        monster.memory.remember_player((700, 200), 0.0)
        self.player.center = (700, 200)

        monster.update(0.05, self.player, False, 2.2)

        self.assertIs(monster.state, MonsterState.ADAPT)
        self.assertGreater(monster.pathfinder.find_path_calls, 0)
        self.assertNotEqual(monster.target_position, (680, 280))
        self.assertTrue(
            any("A* could not reach adaptive flank" in entry
                for entry in monster.decision_log)
        )

    def test_high_priority_learned_area_enters_adapt(self) -> None:
        self.learning.record_hiding_location((600, 150), 101, 0.0)
        self.learning.record_hiding_location((600, 150), 102, 1.1)
        engine = DecisionEngine(
            ((120, 145), (400, 145)),
            learning=self.learning,
        )
        engine.update(
            (400, 150),
            (450, 150),
            2.2,
            player_visible=True,
            sound_location=None,
        )

        decision = engine.update(
            (400, 150),
            (700, 550),
            2.3,
            player_visible=False,
            sound_location=None,
        )

        self.assertIs(decision.state, MonsterState.ADAPT)
        self.assertEqual(decision.target, (600, 200))
        self.assertTrue(
            any("met the adaptation threshold" in entry for entry in engine.decision_log)
        )

    def test_visible_player_immediately_preempts_adapt(self) -> None:
        engine = DecisionEngine(((120, 145), (400, 145)), learning=self.learning)
        self.learning.record_hiding_location((450, 150), 501, 0.0)
        engine.update(
            (400, 150),
            (450, 150),
            1.0,
            player_visible=True,
            sound_location=None,
        )
        engine.update(
            (400, 150),
            (700, 550),
            1.1,
            player_visible=False,
            sound_location=None,
        )
        self.assertIs(engine.state, MonsterState.ADAPT)

        decision = engine.update(
            (410, 150),
            (500, 150),
            1.2,
            player_visible=True,
            sound_location=None,
        )

        self.assertIs(decision.state, MonsterState.CHASE)
        self.assertEqual(decision.target, (500, 150))
        self.assertTrue(
            any("ADAPT ended because the player became visible" in entry
                for entry in engine.decision_log)
        )

    def test_adapt_finishes_counter_sweep_and_resumes_search(self) -> None:
        engine = DecisionEngine(((120, 145), (400, 145)), learning=self.learning)
        self.learning.record_hiding_location((450, 150), 601, 0.0)
        engine.update(
            (400, 150),
            (450, 150),
            1.0,
            player_visible=True,
            sound_location=None,
        )
        decision = engine.update(
            (400, 150),
            (700, 550),
            1.1,
            player_visible=False,
            sound_location=None,
        )
        now = 1.2

        while decision.state is MonsterState.ADAPT:
            self.assertIsNotNone(decision.target)
            decision = engine.update(
                decision.target,
                (700, 550),
                now,
                player_visible=False,
                sound_location=None,
            )
            now += 0.1

        self.assertIs(decision.state, MonsterState.SEARCH)
        self.assertNotEqual(decision.target, engine._adaptive_anchor)
        self.assertTrue(
            any("ADAPT ended:" in entry for entry in engine.decision_log)
        )

    def test_adapt_timeout_returns_to_patrol(self) -> None:
        engine = DecisionEngine(
            ((120, 145), (400, 145)),
            learning=self.learning,
            search_timeout=0.2,
        )
        self.learning.record_hiding_location((450, 150), 701, 0.0)
        engine.update(
            (400, 150),
            (450, 150),
            1.0,
            player_visible=True,
            sound_location=None,
        )
        engine.update(
            (400, 150),
            (700, 550),
            1.1,
            player_visible=False,
            sound_location=None,
        )

        decision = engine.update(
            (400, 150),
            (700, 550),
            1.31,
            player_visible=False,
            sound_location=None,
        )

        self.assertIs(decision.state, MonsterState.PATROL)
        self.assertTrue(
            any("ADAPT ended when the search timer expired" in entry
                for entry in engine.decision_log)
        )

    def test_resetting_learning_during_adapt_resumes_ordinary_search(self) -> None:
        engine = DecisionEngine(((120, 145), (400, 145)), learning=self.learning)
        self.learning.record_hiding_location((450, 150), 801, 0.0)
        engine.update(
            (400, 150),
            (450, 150),
            1.0,
            player_visible=True,
            sound_location=None,
        )
        engine.update(
            (400, 150),
            (700, 550),
            1.1,
            player_visible=False,
            sound_location=None,
        )
        self.assertIs(engine.state, MonsterState.ADAPT)

        self.learning.reset()
        engine.reset_adaptive_search()
        decision = engine.update(
            (400, 150),
            (700, 550),
            1.2,
            player_visible=False,
            sound_location=None,
        )

        self.assertIs(decision.state, MonsterState.SEARCH)
        self.assertIsNotNone(decision.target)
        self.assertEqual(self.learning.location_count, 0)

    def test_completed_unsuccessful_search_lowers_learned_score(self) -> None:
        self.learning.record_hiding_location((600, 150), 1, 0.0)
        self.learning.record_hiding_location((600, 150), 2, 1.1)
        memory = MonsterMemory()
        engine = DecisionEngine(
            ((120, 145), (400, 145)),
            memory,
            learning=self.learning,
            search_timeout=1.0,
        )
        engine.update(
            (400, 150),
            (420, 150),
            3.0,
            player_visible=True,
            sound_location=None,
        )
        selected = engine.update(
            (400, 150),
            (700, 550),
            3.1,
            player_visible=False,
            sound_location=None,
        ).target
        engine.update(
            selected,
            (700, 550),
            3.2,
            player_visible=False,
            sound_location=None,
        )

        engine.update(
            (500, 300),
            (700, 550),
            4.2,
            player_visible=False,
            sound_location=None,
        )

        self.assertEqual(self.learning.area_for((600, 150)).score, 1.5)
        self.assertTrue(
            any(
                "Search priority updated from previous encounters" in message
                for message in engine.decision_log
            )
        )


if __name__ == "__main__":
    unittest.main()
