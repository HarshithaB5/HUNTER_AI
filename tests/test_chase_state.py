"""Regression tests for visible-player detection and chase behavior."""

import unittest

import pygame

from ai.decision_engine import MonsterState
from ai.perception import Perception
from game.monster import Monster
from game.world import World
from learning_test_case import IsolatedLearningTestCase


class ChaseStateTests(IsolatedLearningTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.world = World()

    def test_chase_persists_while_astar_detours_away_from_visible_player(self) -> None:
        monster = Monster(self.world, start_position=(220, 195))
        player = pygame.Rect(0, 0, 24, 24)
        player.center = (260, 208)

        self.assertTrue(
            monster.perception.can_see(
                monster.rect.center,
                player.center,
                monster.facing,
                self.world.walls,
            )
        )
        self.assertFalse(
            monster.pathfinder.line_clear(monster.rect.center, player.center)
        )

        for frame in range(8):
            monster.update(0.05, player, False, frame * 0.05)
            self.assertIs(monster.state, MonsterState.CHASE)
        self.assertIn("Player detected through vision.", monster.decision_log)

    def test_player_behind_wall_does_not_trigger_chase(self) -> None:
        monster = Monster(
            self.world,
            start_position=(300, 280),
            perception=Perception(),
        )
        monster.facing = pygame.Vector2(0, 1)
        player = pygame.Rect(0, 0, 24, 24)
        player.center = (300, 340)

        self.assertFalse(
            monster.perception.can_see(
                monster.rect.center,
                player.center,
                monster.facing,
                self.world.walls,
            )
        )
        monster.update(0.05, player, False, 0.05)
        self.assertIsNot(monster.state, MonsterState.CHASE)

    def test_chase_tracks_moving_player_and_searches_after_sight_is_lost(self) -> None:
        monster = Monster(self.world)
        player = pygame.Rect(0, 0, 24, 24)
        player.center = (460, 150)

        monster.update(0.05, player, False, 0.05)
        self.assertIs(monster.state, MonsterState.CHASE)
        self.assertEqual(monster.target_position, player.center)

        player.center = (480, 160)
        previous_monster_x = monster.rect.centerx
        monster.update(0.05, player, True, 0.10)
        self.assertIs(monster.state, MonsterState.CHASE)
        self.assertEqual(monster.target_position, player.center)
        self.assertGreater(monster.rect.centerx, previous_monster_x)

        last_visible_position = player.center
        player.center = (220, 350)
        monster.update(0.05, player, False, 0.15)
        self.assertIs(monster.state, MonsterState.SEARCH)
        self.assertEqual(
            monster.memory.last_known_player_position,
            last_visible_position,
        )

    def test_visible_player_preempts_investigation(self) -> None:
        monster = Monster(self.world)
        monster.decision_engine.state = MonsterState.INVESTIGATE
        monster.memory.remember_sound((420, 160))
        player = pygame.Rect(0, 0, 24, 24)
        player.center = (460, 150)

        monster.update(0.05, player, False, 0.05)

        self.assertIs(monster.state, MonsterState.CHASE)
        self.assertEqual(monster.target_position, player.center)


if __name__ == "__main__":
    unittest.main()
