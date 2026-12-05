"""Steel-blue police facility layout and cached warehouse rendering."""

from collections import deque
from dataclasses import dataclass
import math
import random

import pygame

from config import (
    BACKGROUND_COLOR,
    FLOOR_COLOR,
    FLOOR_LINE_COLOR,
    HUD_HEIGHT,
    LOCKED_EXIT_COLOR,
    PLAYER_START,
    UNLOCKED_EXIT_COLOR,
    WALL_COLOR,
    WALL_EDGE_COLOR,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
)


@dataclass(frozen=True)
class LevelLayout:
    """Static geometry and spawn data for one playable facility."""

    name: str
    obstacles: tuple[tuple[int, int, int, int], ...]
    key_positions: tuple[tuple[int, int], ...]
    patrol_points: tuple[tuple[int, int], ...]
    player_start: tuple[int, int] = PLAYER_START
    police_start: tuple[int, int] = (400, 150)
    exit_rect: tuple[int, int, int, int] = (714, 520, 34, 48)
    security_doors: tuple[tuple[int, int, int, int], ...] = ()


@dataclass(frozen=True)
class LevelDifficulty:
    """Finite per-level security settings with bounded late-game scaling."""

    level_number: int
    police_count: int
    extra_obstacles: int
    extra_patrol_points: int
    camera_count: int
    alarm_count: int
    laser_count: int
    security_door_count: int
    moving_obstacle_count: int
    challenge_name: str | None
    time_limit_seconds: float | None
    MAX_POLICE_COUNT = 6

    @classmethod
    def for_level(cls, level_number: int) -> LevelDifficulty:
        if level_number < 1:
            raise ValueError("Level number must be a positive integer.")
        return cls(
            level_number=level_number,
            police_count=min(
                cls.MAX_POLICE_COUNT,
                1 + (level_number - 1) // 3,
            ),
            extra_obstacles=min(
                max(0, level_number - World.BUILT_IN_LEVEL_COUNT),
                World.MAX_GENERATED_OBSTACLES,
            ),
            extra_patrol_points=min(
                max(0, level_number - World.BUILT_IN_LEVEL_COUNT),
                World.MAX_GENERATED_PATROL_POINTS,
            ),
            camera_count=(
                0 if level_number < 5
                else 1 if level_number < 16
                else 2 if level_number < 30
                else 3
            ),
            alarm_count=(
                0 if level_number < 5
                else 1 if level_number < 11
                else 2 if level_number < 20
                else 3
            ),
            laser_count=(
                0 if level_number < 8
                else 1 if level_number < 16
                else 2
            ),
            security_door_count=1 if level_number >= 8 else 0,
            moving_obstacle_count=(
                0 if level_number < 19
                else 1 if level_number < 31
                else 2
            ),
            challenge_name=(
                "HIGH-SECURITY LOCKDOWN"
                if level_number >= 10 and level_number % 10 == 0
                else "TIME-LIMITED ESCAPE"
                if level_number >= 7 and level_number % 7 == 0
                else "BONUS TREASURE"
                if level_number >= 5 and level_number % 5 == 0
                else None
            ),
            time_limit_seconds=(
                210.0
                if level_number >= 7 and level_number % 7 == 0
                else None
            ),
        )


@dataclass(frozen=True)
class SecurityCamera:
    position: tuple[int, int]
    direction: tuple[float, float]
    radius: int = 190
    half_fov_degrees: float = 34
    scan_arc_degrees: float = 38
    scan_period: float = 5.5


@dataclass(frozen=True)
class AlarmZone:
    rect: tuple[int, int, int, int]


@dataclass(frozen=True)
class LaserBarrier:
    rect: pygame.Rect
    period: float = 6.0
    active_seconds: float = 2.0
    phase_offset: float = 0.0
    warning_seconds: float = 1.2

    def is_active(self, elapsed_time: float) -> bool:
        phase = (elapsed_time + self.phase_offset) % self.period
        return phase < self.active_seconds

    def is_warning(self, elapsed_time: float) -> bool:
        phase = (elapsed_time + self.phase_offset) % self.period
        return (
            not self.is_active(elapsed_time)
            and phase >= self.period - self.warning_seconds
        )


@dataclass
class SecurityDoor:
    rect: pygame.Rect
    is_open: bool = False


@dataclass
class MovingSecurityObstacle:
    rect: pygame.Rect
    origin: tuple[int, int]
    axis: str
    amplitude: int
    period: float
    phase_offset: float = 0.0

    def swept_rect(self) -> pygame.Rect:
        swept = pygame.Rect(0, 0, self.rect.width, self.rect.height)
        swept.center = self.origin
        if self.axis == "x":
            swept.inflate_ip(self.amplitude * 2, 0)
        else:
            swept.inflate_ip(0, self.amplitude * 2)
        return swept

    def update(self, elapsed_time: float) -> None:
        offset = round(
            math.sin(
                (elapsed_time + self.phase_offset)
                * math.tau
                / self.period
            )
            * self.amplitude
        )
        self.rect.center = (
            (self.origin[0] + offset, self.origin[1])
            if self.axis == "x"
            else (self.origin[0], self.origin[1] + offset)
        )


_LEVEL_ONE_OBSTACLES = (
    (240, 86, 16, 110),
    (240, 262, 16, 134),
    (240, 462, 16, 112),
    (500, 86, 16, 99),
    (500, 251, 16, 129),
    (500, 440, 16, 134),
    (256, 300, 91, 16),
    (430, 300, 70, 16),
    (82, 390, 105, 16),
    (330, 470, 95, 16),
)
_LEVEL_TWO_OBSTACLES = (
    (92, 185, 108, 14),
    (280, 190, 115, 14),
    (550, 210, 155, 14),
    (560, 390, 150, 14),
    (100, 448, 100, 14),
    (350, 115, 90, 14),
    (395, 380, 78, 14),
    (285, 500, 40, 14),
)
_LEVEL_THREE_OBSTACLES = (
    (295, 150, 55, 14),
    (280, 235, 45, 14),
    (410, 245, 55, 14),
    (545, 270, 55, 14),
    (165, 320, 55, 14),
    (285, 350, 55, 14),
    (405, 345, 55, 14),
    (575, 335, 55, 14),
)

LEVEL_LAYOUTS = {
    1: LevelLayout(
        name="Training Warehouse",
        obstacles=_LEVEL_ONE_OBSTACLES,
        key_positions=((106, 132), (654, 136), (662, 486)),
        patrol_points=(
            (120, 145),
            (650, 145),
            (650, 510),
            (400, 520),
            (120, 250),
        ),
    ),
    2: LevelLayout(
        name="Restricted Facility",
        obstacles=(*_LEVEL_ONE_OBSTACLES, *_LEVEL_TWO_OBSTACLES),
        key_positions=((106, 132), (654, 136), (662, 486)),
        patrol_points=(
            (120, 145),
            (400, 145),
            (650, 145),
            (650, 350),
            (650, 510),
            (400, 520),
            (120, 510),
            (120, 250),
        ),
    ),
    3: LevelLayout(
        name="High Security Zone",
        obstacles=(
            *_LEVEL_ONE_OBSTACLES,
            *_LEVEL_TWO_OBSTACLES,
            *_LEVEL_THREE_OBSTACLES,
        ),
        key_positions=((110, 155), (690, 180), (420, 520)),
        patrol_points=(
            (120, 145),
            (380, 150),
            (430, 150),
            (650, 145),
            (700, 300),
            (650, 500),
            (450, 530),
            (280, 500),
            (120, 350),
            (430, 350),
        ),
    ),
}

_GENERATED_DISTRICT_NAMES = (
    "Downtown Security District",
    "Underground Metro",
    "High Security Research Facility",
    "Industrial Harbor",
    "Central Police District",
    "Riverside Depot",
    "Civic Records Annex",
    "East Freight Terminal",
    "Harbor Operations",
    "Central Dispatch",
    "Northside Storage",
    "Transit Control",
    "West Service Yard",
)


class World:
    """Police warehouse geometry; decorative rendering never changes collisions."""

    BUILT_IN_LEVEL_COUNT = len(LEVEL_LAYOUTS)
    MAX_GENERATED_OBSTACLES = 12
    MAX_GENERATED_PATROL_POINTS = 6
    GRID_BOUNDS = (34, 86, 766, 574)
    GRID_CELL_SIZE = 20
    GRID_AGENT_SIZE = 28

    def __init__(self, level_number: int = 1, *, seed: int | None = None) -> None:
        if level_number < 1:
            raise ValueError("Level number must be a positive integer.")

        self.seed = seed if seed is not None else self.seed_for_level(level_number)
        self.difficulty = LevelDifficulty.for_level(level_number)
        if level_number <= self.BUILT_IN_LEVEL_COUNT:
            layout = LEVEL_LAYOUTS[level_number]
        else:
            layout = self._generate_layout(level_number, self.seed)
        self.layout = layout
        self.level_number = level_number
        self.level_name = layout.name
        self.district_name = self.district_name_for(level_number)
        self.key_positions = layout.key_positions
        self.patrol_points = layout.patrol_points
        self.player_start = layout.player_start
        police_starts = self._police_start_positions(
            layout,
            self.difficulty.police_count,
            self.seed,
        )
        if police_starts is None:
            raise RuntimeError(f"Level {level_number} has no valid police spawns.")
        self.police_starts = police_starts
        self.police_start = police_starts[0]
        self.generated_obstacles = (
            layout.obstacles[len(LEVEL_LAYOUTS[3].obstacles) :]
            if level_number > self.BUILT_IN_LEVEL_COUNT
            else ()
        )
        self._base_walls = self._create_walls(layout.obstacles)
        self.security_doors = [
            SecurityDoor(pygame.Rect(*rect))
            for rect in layout.security_doors
        ]
        self.laser_barriers = self._create_laser_barriers(
            self.difficulty.laser_count
        )
        self._active_lasers: set[int] = set()
        self._elapsed_time = 0.0
        self._visible_cameras: set[int] = set()
        self._disabled_cameras: set[int] = set()
        self._occupied_alarm_zones: set[int] = set()
        self.security_cameras = self._create_security_cameras(
            self.difficulty.camera_count
        )
        self._laser_warning_text: pygame.Surface | None = None
        self.alarm_zones = self._create_alarm_zones(
            self.difficulty.alarm_count
        )
        self.walls = [
            *self._base_walls,
            *(door.rect for door in self.security_doors),
        ]
        self._set_active_lasers(0.0)
        self.moving_security_obstacles = self._create_moving_security_obstacles(
            layout,
            self.difficulty,
            self.seed,
            self.walls,
            self.police_starts,
        )
        self.walls.extend(
            obstacle.rect for obstacle in self.moving_security_obstacles
        )
        self.exit_rect = pygame.Rect(*layout.exit_rect)
        self.alternate_exit_rects = self._create_alternate_exits()
        self._background = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT))
        self._draw_background(self._background, self.district_name)
        for wall in self._base_walls:
            self._draw_wall(self._background, wall)
        self._draw_patrol_markers(
            self._background,
            self.patrol_points,
            self.district_name,
        )
        self._security_overlay = pygame.Surface(
            (WINDOW_WIDTH, WINDOW_HEIGHT),
            pygame.SRCALPHA,
        )
        self._camera_overlay = pygame.Surface(
            (WINDOW_WIDTH, WINDOW_HEIGHT),
            pygame.SRCALPHA,
        )
        self._draw_static_security(self._security_overlay)

    @classmethod
    def seed_for_level(cls, level_number: int) -> int:
        """Return a stable seed so any generated level can be reproduced."""
        return 0x484149 + level_number * 1_000_003

    @classmethod
    def level_name_for(cls, level_number: int) -> str:
        if level_number < 1:
            raise ValueError("Level number must be a positive integer.")
        if level_number <= cls.BUILT_IN_LEVEL_COUNT:
            return LEVEL_LAYOUTS[level_number].name
        district_name = cls.district_name_for(level_number)
        return f"District {level_number:03d}: {district_name}"

    @classmethod
    def district_name_for(cls, level_number: int) -> str:
        if level_number < 1:
            raise ValueError("Level number must be a positive integer.")
        if level_number <= cls.BUILT_IN_LEVEL_COUNT:
            return "Training Warehouse"
        district_index = (level_number - cls.BUILT_IN_LEVEL_COUNT - 1) // 3
        return _GENERATED_DISTRICT_NAMES[district_index % len(_GENERATED_DISTRICT_NAMES)]

    @classmethod
    def _generate_layout(cls, level_number: int, seed: int) -> LevelLayout:
        base = LEVEL_LAYOUTS[3]
        difficulty = LevelDifficulty.for_level(level_number)
        obstacle_target = difficulty.extra_obstacles
        patrol_target = difficulty.extra_patrol_points
        laser_obstacles = tuple(
            (
                barrier.rect.x,
                barrier.rect.y,
                barrier.rect.width,
                barrier.rect.height,
            )
            for barrier in cls._create_laser_barriers(difficulty.laser_count)
        )
        door_obstacles = (
            ((160, 420, 24, 24),)
            if difficulty.security_door_count
            else ()
        )
        security_obstacles = (*laser_obstacles, *door_obstacles)
        base_walls = cls._create_walls(
            (*base.obstacles, *security_obstacles)
        )
        patrol_clearance = pygame.Rect(0, 0, 28, 28)
        base_patrol_points: list[tuple[int, int]] = []
        for point in base.patrol_points:
            body = patrol_clearance.copy()
            body.center = point
            if not any(body.colliderect(wall) for wall in base_walls):
                base_patrol_points.append(point)
        door_reserved_positions = ((172, 432),) if door_obstacles else ()
        reserved_positions = (
            base.player_start,
            base.police_start,
            *base.key_positions,
            pygame.Rect(*base.exit_rect).center,
            *base_patrol_points,
            *door_reserved_positions,
        )
        safe_obstacle_candidates = cls._generated_obstacle_candidates(
            base_walls,
            reserved_positions,
        )
        for attempt in range(16):
            obstacle_generator = random.Random(seed ^ 0xB10C ^ attempt)
            obstacle_candidates = list(safe_obstacle_candidates)
            obstacle_generator.shuffle(obstacle_candidates)
            added_obstacles: list[tuple[int, int, int, int]] = []
            for candidate in obstacle_candidates:
                if len(added_obstacles) >= obstacle_target:
                    break
                expanded = pygame.Rect(*candidate).inflate(20, 20)
                if any(
                    expanded.colliderect(pygame.Rect(*existing))
                    for existing in added_obstacles
                ):
                    continue
                candidate_layout = LevelLayout(
                    name=cls.level_name_for(level_number),
                    obstacles=(*base.obstacles, *added_obstacles, candidate),
                    key_positions=base.key_positions,
                    patrol_points=tuple(base_patrol_points),
                    player_start=base.player_start,
                    police_start=base.police_start,
                    exit_rect=base.exit_rect,
                    security_doors=door_obstacles,
                )
                if not cls._layout_is_reachable(
                    candidate_layout,
                    difficulty,
                    seed,
                ):
                    continue
                added_obstacles.append(candidate)
            if len(added_obstacles) != obstacle_target:
                continue

            candidate_walls = cls._create_walls(
                (*base.obstacles, *added_obstacles, *security_obstacles)
            )
            positions, neighbors = cls._walkable_grid(candidate_walls)
            reachable = cls._reachable_nodes(
                base.police_start,
                positions,
                neighbors,
            )
            patrol_points = list(base_patrol_points)
            patrol_candidates = sorted(
                positions[node]
                for node in reachable
                if all(
                    pygame.Vector2(positions[node]).distance_to(existing) >= 52
                    for existing in patrol_points
                )
            )
            random.Random(seed ^ 0xA1F0 ^ attempt).shuffle(patrol_candidates)
            patrol_points.extend(patrol_candidates[:patrol_target])
            if len(patrol_points) < len(base_patrol_points) + patrol_target:
                continue

            layout = LevelLayout(
                name=cls.level_name_for(level_number),
                obstacles=(*base.obstacles, *added_obstacles),
                key_positions=base.key_positions,
                patrol_points=tuple(patrol_points),
                player_start=base.player_start,
                police_start=base.police_start,
                exit_rect=base.exit_rect,
                security_doors=door_obstacles,
            )
            if cls._layout_is_reachable(layout, difficulty, seed):
                return layout

        positions, neighbors = cls._walkable_grid(base_walls)
        reachable = cls._reachable_nodes(
            base.police_start,
            positions,
            neighbors,
        )
        fallback_patrols = list(base_patrol_points)
        fallback_candidates = sorted(
            positions[node]
            for node in reachable
            if all(
                pygame.Vector2(positions[node]).distance_to(existing) >= 52
                for existing in fallback_patrols
            )
        )
        random.Random(seed ^ 0xA1F0).shuffle(fallback_candidates)
        fallback_patrols.extend(fallback_candidates[:patrol_target])
        fallback = LevelLayout(
            name=cls.level_name_for(level_number),
            obstacles=base.obstacles,
            key_positions=base.key_positions,
            patrol_points=tuple(fallback_patrols),
            player_start=base.player_start,
            police_start=base.police_start,
            exit_rect=base.exit_rect,
            security_doors=door_obstacles,
        )
        if cls._layout_is_reachable(fallback, difficulty, seed):
            return fallback
        raise RuntimeError(
            "The built-in fallback layout failed connectivity validation."
        )

    @staticmethod
    def _generated_obstacle_candidates(
        base_walls: list[pygame.Rect],
        reserved_positions: tuple[tuple[int, int], ...],
    ) -> list[tuple[int, int, int, int]]:
        candidates = []
        for row, y in enumerate(range(116, 540, 48)):
            for column, x in enumerate(range(66, 738, 52)):
                if (row + column) % 2:
                    obstacle = pygame.Rect(x, y, 10, 26)
                else:
                    obstacle = pygame.Rect(x, y, 26, 10)
                expanded = obstacle.inflate(36, 36)
                if any(expanded.colliderect(wall) for wall in base_walls):
                    continue
                if any(
                    expanded.colliderect(
                        pygame.Rect(position[0] - 18, position[1] - 18, 36, 36)
                    )
                    for position in reserved_positions
                ):
                    continue
                candidates.append(
                    (obstacle.x, obstacle.y, obstacle.width, obstacle.height)
                )
        return candidates

    @classmethod
    def _layout_is_reachable(
        cls,
        layout: LevelLayout,
        difficulty: LevelDifficulty | None = None,
        seed: int = 0,
        grid: tuple[
            dict[tuple[int, int], tuple[int, int]],
            dict[tuple[int, int], tuple[tuple[int, int], ...]],
        ] | None = None,
    ) -> bool:
        """Check grid connectivity with the same footprint and spacing as A*."""
        difficulty = difficulty or LevelDifficulty.for_level(1)
        laser_obstacles = tuple(
            (
                barrier.rect.x,
                barrier.rect.y,
                barrier.rect.width,
                barrier.rect.height,
            )
            for barrier in cls._create_laser_barriers(difficulty.laser_count)
        )
        walls = cls._create_walls(
            (*layout.obstacles, *layout.security_doors, *laser_obstacles)
        )
        player_clearance = pygame.Rect(0, 0, 24, 24)
        police_clearance = pygame.Rect(0, 0, 28, 28)

        def position_is_clear(
            position: tuple[int, int],
            clearance: pygame.Rect,
        ) -> bool:
            body = clearance.copy()
            body.center = position
            return not any(body.colliderect(wall) for wall in walls)

        player_targets = (*layout.key_positions, pygame.Rect(*layout.exit_rect).center)
        police_targets = (
            *layout.key_positions,
            pygame.Rect(*layout.exit_rect).center,
            *layout.patrol_points,
        )
        if not position_is_clear(layout.player_start, player_clearance):
            return False
        if any(
            not position_is_clear(point, player_clearance)
            for point in layout.key_positions
        ):
            return False
        if any(
            not position_is_clear(point, police_clearance)
            for point in layout.patrol_points
        ):
            return False
        if any(
            pygame.Rect(*layout.exit_rect).colliderect(wall)
            for wall in walls
        ):
            return False

        positions, neighbors = grid or cls._walkable_grid(walls)
        player_reachable = cls._reachable_nodes(
            layout.player_start,
            positions,
            neighbors,
        )
        police_reachable = cls._reachable_nodes(
            layout.police_start,
            positions,
            neighbors,
        )
        if not player_reachable or not police_reachable:
            return False
        police_starts = cls._police_start_positions(
            layout,
            difficulty.police_count,
            seed,
            difficulty,
            positions,
            police_reachable,
        )
        if police_starts is None or any(
            not position_is_clear(point, police_clearance)
            for point in police_starts
        ):
            return False

        return all(
            cls._nearest_grid_node(target, positions) in player_reachable
            for target in player_targets
        ) and all(
            cls._nearest_grid_node(start, positions) in police_reachable
            and all(
                cls._nearest_grid_node(target, positions) in police_reachable
                for target in police_targets
            )
            for start in police_starts
        )

    @classmethod
    def _police_start_positions(
        cls,
        layout: LevelLayout,
        police_count: int,
        seed: int,
        difficulty: LevelDifficulty | None = None,
        positions: dict[tuple[int, int], tuple[int, int]] | None = None,
        reachable: set[tuple[int, int]] | None = None,
    ) -> tuple[tuple[int, int], ...] | None:
        if police_count < 1:
            return None

        difficulty = difficulty or LevelDifficulty.for_level(1)
        laser_obstacles = tuple(
            (
                barrier.rect.x,
                barrier.rect.y,
                barrier.rect.width,
                barrier.rect.height,
            )
            for barrier in cls._create_laser_barriers(difficulty.laser_count)
        )
        walls = cls._create_walls(
            (*layout.obstacles, *layout.security_doors, *laser_obstacles)
        )
        if positions is None or reachable is None:
            positions, neighbors = cls._walkable_grid(walls)
            reachable = cls._reachable_nodes(
                layout.police_start,
                positions,
                neighbors,
            )
        first_node = cls._nearest_grid_node(layout.police_start, positions)
        if first_node is None or first_node not in reachable:
            return None

        starts = [layout.police_start]
        if len(starts) == police_count:
            return tuple(starts)
        candidates = [
            positions[node]
            for node in reachable
            if positions[node] != layout.police_start
            and pygame.Vector2(positions[node]).distance_to(layout.player_start) >= 220
            and all(
                pygame.Vector2(positions[node]).distance_to(target) >= 96
                for target in (
                    *layout.key_positions,
                    pygame.Rect(*layout.exit_rect).center,
                )
            )
        ]
        random.Random(seed ^ 0xC0FFEE).shuffle(candidates)
        for minimum_spacing in (150, 100, 50):
            for candidate in candidates:
                if candidate in starts:
                    continue
                if any(
                    pygame.Vector2(candidate).distance_to(existing) < minimum_spacing
                    for existing in starts
                ):
                    continue
                starts.append(candidate)
                if len(starts) == police_count:
                    return tuple(starts)
        if len(starts) == police_count:
            return tuple(starts)
        return None

    @classmethod
    def _create_moving_security_obstacles(
        cls,
        layout: LevelLayout,
        difficulty: LevelDifficulty,
        seed: int,
        walls: list[pygame.Rect],
        police_starts: tuple[tuple[int, int], ...],
    ) -> tuple[MovingSecurityObstacle, ...]:
        if difficulty.moving_obstacle_count == 0:
            return ()

        positions, neighbors = cls._walkable_grid(walls)
        reachable = cls._reachable_nodes(layout.police_start, positions, neighbors)
        candidates = [
            positions[node]
            for node in reachable
            if node in positions
        ]
        obstacles: list[MovingSecurityObstacle] = []
        swept_obstacles: list[pygame.Rect] = []
        working_walls = list(walls)
        protected_points = (
            layout.player_start,
            *police_starts,
            *layout.key_positions,
            pygame.Rect(*layout.exit_rect).center,
            *layout.patrol_points,
        )

        for index in range(difficulty.moving_obstacle_count):
            candidate_order = list(candidates)
            random.Random(seed ^ 0xD12E ^ index).shuffle(candidate_order)
            axis = "x" if index % 2 == 0 else "y"
            placed = False
            for position in candidate_order[:320]:
                rect = pygame.Rect(0, 0, 24, 24)
                rect.center = position
                obstacle = MovingSecurityObstacle(
                    rect=rect,
                    origin=position,
                    axis=axis,
                    amplitude=24,
                    period=5.0 + index * 0.8,
                    phase_offset=index * 1.7,
                )
                swept = obstacle.swept_rect()
                if any(swept.colliderect(wall) for wall in working_walls):
                    continue
                if any(swept.colliderect(previous) for previous in swept_obstacles):
                    continue
                if any(
                    swept.colliderect(
                        pygame.Rect(0, 0, 56, 56).move(
                            point[0] - 28,
                            point[1] - 28,
                        )
                    )
                    for point in protected_points
                ):
                    continue

                candidate_walls = [*working_walls, swept]
                candidate_grid = cls._walkable_grid(candidate_walls)
                if not cls._layout_is_reachable(
                    layout,
                    difficulty,
                    seed,
                    candidate_grid,
                ):
                    continue

                obstacles.append(obstacle)
                swept_obstacles.append(swept)
                working_walls.extend((rect, swept))
                placed = True
                break

            if not placed:
                break
        return tuple(obstacles)

    @classmethod
    def _walkable_grid(
        cls,
        walls: list[pygame.Rect],
    ) -> tuple[
        dict[tuple[int, int], tuple[int, int]],
        dict[tuple[int, int], tuple[tuple[int, int], ...]],
    ]:
        left, top, right, bottom = cls.GRID_BOUNDS
        margin = cls.GRID_AGENT_SIZE // 2 + 6
        x_values = range(
            left + margin,
            right - margin + 1,
            cls.GRID_CELL_SIZE,
        )
        y_values = range(
            top + margin,
            bottom - margin + 1,
            cls.GRID_CELL_SIZE,
        )
        positions = {
            (column, row): (x, y)
            for row, y in enumerate(y_values)
            for column, x in enumerate(x_values)
        }
        half_size = cls.GRID_AGENT_SIZE // 2
        walkable = set()
        for node, position in positions.items():
            body = pygame.Rect(0, 0, cls.GRID_AGENT_SIZE, cls.GRID_AGENT_SIZE)
            body.center = position
            if not any(body.colliderect(wall) for wall in walls):
                walkable.add(node)
        positions = {node: positions[node] for node in walkable}

        neighbors: dict[tuple[int, int], tuple[tuple[int, int], ...]] = {}
        for node in walkable:
            column, row = node
            x, y = positions[node]
            adjacent = []
            for candidate in (
                (column + 1, row),
                (column - 1, row),
                (column, row + 1),
                (column, row - 1),
            ):
                if candidate not in walkable:
                    continue
                next_x, next_y = positions[candidate]
                swept = pygame.Rect(
                    min(x, next_x) - half_size,
                    min(y, next_y) - half_size,
                    abs(next_x - x) + cls.GRID_AGENT_SIZE,
                    abs(next_y - y) + cls.GRID_AGENT_SIZE,
                )
                if not any(swept.colliderect(wall) for wall in walls):
                    adjacent.append(candidate)
            neighbors[node] = tuple(adjacent)
        return positions, neighbors

    @staticmethod
    def _nearest_grid_node(
        position: tuple[int, int],
        positions: dict[tuple[int, int], tuple[int, int]],
    ) -> tuple[int, int] | None:
        if not positions:
            return None
        return min(
            positions,
            key=lambda node: (
                (positions[node][0] - position[0]) ** 2
                + (positions[node][1] - position[1]) ** 2
            ),
        )

    @classmethod
    def _reachable_nodes(
        cls,
        start: tuple[int, int],
        positions: dict[tuple[int, int], tuple[int, int]],
        neighbors: dict[tuple[int, int], tuple[tuple[int, int], ...]],
    ) -> set[tuple[int, int]]:
        first = cls._nearest_grid_node(start, positions)
        if first is None:
            return set()
        reached = {first}
        frontier = deque((first,))
        while frontier:
            current = frontier.popleft()
            for neighbor in neighbors[current]:
                if neighbor not in reached:
                    reached.add(neighbor)
                    frontier.append(neighbor)
        return reached

    def collision_walls(self, exit_unlocked: bool) -> list[pygame.Rect]:
        """Treat every exit as a solid barrier until all keys are found."""
        if exit_unlocked:
            return self.walls
        return [*self.walls, *self.exit_rects]

    @property
    def exit_rects(self) -> tuple[pygame.Rect, ...]:
        return (self.exit_rect, *self.alternate_exit_rects)

    def _create_alternate_exits(self) -> tuple[pygame.Rect, ...]:
        if self.level_number < 10 or self.level_number % 10 != 0:
            return ()
        positions, neighbors = self._walkable_grid(self.walls)
        reachable = self._reachable_nodes(
            self.player_start,
            positions,
            neighbors,
        )
        anchors = (
            self.player_start,
            *self.key_positions,
            self.exit_rect.center,
            *self.police_starts,
        )
        candidates = [
            positions[node]
            for node in reachable
            if all(
                pygame.Vector2(positions[node]).distance_to(anchor) >= 92
                for anchor in anchors
            )
        ]
        random.Random(self.seed ^ 0x45584954).shuffle(candidates)
        for position in candidates:
            exit_rect = pygame.Rect(0, 0, 30, 38)
            exit_rect.center = position
            if not any(exit_rect.colliderect(wall) for wall in self.walls):
                return (exit_rect,)
        return ()

    @property
    def disabled_camera_count(self) -> int:
        return len(self._disabled_cameras)

    def powerup_spawn_points(self) -> tuple[tuple[int, int], ...]:
        """Select reachable, non-blocking pickup positions for later districts."""
        if self.level_number < 3:
            return ()
        positions, neighbors = self._walkable_grid(self.walls)
        reachable = self._reachable_nodes(
            self.player_start,
            positions,
            neighbors,
        )
        candidates = [
            positions[node]
            for node in reachable
            if all(
                pygame.Vector2(positions[node]).distance_to(anchor) >= 58
                for anchor in (
                    self.player_start,
                    *self.key_positions,
                    self.exit_rect.center,
                    *self.police_starts,
                )
            )
        ]
        random.Random(self.seed ^ 0x504F5745).shuffle(candidates)
        count = min(3, 1 + max(0, (self.level_number - 9) // 8))
        chosen: list[tuple[int, int]] = []
        for position in candidates:
            if all(
                pygame.Vector2(position).distance_to(existing) >= 72
                for existing in chosen
            ):
                chosen.append(position)
                if len(chosen) == count:
                    break
        return tuple(chosen)

    def optional_objective_spawn_points(self) -> tuple[tuple[int, int], ...]:
        """Return reachable pickup locations for bonus coin and treasure goals."""
        if self.level_number < 4:
            return ()
        positions, neighbors = self._walkable_grid(self.walls)
        reachable = self._reachable_nodes(
            self.player_start,
            positions,
            neighbors,
        )
        excluded = (
            self.player_start,
            *self.key_positions,
            self.exit_rect.center,
            *self.police_starts,
            *self.powerup_spawn_points(),
        )
        candidates = [
            positions[node]
            for node in reachable
            if all(
                pygame.Vector2(positions[node]).distance_to(anchor) >= 54
                for anchor in excluded
            )
        ]
        random.Random(self.seed ^ 0x4F424A45).shuffle(candidates)
        count = 2 if self.level_number >= 5 and self.level_number % 5 == 0 else 1
        chosen: list[tuple[int, int]] = []
        for position in candidates:
            if all(
                pygame.Vector2(position).distance_to(existing) >= 72
                for existing in chosen
            ):
                chosen.append(position)
                if len(chosen) == count:
                    break
        return tuple(chosen)

    def disable_camera_near(
        self,
        player_position: tuple[int, int],
        radius: float = 58,
    ) -> bool:
        """Disable one nearby camera once, making its cone harmless thereafter."""
        for index, camera in enumerate(self.security_cameras):
            if (
                index not in self._disabled_cameras
                and pygame.Vector2(player_position).distance_to(camera.position)
                <= radius
            ):
                self._disabled_cameras.add(index)
                self._visible_cameras.discard(index)
                return True
        return False

    def update_security(
        self,
        elapsed_time: float,
        player_rect: pygame.Rect,
    ) -> tuple[tuple[int, int], ...]:
        """Advance timed lasers and return newly triggered, coarse alarm clues."""
        self._elapsed_time = elapsed_time
        for obstacle in self.moving_security_obstacles:
            obstacle.update(elapsed_time)
        self._set_active_lasers(elapsed_time)

        player_position = player_rect.center
        visible_cameras = {
            index
            for index, camera in enumerate(self.security_cameras)
            if index not in self._disabled_cameras
            if self._camera_can_see(camera, player_position)
        }
        alerts = [
            self._coarse_position(player_position)
            for index in visible_cameras - self._visible_cameras
        ]
        self._visible_cameras = visible_cameras

        occupied_zones = {
            index
            for index, zone in enumerate(self.alarm_zones)
            if player_rect.colliderect(pygame.Rect(*zone.rect))
        }
        alerts.extend(
            pygame.Rect(*self.alarm_zones[index].rect).center
            for index in occupied_zones - self._occupied_alarm_zones
        )
        self._occupied_alarm_zones = occupied_zones
        return tuple(dict.fromkeys(alerts))

    def open_security_door(self, index: int) -> bool:
        """Open an optional locked door and update collision/pathfinding geometry."""
        if not 0 <= index < len(self.security_doors):
            return False
        door = self.security_doors[index]
        if door.is_open:
            return False
        door.is_open = True
        self.walls.remove(door.rect)
        return True

    def _set_active_lasers(self, elapsed_time: float) -> None:
        active = {
            index
            for index, barrier in enumerate(self.laser_barriers)
            if barrier.is_active(elapsed_time)
        }
        for index in self._active_lasers - active:
            self.walls.remove(self.laser_barriers[index].rect)
        for index in active - self._active_lasers:
            self.walls.append(self.laser_barriers[index].rect)
        self._active_lasers = active

    def _camera_can_see(
        self,
        camera: SecurityCamera,
        player_position: tuple[int, int],
    ) -> bool:
        offset = pygame.Vector2(player_position) - camera.position
        distance = offset.length()
        if distance > camera.radius:
            return False
        direction = self._camera_direction(camera)
        if direction.length_squared() == 0:
            return False
        direction.normalize_ip()
        if distance and direction.dot(offset.normalize()) < math.cos(
            math.radians(camera.half_fov_degrees)
        ):
            return False
        start = camera.position
        return not any(wall.clipline(start, player_position) for wall in self.walls)

    def _camera_direction(self, camera: SecurityCamera) -> pygame.Vector2:
        direction = pygame.Vector2(camera.direction)
        if camera.scan_period <= 0:
            return direction
        scan = math.sin(
            self._elapsed_time * math.tau / camera.scan_period
        ) * camera.scan_arc_degrees
        return direction.rotate(scan)

    @staticmethod
    def _coarse_position(position: tuple[int, int]) -> tuple[int, int]:
        return (position[0] // 64 * 64 + 32, position[1] // 64 * 64 + 32)

    @staticmethod
    def _create_security_cameras(count: int) -> tuple[SecurityCamera, ...]:
        candidates = (
            SecurityCamera((100, 103), (1.0, 0.35)),
            SecurityCamera((399, 101), (0.0, 1.0)),
            SecurityCamera((700, 104), (-1.0, 0.2)),
        )
        return candidates[:count]

    @staticmethod
    def _create_alarm_zones(count: int) -> tuple[AlarmZone, ...]:
        candidates = (
            AlarmZone((332, 414, 68, 42)),
            AlarmZone((590, 236, 58, 42)),
            AlarmZone((180, 274, 58, 42)),
        )
        return candidates[:count]

    @staticmethod
    def _create_laser_barriers(count: int) -> tuple[LaserBarrier, ...]:
        candidates = (
            LaserBarrier(pygame.Rect(348, 428, 84, 8), phase_offset=0.0),
            LaserBarrier(pygame.Rect(585, 312, 8, 76), phase_offset=2.0),
        )
        return candidates[:count]

    def _draw_static_security(self, surface: pygame.Surface) -> None:
        for zone in self.alarm_zones:
            rect = pygame.Rect(*zone.rect)
            pygame.draw.rect(surface, (215, 72, 81, 24), rect)
            pygame.draw.rect(surface, (186, 91, 103, 120), rect, 1)
            for x in range(rect.left + 8, rect.right, 14):
                pygame.draw.line(
                    surface,
                    (186, 91, 103, 75),
                    (x, rect.top + 2),
                    (x - 8, rect.bottom - 2),
                    1,
                )

    def _draw_security_systems(self, surface: pygame.Surface) -> None:
        self._camera_overlay.fill((0, 0, 0, 0))
        for index, camera in enumerate(self.security_cameras):
            if index in self._disabled_cameras:
                continue
            direction = self._camera_direction(camera).normalize()
            half_angle = math.radians(camera.half_fov_degrees)
            left = pygame.Vector2(camera.position) + direction.rotate(
                math.degrees(half_angle)
            ) * camera.radius
            right = pygame.Vector2(camera.position) + direction.rotate(
                -math.degrees(half_angle)
            ) * camera.radius
            points = (
                camera.position,
                (round(left.x), round(left.y)),
                (round(right.x), round(right.y)),
            )
            pygame.draw.polygon(self._camera_overlay, (92, 176, 225, 22), points)
            pygame.draw.line(
                self._camera_overlay,
                (81, 154, 204, 74),
                points[0],
                points[1],
                1,
            )
            pygame.draw.line(
                self._camera_overlay,
                (81, 154, 204, 74),
                points[0],
                points[2],
                1,
            )
        surface.blit(self._camera_overlay, (0, 0))
        for index, camera in enumerate(self.security_cameras):
            direction = self._camera_direction(camera).normalize()
            disabled = index in self._disabled_cameras
            camera_color = (118, 132, 145) if disabled else (124, 180, 214)
            pygame.draw.circle(surface, (7, 18, 31), camera.position, 8)
            pygame.draw.circle(surface, camera_color, camera.position, 6, 2)
            pygame.draw.circle(
                surface,
                (75, 91, 103) if disabled else (236, 93, 103),
                camera.position,
                2,
            )
            if disabled:
                continue
            indicator = pygame.Vector2(camera.position) + direction * 11
            pygame.draw.line(
                surface,
                (139, 198, 229),
                camera.position,
                (round(indicator.x), round(indicator.y)),
                2,
            )

        for index, door in enumerate(self.security_doors):
            rect = door.rect
            if door.is_open:
                pygame.draw.rect(surface, (17, 47, 67), rect, 2, border_radius=3)
                pygame.draw.line(
                    surface,
                    (89, 205, 166),
                    rect.topleft,
                    rect.bottomright,
                    2,
                )
                continue
            pygame.draw.rect(surface, (13, 27, 44), rect, border_radius=3)
            pygame.draw.rect(surface, (124, 155, 181), rect, 2, border_radius=3)
            pygame.draw.line(
                surface,
                (188, 203, 214),
                (rect.centerx, rect.top + 3),
                (rect.centerx, rect.bottom - 3),
                1,
            )
            pygame.draw.circle(
                surface,
                (237, 191, 73),
                (rect.centerx + (3 if index % 2 == 0 else -3), rect.centery),
                2,
            )

        for index, barrier in enumerate(self.laser_barriers):
            rect = barrier.rect
            active = index in self._active_lasers
            warning = barrier.is_warning(self._elapsed_time)
            color = (
                (231, 82, 98)
                if active and round(pygame.time.get_ticks() / 120) % 2 == 0
                else (178, 62, 82)
                if active
                else (230, 184, 74)
                if warning
                else (75, 135, 174)
            )
            pygame.draw.rect(surface, (14, 26, 42), rect.inflate(8, 8), 1)
            if rect.width >= rect.height:
                points = (rect.left, rect.centery), (rect.right, rect.centery)
            else:
                points = (rect.centerx, rect.top), (rect.centerx, rect.bottom)
            pygame.draw.line(
                surface,
                color,
                points[0],
                points[1],
                3 if active or warning else 1,
            )
            if active:
                pygame.draw.line(
                    surface,
                    (247, 151, 158),
                    points[0],
                    points[1],
                    1,
                )
            elif warning:
                if self._laser_warning_text is None:
                    self._laser_warning_text = pygame.font.SysFont(
                        "georgia",
                        10,
                        bold=True,
                    ).render("LASER WARNING", True, (244, 202, 112))
                surface.blit(
                    self._laser_warning_text,
                    self._laser_warning_text.get_rect(
                        center=(rect.centerx, rect.centery - 12)
                    ),
                )

        for obstacle in self.moving_security_obstacles:
            rect = obstacle.rect
            pygame.draw.ellipse(
                surface,
                (4, 10, 19),
                (rect.left - 7, rect.bottom - 1, rect.width + 14, 8),
            )
            pygame.draw.rect(surface, (22, 43, 62), rect.inflate(8, 8), border_radius=8)
            pygame.draw.rect(surface, (53, 105, 142), rect, border_radius=6)
            pygame.draw.rect(surface, (122, 194, 224), rect, 1, border_radius=6)
            pygame.draw.circle(surface, (223, 75, 87), (rect.centerx - 5, rect.centery), 2)
            pygame.draw.circle(surface, (93, 187, 225), (rect.centerx + 5, rect.centery), 2)

    @staticmethod
    def _create_walls(
        obstacles: tuple[tuple[int, int, int, int], ...],
    ) -> list[pygame.Rect]:
        boundary_walls = (
            pygame.Rect(20, HUD_HEIGHT, WINDOW_WIDTH - 40, 14),
            pygame.Rect(20, WINDOW_HEIGHT - 26, WINDOW_WIDTH - 40, 14),
            pygame.Rect(20, HUD_HEIGHT, 14, WINDOW_HEIGHT - HUD_HEIGHT - 12),
            pygame.Rect(
                WINDOW_WIDTH - 34,
                HUD_HEIGHT,
                14,
                WINDOW_HEIGHT - HUD_HEIGHT - 12,
            ),
        )
        return [
            *boundary_walls,
            *(pygame.Rect(*obstacle) for obstacle in obstacles),
        ]

    @staticmethod
    def _draw_background(
        surface: pygame.Surface,
        district_name: str,
    ) -> None:
        theme_lines = {
            "Training Warehouse": (29, 49, 72),
            "Downtown Security District": (33, 63, 88),
            "Underground Metro": (47, 53, 87),
            "High Security Research Facility": (28, 67, 87),
            "Industrial Harbor": (31, 69, 75),
            "Central Police District": (37, 57, 91),
        }
        line_color = theme_lines.get(district_name, (37, 57, 79))
        surface.fill(BACKGROUND_COLOR)
        floor = pygame.Rect(
            34,
            HUD_HEIGHT + 14,
            WINDOW_WIDTH - 68,
            WINDOW_HEIGHT - HUD_HEIGHT - 40,
        )
        pygame.draw.rect(surface, FLOOR_COLOR, floor)

        for x in range(floor.left + 18, floor.right, 76):
            pygame.draw.line(
                surface,
                line_color,
                (x, floor.top + 2),
                (x, floor.bottom - 2),
                1,
            )
        for y in range(floor.top + 32, floor.bottom, 58):
            pygame.draw.line(
                surface,
                line_color,
                (floor.left + 2, y),
                (floor.right - 2, y),
                1,
            )

        # Painted loading-lane markings keep the open corridors easy to read.
        for x in range(58, 742, 52):
            pygame.draw.line(surface, (73, 101, 130), (x, 548), (x + 25, 548), 2)
        for bay in (
            pygame.Rect(60, 120, 84, 36),
            pygame.Rect(566, 120, 84, 36),
            pygame.Rect(330, 516, 100, 30),
        ):
            pygame.draw.rect(surface, (35, 57, 82), bay, 1)
            pygame.draw.line(
                surface,
                (53, 78, 105),
                (bay.left + 8, bay.bottom - 7),
                (bay.right - 8, bay.bottom - 7),
                1,
            )

        for center in ((70, 104), (728, 104)):
            pygame.draw.circle(surface, (32, 54, 77), center, 9)
            pygame.draw.circle(surface, (82, 117, 151), center, 4)

        if district_name == "Downtown Security District":
            for x in range(90, 720, 126):
                pygame.draw.rect(surface, (17, 34, 52), (x, 176, 54, 31))
                pygame.draw.rect(surface, (43, 82, 111), (x, 176, 54, 31), 1)
                for window_x in range(x + 8, x + 49, 12):
                    pygame.draw.rect(surface, (52, 107, 139), (window_x, 184, 5, 14))
        elif district_name == "Underground Metro":
            for y in (190, 204, 218):
                pygame.draw.line(surface, (88, 98, 137), (58, y), (742, y), 2)
            for x in range(78, 742, 58):
                pygame.draw.line(surface, (50, 64, 95), (x, 185), (x + 14, 223), 1)
            pygame.draw.rect(surface, (17, 31, 52), (314, 106, 172, 20), border_radius=4)
            pygame.draw.rect(surface, (83, 143, 183), (314, 106, 172, 20), 1, border_radius=4)
        elif district_name == "High Security Research Facility":
            for x in range(104, 720, 154):
                pygame.draw.line(surface, (37, 93, 120), (x, 118), (x, 165), 1)
                pygame.draw.line(surface, (37, 93, 120), (x, 165), (x + 32, 165), 1)
                pygame.draw.circle(surface, (67, 150, 181), (x, 118), 3)
        elif district_name == "Industrial Harbor":
            for y in (182, 192, 202):
                pygame.draw.line(surface, (63, 111, 121), (52, y), (748, y), 1)
            for x in range(85, 740, 128):
                pygame.draw.rect(surface, (20, 43, 54), (x, 108, 72, 39))
                pygame.draw.rect(surface, (71, 119, 124), (x, 108, 72, 39), 1)
                pygame.draw.line(surface, (109, 146, 136), (x + 9, 137), (x + 63, 137), 1)
        elif district_name == "Central Police District":
            pygame.draw.line(surface, (95, 48, 69), (52, 178), (399, 178), 2)
            pygame.draw.line(surface, (54, 92, 130), (401, 178), (748, 178), 2)
            for x in range(90, 720, 126):
                pygame.draw.rect(surface, (20, 39, 61), (x, 104, 38, 42))
                pygame.draw.rect(surface, (63, 109, 151), (x, 104, 38, 42), 1)

    @staticmethod
    def _draw_patrol_markers(
        surface: pygame.Surface,
        patrol_points: tuple[tuple[int, int], ...],
        district_name: str,
    ) -> None:
        colors = {
            "Downtown Security District": (84, 191, 219),
            "Underground Metro": (156, 142, 223),
            "High Security Research Facility": (82, 205, 177),
            "Industrial Harbor": (226, 177, 91),
            "Central Police District": (218, 112, 132),
        }
        color = colors.get(district_name, (111, 155, 184))
        for index, position in enumerate(patrol_points):
            pygame.draw.circle(surface, (8, 19, 32), position, 7)
            if district_name == "Underground Metro":
                pygame.draw.rect(
                    surface,
                    color,
                    pygame.Rect(0, 0, 8, 8).move(
                        position[0] - 4,
                        position[1] - 4,
                    ),
                    1,
                )
            elif district_name == "High Security Research Facility":
                pygame.draw.line(
                    surface,
                    color,
                    (position[0] - 4, position[1]),
                    (position[0] + 4, position[1]),
                    1,
                )
                pygame.draw.line(
                    surface,
                    color,
                    (position[0], position[1] - 4),
                    (position[0], position[1] + 4),
                    1,
                )
            elif district_name == "Industrial Harbor":
                pygame.draw.polygon(
                    surface,
                    color,
                    (
                        (position[0], position[1] - 4),
                        (position[0] + 4, position[1] + 3),
                        (position[0] - 4, position[1] + 3),
                    ),
                    1,
                )
            else:
                pygame.draw.circle(
                    surface,
                    color,
                    position,
                    4 + index % 2,
                    1,
                )

    @staticmethod
    def _draw_wall(surface: pygame.Surface, wall: pygame.Rect) -> None:
        pygame.draw.rect(surface, (5, 12, 24), wall.inflate(8, 8), border_radius=3)
        pygame.draw.rect(surface, (30, 48, 69), wall.inflate(3, 3), border_radius=2)
        pygame.draw.rect(surface, WALL_COLOR, wall, border_radius=2)
        pygame.draw.rect(surface, WALL_EDGE_COLOR, wall, 1, border_radius=2)

        if wall.width > wall.height:
            for x in range(wall.left + 20, wall.right - 4, 34):
                pygame.draw.line(
                    surface,
                    (34, 54, 77),
                    (x, wall.top + 3),
                    (x, wall.bottom - 3),
                    1,
                )
                pygame.draw.circle(surface, (139, 165, 190), (x + 5, wall.centery), 1)
        else:
            for y in range(wall.top + 20, wall.bottom - 4, 30):
                pygame.draw.line(
                    surface,
                    (34, 54, 77),
                    (wall.left + 3, y),
                    (wall.right - 3, y),
                    1,
                )
                pygame.draw.circle(surface, (139, 165, 190), (wall.centerx, y + 5), 1)

    def draw(self, surface: pygame.Surface, exit_unlocked: bool) -> None:
        surface.blit(self._background, (0, 0))
        seconds = pygame.time.get_ticks() / 1000
        self._draw_signal_lights(surface, seconds)
        self._draw_exit(surface, exit_unlocked, seconds)
        for exit_rect in self.alternate_exit_rects:
            frame = exit_rect.inflate(8, 6)
            color = UNLOCKED_EXIT_COLOR if exit_unlocked else LOCKED_EXIT_COLOR
            pygame.draw.rect(surface, (5, 11, 22), frame, border_radius=3)
            pygame.draw.rect(surface, (78, 105, 132), frame, 2, border_radius=3)
            pygame.draw.rect(surface, (11, 23, 39), exit_rect, border_radius=2)
            if exit_unlocked:
                pygame.draw.line(
                    surface,
                    color,
                    (exit_rect.left + 5, exit_rect.centery),
                    (exit_rect.right - 5, exit_rect.centery),
                    2,
                )
            else:
                pygame.draw.circle(surface, color, exit_rect.center, 4)
        surface.blit(self._security_overlay, (0, 0))
        self._draw_security_systems(surface)

    @staticmethod
    def _draw_signal_lights(surface: pygame.Surface, seconds: float) -> None:
        phase = round(seconds * 3) % 2
        for center, first_color in (
            ((70, 104), (221, 67, 82)),
            ((728, 104), (74, 153, 226)),
        ):
            color = first_color if phase == 0 else (
                (74, 153, 226) if first_color[0] > 200 else (221, 67, 82)
            )
            pygame.draw.circle(surface, (12, 23, 39), center, 7)
            pygame.draw.circle(surface, color, center, 3)

    def _draw_exit(
        self,
        surface: pygame.Surface,
        unlocked: bool,
        seconds: float,
    ) -> None:
        frame = self.exit_rect.inflate(12, 10)
        frame_color = UNLOCKED_EXIT_COLOR if unlocked else LOCKED_EXIT_COLOR
        pygame.draw.rect(surface, (5, 11, 22), frame, border_radius=4)
        pygame.draw.rect(surface, (78, 105, 132), frame, 3, border_radius=4)
        pygame.draw.rect(surface, (11, 23, 39), self.exit_rect, border_radius=2)

        if unlocked:
            pulse = round(10 * (0.5 + 0.5 * math.sin(seconds * 3)))
            glow = (
                min(255, frame_color[0] + pulse),
                min(255, frame_color[1] + pulse),
                min(255, frame_color[2] + pulse),
            )
            pygame.draw.rect(surface, (25, 65, 87), self.exit_rect.inflate(-6, -6))
            pygame.draw.line(
                surface,
                glow,
                (self.exit_rect.left + 8, self.exit_rect.centery),
                (self.exit_rect.right - 8, self.exit_rect.centery),
                3,
            )
            pygame.draw.polygon(
                surface,
                glow,
                (
                    (self.exit_rect.right - 9, self.exit_rect.centery - 6),
                    (self.exit_rect.right - 3, self.exit_rect.centery),
                    (self.exit_rect.right - 9, self.exit_rect.centery + 6),
                ),
            )
        else:
            pygame.draw.rect(surface, (97, 35, 49), self.exit_rect.inflate(-6, -6))
            pygame.draw.rect(
                surface,
                frame_color,
                (self.exit_rect.centerx - 6, self.exit_rect.centery - 1, 12, 11),
                border_radius=2,
            )
            pygame.draw.arc(
                surface,
                frame_color,
                (self.exit_rect.centerx - 5, self.exit_rect.centery - 8, 10, 14),
                0,
                math.pi,
                2,
            )
