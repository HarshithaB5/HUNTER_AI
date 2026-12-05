"""HUNTER AI: Thief vs Police game loop and interface."""

import math
import random

import pygame

from ai.adaptive_learning import AdaptiveLearning
from ai.pathfinding import AStarPathfinder
from config import (
    BACKGROUND_COLOR,
    FPS,
    HUD_COLOR,
    HUD_HEIGHT,
    KEY_COLOR,
    MAX_FRAME_TIME,
    MUTED_TEXT_COLOR,
    TEXT_COLOR,
    WINDOW_HEIGHT,
    WINDOW_TITLE,
    WINDOW_WIDTH,
)
from ai.decision_engine import MonsterState
from game.audio import GameAudio
from game.collectibles import Collectibles
from game.monster import Monster
from game.objectives import OptionalObjectives
from game.player import KeyState, Player, direction_from_keys
from game.powerups import (
    POWER_UP_COLORS,
    POWER_UP_ORDER,
    PowerUpInventory,
    PowerUpKind,
)
from game.progression import LevelReward, PlayerProgression
from game.world import World


class Game:
    """Owns the active world and coordinates gameplay updates and drawing."""

    ROADMAP_TRAVEL_SECONDS = 3.2
    ROADMAP_UNLOCK_HOLD_SECONDS = 1.2
    ROADMAP_HISTORY_LENGTH = 4
    ROADMAP_CURRENT_X = 540
    ROADMAP_STEP_X = 115
    COMPLETION_SUMMARY_SECONDS = 4.0
    COIN_ANIMATION_SECONDS = 1.8
    VAULT_POSITION = (700, 512)
    STORY_SCENE_SECONDS = 3.0
    STORY_SCENES = (
        ("city", "NIGHTFALL OVER THE CITY", "NARRATOR: One quiet night, a thief slips into the skyline."),
        ("exterior", "A SECURED BUILDING", "THIEF: In and out. No one sees me."),
        ("corridor", "PAST SECURITY", "THIEF: Stay in the shadows. Keep moving."),
        ("vault", "THE BLUEPRINT CORE", "THIEF: The city's security plans... secured."),
        ("vault", "LOCKDOWN", "SECURITY: Alarm activated. All exits sealed."),
        ("police", "THE THEFT IS DISCOVERED", "DISPATCH: The BLUEPRINT CORE is missing. Officers, respond."),
        ("street", "A CITYWIDE ESCAPE", "THIEF: The streets are my only way out."),
        ("street", "THE PURSUIT BEGINS", "DISPATCH: The city is locked down. The hunt begins."),
        ("city", "HUNTER AI", "THIEF VS POLICE  //  THE CHASE STARTS NOW"),
    )

    def __init__(
        self,
        screen: pygame.Surface,
        *,
        show_title: bool = False,
    ) -> None:
        self.screen = screen
        self.progression = PlayerProgression()
        self._adaptive_learning_by_officer: dict[int, AdaptiveLearning] = {}
        self._displayed_coin_balance = self.progression.total_coins
        self._coin_animation_active = False
        self._coin_animation_elapsed = 0.0
        self._coin_animation_amount = 0
        self._coin_reward_text: pygame.Surface | None = None
        self._vault_collection_flash = 0.0
        self.level_number = self.progression.current_level
        self.level_transition = False
        self.completion_summary_active = False
        self._completion_elapsed = 0.0
        self._level_reward: LevelReward | None = None
        self._summary_continue_rect = pygame.Rect(326, 432, 148, 34)
        self._powerup_overlay = pygame.Surface(
            (260, 260),
            pygame.SRCALPHA,
        )
        self.roadmap_unlocked = False
        self._roadmap_elapsed = 0.0
        self._roadmap_completed_level = 0
        self._roadmap_static_surface: pygame.Surface | None = None
        self._roadmap_curve: tuple[tuple[int, int], ...] = ()
        self._roadmap_positions: dict[int, tuple[int, int]] = {}
        self._start_roadmap_surface: pygame.Surface | None = None
        self.main_roadmap_active = False
        self.story_active = False
        self._story_page = 0
        self._story_elapsed = 0.0
        self._story_last_scene = -1
        self.tutorial_active = False
        self._tutorial_page = 0
        self._tutorial_saw_chase = False
        self._tutorial_steps = (
            "MOVE: Use WASD or the arrow keys to explore. Move to continue.",
            "KEYS: Collect all three keys to unlock the exit. Find one key to continue.",
            "VISION: Keep out of the officer's forward view; walls block sight.",
            "HIDING: Break line of sight after detection to make police search.",
            "SOUND: Movement nearby can be heard and investigated by police.",
            "EXIT: Reach the exit after all keys. Press ENTER when ready.",
        )
        self._detection_events = 0
        self._alarm_events = 0
        self._was_any_police_chasing = False
        self._security_message = ""
        self._security_message_time = 0.0
        self.game_over = False
        self._failure_reason = "The police caught up with you."
        self.debug_mode = False
        self.elapsed_time = 0.0
        self.started = not show_title
        self._showing_title = show_title
        self._active_attempt_level: int | None = None
        self.audio = GameAudio()
        self._load_level(self.level_number)
        if self.started:
            self._begin_level_attempt()
        self.audio.update_monster_state(self.monster.state)

        self.title_font = pygame.font.SysFont("georgia", 24, bold=True)
        self.hud_font = pygame.font.SysFont("georgia", 19, bold=True)
        self.small_font = pygame.font.SysFont("georgia", 15)
        self.micro_font = pygame.font.SysFont("georgia", 12)
        self.hero_font = pygame.font.SysFont("georgia", 62, bold=True)
        self.terminal_font = pygame.font.SysFont("georgia", 38, bold=True)
        self.display_font = pygame.font.SysFont("georgia", 23, bold=True)
        self._level_hud_label = pygame.Surface((1, 1), pygame.SRCALPHA)
        self._refresh_level_hud_label()
        self._title_overlay = self._make_overlay((3, 10, 23, 218))
        self._terminal_overlay = self._make_overlay((4, 11, 25, 222))
        self._tutorial_overlay = self._make_overlay((3, 8, 16, 82))
        self._story_caption_panel = pygame.Surface((WINDOW_WIDTH - 64, 82), pygame.SRCALPHA)
        self._story_caption_panel.fill((5, 15, 29, 224))
        self._story_light_surface = pygame.Surface(
            (WINDOW_WIDTH, WINDOW_HEIGHT),
            pygame.SRCALPHA,
        )
        self._story_fade_surface = pygame.Surface(
            (WINDOW_WIDTH, WINDOW_HEIGHT),
            pygame.SRCALPHA,
        )
        self._story_backgrounds = {
            kind: self._make_story_background(kind)
            for kind in {scene[0] for scene in self.STORY_SCENES}
        }
        self._story_captions = tuple(
            (
                self.small_font.render(heading, True, (225, 238, 248)),
                self.micro_font.render(dialogue, True, (163, 196, 220)),
            )
            for _, heading, dialogue in self.STORY_SCENES
        )
        self._story_skip_text = self.micro_font.render(
            "S  SKIP STORY",
            True,
            (224, 237, 247),
        )
        self._story_title_text = self.hero_font.render(
            "HUNTER AI",
            True,
            (164, 220, 249),
        )
        self._story_title_subtitle = self.small_font.render(
            "THIEF VS POLICE",
            True,
            (224, 237, 247),
        )
        self._story_core_label = self.micro_font.render(
            "BLUEPRINT CORE",
            True,
            (194, 225, 238),
        )
        self._story_slogan_text = self.display_font.render(
            "The city is locked down. The hunt begins.",
            True,
            (232, 241, 248),
        )
        self._debug_panel = pygame.Surface((776, 188), pygame.SRCALPHA)
        self._debug_panel.fill((6, 16, 31, 228))
        self._roadmap_title = self.title_font.render(
            "CITY ROUTE // SAFEHOUSE NETWORK",
            True,
            (226, 239, 251),
        )
        self._roadmap_subtitle = self.micro_font.render(
            "COMPLETED STOPS  //  TRAVELING TO THE NEXT DESTINATION",
            True,
            (139, 179, 212),
        )
        self._roadmap_completed_label = self.micro_font.render(
            "ESCAPED FROM",
            True,
            (134, 184, 219),
        )
        self._roadmap_current_label = self.micro_font.render(
            "CURRENT LOCATION",
            True,
            (134, 184, 219),
        )
        self._roadmap_next_label = self.micro_font.render(
            "NEXT DESTINATION",
            True,
            (134, 184, 219),
        )
        self._roadmap_travel_message = self.hud_font.render(
            "ESCAPING TO THE NEXT FACILITY...",
            True,
            (219, 236, 249),
        )
        self._roadmap_continue_message = self.micro_font.render(
            "ENTER TO CONTINUE",
            True,
            (221, 239, 249),
        )
        self._vault_icon = self._make_vault_icon()
        self._vault_title = self.micro_font.render(
            "HEIST VAULT",
            True,
            (239, 210, 135),
        )
        self._vault_balance_text = self._render_vault_balance()
        self._title_static_text = (
            (
                self.micro_font.render(
                    "CITY POLICE // NIGHT SHIFT",
                    True,
                    (143, 190, 226),
                ),
                (400, 183),
            ),
            (
                self.hero_font.render(
                    "THIEF VS POLICE",
                    True,
                    (229, 241, 252),
                ),
                (400, 239),
            ),
            (
                self.display_font.render("HUNTER AI", True, (116, 183, 234)),
                (400, 294),
            ),
            (
                self.small_font.render(
                    "FIND THREE KEYS. REACH THE EXIT.",
                    True,
                    (171, 198, 220),
                ),
                (400, 342),
            ),
            (
                self.micro_font.render(
                    "WASD / ARROWS MOVE   M AUDIO   F1 AI   ESC QUIT",
                    True,
                    (153, 181, 207),
                ),
                (400, 438),
            ),
            (
                self.micro_font.render(
                    "WAREHOUSE SECURITY IS LOOKING FOR YOU",
                    True,
                    (205, 218, 231),
                ),
                (400, 461),
            ),
        )
        self._game_over_text = (
            self.terminal_font.render("UNDER ARREST", True, (239, 112, 121)),
            self.hud_font.render(
                "The police caught up with you.",
                True,
                TEXT_COLOR,
            ),
            self.small_font.render(
                "R  TRY AGAIN     ESC  QUIT",
                True,
                (179, 201, 221),
            ),
        )
    def _refresh_level_hud_label(self) -> None:
        if not hasattr(self, "micro_font"):
            return
        label = f"LEVEL {self.level_number} // {self.world.level_name.upper()}"
        self._level_hud_label = self._fit_text(label, self.micro_font, 184)

    @staticmethod
    def _make_overlay(color: tuple[int, int, int, int]) -> pygame.Surface:
        overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
        overlay.fill(color)
        return overlay

    def _load_level(
        self,
        level_number: int,
        adaptive_learning: AdaptiveLearning | None = None,
    ) -> None:
        """Create level-local objects while reusing learning and progression."""
        if self._active_attempt_level != level_number:
            self._active_attempt_level = None
        self.world = World(level_number)
        if level_number <= self.progression.unlocked_level:
            self.progression.set_current_level(level_number)
            self.progression.unlock_district(self.world.district_name)
        self.player = Player(self.world.player_start)
        self.collectibles = Collectibles(self.world.key_positions)
        self.optional_objectives = OptionalObjectives(
            level_number,
            self.world.optional_objective_spawn_points(),
        )
        self.powerups = PowerUpInventory(
            self.world.powerup_spawn_points(),
            level_number,
        )
        self._smoke_position: tuple[int, int] | None = None
        self._decoy_position: tuple[int, int] | None = None
        self._shortcut_used = False
        self.police_officers = []
        if adaptive_learning is not None:
            self._adaptive_learning_by_officer[0] = adaptive_learning
        pathfinder = AStarPathfinder(
            self.world.walls,
            agent_size=Monster.SIZE,
        )
        patrol_points = self.world.patrol_points
        for index, start_position in enumerate(self.world.police_starts):
            learning = self._adaptive_learning_by_officer.get(index)
            if learning is None:
                if index == 0:
                    learning = AdaptiveLearning()
                else:
                    first_learning = self._adaptive_learning_by_officer[0]
                    learning_path = first_learning.path.with_name(
                        f"{first_learning.path.stem}_officer_{index + 1}"
                        f"{first_learning.path.suffix}"
                    )
                    learning = AdaptiveLearning(learning_path)
                self._adaptive_learning_by_officer[index] = learning
            offset = index * max(1, len(patrol_points) // len(self.world.police_starts))
            officer_patrols = patrol_points[offset:] + patrol_points[:offset]
            self.police_officers.append(
                Monster(
                    self.world,
                    start_position=start_position,
                    adaptive_learning=learning,
                    patrol_points=officer_patrols,
                    pathfinder=pathfinder,
                )
            )
        self.monsters = self.police_officers
        self.monster = self.police_officers[0]
        self.level_number = level_number
        self.elapsed_time = 0.0
        self._detection_events = 0
        self._alarm_events = 0
        self._was_any_police_chasing = False

    def _begin_level_attempt(self) -> None:
        if self._active_attempt_level == self.level_number:
            return
        self.progression.start_level_attempt(self.level_number)
        self._active_attempt_level = self.level_number

    def update(self, frame_time: float, keys: KeyState) -> None:
        """Advance gameplay, clamping time so a pause cannot cause a large jump."""
        if not self.started or self.game_over:
            return

        safe_frame_time = min(max(frame_time, 0.0), MAX_FRAME_TIME)
        if self.story_active:
            self._story_elapsed += safe_frame_time
            current_scene = min(
                int(self._story_elapsed / self.STORY_SCENE_SECONDS),
                len(self.STORY_SCENES) - 1,
            )
            if current_scene != self._story_last_scene:
                self._on_story_scene_started(current_scene)
            if self._story_elapsed >= len(self.STORY_SCENES) * self.STORY_SCENE_SECONDS:
                self._finish_story()
            return
        if self.main_roadmap_active:
            return
        if self.level_transition:
            if self.completion_summary_active:
                self._completion_elapsed += safe_frame_time
                if self._completion_elapsed >= self.COMPLETION_SUMMARY_SECONDS:
                    self._begin_roadmap()
            else:
                self._update_roadmap(safe_frame_time)
            return

        self._security_message_time = max(
            0.0,
            self._security_message_time - safe_frame_time,
        )
        if self._security_message_time == 0:
            self._security_message = ""
        direction = direction_from_keys(keys)
        previous_player_position = self.player.rect.center
        self.elapsed_time += safe_frame_time
        time_limit = self.world.difficulty.time_limit_seconds
        if time_limit is not None and self.elapsed_time >= time_limit:
            self.game_over = True
            self._failure_reason = "The escape time limit expired."
            self.audio.play_effect("game_over")
            self.audio.end_pursuit()
            return
        self.powerups.update(safe_frame_time)
        if self.powerups.remaining[PowerUpKind.SMOKE_BOMB] == 0:
            self._smoke_position = None
        if self.powerups.remaining[PowerUpKind.DECOY_DEVICE] == 0:
            self._decoy_position = None
        alarm_locations = self.world.update_security(
            self.elapsed_time,
            self.player.rect,
        )
        self._alarm_events += len(alarm_locations)
        if alarm_locations:
            self._security_message = "SECURITY ALERT // POSITION REPORTED"
            self._security_message_time = 3.0
            self.audio.play_effect("detection")
        exit_unlocked = (
            self.collectibles.collected_count == self.collectibles.total_count
        )
        self.player.update(
            safe_frame_time,
            direction,
            self.world.collision_walls(exit_unlocked),
            speed_multiplier=(
                1.4
                if self.powerups.remaining[PowerUpKind.SPEED_BOOST] > 0
                else 1.0
            ),
        )
        keys_before = self.collectibles.collected_count
        self.collectibles.collect_touching(self.player.rect)
        if self.collectibles.collected_count > keys_before:
            self.audio.play_effect("key")
        for kind in self.powerups.collect_touching(self.player.rect):
            self._security_message = f"GADGET ACQUIRED  //  {kind.value.upper()}"
            self._security_message_time = 2.5
            self.audio.play_effect("key")
        for objective in self.optional_objectives.collect_touching(
            self.player.rect
        ):
            self._security_message = f"OPTIONAL OBJECTIVE  //  {objective.value.upper()}"
            self._security_message_time = 2.5
            self.audio.play_effect("key")

        if (
            self.collectibles.collected_count == self.collectibles.total_count
            and any(
                self.player.rect.colliderect(exit_rect)
                for exit_rect in self.world.exit_rects
            )
        ):
            self._complete_level()
            return

        any_chasing = any(
            officer.state is MonsterState.CHASE
            for officer in self.police_officers
        )
        smoke_position = self._smoke_position
        decoy_position = self._decoy_position
        decoy_active = (
            decoy_position is not None
            and self.powerups.remaining[PowerUpKind.DECOY_DEVICE] > 0
        )
        smoke_active = (
            smoke_position is not None
            and self.powerups.remaining[PowerUpKind.SMOKE_BOMB] > 0
        )
        smoke_covers_player = (
            smoke_active
            and smoke_position is not None
            and pygame.Vector2(self.player.rect.center).distance_to(
                smoke_position
            ) <= 94
        )
        for index, officer in enumerate(self.police_officers):
            officer_distance_to_smoke = (
                pygame.Vector2(officer.rect.center).distance_to(
                    smoke_position
                )
                if smoke_active and smoke_position is not None
                else float("inf")
            )
            smoke_blocks_vision = (
                smoke_covers_player
                and officer_distance_to_smoke <= 125
            )
            decoy_in_range = (
                decoy_position is not None
                and decoy_active
                and pygame.Vector2(officer.rect.center).distance_to(
                    decoy_position
                ) <= officer.perception.hearing_radius
            )
            if alarm_locations:
                officer_alert = alarm_locations[index % len(alarm_locations)]
            elif smoke_blocks_vision:
                officer_alert = smoke_position
            elif decoy_in_range:
                officer_alert = decoy_position
            else:
                officer_alert = None
            officer.update(
                safe_frame_time,
                self.player.rect,
                self.player.rect.center != previous_player_position,
                self.elapsed_time,
                alert_location=officer_alert,
                avoidance_rects=tuple(
                    other.rect.copy()
                    for other in self.police_officers
                    if other is not officer
                ),
                vision_suppressed=smoke_blocks_vision,
                vision_radius_multiplier=(
                    0.55
                    if self.powerups.remaining[
                        PowerUpKind.TEMPORARY_DISGUISE
                    ] > 0
                    else 1.0
                ),
                alert_overrides_sound=decoy_in_range and not alarm_locations,
            )
        any_chasing = any(
            officer.state is MonsterState.CHASE
            for officer in self.police_officers
        )
        if any_chasing and not self._was_any_police_chasing:
            self._detection_events += 1
        self._was_any_police_chasing = any_chasing
        audio_state = (
            MonsterState.CHASE
            if any_chasing
            else self.monster.state
        )
        self.audio.update_monster_state(audio_state)

        if self.tutorial_active:
            self._update_tutorial(direction)
        if any(
            officer.rect.colliderect(self.player.rect)
            for officer in self.police_officers
        ):
            self.game_over = True
            self._failure_reason = "The police caught up with you."
            self.audio.play_effect("game_over")
            self.audio.end_pursuit()

    def _complete_level(self) -> None:
        if self.level_transition:
            return
        bonus_objectives = (
            self.optional_objectives.completed_count
            + self.world.disabled_camera_count
            + int(self._alarm_events == 0)
            + int(self._detection_events == 0)
            + int(self._shortcut_used)
        )
        self._level_reward = self.progression.complete_level(
            self.level_number,
            self.elapsed_time,
            self._detection_events,
            self.collectibles.collected_count,
            self._alarm_events,
            bonus_objectives,
        )
        if self._level_reward is None:
            self._displayed_coin_balance = self.progression.total_coins
        else:
            self._displayed_coin_balance = (
                self.progression.total_coins - self._level_reward.coins_earned
            )
            self._coin_animation_amount = self._level_reward.coins_earned
            self._vault_balance_text = self._render_vault_balance()
        if self.tutorial_active:
            self.progression.mark_tutorial_completed()
            self.tutorial_active = False
        self.audio.play_effect("victory")
        self.audio.end_pursuit()
        self.level_transition = True
        self.completion_summary_active = True
        self._completion_elapsed = 0.0

    def reset(self) -> None:
        """Restart this level while retaining learned hiding-location data."""
        learning = self.monster.adaptive_learning
        self._active_attempt_level = None
        self._load_level(self.level_number, learning)
        self._begin_level_attempt()
        self.game_over = False
        self._failure_reason = "The police caught up with you."
        self.level_transition = False
        self.completion_summary_active = False
        self.roadmap_unlocked = False
        self._roadmap_static_surface = None
        self._level_reward = None
        self._coin_animation_active = False
        self._displayed_coin_balance = self.progression.total_coins
        self._vault_balance_text = self._render_vault_balance()
        self.started = True
        self.audio.update_monster_state(self.monster.state)

    def continue_to_next_level(self) -> None:
        """Skip the roadmap hold only after the thief reaches its destination."""
        if (
            not self.level_transition
            or self.completion_summary_active
            or not self.roadmap_unlocked
            or self.level_number != self._roadmap_completed_level
        ):
            return
        learning = self.monster.adaptive_learning
        self._active_attempt_level = None
        self._load_level(self.level_number + 1, learning)
        self._begin_level_attempt()
        self.level_transition = False
        self.completion_summary_active = False
        self.roadmap_unlocked = False
        self._roadmap_elapsed = 0.0
        self._roadmap_static_surface = None
        self._roadmap_curve = ()
        self._roadmap_positions = {}
        self._level_reward = None
        self._coin_animation_active = False
        self._displayed_coin_balance = self.progression.total_coins
        self._vault_balance_text = self._render_vault_balance()
        self._refresh_level_hud_label()
        self.audio.update_monster_state(self.monster.state)

    def handle_enter(self) -> None:
        if not self.started:
            self.start()
        elif self.story_active:
            self._advance_story()
        elif self.main_roadmap_active:
            self._start_from_roadmap()
        elif self.tutorial_active:
            self._advance_tutorial()
        elif self.level_transition and self.completion_summary_active:
            self._begin_roadmap()
        elif self.level_transition:
            self.continue_to_next_level()

    def skip_story(self) -> None:
        if self.story_active:
            self._finish_story()

    def skip_tutorial(self) -> None:
        if self.tutorial_active:
            self.progression.mark_tutorial_completed()
            self.tutorial_active = False

    def activate_powerup(self, kind: PowerUpKind) -> bool:
        if (
            not self.started
            or self.story_active
            or self.main_roadmap_active
            or self.level_transition
            or self.game_over
        ):
            return False
        if kind is PowerUpKind.SECURITY_KEYCARD:
            if self.powerups.charges[kind] < 1:
                return False
            for index, door in enumerate(self.world.security_doors):
                if (
                    not door.is_open
                    and pygame.Vector2(self.player.rect.center).distance_to(
                        door.rect.center
                    ) <= 72
                    and self.world.open_security_door(index)
                ):
                    self.powerups.use_keycard()
                    self._shortcut_used = True
                    self._security_message = "SECURITY SHORTCUT OPEN  //  KEYCARD USED"
                    self._security_message_time = 2.5
                    self.audio.play_effect("key")
                    return True
            self._security_message = "KEYCARD REQUIRED NEAR A LOCKED DOOR"
            self._security_message_time = 2.5
            return False

        if not self.powerups.activate(kind):
            return False
        if kind is PowerUpKind.SMOKE_BOMB:
            self._smoke_position = self.player.rect.center
        elif kind is PowerUpKind.DECOY_DEVICE:
            facing = self.player.facing
            if facing.length_squared() == 0:
                facing = pygame.Vector2(1, 0)
            target = pygame.Vector2(self.player.rect.center) + facing * 160
            target.x = min(736, max(64, target.x))
            target.y = min(548, max(104, target.y))
            self._decoy_position = self.world._coarse_position(
                (round(target.x), round(target.y))
            )
        self._security_message = f"GADGET ACTIVE  //  {kind.value.upper()}"
        self._security_message_time = 2.5
        self.audio.play_effect(
            "detection"
            if kind in (PowerUpKind.SMOKE_BOMB, PowerUpKind.DECOY_DEVICE)
            else "key"
        )
        return True

    def _advance_story(self) -> None:
        next_scene = math.floor(self._story_elapsed / self.STORY_SCENE_SECONDS) + 1
        if next_scene >= len(self.STORY_SCENES):
            self._finish_story()
        else:
            self._story_elapsed = next_scene * self.STORY_SCENE_SECONDS

    def _finish_story(self) -> None:
        self.story_active = False
        self.audio.update_monster_state(self.monster.state)
        self.progression.mark_story_watched()
        self.main_roadmap_active = True
        self._prepare_start_roadmap()

    def _start_from_roadmap(self) -> None:
        self.main_roadmap_active = False
        self._begin_level_attempt()
        if not self.progression.tutorial_completed:
            self.tutorial_active = True
            self._tutorial_page = 0
        else:
            self.started = True

    def _advance_tutorial(self) -> None:
        self._tutorial_page += 1
        if self._tutorial_page >= len(self._tutorial_steps):
            self.progression.mark_tutorial_completed()
            self.tutorial_active = False

    def _on_story_scene_started(self, scene_index: int) -> None:
        self._story_last_scene = scene_index
        if scene_index == 3:
            self.audio.play_effect("key")
        elif scene_index in (4, 5):
            self.audio.play_effect("detection")
        elif scene_index == 7:
            self.audio.update_monster_state(MonsterState.CHASE)
        elif scene_index == 8:
            self.audio.update_monster_state(self.monster.state)

    def _update_tutorial(self, direction: pygame.Vector2) -> None:
        if self._tutorial_page == 0 and direction.length_squared() > 0:
            self._advance_tutorial()
        elif self._tutorial_page == 1 and self.collectibles.collected_count > 0:
            self._advance_tutorial()
        elif self._tutorial_page == 2 and any(
            officer.state is MonsterState.CHASE
            for officer in self.police_officers
        ):
            self._tutorial_saw_chase = True
        elif (
            self._tutorial_page == 3
            and self._tutorial_saw_chase
            and all(
                officer.state is not MonsterState.CHASE
                for officer in self.police_officers
            )
        ):
            self._advance_tutorial()
        elif self._tutorial_page == 4 and any(
            officer.state is MonsterState.INVESTIGATE
            for officer in self.police_officers
        ):
            self._advance_tutorial()

    def interact(self) -> bool:
        if self.world.disable_camera_near(self.player.rect.center):
            self._security_message = "SECURITY CAMERA DISABLED"
            self._security_message_time = 2.5
            self.audio.play_effect("key")
            return True
        if self.collectibles.collected_count == 0:
            return False
        for index, door in enumerate(self.world.security_doors):
            if (
                not door.is_open
                and pygame.Vector2(self.player.rect.center).distance_to(
                    door.rect.center
                )
                <= 58
                and self.world.open_security_door(index)
            ):
                self._shortcut_used = True
                self._security_message = "SECURITY DOOR OPEN // KEYCARD ACCEPTED"
                self._security_message_time = 2.5
                return True
        return False

    def _begin_roadmap(self) -> None:
        """Pause play and prepare one animated, non-blocking level transition."""
        if self.level_transition and not self.completion_summary_active:
            return
        self.completion_summary_active = False
        self.level_transition = True
        self.roadmap_unlocked = False
        self._roadmap_elapsed = 0.0
        self._roadmap_completed_level = self.level_number
        self._roadmap_unlocked_text = self.terminal_font.render(
            f"LEVEL {self.level_number + 1} UNLOCKED",
            True,
            (112, 218, 246),
        )
        self._prepare_roadmap()

    def _prepare_start_roadmap(self) -> None:
        current_level = self.progression.unlocked_level
        first_visible = max(1, current_level - self.ROADMAP_HISTORY_LENGTH)
        visible_levels = range(first_visible, current_level + 2)
        positions = {
            level: (
                94 + (level - first_visible) * 112,
                round(299 + math.sin(level * 1.13) * 76),
            )
            for level in visible_levels
        }
        surface = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT))
        surface.fill((5, 14, 29))
        for x in range(18, WINDOW_WIDTH, 40):
            pygame.draw.line(surface, (10, 25, 43), (x, 190), (x, 448), 1)
        for y in range(202, 449, 34):
            pygame.draw.line(surface, (10, 25, 43), (18, y), (782, y), 1)

        title = self.title_font.render(
            "CITY ROUTE // SAFEHOUSE NETWORK",
            True,
            (226, 239, 251),
        )
        subtitle = self.micro_font.render(
            "SELECT YOUR NEXT FACILITY",
            True,
            (139, 179, 212),
        )
        surface.blit(title, title.get_rect(center=(400, 44)))
        surface.blit(subtitle, subtitle.get_rect(center=(400, 74)))
        self._draw_roadmap_info_panel(
            surface,
            pygame.Rect(28, 102, 362, 66),
            self._roadmap_current_label,
            f"LEVEL {current_level}: {World.level_name_for(current_level)}",
        )
        next_level = current_level + 1
        self._draw_roadmap_info_panel(
            surface,
            pygame.Rect(410, 102, 362, 66),
            self._roadmap_completed_label,
            f"NEXT: LEVEL {next_level} // {World.level_name_for(next_level)}",
        )

        for level in range(first_visible, current_level + 1):
            curve = self._make_road_curve(
                positions[level],
                positions[level + 1],
                level,
            )
            pygame.draw.lines(surface, (3, 10, 21), False, curve, 25)
            pygame.draw.lines(surface, (32, 61, 88), False, curve, 17)
            for index in range(0, len(curve) - 1, 6):
                pygame.draw.line(
                    surface,
                    (73, 110, 142),
                    curve[index],
                    curve[index + 1],
                    2,
                )

        for level, position in positions.items():
            completed = level <= self.progression.highest_completed_level
            current = level == current_level
            self._draw_roadmap_level(
                surface,
                level,
                position,
                completed=completed,
                current=current,
                unlocked=level <= self.progression.unlocked_level,
            )

        status = self.small_font.render(
            f"LEVEL {current_level} UNLOCKED",
            True,
            (112, 218, 246),
        )
        totals = self.micro_font.render(
            f"TOTAL STARS  {self.progression.total_stars}",
            True,
            (178, 205, 225),
        )
        prompt = self.hud_font.render(
            "ENTER  BEGIN ESCAPE",
            True,
            (230, 242, 251),
        )
        surface.blit(status, status.get_rect(center=(400, 470)))
        surface.blit(totals, totals.get_rect(center=(335, 505)))
        surface.blit(prompt, prompt.get_rect(center=(335, 548)))
        self._start_roadmap_surface = surface

    def _draw_start_roadmap(self) -> None:
        if self._start_roadmap_surface is None:
            self._prepare_start_roadmap()
        assert self._start_roadmap_surface is not None
        self.screen.blit(self._start_roadmap_surface, (0, 0))
        self._draw_vault_overlay(self.screen)
        current_level = self.progression.unlocked_level
        first_visible = max(1, current_level - self.ROADMAP_HISTORY_LENGTH)
        marker_x = 94 + (current_level - first_visible) * 112
        marker_y = round(299 + math.sin(current_level * 1.13) * 76)
        pygame.draw.ellipse(
            self.screen,
            (3, 9, 18),
            (marker_x - 8, marker_y + 10, 16, 5),
        )
        pygame.draw.circle(
            self.screen,
            (224, 239, 249),
            (marker_x, marker_y - 5),
            4,
        )
        pygame.draw.rect(
            self.screen,
            (33, 99, 151),
            (marker_x - 4, marker_y - 1, 8, 11),
            border_radius=2,
        )

    @staticmethod
    def _make_story_background(kind: str) -> pygame.Surface:
        width = WINDOW_WIDTH + 120
        surface = pygame.Surface((width, WINDOW_HEIGHT))
        if kind in {"city", "exterior", "street"}:
            for y in range(330):
                blend = y / 330
                color = (
                    round(7 + blend * 5),
                    round(15 + blend * 10),
                    round(31 + blend * 18),
                )
                pygame.draw.line(surface, color, (0, y), (width, y))
            for index in range(42):
                x = (index * 193 + 61) % width
                y = 24 + (index * 67) % 194
                pygame.draw.circle(surface, (126, 158, 185), (x, y), 1)

            generator = random.Random(731)
            x = -12
            while x < width:
                building_width = generator.randint(48, 96)
                building_height = generator.randint(105, 215)
                building = pygame.Rect(
                    x,
                    326 - building_height,
                    building_width,
                    building_height,
                )
                pygame.draw.rect(surface, (12, 27, 46), building)
                pygame.draw.rect(surface, (32, 54, 75), building, 1)
                for window_y in range(building.top + 13, building.bottom - 8, 19):
                    for window_x in range(building.left + 9, building.right - 5, 16):
                        window_color = (
                            (56, 111, 143)
                            if generator.random() > 0.45
                            else (27, 54, 78)
                        )
                        pygame.draw.rect(
                            surface,
                            window_color,
                            (window_x, window_y, 5, 8),
                            border_radius=1,
                        )
                x += building_width + generator.randint(5, 13)

            pygame.draw.rect(surface, (16, 31, 48), (0, 326, width, 80))
            pygame.draw.rect(surface, (37, 54, 69), (0, 406, width, 10))
            pygame.draw.rect(surface, (12, 22, 34), (0, 416, width, 184))
            for lane_x in range(-20, width, 120):
                pygame.draw.line(
                    surface,
                    (49, 68, 82),
                    (lane_x, 504),
                    (lane_x + 62, 504),
                    2,
                )
            for lamp_x in range(70, width, 210):
                pygame.draw.line(surface, (39, 62, 81), (lamp_x, 294), (lamp_x, 408), 3)
                pygame.draw.circle(surface, (195, 178, 121), (lamp_x, 293), 5)

            if kind == "exterior":
                facade = pygame.Rect(332, 78, 340, 330)
                pygame.draw.rect(surface, (20, 39, 61), facade)
                pygame.draw.rect(surface, (91, 124, 151), facade, 2)
                for window_y in range(105, 300, 34):
                    pygame.draw.line(
                        surface,
                        (44, 75, 101),
                        (facade.left + 12, window_y),
                        (facade.right - 12, window_y),
                        1,
                    )
                for window_x in range(facade.left + 22, facade.right - 12, 42):
                    pygame.draw.rect(
                        surface,
                        (47, 102, 133),
                        (window_x, 115, 18, 19),
                        border_radius=2,
                    )
                pygame.draw.rect(surface, (7, 18, 32), (454, 327, 83, 81))
                pygame.draw.rect(surface, (96, 142, 174), (454, 327, 83, 81), 2)
                pygame.draw.rect(surface, (22, 61, 88), (440, 57, 128, 16))
                pygame.draw.rect(surface, (111, 171, 204), (440, 57, 128, 16), 1)
                sign = pygame.font.SysFont("georgia", 10, bold=True).render(
                    "CITY SECURITY",
                    True,
                    (181, 209, 225),
                )
                surface.blit(sign, sign.get_rect(center=(504, 65)))
            elif kind == "street":
                for awning_x in range(40, width, 235):
                    pygame.draw.rect(
                        surface,
                        (22, 42, 62),
                        (awning_x, 337, 140, 50),
                        border_radius=4,
                    )
                    pygame.draw.rect(
                        surface,
                        (61, 102, 133),
                        (awning_x, 337, 140, 3),
                    )
        elif kind == "corridor":
            surface.fill((8, 18, 31))
            pygame.draw.polygon(
                surface,
                (17, 37, 58),
                ((0, 0), (900, 0), (720, 395), (180, 395)),
            )
            pygame.draw.polygon(
                surface,
                (23, 38, 53),
                ((180, 395), (720, 395), (900, 600), (0, 600)),
            )
            for x in (100, 260, 640, 800):
                pygame.draw.line(surface, (54, 78, 99), (x, 0), (180 + (x // 5), 395), 2)
            for x in (300, 450, 600):
                pygame.draw.line(surface, (39, 68, 93), (x, 410), (x - 90, 600), 1)
            pygame.draw.rect(surface, (34, 59, 81), (702, 142, 42, 20), border_radius=3)
            pygame.draw.circle(surface, (102, 171, 206), (711, 152), 5)
        elif kind == "vault":
            surface.fill((9, 19, 32))
            pygame.draw.rect(surface, (18, 35, 54), (0, 0, width, 390))
            pygame.draw.polygon(
                surface,
                (24, 39, 54),
                ((0, 390), (width, 390), (width, 600), (0, 600)),
            )
            for x in range(24, width, 90):
                pygame.draw.line(surface, (35, 59, 79), (x, 40), (x, 388), 1)
            pygame.draw.rect(surface, (13, 30, 47), (351, 150, 210, 232), border_radius=5)
            pygame.draw.rect(surface, (99, 145, 177), (351, 150, 210, 232), 2, border_radius=5)
            pygame.draw.rect(surface, (16, 38, 59), (388, 181, 136, 155), border_radius=4)
            pygame.draw.rect(surface, (83, 135, 169), (388, 181, 136, 155), 2, border_radius=4)
            pygame.draw.rect(surface, (86, 146, 182), (0, 0, width, 4))
        elif kind == "police":
            surface.fill((8, 17, 31))
            pygame.draw.rect(surface, (16, 32, 50), (0, 0, width, 414))
            for x in (82, 320, 558, 796):
                pygame.draw.rect(surface, (12, 27, 44), (x, 78, 168, 112), border_radius=4)
                pygame.draw.rect(surface, (66, 128, 168), (x, 78, 168, 112), 2, border_radius=4)
                pygame.draw.line(surface, (44, 107, 145), (x + 16, 115), (x + 151, 115), 1)
                pygame.draw.circle(surface, (74, 160, 207), (x + 84, 146), 20, 1)
            pygame.draw.polygon(
                surface,
                (20, 35, 51),
                ((0, 414), (width, 414), (width, 600), (0, 600)),
            )
            pygame.draw.rect(surface, (18, 42, 65), (116, 367, 668, 76), border_radius=8)
            pygame.draw.rect(surface, (74, 117, 148), (116, 367, 668, 76), 2, border_radius=8)
        return surface

    @staticmethod
    def _draw_story_thief(
        surface: pygame.Surface,
        position: tuple[int, int],
        phase: float,
        *,
        carrying_core: bool = False,
        sneaking: bool = False,
    ) -> None:
        x, y = position
        stride = math.sin(phase * 2 * math.pi) * (7 if not sneaking else 2)
        pygame.draw.ellipse(surface, (4, 10, 20), (x - 17, y - 3, 34, 9))
        pygame.draw.line(
            surface,
            (18, 39, 59),
            (x - 4, y - 19),
            (round(x - 7 + stride), y),
            4,
        )
        pygame.draw.line(
            surface,
            (18, 39, 59),
            (x + 4, y - 19),
            (round(x + 7 - stride), y),
            4,
        )
        pygame.draw.rect(surface, (31, 93, 143), (x - 9, y - 46, 18, 28), border_radius=5)
        pygame.draw.circle(surface, (142, 174, 193), (x, y - 55), 9)
        pygame.draw.arc(surface, (18, 42, 64), (x - 11, y - 66, 22, 19), 0, math.pi, 4)
        pygame.draw.line(
            surface,
            (31, 93, 143),
            (x - 7, y - 39),
            (x - 13, y - 25 + round(stride)),
            4,
        )
        arm_end = (x + 15, y - 36) if carrying_core else (x + 13, y - 26)
        pygame.draw.line(surface, (31, 93, 143), (x + 7, y - 40), arm_end, 4)
        if carrying_core:
            core_center = (x + 21, y - 38)
            pygame.draw.circle(surface, (49, 121, 165), core_center, 12, 1)
            pygame.draw.polygon(
                surface,
                (112, 207, 240),
                (
                    (core_center[0], core_center[1] - 7),
                    (core_center[0] + 6, core_center[1]),
                    (core_center[0], core_center[1] + 7),
                    (core_center[0] - 6, core_center[1]),
                ),
            )

    @staticmethod
    def _draw_story_officer(
        surface: pygame.Surface,
        position: tuple[int, int],
        phase: float,
    ) -> None:
        x, y = position
        stride = round(math.sin(phase * 2 * math.pi) * 5)
        pygame.draw.ellipse(surface, (4, 10, 20), (x - 18, y - 3, 36, 9))
        pygame.draw.line(surface, (15, 30, 48), (x - 4, y - 20), (x - 7 + stride, y), 5)
        pygame.draw.line(surface, (15, 30, 48), (x + 4, y - 20), (x + 7 - stride, y), 5)
        pygame.draw.rect(surface, (29, 61, 100), (x - 10, y - 48, 20, 30), border_radius=4)
        pygame.draw.circle(surface, (196, 209, 218), (x, y - 57), 9)
        pygame.draw.rect(surface, (22, 47, 76), (x - 11, y - 67, 22, 5), border_radius=2)
        pygame.draw.circle(surface, (210, 183, 91), (x + 4, y - 39), 2)

    @staticmethod
    def _draw_story_vehicle(
        surface: pygame.Surface,
        position: tuple[int, int],
        phase: float,
    ) -> None:
        x, y = position
        pygame.draw.ellipse(surface, (4, 10, 20), (x - 59, y + 12, 118, 12))
        pygame.draw.rect(surface, (20, 48, 76), (x - 55, y - 20, 110, 31), border_radius=9)
        pygame.draw.polygon(
            surface,
            (27, 61, 92),
            ((x - 29, y - 20), (x - 15, y - 37), (x + 24, y - 37), (x + 39, y - 20)),
        )
        pygame.draw.rect(surface, (96, 153, 183), (x - 12, y - 34, 31, 13), border_radius=2)
        pygame.draw.circle(surface, (9, 17, 27), (x - 34, y + 9), 10)
        pygame.draw.circle(surface, (9, 17, 27), (x + 34, y + 9), 10)
        red_blue = (220, 66, 80) if round(phase * 5) % 2 == 0 else (69, 150, 225)
        pygame.draw.rect(surface, red_blue, (x - 12, y - 42, 24, 5), border_radius=2)

    def _draw_story(self) -> None:
        scene_index = min(
            int(self._story_elapsed / self.STORY_SCENE_SECONDS),
            len(self.STORY_SCENES) - 1,
        )
        scene_progress = (
            self._story_elapsed / self.STORY_SCENE_SECONDS - scene_index
        )
        background_kind, _, _ = self.STORY_SCENES[scene_index]
        background = self._story_backgrounds[background_kind]
        camera_offset = round(48 + 20 * math.sin(self._story_elapsed * 0.65))
        self.screen.blit(
            background,
            (0, 0),
            pygame.Rect(camera_offset, 0, WINDOW_WIDTH, WINDOW_HEIGHT),
        )
        animation_phase = self._story_elapsed * 1.7
        if scene_index == 1:
            x = round(-20 + scene_progress * 405)
            self._draw_story_thief(self.screen, (x, 455), animation_phase, sneaking=True)
        elif scene_index == 2:
            x = round(88 + scene_progress * 380)
            self._story_light_surface.fill((0, 0, 0, 0))
            sweep = round(525 + 75 * math.sin(animation_phase))
            pygame.draw.polygon(
                self._story_light_surface,
                (91, 170, 214, 42),
                ((710, 160), (sweep - 85, 397), (sweep + 85, 397)),
            )
            self.screen.blit(self._story_light_surface, (0, 0))
            pygame.draw.circle(self.screen, (130, 186, 218), (710, 160), 6)
            self._draw_story_thief(self.screen, (x, 418), animation_phase, sneaking=True)
        elif scene_index == 3:
            x = round(185 + scene_progress * 165)
            core_taken = scene_progress > 0.62
            self._draw_story_thief(
                self.screen,
                (x, 466),
                animation_phase,
                carrying_core=core_taken,
            )
            core_center = (455, 267)
            if not core_taken:
                glow = 8 + round(2 * math.sin(animation_phase * 2))
                pygame.draw.circle(self.screen, (41, 91, 119), core_center, 23 + glow, 1)
                pygame.draw.polygon(
                    self.screen,
                    (117, 215, 246),
                    (
                        (core_center[0], core_center[1] - 14),
                        (core_center[0] + 12, core_center[1]),
                        (core_center[0], core_center[1] + 14),
                        (core_center[0] - 12, core_center[1]),
                    ),
                )
                self.screen.blit(
                    self._story_core_label,
                    self._story_core_label.get_rect(center=(455, 303)),
                )
        elif scene_index == 4:
            pulse = 0.5 + 0.5 * math.sin(animation_phase * 6)
            self._story_light_surface.fill((0, 0, 0, 0))
            self._story_light_surface.fill((105, 15, 24, round(30 + pulse * 38)))
            self.screen.blit(self._story_light_surface, (0, 0))
            for x in (120, 400, 680):
                pygame.draw.circle(self.screen, (239, 69, 78), (x, 76), 6 + round(pulse * 3))
            self._draw_story_thief(
                self.screen,
                (round(730 - scene_progress * 420), 463),
                animation_phase,
                carrying_core=True,
            )
        elif scene_index == 5:
            self._draw_story_officer(self.screen, (314, 454), animation_phase)
            self._draw_story_officer(self.screen, (510, 454), animation_phase + 0.5)
            pygame.draw.rect(self.screen, (17, 58, 84), (397, 264, 92, 63), border_radius=4)
            pygame.draw.rect(self.screen, (100, 183, 215), (397, 264, 92, 63), 2, border_radius=4)
            pygame.draw.polygon(
                self.screen,
                (147, 207, 229),
                ((441, 275), (460, 294), (441, 314), (423, 294)),
            )
            pygame.draw.line(self.screen, (227, 71, 87), (421, 294), (460, 294), 2)
        elif scene_index == 6:
            x = round(-34 + scene_progress * 835)
            self._draw_story_thief(
                self.screen,
                (x, 477),
                animation_phase,
                carrying_core=True,
            )
        elif scene_index == 7:
            thief_x = round(70 + scene_progress * 520)
            vehicle_x = round(870 - scene_progress * 620)
            self._draw_story_thief(
                self.screen,
                (thief_x, 477),
                animation_phase,
                carrying_core=True,
            )
            self._draw_story_vehicle(
                self.screen,
                (vehicle_x, 486),
                animation_phase,
            )
            self.screen.blit(
                self._story_slogan_text,
                self._story_slogan_text.get_rect(center=(400, 254)),
            )
        elif scene_index == 8:
            title_alpha = min(255, round(scene_progress * 430))
            self._story_title_text.set_alpha(title_alpha)
            self._story_title_subtitle.set_alpha(title_alpha)
            self.screen.blit(
                self._story_title_text,
                self._story_title_text.get_rect(center=(400, 258)),
            )
            self.screen.blit(
                self._story_title_subtitle,
                self._story_title_subtitle.get_rect(center=(400, 311)),
            )

        fade_alpha = 0
        if scene_progress < 0.1:
            fade_alpha = round(255 * (1 - scene_progress / 0.1))
        elif scene_progress > 0.9:
            fade_alpha = round(255 * ((scene_progress - 0.9) / 0.1))
        if fade_alpha:
            self._story_fade_surface.fill((1, 5, 12, fade_alpha))
            self.screen.blit(self._story_fade_surface, (0, 0))

        heading, dialogue = self._story_captions[scene_index]
        self.screen.blit(self._story_caption_panel, (32, 472))
        self.screen.blit(heading, (50, 486))
        self.screen.blit(dialogue, (50, 514))
        for index in range(len(self.STORY_SCENES)):
            color = (97, 193, 231) if index <= scene_index else (43, 68, 91)
            pygame.draw.rect(
                self.screen,
                color,
                (50 + index * 22, 18, 14, 3),
                border_radius=1,
            )
        self.screen.blit(
            self._story_skip_text,
            self._story_skip_text.get_rect(bottomright=(WINDOW_WIDTH - 24, WINDOW_HEIGHT - 14)),
        )

    def _draw_tutorial(self) -> None:
        self.screen.blit(self._tutorial_overlay, (0, 0))
        panel = pygame.Rect(32, 420, 736, 148)
        pygame.draw.rect(self.screen, (9, 24, 42), panel, border_radius=7)
        pygame.draw.rect(self.screen, (82, 153, 198), panel, 1, border_radius=7)
        header = self.micro_font.render(
            f"FIRST-RUN TUTORIAL  //  {self._tutorial_page + 1} OF "
            f"{len(self._tutorial_steps)}",
            True,
            (139, 190, 220),
        )
        message = self.small_font.render(
            self._tutorial_steps[self._tutorial_page],
            True,
            (232, 241, 248),
        )
        if self._tutorial_page == 1:
            message = self.small_font.render(
                f"KEYS: Collect all three keys to unlock the exit. "
                f"FOUND {self.collectibles.collected_count}/3.",
                True,
                (232, 241, 248),
            )
        self.screen.blit(header, (panel.left + 20, panel.top + 20))
        self.screen.blit(message, (panel.left + 20, panel.top + 58))
        controls = self.micro_font.render(
            "ENTER  CONTINUE     T  SKIP TUTORIAL",
            True,
            (160, 192, 216),
        )
        self.screen.blit(controls, (panel.left + 20, panel.bottom - 30))

    def _draw_level_summary(self) -> None:
        self.screen.blit(self._terminal_overlay, (0, 0))
        panel = pygame.Rect(92, 116, 616, 368)
        pygame.draw.rect(self.screen, (14, 31, 50), panel, border_radius=8)
        pygame.draw.rect(self.screen, (93, 164, 205), panel, 1, border_radius=8)
        title = self.terminal_font.render(
            "FACILITY ESCAPED",
            True,
            (126, 222, 195),
        )
        self.screen.blit(title, title.get_rect(center=(400, 176)))
        name = self.small_font.render(
            f"LEVEL {self.level_number}  //  {self.world.level_name}",
            True,
            (194, 215, 232),
        )
        self.screen.blit(name, name.get_rect(center=(400, 224)))
        reward = self._level_reward
        if reward is None:
            attempts = self.progression.attempts_per_level.get(
                self.level_number,
                0,
            )
            stars = 0
            best_stars = self.progression.best_stars_per_level.get(
                self.level_number,
                0,
            )
            coins_earned = 0
            bonus_objectives = 0
            objective_bonus = 0
            first_completion = False
        else:
            attempts = reward.attempts
            stars = reward.stars_earned
            best_stars = reward.best_stars
            coins_earned = reward.coins_earned
            bonus_objectives = reward.bonus_objectives
            objective_bonus = reward.objective_bonus
            first_completion = reward.is_first_completion
        next_level_state = (
            "UNLOCKED"
            if first_completion
            else "AVAILABLE"
        )
        details = (
            f"ATTEMPTS TO COMPLETE  {attempts}",
            f"STARS EARNED  {stars}/5   //   BEST  {best_stars}/5",
            (
                f"COINS EARNED  +{coins_earned}"
                if first_completion
                else "REPLAY COMPLETE  //  NO COMPLETION COINS"
            ),
            f"NEXT LEVEL  {self.level_number + 1}  {next_level_state}",
            (
                f"OPTIONAL OBJECTIVES  {bonus_objectives}  //  "
                f"+{objective_bonus} BONUS COINS"
            ),
            f"HEIST VAULT BALANCE  {self.progression.total_coins}",
        )
        for index, line in enumerate(details):
            font = self.micro_font if index >= 2 else self.small_font
            color = (175, 201, 220) if index >= 2 else (213, 230, 242)
            text = font.render(line, True, color)
            self.screen.blit(text, text.get_rect(center=(400, 290 + index * 25)))
        for index in range(5):
            animation = self._completion_elapsed - index * 0.12
            scale = min(1.0, max(0.0, animation / 0.2))
            radius = round(7 + 4 * scale)
            self._draw_star(
                self.screen,
                (344 + index * 28, 252),
                radius,
                filled=index < stars and animation >= 0,
            )
        pygame.draw.rect(
            self.screen,
            (25, 82, 116),
            self._summary_continue_rect,
            border_radius=5,
        )
        pygame.draw.rect(
            self.screen,
            (102, 182, 220),
            self._summary_continue_rect,
            1,
            border_radius=5,
        )
        button_text = self.micro_font.render(
            "CONTINUE  //  ENTER",
            True,
            (223, 242, 251),
        )
        self.screen.blit(
            button_text,
            button_text.get_rect(center=self._summary_continue_rect.center),
        )

    def _prepare_roadmap(self) -> None:
        completed_level = self._roadmap_completed_level
        first_visible_level = max(
            1,
            completed_level - self.ROADMAP_HISTORY_LENGTH + 1,
        )
        visible_levels = range(first_visible_level, completed_level + 2)
        self._roadmap_positions = {
            level: (
                self.ROADMAP_CURRENT_X
                + (level - completed_level) * self.ROADMAP_STEP_X,
                round(292 + math.sin(level * 1.13) * 82),
            )
            for level in visible_levels
        }
        self._roadmap_curve = self._make_road_curve(
            self._roadmap_positions[completed_level],
            self._roadmap_positions[completed_level + 1],
            completed_level,
        )

        surface = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT))
        surface.fill((5, 14, 29))
        for x in range(18, WINDOW_WIDTH, 40):
            pygame.draw.line(surface, (10, 25, 43), (x, 190), (x, 448), 1)
        for y in range(202, 449, 34):
            pygame.draw.line(surface, (10, 25, 43), (18, y), (782, y), 1)
        for index, x in enumerate(range(28, 778, 74)):
            top = 198 + (index % 3) * 11
            bottom = 425 - (index % 2) * 13
            pygame.draw.rect(surface, (9, 23, 40), (x, 202, 42, 30))
            pygame.draw.rect(surface, (9, 23, 40), (x + 12, 390, 48, 34))
            pygame.draw.rect(
                surface,
                (17, 38, 59),
                (x + 5, top, 5, 5),
                border_radius=1,
            )
            pygame.draw.rect(
                surface,
                (17, 38, 59),
                (x + 24, bottom, 5, 5),
                border_radius=1,
            )

        surface.blit(
            self._roadmap_title,
            self._roadmap_title.get_rect(center=(WINDOW_WIDTH // 2, 45)),
        )
        surface.blit(
            self._roadmap_subtitle,
            self._roadmap_subtitle.get_rect(center=(WINDOW_WIDTH // 2, 75)),
        )
        self._draw_roadmap_info_panel(
            surface,
            pygame.Rect(28, 103, 362, 66),
            self._roadmap_completed_label,
            f"LEVEL {completed_level}: {self.world.level_name}",
        )
        next_level = completed_level + 1
        self._draw_roadmap_info_panel(
            surface,
            pygame.Rect(410, 103, 362, 66),
            self._roadmap_next_label,
            f"LEVEL {next_level}: {World.level_name_for(next_level)}",
        )

        for level in range(first_visible_level, completed_level + 1):
            curve = self._make_road_curve(
                self._roadmap_positions[level],
                self._roadmap_positions[level + 1],
                level,
            )
            pygame.draw.lines(surface, (3, 10, 21), False, curve, 25)
            pygame.draw.lines(surface, (32, 61, 88), False, curve, 17)
            for index in range(0, len(curve) - 1, 6):
                pygame.draw.line(
                    surface,
                    (73, 110, 142),
                    curve[index],
                    curve[index + 1],
                    2,
                )

        for level, position in self._roadmap_positions.items():
            completed = level <= completed_level
            self._draw_roadmap_level(
                surface,
                level,
                position,
                completed=completed,
                current=level == completed_level + 1,
                unlocked=level <= self.progression.unlocked_level,
            )

        pygame.draw.rect(surface, (10, 27, 46), (28, 454, 744, 105), border_radius=6)
        pygame.draw.rect(
            surface,
            (54, 105, 145),
            (28, 454, 744, 105),
            1,
            border_radius=6,
        )
        surface.blit(
            self.micro_font.render(
                f"ROUTE HISTORY  //  LEVEL {first_visible_level} TO {next_level}",
                True,
                (126, 166, 199),
            ),
            (48, 469),
        )
        self._roadmap_static_surface = surface
        reward = self._level_reward
        self._coin_animation_active = bool(
            reward is not None and reward.coins_earned > 0
        )
        self._coin_animation_elapsed = 0.0
        self._coin_animation_amount = (
            reward.coins_earned if reward is not None else 0
        )
        self._coin_reward_text = (
            self.micro_font.render(
                f"+{self._coin_animation_amount} COINS",
                True,
                (244, 211, 128),
            )
            if self._coin_animation_active
            else None
        )
        if not self._coin_animation_active:
            self._displayed_coin_balance = self.progression.total_coins
            self._vault_balance_text = self._render_vault_balance()

    def _draw_roadmap_level(
        self,
        surface: pygame.Surface,
        level: int,
        position: tuple[int, int],
        *,
        completed: bool,
        current: bool,
        unlocked: bool,
    ) -> None:
        fill = (
            (26, 86, 126)
            if completed
            else (31, 130, 170)
            if current
            else (19, 40, 60)
            if unlocked
            else (13, 25, 38)
        )
        outline = (
            (112, 193, 230)
            if completed
            else (198, 239, 251)
            if current
            else (62, 94, 122)
            if unlocked
            else (49, 66, 82)
        )
        pygame.draw.circle(surface, (4, 12, 23), position, 22)
        pygame.draw.circle(surface, fill, position, 17)
        pygame.draw.circle(surface, outline, position, 17, 2)
        if completed:
            pygame.draw.lines(
                surface,
                (197, 232, 247),
                False,
                (
                    (position[0] - 6, position[1]),
                    (position[0] - 1, position[1] + 5),
                    (position[0] + 7, position[1] - 5),
                ),
                2,
            )
        elif not unlocked:
            pygame.draw.arc(
                surface,
                (143, 166, 183),
                (position[0] - 5, position[1] - 8, 10, 11),
                math.pi,
                math.tau,
                2,
            )
            pygame.draw.rect(
                surface,
                (143, 166, 183),
                (position[0] - 6, position[1] - 2, 12, 9),
                border_radius=2,
            )
        else:
            pygame.draw.circle(surface, (230, 249, 255), position, 4)

        best_stars = self.progression.best_stars_per_level.get(level, 0)
        for index in range(5):
            self._draw_star(
                surface,
                (position[0] - 28 + index * 14, position[1] - 29),
                5,
                filled=index < best_stars,
            )
        level_label = self.micro_font.render(
            f"LEVEL {level}",
            True,
            (196, 237, 248) if unlocked else (115, 139, 158),
        )
        surface.blit(
            level_label,
            level_label.get_rect(center=(position[0], position[1] + 27)),
        )
        district_name = self._fit_text(
            World.level_name_for(level),
            self.micro_font,
            108,
        )
        surface.blit(
            district_name,
            district_name.get_rect(center=(position[0], position[1] + 40)),
        )
        status = (
            "COMPLETED"
            if completed
            else "CURRENT"
            if current
            else "UNLOCKED"
            if unlocked
            else "LOCKED"
        )
        status_color = (
            (131, 207, 228)
            if completed or current
            else (117, 174, 202)
            if unlocked
            else (102, 119, 133)
        )
        status_text = self.micro_font.render(status, True, status_color)
        surface.blit(
            status_text,
            status_text.get_rect(center=(position[0], position[1] + 53)),
        )

    @staticmethod
    def _draw_star(
        surface: pygame.Surface,
        center: tuple[int, int],
        radius: int,
        *,
        filled: bool,
    ) -> None:
        points = []
        for index in range(10):
            point_radius = radius if index % 2 == 0 else radius * 0.46
            angle = -math.pi / 2 + index * math.pi / 5
            points.append(
                (
                    round(center[0] + math.cos(angle) * point_radius),
                    round(center[1] + math.sin(angle) * point_radius),
                )
            )
        fill = (235, 190, 67) if filled else (35, 38, 42)
        outline = (255, 223, 125) if filled else (201, 160, 64)
        pygame.draw.polygon(surface, fill, points)
        pygame.draw.polygon(surface, outline, points, 1)

    def _draw_roadmap_info_panel(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        heading: pygame.Surface,
        detail: str,
    ) -> None:
        pygame.draw.rect(surface, (9, 25, 43), rect, border_radius=4)
        pygame.draw.rect(surface, (39, 78, 111), rect, 1, border_radius=4)
        surface.blit(heading, (rect.left + 12, rect.top + 8))
        detail_text = self._fit_text(detail, self.small_font, rect.width - 24)
        surface.blit(detail_text, (rect.left + 12, rect.top + 31))

    @staticmethod
    def _make_road_curve(
        start: tuple[int, int],
        end: tuple[int, int],
        segment_number: int,
    ) -> tuple[tuple[int, int], ...]:
        start_x, start_y = start
        end_x, end_y = end
        bend = math.sin(segment_number * 1.37) * 34
        first_control = (
            start_x + (end_x - start_x) / 3,
            start_y + (end_y - start_y) / 3 - bend,
        )
        second_control = (
            start_x + (end_x - start_x) * 2 / 3,
            start_y + (end_y - start_y) * 2 / 3 + bend,
        )
        points = []
        for step in range(41):
            t = step / 40
            inverse = 1 - t
            x = (
                inverse**3 * start_x
                + 3 * inverse**2 * t * first_control[0]
                + 3 * inverse * t**2 * second_control[0]
                + t**3 * end_x
            )
            y = (
                inverse**3 * start_y
                + 3 * inverse**2 * t * first_control[1]
                + 3 * inverse * t**2 * second_control[1]
                + t**3 * end_y
            )
            points.append((round(x), round(y)))
        return tuple(points)

    def _update_roadmap(self, frame_time: float) -> None:
        self._roadmap_elapsed += frame_time
        self._vault_collection_flash = max(
            0.0,
            self._vault_collection_flash - frame_time,
        )
        if self._coin_animation_active:
            self._coin_animation_elapsed += frame_time
            if self._coin_animation_elapsed >= self.COIN_ANIMATION_SECONDS:
                self._coin_animation_active = False
                self._displayed_coin_balance = self.progression.total_coins
                self._vault_balance_text = self._render_vault_balance()
                self._vault_collection_flash = 0.75
                self.audio.play_effect("coin")
        if self._roadmap_elapsed >= self.ROADMAP_TRAVEL_SECONDS:
            self.roadmap_unlocked = True
        if (
            self.roadmap_unlocked
            and self._roadmap_elapsed
            >= self.ROADMAP_TRAVEL_SECONDS + self.ROADMAP_UNLOCK_HOLD_SECONDS
        ):
            self.continue_to_next_level()

    def _roadmap_marker_position(self) -> tuple[int, int]:
        progress = min(1.0, self._roadmap_elapsed / self.ROADMAP_TRAVEL_SECONDS)
        eased = progress * progress * (3 - 2 * progress)
        curve_position = eased * (len(self._roadmap_curve) - 1)
        lower_index = math.floor(curve_position)
        upper_index = min(lower_index + 1, len(self._roadmap_curve) - 1)
        fraction = curve_position - lower_index
        start = self._roadmap_curve[lower_index]
        end = self._roadmap_curve[upper_index]
        return (
            round(start[0] + (end[0] - start[0]) * fraction),
            round(start[1] + (end[1] - start[1]) * fraction),
        )

    def _draw_roadmap(self) -> None:
        if self._roadmap_static_surface is None:
            return
        self.screen.blit(self._roadmap_static_surface, (0, 0))
        self._draw_vault_overlay(self.screen)
        next_position = self._roadmap_positions[self._roadmap_completed_level + 1]
        if self.roadmap_unlocked:
            pulse = 14 + round(3 * math.sin(pygame.time.get_ticks() / 120))
            pygame.draw.circle(self.screen, (104, 218, 244), next_position, pulse, 2)
            unlocked = self._roadmap_unlocked_text
            self.screen.blit(
                unlocked,
                unlocked.get_rect(center=(WINDOW_WIDTH // 2, 495)),
            )
            self.screen.blit(
                self._roadmap_continue_message,
                self._roadmap_continue_message.get_rect(
                    center=(WINDOW_WIDTH // 2, 532)
                ),
            )
        else:
            self.screen.blit(
                self._roadmap_travel_message,
                self._roadmap_travel_message.get_rect(
                    center=(WINDOW_WIDTH // 2, 496)
                ),
            )
            progress = min(
                1.0,
                self._roadmap_elapsed / self.ROADMAP_TRAVEL_SECONDS,
            )
            progress_rect = pygame.Rect(50, 526, 500, 8)
            pygame.draw.rect(self.screen, (24, 48, 70), progress_rect, border_radius=4)
            fill_rect = pygame.Rect(
                progress_rect.left,
                progress_rect.top,
                round(progress_rect.width * progress),
                progress_rect.height,
            )
            if fill_rect.width:
                pygame.draw.rect(
                    self.screen,
                    (83, 190, 229),
                    fill_rect,
                    border_radius=4,
                )

        marker_x, marker_y = self._roadmap_marker_position()
        pygame.draw.ellipse(
            self.screen,
            (3, 9, 18),
            (marker_x - 8, marker_y + 10, 16, 5),
        )
        pygame.draw.circle(
            self.screen,
            (224, 239, 249),
            (marker_x, marker_y - 5),
            4,
        )
        pygame.draw.rect(
            self.screen,
            (33, 99, 151),
            (marker_x - 4, marker_y - 1, 8, 11),
            border_radius=2,
        )
        pygame.draw.line(
            self.screen,
            (177, 219, 243),
            (marker_x - 3, marker_y + 9),
            (marker_x - 5, marker_y + 13),
            2,
        )
        pygame.draw.line(
            self.screen,
            (177, 219, 243),
            (marker_x + 3, marker_y + 9),
            (marker_x + 5, marker_y + 13),
            2,
        )

    def toggle_mute(self) -> bool:
        """Mute or restore all game audio; returns the new mute state."""
        return self.audio.toggle_mute()

    def reset_learning(self) -> None:
        """Reset learned hiding data without restarting the current game."""
        for officer in self.police_officers:
            officer.reset_learning()

    @staticmethod
    def _make_vault_icon() -> pygame.Surface:
        icon = pygame.Surface((72, 72), pygame.SRCALPHA)
        pygame.draw.rect(icon, (35, 29, 19), (7, 9, 58, 54), border_radius=8)
        pygame.draw.rect(icon, (222, 174, 64), (7, 9, 58, 54), 3, border_radius=8)
        pygame.draw.circle(icon, (126, 91, 37), (36, 36), 19)
        pygame.draw.circle(icon, (246, 205, 107), (36, 36), 17, 3)
        pygame.draw.circle(icon, (176, 127, 48), (36, 36), 8, 2)
        pygame.draw.line(icon, (255, 227, 151), (36, 25), (36, 47), 3)
        pygame.draw.line(icon, (255, 227, 151), (25, 36), (47, 36), 3)
        for x, y in ((15, 17), (57, 17), (15, 55), (57, 55)):
            pygame.draw.circle(icon, (255, 224, 132), (x, y), 2)
        return icon

    def _render_vault_balance(self) -> pygame.Surface:
        return self.micro_font.render(
            f"{self._displayed_coin_balance:,} COINS",
            True,
            (243, 217, 153),
        )

    def _draw_vault_overlay(self, surface: pygame.Surface) -> None:
        center = self.VAULT_POSITION
        pulse = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() / 360)
        pygame.draw.circle(
            surface,
            (62, 49, 28),
            center,
            39 + round(pulse * 3),
            1,
        )
        surface.blit(self._vault_icon, self._vault_icon.get_rect(center=center))
        surface.blit(
            self._vault_title,
            self._vault_title.get_rect(center=(center[0], center[1] - 42)),
        )
        surface.blit(
            self._vault_balance_text,
            self._vault_balance_text.get_rect(center=(center[0], center[1] + 42)),
        )
        sparkle_points = (
            (center[0] - 36, center[1] - 27),
            (center[0] + 34, center[1] - 20),
            (center[0] - 29, center[1] + 25),
            (center[0] + 34, center[1] + 27),
        )
        for index, point in enumerate(sparkle_points):
            brightness = round(140 + 110 * (0.5 + 0.5 * math.sin(pulse * 6 + index)))
            color = (brightness, round(brightness * 0.79), 105)
            pygame.draw.line(
                surface,
                color,
                (point[0] - 3, point[1]),
                (point[0] + 3, point[1]),
                1,
            )
            pygame.draw.line(
                surface,
                color,
                (point[0], point[1] - 3),
                (point[0], point[1] + 3),
                1,
            )

        if self._coin_animation_active:
            origin = self._roadmap_positions.get(
                self._roadmap_completed_level,
                (self.ROADMAP_CURRENT_X, 292),
            )
            destination = (center[0], center[1] - 4)
            control = (
                round((origin[0] + destination[0]) / 2),
                min(origin[1], destination[1]) - 82,
            )
            for index in range(5):
                progress = (
                    self._coin_animation_elapsed - index * 0.13
                ) / 1.15
                if not 0 <= progress <= 1:
                    continue
                inverse = 1 - progress
                x = round(
                    inverse**2 * origin[0]
                    + 2 * inverse * progress * control[0]
                    + progress**2 * destination[0]
                )
                y = round(
                    inverse**2 * origin[1]
                    + 2 * inverse * progress * control[1]
                    + progress**2 * destination[1]
                )
                rotation = progress * math.tau + index * 0.7
                coin_width = max(4, round(14 * abs(math.cos(rotation))))
                pygame.draw.circle(surface, (112, 82, 32), (x, y), 10)
                pygame.draw.ellipse(
                    surface,
                    (248, 204, 89),
                    (x - coin_width // 2, y - 6, coin_width, 12),
                )
                pygame.draw.ellipse(
                    surface,
                    (255, 236, 164),
                    (x - coin_width // 2, y - 6, coin_width, 12),
                    1,
                )
            if self._coin_reward_text is not None:
                surface.blit(
                    self._coin_reward_text,
                    self._coin_reward_text.get_rect(
                        center=(center[0], center[1] - 56)
                    ),
                )
        if self._vault_collection_flash > 0:
            flash = self._vault_collection_flash
            for index in range(8):
                angle = index * math.tau / 8 + pygame.time.get_ticks() / 800
                distance = round(37 + (1 - flash / 0.75) * 13)
                start = (
                    round(center[0] + math.cos(angle) * distance),
                    round(center[1] + math.sin(angle) * distance),
                )
                end = (
                    round(center[0] + math.cos(angle) * (distance + 6)),
                    round(center[1] + math.sin(angle) * (distance + 6)),
                )
                pygame.draw.line(surface, (255, 224, 136), start, end, 2)

    def start(self) -> None:
        """Begin the opening story after the title screen."""
        if self.started:
            return
        self.started = True
        self.story_active = True
        self._story_page = 0
        self._story_elapsed = 0.0

    def draw(self) -> None:
        self.screen.fill(BACKGROUND_COLOR)
        if not self.started:
            self._draw_title_screen()
            pygame.display.flip()
            return
        if self.story_active:
            self._draw_story()
            pygame.display.flip()
            return
        if self.main_roadmap_active:
            self._draw_start_roadmap()
            pygame.display.flip()
            return
        if self.level_transition:
            if self.completion_summary_active:
                self._draw_level_summary()
            else:
                self._draw_roadmap()
            pygame.display.flip()
            return

        self.world.draw(
            self.screen,
            exit_unlocked=self.collectibles.collected_count
            == self.collectibles.total_count,
        )
        self.powerups.draw_pickups(self.screen, self.elapsed_time)
        self._draw_powerup_effects()
        self.optional_objectives.draw(
            self.screen,
            self.elapsed_time,
            self.player.rect.center,
        )
        self.collectibles.draw(self.screen)
        if self.debug_mode:
            for officer in self.police_officers:
                officer.draw_debug(self.screen)
        self.player.draw(self.screen)
        for officer in self.police_officers:
            officer.draw(self.screen)

        self._draw_state_feedback()
        self._draw_hud()

        if self.tutorial_active:
            self._draw_tutorial()
        if self.game_over:
            self._draw_game_over()

        pygame.display.flip()

    def _draw_hud(self) -> None:
        pygame.draw.rect(self.screen, HUD_COLOR, (0, 0, WINDOW_WIDTH, HUD_HEIGHT))
        pygame.draw.line(self.screen, (68, 139, 192), (0, 1), (WINDOW_WIDTH, 1), 2)
        pygame.draw.line(
            self.screen,
            (34, 65, 94),
            (0, HUD_HEIGHT - 1),
            (WINDOW_WIDTH, HUD_HEIGHT - 1),
            1,
        )

        title = self.title_font.render("HUNTER AI", True, TEXT_COLOR)
        self.screen.blit(title, (22, 7))
        self.screen.blit(self._level_hud_label, (24, 39))

        chasing = any(
            officer.state is MonsterState.CHASE
            for officer in self.police_officers
        )
        state = MonsterState.CHASE if chasing else self.monster.state
        state_colors = {
            MonsterState.PATROL: (164, 198, 226),
            MonsterState.INVESTIGATE: (194, 214, 233),
            MonsterState.CHASE: (239, 96, 106),
            MonsterState.SEARCH: (155, 190, 222),
            MonsterState.ADAPT: (105, 183, 226),
        }
        self._draw_hud_panel((218, 8, 188, 48), (64, 111, 153))
        key_title = self.micro_font.render("KEYS FOUND", True, MUTED_TEXT_COLOR)
        self.screen.blit(key_title, (263, 11))
        count = self.collectibles.collected_count
        count_text = self.hud_font.render(f"{count}/3", True, KEY_COLOR)
        self.screen.blit(count_text, (230, 28))
        for index, key in enumerate(self.collectibles.keys):
            x = 318 + index * 27
            y = 35
            pygame.draw.circle(
                self.screen,
                key.color if key.collected else (48, 67, 87),
                (x, y),
                6,
                1,
            )
            if key.collected:
                pygame.draw.circle(self.screen, key.color, (x, y), 2)

        self._draw_hud_panel((418, 8, 214, 48), (64, 111, 153))
        state_label = self.micro_font.render(
            f"POLICE // {len(self.police_officers)} ACTIVE",
            True,
            MUTED_TEXT_COLOR,
        )
        self.screen.blit(state_label, (440, 11))
        state_text = self.hud_font.render(state.value, True, state_colors[state])
        self.screen.blit(state_text, (440, 27))

        self._draw_hud_panel((643, 8, 145, 48), (64, 111, 153))
        status_color = (
            (239, 112, 121)
            if self.game_over
            else (238, 105, 112)
            if chasing
            else (165, 202, 231)
        )
        status = (
            "CAUGHT"
            if self.game_over
            else "PURSUIT"
            if chasing
            else "ON THE RUN"
        )
        self.screen.blit(
            self.micro_font.render("THIEF STATUS", True, MUTED_TEXT_COLOR),
            (655, 11),
        )
        self.screen.blit(
            self.small_font.render(status, True, status_color),
            (655, 29),
        )
        challenge_name = self.world.difficulty.challenge_name
        if challenge_name is not None:
            time_limit = self.world.difficulty.time_limit_seconds
            challenge_detail = (
                f"{max(0, time_limit - self.elapsed_time):.0f}s"
                if time_limit is not None
                else "ACTIVE"
            )
            challenge_text = self._fit_text(
                f"{challenge_name}  {challenge_detail}",
                self.micro_font,
                132,
            )
            self.screen.blit(challenge_text, (649, 45))

        if self.game_over:
            hint_label = (
                "R RETRY   M AUDIO: "
                + ("OFF" if self.audio.muted else "ON")
                + "   ESC QUIT"
            )
        else:
            hint_label = (
                "MOVE: WASD / ARROWS   1-5 GADGETS   M AUDIO: "
                + ("OFF" if self.audio.muted else "ON")
                + "   E DOOR   F1 AI   F2 RESET"
            )
        hint = self._fit_text(hint_label, self.small_font, 376)
        self.screen.blit(hint, (22, 57))

        if not self.game_over:
            latest_decision = (
                self._security_message
                if self._security_message_time > 0
                else f"POLICE RADIO // {self.monster.decision_log[-1]}"
            )
            decision_text = self._fit_text(
                latest_decision,
                self.micro_font,
                230,
            )
            self.screen.blit(decision_text, (410, 59))
        totals = self.micro_font.render(
            f"C {self.progression.total_coins}  S {self.progression.total_stars}",
            True,
            MUTED_TEXT_COLOR,
        )
        self.screen.blit(totals, totals.get_rect(topright=(780, 59)))
        self._draw_powerup_hud()

        if self.debug_mode:
            self._draw_debug_log()

    def _draw_powerup_hud(self) -> None:
        pygame.draw.rect(self.screen, (7, 17, 30), (10, 73, 780, 15))
        for index, kind in enumerate(POWER_UP_ORDER):
            x = 20 + index * 154
            color = POWER_UP_COLORS[kind]
            pygame.draw.circle(self.screen, color, (x + 4, 80), 4)
            remaining = self.powerups.remaining[kind]
            status = (
                f"{remaining:.1f}s"
                if remaining > 0
                else f"x{self.powerups.charges[kind]}"
            )
            text = self.micro_font.render(
                f"{index + 1} {kind.value.upper()} {status}",
                True,
                (211, 226, 238),
            )
            self.screen.blit(text, (x + 11, 73))

    def _draw_powerup_effects(self) -> None:
        smoke_active = (
            self._smoke_position is not None
            and self.powerups.remaining[PowerUpKind.SMOKE_BOMB] > 0
        )
        decoy_active = (
            self._decoy_position is not None
            and self.powerups.remaining[PowerUpKind.DECOY_DEVICE] > 0
        )
        if smoke_active:
            self._powerup_overlay.fill((0, 0, 0, 0))
            center = (
                self._smoke_position[0] - 130,
                self._smoke_position[1] - 130,
            )
            pygame.draw.circle(
                self._powerup_overlay,
                (177, 194, 210, 54),
                (130, 130),
                94,
            )
            pygame.draw.circle(
                self._powerup_overlay,
                (216, 228, 237, 130),
                (130, 130),
                94,
                2,
            )
            self.screen.blit(self._powerup_overlay, center)
        if decoy_active:
            pulse = int(self.elapsed_time * 7) % 18
            for radius in (12 + pulse, 28 + pulse):
                pygame.draw.circle(
                    self.screen,
                    (92, 207, 220),
                    self._decoy_position,
                    radius,
                    2,
                )

    def _draw_hud_panel(
        self,
        rect: tuple[int, int, int, int],
        border_color: tuple[int, int, int],
    ) -> None:
        pygame.draw.rect(self.screen, (16, 34, 55), rect, border_radius=4)
        pygame.draw.rect(self.screen, border_color, rect, 1, border_radius=4)
        pygame.draw.line(
            self.screen,
            (72, 143, 196),
            (rect[0] + 5, rect[1] + 3),
            (rect[0] + rect[2] - 6, rect[1] + 3),
            1,
        )

    def _draw_state_feedback(self) -> None:
        palette = {
            MonsterState.PATROL: (35, 83, 126),
            MonsterState.INVESTIGATE: (54, 114, 163),
            MonsterState.CHASE: (172, 49, 65),
            MonsterState.SEARCH: (42, 94, 143),
            MonsterState.ADAPT: (35, 124, 177),
        }
        color = palette[self.monster.state]
        pulse = 0.55 + 0.45 * math.sin(pygame.time.get_ticks() / 240)
        edge = tuple(round(component * pulse) for component in color)
        pygame.draw.line(
            self.screen,
            edge,
            (0, HUD_HEIGHT + 1),
            (WINDOW_WIDTH, HUD_HEIGHT + 1),
            1,
        )
        if self.monster.state is MonsterState.CHASE:
            flash = (
                (239, 74, 88)
                if round(pygame.time.get_ticks() / 180) % 2 == 0
                else (73, 157, 231)
            )
            for x in (8, WINDOW_WIDTH - 9):
                pygame.draw.line(
                    self.screen,
                    flash,
                    (x, HUD_HEIGHT + 8),
                    (x, HUD_HEIGHT + 42),
                    2,
                )

    def _draw_title_screen(self) -> None:
        time_seconds = pygame.time.get_ticks() / 1000
        self.screen.blit(self._title_overlay, (0, 0))

        pulse = 0.5 + 0.5 * math.sin(time_seconds * 1.4)
        panel = pygame.Rect(84, 121, 632, 354)
        pygame.draw.rect(self.screen, (11, 25, 44), panel, border_radius=6)
        pygame.draw.rect(self.screen, (82, 145, 194), panel, 1, border_radius=6)
        pygame.draw.line(
            self.screen,
            (204, 67, 82),
            (108, 146),
            (400, 146),
            2,
        )
        pygame.draw.line(
            self.screen,
            (70, 151, 224),
            (400, 146),
            (692, 146),
            2,
        )
        for text, center in self._title_static_text:
            self.screen.blit(text, text.get_rect(center=center))

        prompt_color = (239, 247, 252) if pulse > 0.35 else (137, 186, 221)
        prompt = self.hud_font.render("PRESS ENTER TO START", True, prompt_color)
        self.screen.blit(prompt, prompt.get_rect(center=(400, 396)))
        flash = (231, 66, 83) if round(time_seconds * 2) % 2 == 0 else (74, 158, 232)
        pygame.draw.circle(self.screen, flash, (130, 170), 4)
        second_flash = (74, 158, 232) if flash[0] > 200 else (231, 66, 83)
        pygame.draw.circle(self.screen, second_flash, (670, 170), 4)

    def _draw_game_over(self) -> None:
        self.screen.blit(self._terminal_overlay, (0, 0))

        panel = pygame.Rect(106, 154, 588, 296)
        pygame.draw.rect(self.screen, (23, 28, 43), panel, border_radius=6)
        pygame.draw.rect(self.screen, (207, 72, 87), panel, 1, border_radius=6)
        title = (
            "TIME EXPIRED"
            if self._failure_reason == "The escape time limit expired."
            else "UNDER ARREST"
        )
        texts = (
            self.terminal_font.render(title, True, (239, 112, 121)),
            self.small_font.render(self._failure_reason, True, TEXT_COLOR),
            self._game_over_text[2],
        )
        for text, y in zip(texts, (256, 314, 360), strict=True):
            self.screen.blit(text, text.get_rect(center=(WINDOW_WIDTH // 2, y)))

    def _draw_debug_log(self) -> None:
        panel_top = WINDOW_HEIGHT - 200
        self.screen.blit(self._debug_panel, (12, panel_top))

        heading = self.small_font.render(
            "POLICE AI // PURSUIT LOG (F1 to hide)",
            True,
            TEXT_COLOR,
        )
        self.screen.blit(heading, (24, panel_top + 8))

        learning = self.monster.adaptive_learning
        highest = learning.highest_priority_location
        highest_text = (
            "Highest-priority hiding area: none"
            if highest is None
            else (
                f"Highest priority: {highest.label} "
                f"({highest.position[0]}, {highest.position[1]}) "
                f"score {highest.score:.1f}"
            )
        )
        summary_lines = (
            "Police states: "
            + ", ".join(officer.state.value for officer in self.police_officers),
            f"Learned hiding places: {learning.location_count} | {highest_text}",
            f"ADAPT strategy: {self.monster.decision_engine.adaptive_strategy}",
            f"Latest adaptive decision: {learning.latest_decision}",
        )
        for index, line in enumerate(summary_lines):
            text = self._fit_text(line, self.small_font, 748)
            self.screen.blit(text, (24, panel_top + 30 + index * 18))

        for index, entry in enumerate(self.monster.decision_log[-3:]):
            text = self._fit_text(entry, self.small_font, 748)
            self.screen.blit(text, (24, panel_top + 104 + index * 18))

        target = self.monster.target_position
        if target is not None:
            target_text = self.small_font.render(
                f"POLICE TARGET: {target[0]}, {target[1]}",
                True,
                (150, 210, 243),
            )
            self.screen.blit(target_text, (530, WINDOW_HEIGHT - 35))
        if len(self.police_officers) > 1:
            secondary_states = " | ".join(
                f"OFFICER {index + 1}: {officer.state.value} "
                f"TARGET {officer.target_position}"
                for index, officer in enumerate(self.police_officers[1:], start=1)
            )
            text = self._fit_text(secondary_states, self.micro_font, 748)
            self.screen.blit(text, (24, WINDOW_HEIGHT - 18))

    @staticmethod
    def _fit_text(
        text: str,
        font: pygame.font.Font,
        max_width: int,
    ) -> pygame.Surface:
        while text and font.size(text)[0] > max_width:
            text = text[:-4] + "..."
        return font.render(text, True, MUTED_TEXT_COLOR)


def main() -> None:
    pygame.init()
    try:
        screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT))
        pygame.display.set_caption(WINDOW_TITLE)
        clock = pygame.time.Clock()
        game = Game(screen, show_title=True)
        running = True

        while running:
            frame_time = min(clock.tick(FPS) / 1000.0, MAX_FRAME_TIME)

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif (
                    event.type == pygame.MOUSEBUTTONDOWN
                    and event.button == 1
                    and game.completion_summary_active
                    and game._summary_continue_rect.collidepoint(event.pos)
                ):
                    game.handle_enter()
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_F1:
                    game.debug_mode = not game.debug_mode
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_F2:
                    game.reset_learning()
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_m:
                    game.toggle_mute()
                elif (
                    event.type == pygame.KEYDOWN
                    and pygame.K_1 <= event.key <= pygame.K_5
                ):
                    game.activate_powerup(
                        POWER_UP_ORDER[event.key - pygame.K_1]
                    )
                elif (
                    event.type == pygame.KEYDOWN
                    and event.key == pygame.K_s
                    and game.story_active
                ):
                    game.skip_story()
                elif (
                    event.type == pygame.KEYDOWN
                    and event.key == pygame.K_t
                    and game.tutorial_active
                ):
                    game.skip_tutorial()
                elif (
                    event.type == pygame.KEYDOWN
                    and event.key == pygame.K_e
                    and not game.level_transition
                    and not game.story_active
                    and not game.main_roadmap_active
                ):
                    game.interact()
                elif (
                    event.type == pygame.KEYDOWN
                    and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)
                ):
                    game.handle_enter()
                elif (
                    event.type == pygame.KEYDOWN
                    and event.key == pygame.K_r
                    and game.game_over
                ):
                    game.reset()

            game.update(frame_time, pygame.key.get_pressed())
            game.draw()
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
