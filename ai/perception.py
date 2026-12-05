"""Monster vision and approximate sound perception."""

from dataclasses import dataclass
import math

import pygame


Position = tuple[int, int]


@dataclass(frozen=True)
class PerceptionResult:
    """Information the monster can sense during one update."""

    player_visible: bool
    sound_location: Position | None


class Perception:
    """Configurable line-of-sight vision and coarse, rate-limited hearing."""

    def __init__(
        self,
        vision_radius: float = 280,
        field_of_view_degrees: float = 110,
        hearing_radius: float = 220,
        sound_interval: float = 0.55,
        sound_grid_size: int = 64,
    ) -> None:
        if vision_radius <= 0 or hearing_radius < 0:
            raise ValueError("Vision radius must be positive and hearing radius non-negative.")
        if not 0 < field_of_view_degrees <= 360:
            raise ValueError("Field of view must be between 0 and 360 degrees.")
        if sound_interval <= 0 or sound_grid_size <= 0:
            raise ValueError("Sound interval and grid size must be positive.")

        self.vision_radius = vision_radius
        self.field_of_view_degrees = field_of_view_degrees
        self.hearing_radius = hearing_radius
        self.sound_interval = sound_interval
        self.sound_grid_size = sound_grid_size
        self._sound_cooldown = 0.0

    def can_see(
        self,
        monster_position: tuple[float, float],
        player_position: tuple[float, float],
        facing: pygame.Vector2,
        walls: list[pygame.Rect],
        vision_radius_multiplier: float = 1.0,
    ) -> bool:
        if vision_radius_multiplier <= 0:
            raise ValueError("Vision radius multiplier must be positive.")
        offset = pygame.Vector2(player_position) - pygame.Vector2(monster_position)
        distance = offset.length()
        if distance > self.vision_radius * vision_radius_multiplier:
            return False
        if distance == 0:
            return True

        direction = pygame.Vector2(facing)
        if direction.length_squared() == 0:
            return False
        direction.normalize_ip()
        half_fov = math.radians(self.field_of_view_degrees / 2)
        if direction.dot(offset.normalize()) < math.cos(half_fov):
            return False

        start = (round(monster_position[0]), round(monster_position[1]))
        end = (round(player_position[0]), round(player_position[1]))
        return not any(wall.clipline(start, end) for wall in walls)

    def observe(
        self,
        monster_position: tuple[float, float],
        player_position: tuple[float, float],
        facing: pygame.Vector2,
        player_moving: bool,
        frame_time: float,
        walls: list[pygame.Rect],
        *,
        vision_suppressed: bool = False,
        vision_radius_multiplier: float = 1.0,
    ) -> PerceptionResult:
        self._sound_cooldown = max(0.0, self._sound_cooldown - frame_time)
        player_visible = (
            not vision_suppressed
            and self.can_see(
                monster_position,
                player_position,
                facing,
                walls,
                vision_radius_multiplier,
            )
        )
        if player_visible or not player_moving or self._sound_cooldown > 0:
            return PerceptionResult(player_visible, None)

        distance = pygame.Vector2(player_position).distance_to(monster_position)
        if distance > self.hearing_radius:
            return PerceptionResult(False, None)

        self._sound_cooldown = self.sound_interval
        return PerceptionResult(
            False,
            self._estimate_sound_location(player_position),
        )

    def _estimate_sound_location(
        self,
        player_position: tuple[float, float],
    ) -> Position:
        """Snap sound to a coarse grid so hearing never exposes exact coordinates."""
        size = self.sound_grid_size
        return (
            int(player_position[0] // size) * size + size // 2,
            int(player_position[1] // size) * size + size // 2,
        )
