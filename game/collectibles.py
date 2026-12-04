"""Three collectible facility keys and their visual representation."""

import math

import pygame

from config import KEY_COLOR


class Key:
    """A brass service key positioned by its center point."""

    def __init__(
        self,
        center: tuple[int, int],
        color: tuple[int, int, int] = KEY_COLOR,
    ) -> None:
        self.rect = pygame.Rect(0, 0, 28, 28)
        self.rect.center = center
        self.collected = False
        self.color = color

    def draw(self, surface: pygame.Surface) -> None:
        if self.collected:
            return

        time_seconds = pygame.time.get_ticks() / 1000
        phase = time_seconds * 1.4 + self.rect.centerx * 0.02
        center = (
            self.rect.centerx,
            round(self.rect.centery + math.sin(phase) * 1.5),
        )
        shadow = (8, 17, 30)
        edge = tuple(min(255, component + 35) for component in self.color)
        ring_center = (center[0] - 6, center[1])
        pygame.draw.circle(surface, shadow, center, 11)
        pygame.draw.circle(surface, self.color, ring_center, 6, 3)
        pygame.draw.circle(surface, edge, ring_center, 3, 1)
        pygame.draw.line(
            surface,
            self.color,
            (ring_center[0] + 5, center[1]),
            (center[0] + 10, center[1]),
            3,
        )
        pygame.draw.line(
            surface,
            edge,
            (ring_center[0] + 6, center[1] - 1),
            (center[0] + 9, center[1] - 1),
            1,
        )
        pygame.draw.line(
            surface,
            self.color,
            (center[0] + 6, center[1]),
            (center[0] + 6, center[1] + 4),
            2,
        )
        pygame.draw.line(
            surface,
            self.color,
            (center[0] + 9, center[1]),
            (center[0] + 9, center[1] + 3),
            2,
        )


class Collectibles:
    """Tracks all keys and collects them when the player touches them."""

    DEFAULT_KEY_POSITIONS = ((106, 132), (654, 136), (662, 486))
    KEY_COLORS = (
        (250, 209, 94),
        (242, 190, 62),
        (255, 220, 112),
    )

    def __init__(
        self,
        key_positions: tuple[tuple[int, int], ...] = DEFAULT_KEY_POSITIONS,
    ) -> None:
        if len(key_positions) != len(self.KEY_COLORS):
            raise ValueError("Each level must define exactly three key positions.")
        self.keys = [
            Key(position, color)
            for position, color in zip(key_positions, self.KEY_COLORS, strict=True)
        ]

    @property
    def total_count(self) -> int:
        return len(self.keys)

    @property
    def collected_count(self) -> int:
        return sum(key.collected for key in self.keys)

    def collect_touching(self, player_rect: pygame.Rect) -> None:
        for key in self.keys:
            if not key.collected and player_rect.colliderect(key.rect):
                key.collected = True

    def draw(self, surface: pygame.Surface) -> None:
        for key in self.keys:
            key.draw(surface)
