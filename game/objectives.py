"""Level-local optional coin and treasure objectives."""

from dataclasses import dataclass
from enum import Enum
import math

import pygame


class OptionalObjectiveKind(Enum):
    BONUS_COIN = "bonus coin"
    HIDDEN_TREASURE = "hidden treasure"


@dataclass
class ObjectivePickup:
    kind: OptionalObjectiveKind
    rect: pygame.Rect
    collected: bool = False

    def draw(
        self,
        surface: pygame.Surface,
        elapsed_time: float,
        player_position: tuple[int, int],
    ) -> None:
        if self.collected:
            return
        if (
            self.kind is OptionalObjectiveKind.HIDDEN_TREASURE
            and pygame.Vector2(player_position).distance_to(self.rect.center) > 76
        ):
            return
        bob = round(math.sin(elapsed_time * 3 + self.rect.centerx) * 2)
        center = (self.rect.centerx, self.rect.centery + bob)
        if self.kind is OptionalObjectiveKind.BONUS_COIN:
            pygame.draw.circle(surface, (9, 17, 26), center, 11)
            pygame.draw.circle(surface, (245, 194, 70), center, 8)
            pygame.draw.circle(surface, (255, 227, 139), center, 5, 1)
            pygame.draw.line(
                surface,
                (255, 227, 139),
                (center[0], center[1] - 4),
                (center[0], center[1] + 4),
                1,
            )
        else:
            pygame.draw.rect(
                surface,
                (8, 18, 30),
                (center[0] - 12, center[1] - 7, 24, 16),
                border_radius=3,
            )
            pygame.draw.rect(
                surface,
                (87, 187, 205),
                (center[0] - 10, center[1] - 6, 20, 13),
                border_radius=2,
            )
            pygame.draw.line(
                surface,
                (196, 237, 234),
                (center[0], center[1] - 5),
                (center[0], center[1] + 6),
                2,
            )


class OptionalObjectives:
    """Tracks optional rewards without affecting the keys-to-exit requirement."""

    def __init__(
        self,
        level_number: int,
        spawn_points: tuple[tuple[int, int], ...],
    ) -> None:
        kinds = []
        if level_number >= 4 and spawn_points:
            kinds.append(OptionalObjectiveKind.BONUS_COIN)
        if (
            level_number >= 5
            and level_number % 5 == 0
            and len(spawn_points) > 1
        ):
            kinds.append(OptionalObjectiveKind.HIDDEN_TREASURE)
        self.pickups = [
            ObjectivePickup(kind, pygame.Rect(0, 0, 24, 24))
            for kind in kinds
        ]
        for pickup, position in zip(self.pickups, spawn_points, strict=True):
            pickup.rect.center = position

    @property
    def completed_count(self) -> int:
        return sum(pickup.collected for pickup in self.pickups)

    def collect_touching(
        self,
        player_rect: pygame.Rect,
    ) -> tuple[OptionalObjectiveKind, ...]:
        collected = []
        for pickup in self.pickups:
            if not pickup.collected and player_rect.colliderect(pickup.rect):
                pickup.collected = True
                collected.append(pickup.kind)
        return tuple(collected)

    def draw(
        self,
        surface: pygame.Surface,
        elapsed_time: float,
        player_position: tuple[int, int],
    ) -> None:
        for pickup in self.pickups:
            pickup.draw(surface, elapsed_time, player_position)
