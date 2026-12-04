"""Regression tests for monster movement after losing visual contact."""

import unittest

import pygame

from ai.decision_engine import DecisionEngine, MonsterState
from ai.memory import MonsterMemory
from ai.perception import Perception
from config import MONSTER_SEARCH_TIMEOUT
from game.monster import Monster
from game.world import World
from learning_test_case import IsolatedLearningTestCase
from main import Game


class SearchBehaviorTests(IsolatedLearningTestCase):
    def setUp(self) -> None:
        super().setUp()
        pygame.init()
        self.world = World()
        self.player = pygame.Rect(0, 0, 24, 24)

    def tearDown(self) -> None:
        pygame.quit()

    def test_lost_sight_moves_toward_last_known_position(self) -> None:
        monster = Monster(self.world, start_position=(400, 150))
        self.player.center = (450, 150)
        monster.update(0.05, self.player, False, 0.05)
        last_known = self.player.center
        self.player.center = (700, 550)
        start = pygame.Vector2(monster.rect.center)

        for frame in range(10):
            monster.update(0.05, self.player, False, 0.1 + frame * 0.05)

        self.assertIs(monster.state, MonsterState.SEARCH)
        self.assertEqual(monster.memory.last_known_player_position, last_known)
        self.assertLess(
            pygame.Vector2(monster.rect.center).distance_to(last_known),
            start.distance_to(last_known),
        )

    def test_search_skips_unreachable_target_and_keeps_moving(self) -> None:
        monster = Monster(self.world, start_position=(400, 150))
        self.player.center = (450, 150)
        monster.update(0.05, self.player, False, 0.05)
        self.player.center = (700, 550)

        for frame in range(70):
            monster.update(0.05, self.player, False, 0.1 + frame * 0.05)

        self.assertIs(monster.state, MonsterState.SEARCH)
        self.assertNotEqual(monster.target_position, (498, 150))
        self.assertGreater(len(monster.memory.previous_search_locations), 1)

        start = pygame.Vector2(monster.rect.center)
        for frame in range(10):
            monster.update(0.05, self.player, False, 3.6 + frame * 0.05)
        self.assertGreater(
            pygame.Vector2(monster.rect.center).distance_to(start),
            10,
        )

    def test_sound_without_vision_starts_investigation_and_moves(self) -> None:
        monster = Monster(
            self.world,
            start_position=(300, 280),
            perception=Perception(
                vision_radius=280,
                field_of_view_degrees=90,
                hearing_radius=220,
            ),
        )
        monster.facing = pygame.Vector2(0, 1)
        self.player.center = (300, 340)
        self.assertFalse(
            monster.perception.can_see(
                monster.rect.center,
                self.player.center,
                monster.facing,
                self.world.walls,
            )
        )
        start = pygame.Vector2(monster.rect.center)

        for frame in range(10):
            monster.update(0.05, self.player, True, 0.05 + frame * 0.05)

        self.assertIs(monster.state, MonsterState.INVESTIGATE)
        self.assertIsNotNone(monster.memory.previous_sound_location)
        self.assertGreater(
            pygame.Vector2(monster.rect.center).distance_to(start),
            10,
        )

    def test_search_timeout_returns_to_patrol(self) -> None:
        memory = MonsterMemory()
        engine = DecisionEngine(((120, 145), (400, 145)), memory)
        engine.update(
            (400, 150),
            (420, 150),
            0.0,
            player_visible=True,
            sound_location=None,
        )
        engine.update(
            (400, 150),
            (700, 550),
            0.1,
            player_visible=False,
            sound_location=None,
        )

        before_timeout = engine.update(
            (400, 150),
            (700, 550),
            0.1 + MONSTER_SEARCH_TIMEOUT - 0.01,
            player_visible=False,
            sound_location=None,
        )
        after_timeout = engine.update(
            (400, 150),
            (700, 550),
            0.1 + MONSTER_SEARCH_TIMEOUT,
            player_visible=False,
            sound_location=None,
        )

        self.assertIs(before_timeout.state, MonsterState.SEARCH)
        self.assertIs(after_timeout.state, MonsterState.PATROL)
        self.assertIsNotNone(after_timeout.target)

    def test_monster_moves_again_after_search_timeout(self) -> None:
        monster = Monster(
            self.world,
            start_position=(400, 150),
            perception=Perception(),
        )
        monster.decision_engine.search_timeout = 0.5
        self.player.center = (450, 150)
        monster.update(0.05, self.player, False, 0.05)
        self.player.center = (700, 550)

        for frame in range(20):
            monster.update(0.05, self.player, False, 0.1 + frame * 0.05)

        self.assertIs(monster.state, MonsterState.PATROL)
        position_after_timeout = pygame.Vector2(monster.rect.center)
        for frame in range(10):
            monster.update(0.05, self.player, False, 1.2 + frame * 0.05)
        self.assertGreater(
            pygame.Vector2(monster.rect.center).distance_to(position_after_timeout),
            10,
        )

    def test_adapt_state_uses_learned_counter_sweep_target(self) -> None:
        monster = Monster(
            self.world,
            start_position=(400, 150),
            perception=Perception(vision_radius=1, hearing_radius=0),
        )
        monster.adaptive_learning.record_hiding_location((450, 150), 501, 0.0)
        monster.decision_engine.state = MonsterState.CHASE
        monster.memory.remember_player((450, 150), 0.0)
        self.player.center = (700, 550)

        monster.update(0.05, self.player, False, 1.1)

        self.assertIs(monster.state, MonsterState.ADAPT)
        self.assertEqual(monster.target_position, (440, 200))
        self.assertGreater(monster.pathfinder.find_path_calls, 0)

    def test_game_reset_learning_clears_data_and_debug_draws(self) -> None:
        screen = pygame.display.set_mode((800, 600))
        game = Game(screen)
        learner = game.monster.adaptive_learning
        learner.record_hiding_location((600, 150), 1, 0.0)
        self.assertGreater(learner.location_count, 0)

        game.reset_learning()
        game.debug_mode = True
        game.draw()

        self.assertEqual(learner.location_count, 0)
        self.assertFalse(learner.path.exists())

    def test_patrol_keeps_moving_without_player_clues(self) -> None:
        monster = Monster(
            self.world,
            start_position=(400, 150),
            perception=Perception(vision_radius=1, hearing_radius=0),
        )
        self.player.center = (700, 550)
        start = pygame.Vector2(monster.rect.center)

        for frame in range(60):
            monster.update(0.05, self.player, False, frame * 0.05)

        self.assertIs(monster.state, MonsterState.PATROL)
        self.assertGreater(
            pygame.Vector2(monster.rect.center).distance_to(start),
            50,
        )


if __name__ == "__main__":
    unittest.main()
