"""Player controls, movement, collision, and rendering."""

import math
from typing import Protocol

import pygame

from config import (
    PLAYER_COLOR,
    PLAYER_HIGHLIGHT_COLOR,
    PLAYER_SIZE,
    PLAYER_SPEED,
    PLAYER_START,
)
from game.collision import move_rect


class KeyState(Protocol):
    """The indexed key-state interface shared by pygame and test inputs."""

    def __getitem__(self, key: int, /) -> bool: ...


def direction_from_keys(keys: KeyState) -> pygame.Vector2:
    """Convert WASD or arrow-key state into a normalized movement direction."""
    horizontal = int(bool(keys[pygame.K_d] or keys[pygame.K_RIGHT])) - int(
        bool(keys[pygame.K_a] or keys[pygame.K_LEFT])
    )
    vertical = int(bool(keys[pygame.K_s] or keys[pygame.K_DOWN])) - int(
        bool(keys[pygame.K_w] or keys[pygame.K_UP])
    )

    direction = pygame.Vector2(horizontal, vertical)
    if direction.length_squared() > 1:
        direction.normalize_ip()
    return direction


class Player:
    """A quick-footed thief with smooth, wall-blocked movement."""

    def __init__(
        self,
        start_position: tuple[int, int] = PLAYER_START,
    ) -> None:
        self.rect = pygame.Rect(*start_position, PLAYER_SIZE, PLAYER_SIZE)
        self._movement_remainder = pygame.Vector2()
        self.facing = pygame.Vector2(1, 0)
        self._animation_time = 0.0

    def update(
        self,
        frame_time: float,
        direction: pygame.Vector2,
        walls: list[pygame.Rect],
        speed_multiplier: float = 1.0,
    ) -> None:
        if speed_multiplier <= 0:
            raise ValueError("Player speed multiplier must be positive.")
        movement = pygame.Vector2(direction)
        if movement.length_squared() > 1:
            movement.normalize_ip()
        if movement.length_squared() > 0:
            self.facing = movement
        self._movement_remainder += (
            movement * PLAYER_SPEED * speed_multiplier * frame_time
        )

        dx = int(self._movement_remainder.x)
        dy = int(self._movement_remainder.y)
        self._movement_remainder.x -= dx
        self._movement_remainder.y -= dy

        previous_position = self.rect.center
        blocked_x, blocked_y = move_rect(self.rect, dx, dy, walls)
        if blocked_x:
            self._movement_remainder.x = 0
        if blocked_y:
            self._movement_remainder.y = 0
        if self.rect.center != previous_position:
            self._animation_time += frame_time

    def draw(self, surface: pygame.Surface) -> None:
        center = pygame.Vector2(self.rect.center)
        forward = self.facing if self.facing.length_squared() else pygame.Vector2(1, 0)
        side = pygame.Vector2(-forward.y, forward.x)

        def point(forward_distance: float, side_distance: float) -> tuple[int, int]:
            position = center + forward * forward_distance + side * side_distance
            return round(position.x), round(position.y)

        gait = math.sin(self._animation_time * 12)
        pygame.draw.ellipse(surface, (5, 11, 22), self.rect.inflate(12, 8))

        bag_center = point(-5, -9)
        pygame.draw.circle(surface, (13, 27, 45), bag_center, 6)
        pygame.draw.circle(surface, (73, 115, 153), bag_center, 6, 1)
        pygame.draw.line(
            surface,
            PLAYER_HIGHLIGHT_COLOR,
            point(-4, -9),
            point(-7, -9),
            1,
        )

        for side_sign in (-1, 1):
            hip = point(-4, side_sign * 3)
            shoe = point(-12 + gait * side_sign * 3, side_sign * 5)
            pygame.draw.line(surface, (11, 24, 41), hip, shoe, 5)
            pygame.draw.line(surface, (67, 91, 117), hip, shoe, 2)
            pygame.draw.circle(surface, (8, 15, 27), shoe, 2)

        torso = [
            point(6, -6),
            point(3, -8),
            point(-5, -7),
            point(-9, -4),
            point(-9, 4),
            point(-5, 7),
            point(3, 8),
            point(6, 6),
        ]
        pygame.draw.polygon(surface, (8, 19, 34), torso)
        pygame.draw.polygon(surface, PLAYER_COLOR, torso[1:7])
        pygame.draw.polygon(surface, PLAYER_HIGHLIGHT_COLOR, torso, 1)
        pygame.draw.line(surface, (176, 218, 243), point(2, 0), point(-5, 0), 1)
        pygame.draw.circle(surface, (12, 29, 49), point(-2, 0), 2)

        for side_sign in (-1, 1):
            shoulder = point(3, side_sign * 6)
            hand = point(-1 + gait * side_sign * 2, side_sign * 11)
            pygame.draw.line(surface, (20, 45, 70), shoulder, hand, 4)
            pygame.draw.line(surface, PLAYER_HIGHLIGHT_COLOR, shoulder, hand, 1)
            pygame.draw.circle(surface, (180, 199, 215), hand, 2)

        head = point(8, 0)
        pygame.draw.circle(surface, (8, 18, 32), head, 7)
        pygame.draw.circle(surface, (103, 143, 175), head, 6)
        pygame.draw.ellipse(
            surface,
            (202, 211, 218),
            (head[0] - 3, head[1] - 4, 6, 7),
        )
        pygame.draw.line(
            surface,
            (12, 31, 51),
            point(8, -3),
            point(8, 3),
            2,
        )
        pygame.draw.circle(surface, (197, 222, 239), point(8, -2), 1)
        pygame.draw.line(
            surface,
            (12, 31, 51),
            point(9, -4),
            point(9, 4),
            3,
        )
        pygame.draw.line(
            surface,
            PLAYER_HIGHLIGHT_COLOR,
            point(12, -5),
            point(12, 5),
            2,
        )
