"""Power-up timing, reachability, and player/police integration regressions."""

import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from ai.perception import Perception
from game.objectives import OptionalObjectiveKind, OptionalObjectives
from game.player import Player
from game.powerups import POWER_UP_ORDER, PowerUpInventory, PowerUpKind
from game.world import World
from learning_test_case import IsolatedLearningTestCase
from main import Game


class PowerUpUnitTests(unittest.TestCase):
    def test_all_pickups_grant_limited_charges_and_effects_expire(self) -> None:
        positions = tuple((100 + index * 40, 100) for index in range(5))
        inventory = PowerUpInventory(positions, level_number=3)

        for pickup in inventory.pickups:
            player_rect = pygame.Rect(0, 0, 24, 24)
            player_rect.center = pickup.rect.center
            self.assertEqual(inventory.collect_touching(player_rect), (pickup.kind,))
            self.assertEqual(inventory.charges[pickup.kind], 1)

        for kind in POWER_UP_ORDER:
            if kind is PowerUpKind.SECURITY_KEYCARD:
                self.assertFalse(inventory.activate(kind))
                self.assertTrue(inventory.use_keycard())
                continue
            self.assertTrue(inventory.activate(kind))
            self.assertGreater(inventory.remaining[kind], 0)
        inventory.update(7.0)
        self.assertTrue(
            all(
                remaining == 0
                for kind, remaining in inventory.remaining.items()
                if kind is not PowerUpKind.SECURITY_KEYCARD
            )
        )
        self.assertFalse(inventory.use_keycard())

    def test_bonus_coin_and_treasure_are_optional_pickups(self) -> None:
        objectives = OptionalObjectives(
            5,
            ((100, 100), (180, 100)),
        )
        self.assertEqual(
            [pickup.kind for pickup in objectives.pickups],
            [
                OptionalObjectiveKind.BONUS_COIN,
                OptionalObjectiveKind.HIDDEN_TREASURE,
            ],
        )
        for pickup in objectives.pickups:
            player_rect = pygame.Rect(0, 0, 24, 24)
            player_rect.center = pickup.rect.center
            objectives.collect_touching(player_rect)
        self.assertEqual(objectives.completed_count, 2)

    def test_player_speed_multiplier_changes_distance_without_changing_controls(self) -> None:
        normal = Player((100, 100))
        boosted = Player((100, 100))

        normal.update(0.2, pygame.Vector2(1, 0), [])
        boosted.update(0.2, pygame.Vector2(1, 0), [], speed_multiplier=1.4)

        self.assertGreater(boosted.rect.centerx, normal.rect.centerx)

    def test_perception_supports_smoke_and_disguise_limits(self) -> None:
        perception = Perception()
        facing = pygame.Vector2(1, 0)
        walls: list[pygame.Rect] = []

        self.assertTrue(perception.can_see((0, 0), (200, 0), facing, walls))
        self.assertFalse(
            perception.can_see(
                (0, 0),
                (200, 0),
                facing,
                walls,
                vision_radius_multiplier=0.55,
            )
        )
        smoke_result = perception.observe(
            (0, 0),
            (100, 0),
            facing,
            False,
            0.1,
            walls,
            vision_suppressed=True,
        )
        self.assertFalse(smoke_result.player_visible)


class PowerUpIntegrationTests(IsolatedLearningTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.screen = pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls) -> None:
        pygame.quit()

    def test_level_powerup_spawns_are_walkable_and_player_reachable(self) -> None:
        world = World(3)
        spawn_points = world.powerup_spawn_points()
        positions, neighbors = world._walkable_grid(world.walls)
        reachable = world._reachable_nodes(
            world.player_start,
            positions,
            neighbors,
        )

        self.assertEqual(len(spawn_points), 1)
        self.assertTrue(
            all(
                any(positions[node] == point for node in reachable)
                for point in spawn_points
            )
        )
        for point in spawn_points:
            body = pygame.Rect(0, 0, 24, 24)
            body.center = point
            self.assertFalse(any(body.colliderect(wall) for wall in world.walls))

    def test_optional_objectives_have_reachable_locations_and_cameras_disable(self) -> None:
        world = World(5)
        objectives = world.optional_objective_spawn_points()
        positions, neighbors = world._walkable_grid(world.walls)
        reachable = world._reachable_nodes(
            world.player_start,
            positions,
            neighbors,
        )
        self.assertEqual(len(objectives), 2)
        self.assertTrue(
            all(
                any(positions[node] == point for node in reachable)
                for point in objectives
            )
        )

        camera = world.security_cameras[0]
        player_rect = pygame.Rect(0, 0, 24, 24)
        player_rect.center = camera.position
        world.update_security(0.0, player_rect)
        self.assertTrue(world.disable_camera_near(camera.position))
        self.assertEqual(world.disabled_camera_count, 1)
        self.assertFalse(world.disable_camera_near(camera.position))

    def test_game_uses_smoke_to_suppress_nearby_police_vision(self) -> None:
        game = Game(self.screen)
        officer = game.monster
        officer.rect.center = (
            game.player.rect.centerx + 80,
            game.player.rect.centery,
        )
        officer.update = Mock()
        game.powerups.charges[PowerUpKind.SMOKE_BOMB] = 1

        self.assertTrue(game.activate_powerup(PowerUpKind.SMOKE_BOMB))
        game.update(0.01, NoKeys())
        self.assertTrue(officer.update.call_args.kwargs["vision_suppressed"])

        officer.rect.centerx = game.player.rect.centerx + 160
        game.update(0.01, NoKeys())
        self.assertFalse(officer.update.call_args.kwargs["vision_suppressed"])

    def test_decoy_alert_is_sent_to_nearby_police(self) -> None:
        game = Game(self.screen)
        officer = game.monster
        game.powerups.charges[PowerUpKind.DECOY_DEVICE] = 1
        self.assertTrue(game.activate_powerup(PowerUpKind.DECOY_DEVICE))
        assert game._decoy_position is not None
        officer.rect.center = game._decoy_position
        officer.update = Mock()

        game.update(0.01, NoKeys())

        self.assertEqual(
            officer.update.call_args.kwargs["alert_location"],
            game._decoy_position,
        )
        self.assertTrue(
            officer.update.call_args.kwargs["alert_overrides_sound"]
        )

    def test_keycard_opens_a_nearby_security_door(self) -> None:
        game = Game(self.screen)
        game._load_level(8)
        door = game.world.security_doors[0]
        game.player.rect.center = door.rect.center
        game.powerups.charges[PowerUpKind.SECURITY_KEYCARD] = 1

        self.assertTrue(
            game.activate_powerup(PowerUpKind.SECURITY_KEYCARD)
        )
        self.assertTrue(door.is_open)
        self.assertEqual(
            game.powerups.charges[PowerUpKind.SECURITY_KEYCARD],
            0,
        )

    def test_time_limited_challenge_fails_cleanly_at_its_deadline(self) -> None:
        game = Game(self.screen)
        game._load_level(7)
        time_limit = game.world.difficulty.time_limit_seconds
        self.assertIsNotNone(time_limit)
        assert time_limit is not None
        game.elapsed_time = time_limit - 0.01

        game.update(0.05, NoKeys())

        self.assertTrue(game.game_over)
        self.assertEqual(
            game._failure_reason,
            "The escape time limit expired.",
        )


class NoKeys:
    def __getitem__(self, key: int) -> bool:
        return False


if __name__ == "__main__":
    unittest.main()
