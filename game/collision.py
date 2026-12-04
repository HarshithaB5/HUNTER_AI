"""Small helpers for axis-separated rectangular wall collision."""

import pygame


def move_rect(
    rect: pygame.Rect,
    dx: int,
    dy: int,
    walls: list[pygame.Rect],
) -> tuple[bool, bool]:
    """Move a rectangle, stopping each axis at walls while allowing wall sliding."""
    blocked_x = False
    rect.x += dx
    for wall in walls:
        if rect.colliderect(wall):
            blocked_x = True
            if dx > 0:
                rect.right = wall.left
            elif dx < 0:
                rect.left = wall.right

    blocked_y = False
    rect.y += dy
    for wall in walls:
        if rect.colliderect(wall):
            blocked_y = True
            if dy > 0:
                rect.bottom = wall.top
            elif dy < 0:
                rect.top = wall.bottom

    return blocked_x, blocked_y
