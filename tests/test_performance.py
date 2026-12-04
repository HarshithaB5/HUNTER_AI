"""Performance and event-loop regression tests for monster pursuit."""

import unittest

import pygame

from ai.pathfinding import AStarPathfinder
from ai.perception import Perception
from config import (
    MAX_FRAME_TIME,
    MONSTER_CHASE_SPEED,
    MONSTER_INVESTIGATE_SPEED,
    MONSTER_PATROL_SPEED,
    MONSTER_SEARCH_SPEED,
    PATHFINDING_MAX_NODE_EXPANSIONS,
    PLAYER_SPEED,
)
from game.monster import Monster
from game.player import Player
from game.world import World
from main import Game
from learning_test_case import IsolatedLearningTestCase


class DirectionKeys:
    def __init__(self, horizontal: int, vertical: int) -> None:
        self.horizontal = horizontal
        self.vertical = vertical

    def __getitem__(self, key: int) -> bool:
        return {
            pygame.K_d: self.horizontal > 0,
            pygame.K_RIGHT: self.horizontal > 0,
            pygame.K_a: self.horizontal < 0,
            pygame.K_LEFT: self.horizontal < 0,
            pygame.K_s: self.vertical > 0,
            pygame.K_DOWN: self.vertical > 0,
            pygame.K_w: self.vertical < 0,
            pygame.K_UP: self.vertical < 0,
        }.get(key, False)


class PerformanceTests(IsolatedLearningTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.screen = pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls) -> None:
        pygame.quit()

    def test_player_and_monster_speeds_are_comparable_across_states(self) -> None:
        monster = Monster(World())
        self.assertAlmostEqual(PLAYER_SPEED, 135)
        self.assertEqual(monster.patrol_speed, 135)
        self.assertEqual(monster.investigate_speed, 135)
        self.assertEqual(monster.search_speed, 135)
        self.assertEqual(monster.chase_speed, 140)
        self.assertLessEqual(monster.chase_speed - PLAYER_SPEED, 5)

    def test_astar_stops_at_configured_expansion_limit(self) -> None:
        pathfinder = AStarPathfinder(
            World().walls,
            max_node_expansions=25,
        )

        path = pathfinder.find_path((60, 100), (740, 560))

        self.assertEqual(path, [])
        self.assertLessEqual(pathfinder.last_node_expansions, 25)
        self.assertEqual(pathfinder.max_node_expansions, 25)
        self.assertGreaterEqual(pathfinder.last_search_seconds, 0)

    def test_unreachable_target_returns_without_unbounded_search(self) -> None:
        world = World()
        world.walls.append(pygame.Rect(390, 86, 20, 488))
        pathfinder = AStarPathfinder(world.walls)

        path = pathfinder.find_path((100, 200), (700, 200))

        self.assertEqual(path, [])
        self.assertLessEqual(
            pathfinder.last_node_expansions,
            PATHFINDING_MAX_NODE_EXPANSIONS,
        )

    def test_sixty_seconds_of_rapid_escape_stays_bounded(self) -> None:
        world = World()
        player = Player()
        monster = Monster(
            world,
            start_position=(400, 270),
            perception=Perception(),
        )
        frame_time = 1 / 60
        directions = (
            DirectionKeys(1, 0),
            DirectionKeys(0, -1),
            DirectionKeys(-1, 0),
            DirectionKeys(0, 1),
        )
        frames = round(60 / frame_time)

        for frame in range(frames):
            direction = directions[(frame // 6) % len(directions)]
            player.update(
                frame_time,
                pygame.Vector2(
                    int(direction[pygame.K_d] or direction[pygame.K_RIGHT])
                    - int(direction[pygame.K_a] or direction[pygame.K_LEFT]),
                    int(direction[pygame.K_s] or direction[pygame.K_DOWN])
                    - int(direction[pygame.K_w] or direction[pygame.K_UP]),
                ),
                world.walls,
            )
            monster.update(
                frame_time,
                player.rect,
                True,
                (frame + 1) * frame_time,
            )
            self.assertLessEqual(
                monster.pathfinder.last_node_expansions,
                PATHFINDING_MAX_NODE_EXPANSIONS,
            )

        self.assertEqual(frames, 3600)
        self.assertLessEqual(
            monster.pathfinder.find_path_calls,
            1 + 60 / 0.3 + 1,
        )
        self.assertLess(monster.pathfinder.max_search_seconds_observed, 1.0)
        print(
            "60s stress: "
            f"{monster.pathfinder.find_path_calls} A* calls, "
            f"{monster.pathfinder.max_node_expansions_observed} max expansions, "
            f"{monster.pathfinder.max_search_seconds_observed:.6f}s max A* time"
        )

    def test_events_and_rendering_continue_during_chase(self) -> None:
        game = Game(self.screen)
        game.monster.rect.center = (400, 220)
        game.player.rect.center = (470, 220)
        processed_events = 0
        rendered_frames = 0
        frame_time = 1 / 60

        for frame in range(180):
            pygame.event.post(pygame.event.Event(pygame.USEREVENT))
            for event in pygame.event.get():
                if event.type == pygame.USEREVENT:
                    processed_events += 1
            game.update(frame_time, DirectionKeys(1, 0))
            game.draw()
            rendered_frames += 1

        self.assertEqual(processed_events, 180)
        self.assertEqual(rendered_frames, 180)
        self.assertEqual(game.monster.state.value, "CHASE")
        self.assertLessEqual(frame_time, MAX_FRAME_TIME)


if __name__ == "__main__":
    unittest.main()
