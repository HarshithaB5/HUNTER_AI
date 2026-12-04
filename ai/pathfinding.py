"""Grid-based A* pathfinding through the existing rectangular facility map."""

from heapq import heappop, heappush
import math
from time import perf_counter

import pygame

from config import PATHFINDING_MAX_NODE_EXPANSIONS

Node = tuple[int, int]
Position = tuple[int, int]


class AStarPathfinder:
    """Finds four-directional routes while accounting for the agent's size."""

    MAX_SMOOTHING_LOOKAHEAD = 12

    def __init__(
        self,
        walls: list[pygame.Rect],
        *,
        bounds: tuple[int, int, int, int] = (34, 86, 766, 574),
        cell_size: int = 20,
        agent_size: int = 28,
        max_node_expansions: int = PATHFINDING_MAX_NODE_EXPANSIONS,
    ) -> None:
        if cell_size <= 0 or agent_size <= 0 or max_node_expansions <= 0:
            raise ValueError("Cell size, agent size, and expansion limit must be positive.")

        self.walls = walls
        self.cell_size = cell_size
        self.agent_size = agent_size
        self.max_node_expansions = max_node_expansions
        self.bounds = bounds
        self._wall_signature: tuple[tuple[int, int, int, int], ...] = ()
        self._positions: dict[Node, Position] = {}
        self._walkable: set[Node] = set()
        self._neighbors: dict[Node, list[Node]] = {}
        self.revision = 0
        self.last_node_expansions = 0
        self.max_node_expansions_observed = 0
        self.last_search_seconds = 0.0
        self.max_search_seconds_observed = 0.0
        self.find_path_calls = 0
        self._refresh_map()

    def _refresh_map(self) -> None:
        self.revision += 1
        self._wall_signature = tuple(
            (wall.x, wall.y, wall.width, wall.height) for wall in self.walls
        )
        left, top, right, bottom = self.bounds
        margin = self.agent_size // 2 + 6
        x_values = range(
            left + margin,
            right - margin + 1,
            self.cell_size,
        )
        y_values = range(
            top + margin,
            bottom - margin + 1,
            self.cell_size,
        )
        self._positions: dict[Node, Position] = {
            (column, row): (x, y)
            for row, y in enumerate(y_values)
            for column, x in enumerate(x_values)
        }
        self._walkable = {
            node
            for node, position in self._positions.items()
            if self._clear_position(position)
        }
        self._neighbors = self._build_neighbors()

    def _refresh_if_walls_changed(self) -> None:
        signature = tuple(
            (wall.x, wall.y, wall.width, wall.height) for wall in self.walls
        )
        if signature != self._wall_signature:
            self._refresh_map()

    def nearest_node(self, position: tuple[float, float]) -> Node | None:
        self._refresh_if_walls_changed()
        if not self._walkable:
            return None
        return min(
            self._walkable,
            key=lambda node: (
                (self._positions[node][0] - position[0]) ** 2
                + (self._positions[node][1] - position[1]) ** 2
            ),
        )

    def find_path(
        self,
        start_position: tuple[float, float],
        goal_position: tuple[float, float],
        *,
        blocked_nodes: set[Node] | frozenset[Node] = frozenset(),
    ) -> list[Position]:
        """Return world-space waypoints; an empty list means no route is needed/found."""
        started_at = perf_counter()
        self.last_node_expansions = 0
        self.find_path_calls += 1
        try:
            return self._find_path(
                start_position,
                goal_position,
                blocked_nodes=blocked_nodes,
            )
        finally:
            self.last_search_seconds = perf_counter() - started_at
            self.max_search_seconds_observed = max(
                self.max_search_seconds_observed,
                self.last_search_seconds,
            )

    def _find_path(
        self,
        start_position: tuple[float, float],
        goal_position: tuple[float, float],
        *,
        blocked_nodes: set[Node] | frozenset[Node],
    ) -> list[Position]:
        self._refresh_if_walls_changed()
        start = self.nearest_node(start_position)
        goal = self.nearest_node(goal_position)
        if start is None or goal is None or start == goal:
            return []

        frontier: list[tuple[int, Node]] = []
        heappush(frontier, (self._heuristic(start, goal), start))
        came_from: dict[Node, Node] = {}
        cost_so_far = {start: 0}
        expanded_nodes: set[Node] = set()

        while frontier:
            _, current = heappop(frontier)
            if current in expanded_nodes:
                continue
            if self.last_node_expansions >= self.max_node_expansions:
                return []
            expanded_nodes.add(current)
            self.last_node_expansions += 1
            self.max_node_expansions_observed = max(
                self.max_node_expansions_observed,
                self.last_node_expansions,
            )
            if current == goal:
                return self._smooth_path(
                    self._reconstruct_path(came_from, start, goal)
                )

            for neighbor in self._neighbors[current]:
                if neighbor in blocked_nodes and neighbor != goal:
                    continue
                new_cost = cost_so_far[current] + 1
                if new_cost >= cost_so_far.get(neighbor, math.inf):
                    continue
                cost_so_far[neighbor] = new_cost
                came_from[neighbor] = current
                priority = new_cost + self._heuristic(neighbor, goal)
                heappush(frontier, (priority, neighbor))

        return []

    def nearby_waypoints(self, position: Position) -> list[Position]:
        """Return safe adjacent grid points for a local stuck-recovery step."""
        self._refresh_if_walls_changed()
        node = self.nearest_node(position)
        if node is None:
            return []
        current_position = self._positions[node]
        return [
            self._positions[neighbor]
            for neighbor in self._neighbors[node]
            if self.line_clear(position, self._positions[neighbor])
            and self._positions[neighbor] != current_position
        ]

    def line_clear(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> bool:
        """Check a segment using the full agent footprint, not just its center."""
        self._refresh_if_walls_changed()
        distance = pygame.Vector2(end).distance_to(start)
        steps = max(1, math.ceil(distance / 4))
        for step in range(steps + 1):
            fraction = step / steps
            center_x = start[0] + (end[0] - start[0]) * fraction
            center_y = start[1] + (end[1] - start[1]) * fraction
            body = pygame.Rect(0, 0, self.agent_size, self.agent_size)
            body.center = (round(center_x), round(center_y))
            if any(body.colliderect(wall) for wall in self.walls):
                return False
        return True

    def _clear_position(self, position: Position) -> bool:
        body = pygame.Rect(0, 0, self.agent_size, self.agent_size)
        body.center = position
        return not any(body.colliderect(wall) for wall in self.walls)

    def _smooth_path(self, path: list[Position]) -> list[Position]:
        """Skip intermediate grid points when the larger agent has clear passage."""
        if len(path) < 3:
            return path

        smoothed: list[Position] = []
        anchor_index = 0
        while anchor_index < len(path) - 1:
            next_index = min(
                len(path) - 1,
                anchor_index + self.MAX_SMOOTHING_LOOKAHEAD,
            )
            while next_index > anchor_index + 1:
                anchor = path[anchor_index]
                candidate = path[next_index]
                if self.line_clear(anchor, candidate):
                    break
                next_index -= 1
            smoothed.append(path[next_index])
            anchor_index = next_index
        return smoothed

    def _build_neighbors(self) -> dict[Node, list[Node]]:
        neighbors: dict[Node, list[Node]] = {}
        for node in self._walkable:
            column, row = node
            position = self._positions[node]
            adjacent: list[Node] = []
            for candidate in (
                (column + 1, row),
                (column - 1, row),
                (column, row + 1),
                (column, row - 1),
            ):
                if candidate not in self._walkable:
                    continue
                if self.line_clear(position, self._positions[candidate]):
                    adjacent.append(candidate)
            neighbors[node] = adjacent
        return neighbors

    @staticmethod
    def _heuristic(start: Node, goal: Node) -> int:
        return abs(start[0] - goal[0]) + abs(start[1] - goal[1])

    def _reconstruct_path(
        self,
        came_from: dict[Node, Node],
        start: Node,
        goal: Node,
    ) -> list[Position]:
        current = goal
        nodes = [current]
        while current != start:
            current = came_from[current]
            nodes.append(current)
        nodes.reverse()
        return [self._positions[node] for node in nodes[1:]]
