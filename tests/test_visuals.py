"""Regression checks for title flow and lightweight procedural rendering."""

import unittest

import pygame

from config import PLAYER_COLOR, POLICE_UNIFORM_COLOR
from game.player import Player
from game.world import World
from main import Game
from learning_test_case import IsolatedLearningTestCase


class RightKey:
    def __getitem__(self, key: int) -> bool:
        return key in (pygame.K_d, pygame.K_RIGHT)


class VisualTests(IsolatedLearningTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.screen = pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls) -> None:
        pygame.quit()

    def test_title_waits_for_enter_before_starting_gameplay(self) -> None:
        game = Game(self.screen, show_title=True)
        starting_position = game.player.rect.center

        game.update(0.05, RightKey())
        game.draw()

        self.assertFalse(game.started)
        self.assertEqual(game.player.rect.center, starting_position)

        game.handle_enter()
        self.assertTrue(game.story_active)
        game.update(0.05, RightKey())
        self.assertAlmostEqual(game._story_elapsed, 0.05)
        game.skip_story()
        self.assertTrue(game.progression.story_watched)
        self.assertTrue(game.main_roadmap_active)
        game.handle_enter()
        self.assertTrue(game.tutorial_active)
        game.skip_tutorial()
        game.update(0.05, RightKey())
        self.assertTrue(game.started)
        self.assertGreater(game.player.rect.centerx, starting_position[0])

    def test_story_roadmap_and_tutorial_show_in_first_run_order(self) -> None:
        game = Game(self.screen, show_title=True)

        game.handle_enter()
        self.assertTrue(game.story_active)
        game.draw()
        game.handle_enter()
        self.assertTrue(game.story_active)
        game.skip_story()
        self.assertTrue(game.main_roadmap_active)
        game.draw()
        game.handle_enter()
        self.assertTrue(game.tutorial_active)
        game.skip_tutorial()
        self.assertTrue(game.progression.tutorial_completed)

        later_game = Game(self.screen, show_title=True)
        later_game.handle_enter()
        self.assertTrue(later_game.story_active)
        later_game.skip_story()
        self.assertTrue(later_game.main_roadmap_active)
        later_game.handle_enter()
        self.assertFalse(later_game.tutorial_active)

    def test_new_player_flow_is_story_roadmap_tutorial_then_level_one(self) -> None:
        game = Game(self.screen, show_title=True)

        self.assertEqual(game.level_number, 1)
        self.assertEqual(tuple(game.progression.completed_levels), ())
        self.assertEqual(game.progression.total_coins, 0)
        self.assertFalse(game.progression.tutorial_completed)
        self.assertFalse(game.progression.story_watched)
        self.assertEqual(game.progression.attempts_per_level, {})

        game.handle_enter()
        self.assertTrue(game.story_active)
        game.skip_story()
        self.assertTrue(game.main_roadmap_active)
        game.handle_enter()

        self.assertTrue(game.tutorial_active)
        self.assertEqual(game.progression.attempts_per_level, {1: 1})
        game.skip_tutorial()
        game.update(0.05, RightKey())
        self.assertFalse(game.tutorial_active)
        self.assertEqual(game.level_number, 1)
        self.assertGreater(game.player.rect.centerx, 58)

    def test_story_plays_on_a_fresh_launch_when_save_says_it_was_watched(self) -> None:
        first_game = Game(self.screen, show_title=True)
        first_game.start()
        first_game.skip_story()
        self.assertTrue(first_game.progression.story_watched)

        fresh_game = Game(self.screen, show_title=True)
        fresh_game.start()

        self.assertTrue(fresh_game.progression.story_watched)
        self.assertTrue(fresh_game.story_active)
        self.assertFalse(fresh_game.main_roadmap_active)
        fresh_game.skip_story()
        self.assertTrue(fresh_game.main_roadmap_active)
        fresh_game.handle_enter()
        self.assertTrue(fresh_game.tutorial_active)

    def test_restarting_a_level_does_not_replay_the_story(self) -> None:
        game = Game(self.screen, show_title=True)
        game.start()
        game.skip_story()
        game.handle_enter()
        game.skip_tutorial()
        game.reset()

        game.start()

        self.assertFalse(game.story_active)
        self.assertFalse(game.main_roadmap_active)
        self.assertFalse(game.tutorial_active)

    def test_story_automatically_reaches_the_roadmap_after_its_cinematic(self) -> None:
        game = Game(self.screen, show_title=True)
        game.handle_enter()

        for _ in range(round(len(game.STORY_SCENES) * game.STORY_SCENE_SECONDS / 0.05)):
            game.update(0.05, RightKey())

        self.assertFalse(game.story_active)
        self.assertTrue(game.progression.story_watched)
        self.assertTrue(game.main_roadmap_active)

    def test_vault_balance_updates_after_the_reward_animation(self) -> None:
        game = Game(self.screen)
        reward = game.progression.complete_level(1, 60, 0, 3)
        assert reward is not None
        game._level_reward = reward
        game._displayed_coin_balance = game.progression.total_coins - reward.coins_earned
        game._begin_roadmap()

        self.assertTrue(game._coin_animation_active)
        self.assertEqual(game._displayed_coin_balance, 0)
        game._draw_roadmap()
        game._update_roadmap(game.COIN_ANIMATION_SECONDS)

        self.assertFalse(game._coin_animation_active)
        self.assertEqual(game._displayed_coin_balance, game.progression.total_coins)
        game._draw_roadmap()

    def test_reset_learning_does_not_change_player_progression(self) -> None:
        game = Game(self.screen)
        game.progression.complete_level(1, 120, 1, 3)
        game.progression.mark_story_watched()
        saved_state = (
            game.progression.unlocked_level,
            game.progression.current_level,
            game.progression.total_coins,
            game.progression.total_stars,
            dict(game.progression.best_stars_per_level),
            game.progression.story_watched,
        )

        game.reset_learning()

        self.assertEqual(
            saved_state,
            (
                game.progression.unlocked_level,
                game.progression.current_level,
                game.progression.total_coins,
                game.progression.total_stars,
                game.progression.best_stars_per_level,
                game.progression.story_watched,
            ),
        )

    def test_police_agents_keep_independent_memories_and_avoid_collisions(self) -> None:
        game = Game(self.screen)
        game._load_level(7)
        officers = game.police_officers

        self.assertEqual(len(officers), 3)
        self.assertEqual(len({id(officer.memory) for officer in officers}), 3)
        self.assertEqual(len({id(officer.adaptive_learning) for officer in officers}), 3)
        self.assertEqual(len({id(officer.perception) for officer in officers}), 3)
        self.assertEqual(len({id(officer.pathfinder) for officer in officers}), 1)

        officers[0].memory.remember_player((200, 200), 1.0)
        self.assertIsNone(officers[1].memory.last_known_player_position)
        self.assertIsNone(officers[2].memory.last_known_player_position)

        moving_officer = officers[0]
        moving_officer.rect.center = (300, 300)
        blocker = pygame.Rect(0, 0, moving_officer.SIZE, moving_officer.SIZE)
        blocker.center = (340, 300)
        moving_officer._avoidance_rects = (blocker,)
        for _ in range(10):
            moving_officer._move_toward(
                0.05,
                pygame.Vector2(blocker.center),
            )
        self.assertFalse(moving_officer.rect.colliderect(blocker))

    def test_gameplay_debug_and_terminal_screens_render(self) -> None:
        game = Game(self.screen)
        game.debug_mode = True
        game.draw()

        game.game_over = True
        game.draw()
        game.game_over = False
        game._begin_roadmap()
        game.draw()

    def test_districts_have_distinct_backgrounds_and_patrol_markers(self) -> None:
        downtown = World(4)
        metro = World(7)

        self.assertNotEqual(downtown.district_name, metro.district_name)
        self.assertNotEqual(
            pygame.image.tobytes(downtown._background, "RGB"),
            pygame.image.tobytes(metro._background, "RGB"),
        )

    def test_laser_warning_text_is_rendered_while_barrier_is_inactive(self) -> None:
        world = World(8)
        surface = pygame.Surface((800, 600))
        barrier = world.laser_barriers[0]
        world.update_security(5.0, pygame.Rect(40, 100, 24, 24))

        surface.fill((0, 0, 0))
        world._draw_security_systems(surface)

        self.assertNotIn(barrier.rect, world.walls)
        self.assertIsNotNone(world._laser_warning_text)
        warning_rect = world._laser_warning_text.get_rect(
            center=(barrier.rect.centerx, barrier.rect.centery - 12)
        )
        self.assertTrue(
            any(
                surface.get_at((x, y))[:3] == (244, 202, 112)
                for x in range(warning_rect.left, warning_rect.right)
                for y in range(warning_rect.top, warning_rect.bottom)
            )
        )

    def test_thief_and_police_uniform_are_visible(self) -> None:
        game = Game(self.screen)
        game.player.rect.center = (150, 300)
        game.monster.rect.center = (400, 300)
        self.screen.fill((0, 0, 0))

        game.player.draw(self.screen)
        game.monster.draw(self.screen)

        thief_area = pygame.Rect(130, 280, 40, 40)
        police_area = pygame.Rect(380, 275, 40, 50)
        self.assertTrue(
            any(
                self.screen.get_at((x, y))[:3] == PLAYER_COLOR
                for x in range(thief_area.left, thief_area.right)
                for y in range(thief_area.top, thief_area.bottom)
            )
        )
        self.assertTrue(
            any(
                self.screen.get_at((x, y))[:3] == POLICE_UNIFORM_COLOR
                for x in range(police_area.left, police_area.right)
                for y in range(police_area.top, police_area.bottom)
            )
        )

    def test_procedural_rendering_does_not_change_collision_geometry(self) -> None:
        world = World()
        player = Player()
        wall_rects = [wall.copy() for wall in world.walls]
        exit_rect = world.exit_rect.copy()
        player_rect = player.rect.copy()
        game = Game(self.screen)
        fragment_rects = [key.rect.copy() for key in game.collectibles.keys]
        monster_rect = game.monster.rect.copy()

        world.draw(self.screen, exit_unlocked=False)
        player.draw(self.screen)
        game.collectibles.draw(self.screen)
        game.monster.draw(self.screen)

        self.assertEqual(world.walls, wall_rects)
        self.assertEqual(world.exit_rect, exit_rect)
        self.assertEqual(player.rect, player_rect)
        self.assertEqual(
            [key.rect for key in game.collectibles.keys],
            fragment_rects,
        )
        self.assertEqual(game.monster.rect, monster_rect)


if __name__ == "__main__":
    unittest.main()
