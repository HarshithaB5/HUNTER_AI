"""Limited-use player gadgets and their level-local pickups."""

from dataclasses import dataclass
from enum import Enum
import math

import pygame


class PowerUpKind(Enum):
    SMOKE_BOMB = "smoke"
    SPEED_BOOST = "speed"
    DECOY_DEVICE = "decoy"
    TEMPORARY_DISGUISE = "disguise"
    SECURITY_KEYCARD = "keycard"


POWER_UP_ORDER = tuple(PowerUpKind)
POWER_UP_DURATIONS = {
    PowerUpKind.SMOKE_BOMB: 5.0,
    PowerUpKind.SPEED_BOOST: 4.0,
    PowerUpKind.DECOY_DEVICE: 2.5,
    PowerUpKind.TEMPORARY_DISGUISE: 6.0,
    PowerUpKind.SECURITY_KEYCARD: 0.0,
}
POWER_UP_COLORS = {
    PowerUpKind.SMOKE_BOMB: (184, 197, 211),
    PowerUpKind.SPEED_BOOST: (245, 184, 73),
    PowerUpKind.DECOY_DEVICE: (105, 207, 220),
    PowerUpKind.TEMPORARY_DISGUISE: (164, 145, 220),
    PowerUpKind.SECURITY_KEYCARD: (99, 208, 157),
}
MAX_POWER_UP_CHARGES = 3


@dataclass
class PowerUpPickup:
    kind: PowerUpKind
    rect: pygame.Rect
    collected: bool = False

    def draw(self, surface: pygame.Surface, elapsed_time: float) -> None:
        if self.collected:
            return
        pulse = round(
            2 * (0.5 + 0.5 * math.sin(elapsed_time * 4 + self.rect.centerx * 0.1))
        )
        center = (self.rect.centerx, self.rect.centery - pulse)
        color = POWER_UP_COLORS[self.kind]
        pygame.draw.circle(surface, (6, 16, 29), center, 13)
        pygame.draw.circle(surface, color, center, 10, 2)

        if self.kind is PowerUpKind.SMOKE_BOMB:
            for offset in (-4, 0, 4):
                pygame.draw.circle(
                    surface,
                    color,
                    (center[0] + offset, center[1] - (abs(offset) // 2)),
                    2,
                )
        elif self.kind is PowerUpKind.SPEED_BOOST:
            pygame.draw.polygon(
                surface,
                color,
                (
                    (center[0] + 2, center[1] - 7),
                    (center[0] - 4, center[1] + 1),
                    (center[0], center[1] + 1),
                    (center[0] - 2, center[1] + 7),
                    (center[0] + 5, center[1] - 2),
                    (center[0] + 1, center[1] - 2),
                ),
            )
        elif self.kind is PowerUpKind.DECOY_DEVICE:
            pygame.draw.circle(surface, color, center, 4, 1)
            pygame.draw.circle(surface, color, center, 7, 1)
        elif self.kind is PowerUpKind.TEMPORARY_DISGUISE:
            pygame.draw.ellipse(
                surface,
                color,
                (center[0] - 6, center[1] - 3, 12, 6),
                2,
            )
            pygame.draw.circle(surface, color, center, 1)
        else:
            pygame.draw.rect(
                surface,
                color,
                (center[0] - 6, center[1] - 4, 12, 8),
                border_radius=2,
            )
            pygame.draw.line(
                surface,
                (21, 54, 51),
                (center[0] - 3, center[1] - 1),
                (center[0] + 3, center[1] - 1),
                1,
            )


class PowerUpInventory:
    """Tracks collectible charges and short-lived effects for the current level."""

    def __init__(
        self,
        spawn_points: tuple[tuple[int, int], ...] = (),
        level_number: int = 1,
    ) -> None:
        self.pickups = [
            PowerUpPickup(
                POWER_UP_ORDER[(level_number - 3 + index) % len(POWER_UP_ORDER)],
                pygame.Rect(0, 0, 24, 24),
            )
            for index in range(len(spawn_points))
        ]
        for pickup, position in zip(self.pickups, spawn_points, strict=True):
            pickup.rect.center = position
        self.charges = {kind: 0 for kind in POWER_UP_ORDER}
        self.remaining = {kind: 0.0 for kind in POWER_UP_ORDER}

    def collect_touching(self, player_rect: pygame.Rect) -> tuple[PowerUpKind, ...]:
        collected = []
        for pickup in self.pickups:
            if (
                not pickup.collected
                and self.charges[pickup.kind] < MAX_POWER_UP_CHARGES
                and player_rect.colliderect(pickup.rect)
            ):
                pickup.collected = True
                self.charges[pickup.kind] += 1
                collected.append(pickup.kind)
        return tuple(collected)

    def activate(self, kind: PowerUpKind) -> bool:
        if kind is PowerUpKind.SECURITY_KEYCARD or self.charges[kind] < 1:
            return False
        self.charges[kind] -= 1
        self.remaining[kind] = POWER_UP_DURATIONS[kind]
        return True

    def use_keycard(self) -> bool:
        if self.charges[PowerUpKind.SECURITY_KEYCARD] < 1:
            return False
        self.charges[PowerUpKind.SECURITY_KEYCARD] -= 1
        return True

    def update(self, frame_time: float) -> None:
        elapsed = max(0.0, frame_time)
        for kind, remaining in self.remaining.items():
            self.remaining[kind] = max(0.0, remaining - elapsed)

    def draw_pickups(
        self,
        surface: pygame.Surface,
        elapsed_time: float,
    ) -> None:
        for pickup in self.pickups:
            pickup.draw(surface, elapsed_time)
