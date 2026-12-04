"""Regression tests for monster speed, route following, and stuck recovery."""

import unittest

import pygame

from ai.decision_engine import MonsterState
from ai.perception import Perception
from config import MONSTER_CHASE_SPEED, MONSTER_PATROL_SPEED
from game.monster import Monster
from game.player import Player
from game.world import World
from main import Game
from learning_test_case import IsolatedLearningTestCase


class NoKeys:
    def __getitem__(self, key: int) -> bool:
        return False


class RightKey:
    def __getitem__(self, key: int) -> bool:
        return key == pygame.K_d


class MonsterRecoveryTests(IsolatedLearningTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.screen = pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls) -> None:
        pygame.quit()

    def test_chase_speed_is_faster_and_consistent_across_frame_rates(self) -> None:
        self.assertGreater(MONSTER_CHASE_SPEED, MONSTER_PATROL_SPEED)

        def distance_after(duration: float, frame_time: float) -> int:
            monster = Monster(
                World(),
                start_position=(350, 220),
                perception=Perception(vision_radius=400),
            )
            player = pygame.Rect(0, 0, 24, 24)
            player.center = (450, 220)
            steps = round(duration / frame_time)
            for frame in range(steps):
                monster.update(frame_time, player, False, frame * frame_time)
            self.assertIs(monster.state, MonsterState.CHASE)
            self.assertEqual(monster.speed, MONSTER_CHASE_SPEED)
            return monster.rect.centerx - 350

        distance_60_fps = distance_after(0.2, 1 / 60)
        distance_30_fps = distance_after(0.2, 1 / 30)

        self.assertAlmostEqual(distance_60_fps, MONSTER_CHASE_SPEED * 0.2, delta=2)
        self.assertAlmostEqual(distance_30_fps, MONSTER_CHASE_SPEED * 0.2, delta=2)
        self.assertAlmostEqual(distance_60_fps, distance_30_fps, delta=1)

    def test_monster_tracks_player_changing_direction(self) -> None:
        monster = Monster(World(), start_position=(400, 220))
        player = pygame.Rect(0, 0, 24, 24)
        player.center = (470, 220)
        monster.update(0.05, player, True, 0.05)

        player.center = (470, 260)
        previous_y = monster.rect.centery
        monster.update(0.1, player, True, 0.15)

        self.assertIs(monster.state, MonsterState.CHASE)
        self.assertEqual(monster.target_position, player.center)
        self.assertGreater(monster.rect.centery, previous_y)

    def test_monster_routes_around_wall_and_recovers_from_stall(self) -> None:
        world = World()
        monster = Monster(
            world,
            start_position=(300, 270),
            perception=Perception(vision_radius=1, hearing_radius=0),
        )
        monster.decision_engine.state = MonsterState.INVESTIGATE
        monster.memory.remember_sound((300, 340))
        player = pygame.Rect(0, 0, 24, 24)
        player.center = (700, 550)
        start = monster.rect.center

        for frame in range(50):
            monster.update(0.05, player, False, frame * 0.05)
            self.assertFalse(
                any(monster.rect.colliderect(wall) for wall in world.walls),
                f"monster collided with a wall on frame {frame}",
            )

        self.assertGreater(
            pygame.Vector2(monster.rect.center).distance_to(start),
            30,
        )
        self.assertGreater(monster._route_recalculations, 0)

    def test_stuck_recovery_tries_an_alternative_instead_of_reusing_route(self) -> None:
        monster = Monster(World(), start_position=(400, 150))
        player = pygame.Rect(0, 0, 24, 24)
        player.center = (500, 150)
        monster._move_toward = lambda frame_time, target: None  # type: ignore[method-assign]

        for frame in range(40):
            monster.update(0.05, player, False, frame * 0.05)

        self.assertGreaterEqual(monster._stuck_recoveries, 2)
        self.assertGreater(monster._route_recalculations, 2)
        self.assertTrue(monster._failed_waypoint_nodes)
        self.assertTrue(monster.path)

    def test_dynamic_obstacle_invalidates_cached_route(self) -> None:
        world = World()
        monster = Monster(
            world,
            start_position=(300, 270),
            perception=Perception(vision_radius=1, hearing_radius=0),
        )
        monster.decision_engine.state = MonsterState.INVESTIGATE
        monster.memory.remember_sound((300, 340))
        player = pygame.Rect(0, 0, 24, 24)
        player.center = (700, 550)
        monster.update(0.05, player, False, 0.05)

        original_first_waypoint = monster.path[0]
        original_recalculations = monster._route_recalculations
        world.walls.append(
            pygame.Rect(
                original_first_waypoint[0] - 15,
                original_first_waypoint[1] - 15,
                30,
                30,
            )
        )

        monster.update(0.05, player, False, 0.1)
        monster.update(0.05, player, False, 0.4)

        self.assertGreater(monster._route_recalculations, original_recalculations)
        self.assertNotEqual(monster.path[0], original_first_waypoint)
        self.assertFalse(any(monster.rect.colliderect(wall) for wall in world.walls))

    def test_investigate_and_search_states_keep_their_speeds(self) -> None:
        monster = Monster(
            World(),
            start_position=(300, 270),
            perception=Perception(vision_radius=1, hearing_radius=0),
        )
        player = pygame.Rect(0, 0, 24, 24)
        player.center = (700, 550)
        monster.decision_engine.state = MonsterState.INVESTIGATE
        monster.memory.remember_sound((300, 340))
        monster.update(0, player, False, 0)
        self.assertIs(monster.state, MonsterState.INVESTIGATE)
        self.assertEqual(monster.speed, monster.investigate_speed)

        monster.rect.center = (300, 340)
        monster.update(0, player, False, 0.1)
        self.assertIs(monster.state, MonsterState.SEARCH)
        self.assertEqual(monster.speed, monster.search_speed)

    def test_capture_restart_keys_and_progression_still_work(self) -> None:
        game = Game(self.screen)
        game.monster.rect.center = game.player.rect.center
        game.update(0, NoKeys())
        self.assertTrue(game.game_over)

        game.reset()
        self.assertFalse(game.game_over)
        for level_number in range(1, 5):
            for key in game.collectibles.keys:
                game.player.rect.center = key.rect.center
                game.update(0, NoKeys())
            self.assertEqual(game.collectibles.collected_count, 3)

            game.monster.rect.center = (400, 150)
            game.player.rect.left = game.world.exit_rect.left - game.player.rect.width
            game.player.rect.centery = game.world.exit_rect.centery
            game.update(0.05, RightKey())

            self.assertTrue(game.level_transition)
            game.handle_enter()
            for _ in range(100):
                game.update(0.05, NoKeys())
                if game.level_number != level_number:
                    break
            self.assertEqual(game.level_number, level_number + 1)
        self.assertFalse(game.game_over)

    def test_player_stops_at_world_wall(self) -> None:
        world = World()
        player = Player()
        wall = next(
            wall
            for wall in world.walls
            if wall.x == 240 and wall.top <= 320 < wall.bottom
        )
        player.rect.center = (225, 320)

        for _ in range(20):
            player.update(0.05, pygame.Vector2(1, 0), world.walls)

        self.assertEqual(player.rect.right, wall.left)


if __name__ == "__main__":
    unittest.main()
