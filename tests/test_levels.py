"""Infinite progression, per-level objectives, and roadmap regressions."""

import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from ai.pathfinding import AStarPathfinder
from game.world import LevelDifficulty, World
from main import Game
from learning_test_case import IsolatedLearningTestCase


class NoKeys:
    def __getitem__(self, key: int) -> bool:
        return False


class LevelProgressionTests(IsolatedLearningTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.screen = pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls) -> None:
        pygame.quit()

    def setUp(self) -> None:
        super().setUp()
        self.game = Game(self.screen)
        self.no_keys = NoKeys()

    def _collect_keys_and_reach_exit(self) -> None:
        self.game.monster.update = Mock()
        for key in self.game.collectibles.keys:
            self.game.player.rect.center = key.rect.center
            self.game.update(0.0, self.no_keys)
        self.assertEqual(self.game.collectibles.collected_count, 3)

        self.game.player.rect.center = self.game.world.exit_rect.center
        self.game.update(0.0, self.no_keys)

    def _advance_roadmap(self) -> None:
        if self.game.completion_summary_active:
            self.game.handle_enter()
        starting_level = self.game.level_number
        for _ in range(180):
            self.game.update(0.05, self.no_keys)
            if self.game.level_number != starting_level:
                return
        self.fail("Roadmap did not automatically advance to the next level.")

    def test_exit_collision_unlocks_after_the_third_key(self) -> None:
        self.game.monster.update = Mock()
        player_update = Mock(wraps=self.game.player.update)
        self.game.player.update = player_update
        self.game.update(0.0, self.no_keys)
        self.assertIn(
            self.game.world.exit_rect,
            player_update.call_args.args[2],
        )

        for key in self.game.collectibles.keys:
            self.game.player.rect.center = key.rect.center
            self.game.update(0.0, self.no_keys)
        self.assertEqual(self.game.collectibles.collected_count, 3)

        self.game.update(0.0, self.no_keys)
        self.assertNotIn(
            self.game.world.exit_rect,
            player_update.call_args.args[2],
        )

    def test_start_and_manual_restart_count_persisted_level_attempts(self) -> None:
        self.assertEqual(self.game.progression.attempts_per_level, {1: 1})

        self.game.reset()

        self.assertEqual(self.game.progression.attempts_per_level, {1: 2})

    def test_first_three_levels_keep_their_named_layouts(self) -> None:
        worlds = [World(level_number) for level_number in range(1, 4)]

        self.assertEqual(
            [world.level_name for world in worlds],
            [
                "Training Warehouse",
                "Restricted Facility",
                "High Security Zone",
            ],
        )
        self.assertEqual([len(world.key_positions) for world in worlds], [3, 3, 3])
        self.assertEqual(
            [len(world.patrol_points) for world in worlds],
            [5, 8, 10],
        )
        self.assertEqual(
            [len(world.walls) for world in worlds],
            sorted(len(world.walls) for world in worlds),
        )
        self.assertLess(len(worlds[0].walls), len(worlds[1].walls))
        self.assertLess(len(worlds[1].walls), len(worlds[2].walls))

    def test_generated_levels_increase_and_cap_difficulty_predictably(self) -> None:
        for level_number in range(4, 17):
            with self.subTest(level=level_number):
                world = World(level_number)
                expected_extras = min(
                    level_number - World.BUILT_IN_LEVEL_COUNT,
                    World.MAX_GENERATED_OBSTACLES,
                )
                expected_patrols = min(
                    level_number - World.BUILT_IN_LEVEL_COUNT,
                    World.MAX_GENERATED_PATROL_POINTS,
                )
                self.assertEqual(len(world.generated_obstacles), expected_extras)
                self.assertEqual(len(world.key_positions), 3)
                self.assertEqual(
                    len(world.patrol_points),
                    8 + expected_patrols,
                )
        self.assertEqual(World(10_000).level_number, 10_000)

    def test_generated_layouts_are_seeded_and_vary_by_seed(self) -> None:
        first = World(10, seed=441)
        repeat = World(10, seed=441)
        alternate = World(10, seed=442)

        self.assertEqual(first.seed, repeat.seed)
        self.assertEqual(first.generated_obstacles, repeat.generated_obstacles)
        self.assertEqual(first.patrol_points, repeat.patrol_points)
        self.assertNotEqual(first.generated_obstacles, alternate.generated_obstacles)
        self.assertEqual(
            first.level_name,
            World.level_name_for(10),
        )

    def test_roadmap_keeps_a_bounded_recent_route_history(self) -> None:
        self.game._load_level(20)
        self.game._begin_roadmap()

        self.assertEqual(
            sorted(self.game._roadmap_positions),
            [17, 18, 19, 20, 21],
        )
        self.assertEqual(
            self.game._roadmap_curve[0],
            self.game._roadmap_positions[20],
        )
        self.assertEqual(
            self.game._roadmap_curve[-1],
            self.game._roadmap_positions[21],
        )
        self.assertLessEqual(len(self.game._roadmap_positions), 5)

    def test_fixed_and_generated_levels_have_astar_routes_to_objectives(self) -> None:
        for level_number in (1, 2, 3, 4, 5, 9, 15, 16, 37, 100):
            with self.subTest(level=level_number):
                world = World(level_number)
                pathfinder = AStarPathfinder(world.walls, agent_size=28)
                destinations = (
                    *world.key_positions,
                    world.exit_rect.center,
                    *world.patrol_points,
                )
                for destination in destinations:
                    start_node = pathfinder.nearest_node(world.police_start)
                    destination_node = pathfinder.nearest_node(destination)
                    self.assertIsNotNone(start_node)
                    self.assertIsNotNone(destination_node)
                    route = pathfinder.find_path(world.police_start, destination)
                    self.assertTrue(
                        route or start_node == destination_node,
                        f"Level {level_number} has no route to {destination}",
                    )

    def test_difficulty_config_scales_police_and_security_systems(self) -> None:
        levels = [LevelDifficulty.for_level(level) for level in (1, 3, 5, 8, 11, 16, 30)]

        self.assertEqual([level.police_count for level in levels], [1, 1, 2, 3, 4, 6, 6])
        self.assertEqual([level.camera_count for level in levels], [0, 0, 1, 1, 1, 2, 3])
        self.assertEqual([level.alarm_count for level in levels], [0, 0, 1, 1, 2, 2, 3])
        self.assertEqual([level.laser_count for level in levels], [0, 0, 0, 1, 1, 2, 2])
        self.assertEqual([level.security_door_count for level in levels], [0, 0, 0, 1, 1, 1, 1])
        self.assertEqual(
            [level.moving_obstacle_count for level in levels],
            [0, 0, 0, 0, 0, 0, 1],
        )
        self.assertEqual(
            LevelDifficulty.for_level(7).challenge_name,
            "TIME-LIMITED ESCAPE",
        )
        self.assertIsNotNone(LevelDifficulty.for_level(7).time_limit_seconds)
        self.assertEqual(
            LevelDifficulty.for_level(10).challenge_name,
            "HIGH-SECURITY LOCKDOWN",
        )
        self.assertIsNone(LevelDifficulty.for_level(6).time_limit_seconds)

    def test_police_count_escalates_at_each_three_level_milestone(self) -> None:
        counts = [
            LevelDifficulty.for_level(level).police_count
            for level in range(1, 19)
        ]

        self.assertEqual(
            counts,
            [1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4, 5, 5, 5, 6, 6, 6],
        )

    def test_special_level_alternate_exit_is_reachable_and_key_locked(self) -> None:
        world = World(10)
        self.assertEqual(len(world.alternate_exit_rects), 1)
        alternate_exit = world.alternate_exit_rects[0]
        self.assertIn(alternate_exit, world.collision_walls(False))
        self.assertNotIn(alternate_exit, world.collision_walls(True))

        positions, neighbors = world._walkable_grid(world.walls)
        reachable = world._reachable_nodes(
            world.player_start,
            positions,
            neighbors,
        )
        self.assertTrue(
            any(positions[node] == alternate_exit.center for node in reachable)
        )

    def test_police_spawns_and_keys_remain_reachable_on_hazard_levels(self) -> None:
        for level_number in (3, 8, 11, 16, 30):
            with self.subTest(level=level_number):
                world = World(level_number)
                self.assertEqual(
                    len(world.police_starts),
                    world.difficulty.police_count,
                )
                pathfinder = AStarPathfinder(world.walls, agent_size=28)
                destinations = (
                    *world.key_positions,
                    world.exit_rect.center,
                    *world.patrol_points,
                )
                for start in world.police_starts:
                    for destination in destinations:
                        route = pathfinder.find_path(start, destination)
                        self.assertTrue(
                            route
                            or pathfinder.nearest_node(start)
                            == pathfinder.nearest_node(destination),
                            f"Level {level_number}: no route {start} -> {destination}",
                        )

    def test_camera_and_alarm_alerts_trigger_once_on_entry(self) -> None:
        world = World(5)
        camera_target = pygame.Rect(0, 0, 24, 24)
        camera_target.center = (190, 135)
        first_camera_alerts = world.update_security(0.1, camera_target)
        second_camera_alerts = world.update_security(0.2, camera_target)
        self.assertEqual(len(first_camera_alerts), 1)
        self.assertEqual(second_camera_alerts, ())

        alarm_target = pygame.Rect(0, 0, 24, 24)
        alarm_target.center = pygame.Rect(*world.alarm_zones[0].rect).center
        first_alarm_alerts = world.update_security(0.3, alarm_target)
        second_alarm_alerts = world.update_security(0.4, alarm_target)
        self.assertEqual(len(first_alarm_alerts), 1)
        self.assertEqual(second_alarm_alerts, ())

    def test_scanning_camera_can_be_avoided_outside_its_current_cone(self) -> None:
        world = World(5)
        camera = world.security_cameras[0]
        player_position = (190, 135)

        self.assertTrue(world._camera_can_see(camera, player_position))
        world.update_security(1.375, pygame.Rect(40, 100, 24, 24))

        self.assertFalse(world._camera_can_see(camera, player_position))

    def test_laser_warning_precedes_reactivation(self) -> None:
        world = World(8)
        barrier = world.laser_barriers[0]

        self.assertTrue(barrier.is_active(0.0))
        self.assertFalse(barrier.is_warning(4.0))
        self.assertTrue(barrier.is_warning(5.0))
        self.assertFalse(barrier.is_active(5.0))

    def test_alarm_entry_shows_a_security_alert_and_plays_detection_audio(self) -> None:
        self.game._load_level(5)
        zone = pygame.Rect(*self.game.world.alarm_zones[0].rect)
        self.game.player.rect.center = zone.center
        self.game.audio.play_effect = Mock()

        self.game.update(0.01, self.no_keys)

        self.assertEqual(
            self.game._security_message,
            "SECURITY ALERT // POSITION REPORTED",
        )
        self.assertGreater(self.game._security_message_time, 0)
        self.game.audio.play_effect.assert_any_call("detection")

    def test_laser_barriers_toggle_and_security_doors_open(self) -> None:
        world = World(8)
        barrier = world.laser_barriers[0]
        self.assertIn(barrier.rect, world.walls)
        world.update_security(2.1, pygame.Rect(40, 100, 24, 24))
        self.assertNotIn(barrier.rect, world.walls)

        self.assertEqual(len(world.security_doors), 1)
        door = world.security_doors[0]
        self.assertIn(door.rect, world.walls)
        self.assertTrue(world.open_security_door(0))
        self.assertTrue(door.is_open)
        self.assertNotIn(door.rect, world.walls)
        self.assertFalse(world.open_security_door(0))

    def test_moving_security_obstacles_are_bounded_and_keep_routes_solvable(self) -> None:
        for level_number in (19, 31):
            with self.subTest(level=level_number):
                world = World(level_number)
                self.assertEqual(
                    len(world.moving_security_obstacles),
                    world.difficulty.moving_obstacle_count,
                )
                obstacle = world.moving_security_obstacles[0]
                start = obstacle.rect.center
                pathfinder = AStarPathfinder(world.walls, agent_size=28)
                initial_revision = pathfinder.revision
                world.update_security(1.25, pygame.Rect(40, 100, 24, 24))
                self.assertNotEqual(obstacle.rect.center, start)
                self.assertIn(obstacle.rect, world.walls)
                pathfinder.nearest_node(world.layout.player_start)
                self.assertGreater(pathfinder.revision, initial_revision)

                validation_walls = [
                    wall
                    for wall in world.walls
                    if all(
                        wall is not moving.rect
                        for moving in world.moving_security_obstacles
                    )
                ]
                validation_walls.extend(
                    moving.swept_rect()
                    for moving in world.moving_security_obstacles
                )
                grid = World._walkable_grid(validation_walls)
                self.assertTrue(
                    World._layout_is_reachable(
                        world.layout,
                        world.difficulty,
                        world.seed,
                        grid,
                    )
                )

    def test_door_interaction_requires_a_collected_key(self) -> None:
        self.game._load_level(8)
        door = self.game.world.security_doors[0]
        self.game.player.rect.center = door.rect.center
        self.assertFalse(self.game.interact())
        self.game.collectibles.keys[0].collected = True
        self.assertTrue(self.game.interact())
        self.assertTrue(door.is_open)

    def test_exit_starts_roadmap_and_enter_skips_only_after_arrival(self) -> None:
        self.assertIn(
            self.game.world.exit_rect,
            self.game.world.collision_walls(exit_unlocked=False),
        )

        self._collect_keys_and_reach_exit()

        self.assertTrue(self.game.level_transition)
        self.assertTrue(self.game.completion_summary_active)
        self.assertEqual(self.game.level_number, 1)
        self.game.handle_enter()
        self.assertFalse(self.game.completion_summary_active)
        start_position = self.game._roadmap_marker_position()
        for _ in range(10):
            self.game.update(0.05, self.no_keys)
        self.assertNotEqual(self.game._roadmap_marker_position(), start_position)
        self.assertEqual(self.game.level_number, 1)
        self.game.draw()
        for _ in range(70):
            self.game.update(0.05, self.no_keys)
            if self.game.roadmap_unlocked:
                break
        self.assertTrue(self.game.roadmap_unlocked)
        self.assertEqual(self.game.level_number, 1)
        self.game.continue_to_next_level()
        self.assertEqual(self.game.level_number, 2)
        self.assertEqual(self.game.world.level_name, "Restricted Facility")
        self.assertEqual(self.game.collectibles.collected_count, 0)
        self.assertFalse(self.game.level_transition)
        self.game.continue_to_next_level()
        self.assertEqual(self.game.level_number, 2)

    def test_transition_preserves_learning_and_reuses_audio_manager(self) -> None:
        learning = self.game.monster.adaptive_learning
        learning.record_hiding_location((610, 190), encounter_id=101, observed_at=2.0)
        audio = self.game.audio
        self._collect_keys_and_reach_exit()
        self._advance_roadmap()

        self.assertIs(self.game.monster.adaptive_learning, learning)
        self.assertEqual(learning.location_count, 1)
        self.assertIs(self.game.audio, audio)
        self.assertTrue(self.game.audio.background_music_started)

    def test_restart_reloads_current_level_without_erasing_learning(self) -> None:
        self._collect_keys_and_reach_exit()
        self._advance_roadmap()
        learning = self.game.monster.adaptive_learning
        learning.record_hiding_location((450, 390), encounter_id=202, observed_at=4.0)
        self.game.collectibles.keys[0].collected = True
        self.game.game_over = True
        audio = self.game.audio

        self.game.reset()

        self.assertEqual(self.game.level_number, 2)
        self.assertEqual(self.game.world.level_name, "Restricted Facility")
        self.assertFalse(self.game.game_over)
        self.assertEqual(self.game.collectibles.collected_count, 0)
        self.assertIs(self.game.monster.adaptive_learning, learning)
        self.assertEqual(learning.location_count, 1)
        self.assertIs(self.game.audio, audio)

    def test_level_three_and_later_always_continue_without_final_victory(self) -> None:
        self.assertFalse(hasattr(self.game, "won"))
        for expected_level in (1, 2, 3):
            self.assertEqual(self.game.level_number, expected_level)
            self._collect_keys_and_reach_exit()
            self.assertTrue(self.game.level_transition)
            self.game.draw()
            self._advance_roadmap()

        self.assertEqual(self.game.level_number, 4)
        self.assertTrue(self.game.world.level_name.startswith("District 004:"))
        self._collect_keys_and_reach_exit()
        self.assertTrue(self.game.level_transition)
        self._advance_roadmap()
        self.assertEqual(self.game.level_number, 5)


if __name__ == "__main__":
    unittest.main()
