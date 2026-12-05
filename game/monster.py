"""Monster movement, navigation, rendering, and optional AI debug visuals."""

import math

import pygame

from ai.adaptive_learning import AdaptiveLearning
from ai.decision_engine import DecisionEngine, MonsterState
from ai.memory import MonsterMemory
from ai.pathfinding import AStarPathfinder, Node, Position
from ai.perception import Perception
from config import (
    MONSTER_CHASE_SPEED,
    MONSTER_INVESTIGATE_SPEED,
    MONSTER_PATROL_SPEED,
    MONSTER_SEARCH_SPEED,
    PATHFINDING_RECALC_INTERVAL,
    POLICE_HIGHLIGHT_COLOR,
    POLICE_UNIFORM_COLOR,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
)
from game.collision import move_rect
from game.world import World


class Monster:
    """Police officer agent retaining the Monster class for AI compatibility."""

    PATROL_POINTS: tuple[Position, ...] = (
        (120, 145),
        (400, 145),
        (650, 145),
        (650, 350),
        (650, 510),
        (400, 520),
        (120, 510),
        (120, 250),
    )
    SIZE = 28
    WAYPOINT_REACHED_DISTANCE = 7
    PATH_REPLAN_DISTANCE = 44
    STUCK_CHECK_INTERVAL = 0.8
    STUCK_PROGRESS_DISTANCE = 8
    FAILED_WAYPOINT_LIMIT = 12

    def __init__(
        self,
        world: World,
        *,
        start_position: Position = (400, 150),
        speed: float | None = None,
        perception: Perception | None = None,
        adaptive_learning: AdaptiveLearning | None = None,
        patrol_points: tuple[Position, ...] | None = None,
        pathfinder: AStarPathfinder | None = None,
    ) -> None:
        if speed is not None and speed <= 0:
            raise ValueError("Monster speed must be positive.")

        self.rect = pygame.Rect(0, 0, self.SIZE, self.SIZE)
        self.rect.center = start_position
        self.patrol_speed = speed if speed is not None else MONSTER_PATROL_SPEED
        self.investigate_speed = MONSTER_INVESTIGATE_SPEED
        self.search_speed = MONSTER_SEARCH_SPEED
        self.chase_speed = MONSTER_CHASE_SPEED
        self.speed = self.patrol_speed
        self.world = world
        self.perception = perception if perception is not None else Perception()
        self.memory = MonsterMemory()
        self.adaptive_learning = (
            adaptive_learning if adaptive_learning is not None else AdaptiveLearning()
        )
        patrol_points = patrol_points or getattr(
            world,
            "patrol_points",
            self.PATROL_POINTS,
        )
        self.decision_engine = DecisionEngine(
            patrol_points,
            self.memory,
            learning=self.adaptive_learning,
        )
        self.pathfinder = pathfinder or AStarPathfinder(
            world.walls,
            agent_size=self.SIZE,
        )
        self._avoidance_rects: tuple[pygame.Rect, ...] = ()
        self.facing = pygame.Vector2(1, 0)
        self.path: list[Position] = []
        self.target_position: Position | None = None
        self._path_target_node: tuple[int, int] | None = None
        self._path_map_revision = self.pathfinder.revision
        self._planned_target_position: Position | None = None
        self._path_is_fallback = False
        self._failed_waypoint_nodes: list[Node] = []
        self._movement_remainder = pygame.Vector2()
        self._progress_target: Position | None = None
        self._progress_position: Position | None = None
        self._progress_distance = 0.0
        self._progress_started_at: float | None = None
        self._stuck_recoveries = 0
        self._route_recalculations = 0
        self._path_plans_this_update = 0
        self._last_pathfinding_time: float | None = None
        self._visual_animation_time = 0.0
        self._debug_overlay = pygame.Surface(
            (WINDOW_WIDTH, WINDOW_HEIGHT),
            pygame.SRCALPHA,
        )

    @property
    def state(self) -> MonsterState:
        return self.decision_engine.state

    @property
    def decision_log(self) -> list[str]:
        return self.decision_engine.decision_log

    def update(
        self,
        frame_time: float,
        player_rect: pygame.Rect,
        player_moving: bool,
        now: float,
        alert_location: Position | None = None,
        avoidance_rects: tuple[pygame.Rect, ...] = (),
        vision_suppressed: bool = False,
        vision_radius_multiplier: float = 1.0,
        alert_overrides_sound: bool = False,
    ) -> None:
        self._path_plans_this_update = 0
        self._avoidance_rects = avoidance_rects
        result = self.perception.observe(
            self.rect.center,
            player_rect.center,
            self.facing,
            player_moving,
            frame_time,
            self.world.walls,
            vision_suppressed=vision_suppressed,
            vision_radius_multiplier=vision_radius_multiplier,
        )
        sound_location = (
            alert_location
            if alert_overrides_sound and alert_location is not None
            else result.sound_location or alert_location
        )
        decision = self.decision_engine.update(
            self.rect.center,
            player_rect.center,
            now,
            player_visible=result.player_visible,
            sound_location=sound_location,
        )
        self.target_position = decision.target
        self.speed = self._speed_for_state()
        if self.target_position is None:
            self.path.clear()
            self._reset_progress(now, None)
            return

        if (
            self._planned_target_position is not None
            and pygame.Vector2(self.target_position).distance_to(
                self._planned_target_position
            )
            >= self.PATH_REPLAN_DISTANCE
        ):
            self._failed_waypoint_nodes.clear()

        current_position = self.rect.center
        if (
            self.state is not MonsterState.ADAPT
            and self.pathfinder.line_clear(current_position, self.target_position)
        ):
            self.path = []
            self._path_target_node = None
            self._planned_target_position = self.target_position
            movement_target = pygame.Vector2(self.target_position)
            self.decision_engine.confirm_search_target(self.target_position)
        else:
            target_node = self.pathfinder.nearest_node(self.target_position)
            if target_node is None:
                return
            target_moved = (
                self._planned_target_position is None
                or pygame.Vector2(self.target_position).distance_to(
                    self._planned_target_position
                )
                >= self.PATH_REPLAN_DISTANCE
            )
            next_waypoint_blocked = bool(
                self.path
                and not self.pathfinder.line_clear(current_position, self.path[0])
            )
            if (
                (
                    not self.path
                    and (
                        self._planned_target_position is None
                        or self._path_is_fallback
                    )
                )
                or target_moved
                or next_waypoint_blocked
                or self._path_map_revision != self.pathfinder.revision
            ):
                planned = self._plan_path(current_position, target_node, now)
                if not planned and next_waypoint_blocked:
                    self.path.clear()
            else:
                planned = False

            while (
                self.path
                and pygame.Vector2(self.path[0]).distance_to(current_position)
                <= self.WAYPOINT_REACHED_DISTANCE
            ):
                self.path.pop(0)
            if not self.path:
                same_node = (
                    self.pathfinder.nearest_node(current_position) == target_node
                )
                direct_route_clear = self.pathfinder.line_clear(
                    current_position,
                    self.target_position,
                )
                if same_node and direct_route_clear:
                    movement_target = pygame.Vector2(self.target_position)
                else:
                    if same_node:
                        self._handle_unreachable_target(now)
                        return
                    self._check_progress(now, pygame.Vector2(self.target_position))
                    if planned:
                        self._handle_unreachable_target(now)
                    return
            else:
                movement_target = pygame.Vector2(self.path[0])

        self._move_toward(frame_time, movement_target)
        self._check_progress(now, movement_target)
        if result.player_visible:
            player_direction = pygame.Vector2(player_rect.center) - pygame.Vector2(
                self.rect.center
            )
            if player_direction.length_squared() > 0:
                self.facing = player_direction.normalize()

    def _handle_unreachable_target(self, now: float) -> None:
        if self.state is MonsterState.CHASE:
            alternatives = self.pathfinder.nearby_waypoints(self.rect.center)
            alternatives.sort(
                key=lambda point: pygame.Vector2(point).distance_to(
                    self.target_position or self.rect.center
                )
            )
            for waypoint in alternatives:
                node = self.pathfinder.nearest_node(waypoint)
                if node is None or node in self._failed_waypoint_nodes:
                    continue
                self.path = [waypoint]
                self._failed_waypoint_nodes.append(node)
                self._failed_waypoint_nodes = self._failed_waypoint_nodes[
                    -self.FAILED_WAYPOINT_LIMIT :
                ]
                self._planned_target_position = self.target_position
                self._path_is_fallback = True
                return

            self._failed_waypoint_nodes.clear()

        decision = self.decision_engine.skip_unreachable_target(
            now,
            self.rect.center,
        )
        self.target_position = decision.target
        self._reset_progress(now, decision.target)
        self._path_is_fallback = False

    def reset_learning(self) -> None:
        """Clear persisted learning and remove learned locations from active search."""
        self.adaptive_learning.reset()
        self.decision_engine.reset_adaptive_search()

    def _speed_for_state(self) -> float:
        return {
            MonsterState.PATROL: self.patrol_speed,
            MonsterState.INVESTIGATE: self.investigate_speed,
            MonsterState.CHASE: self.chase_speed,
            MonsterState.SEARCH: self.search_speed,
            MonsterState.ADAPT: self.patrol_speed,
        }[self.state]

    def _check_progress(
        self,
        now: float,
        movement_target: pygame.Vector2,
    ) -> None:
        target = (round(movement_target.x), round(movement_target.y))
        position = self.rect.center
        distance = pygame.Vector2(target).distance_to(position)
        target_shifted = (
            self._progress_target is not None
            and pygame.Vector2(target).distance_to(self._progress_target)
            >= self.PATH_REPLAN_DISTANCE
        )
        if self._progress_started_at is None or target_shifted:
            self._reset_progress(now, target)
            return
        if now - self._progress_started_at < self.STUCK_CHECK_INTERVAL:
            return

        assert self._progress_position is not None
        displacement = pygame.Vector2(position).distance_to(self._progress_position)
        distance_progress = self._progress_distance - distance
        if (
            displacement < self.STUCK_PROGRESS_DISTANCE
            and distance_progress < self.STUCK_PROGRESS_DISTANCE
        ):
            self._recover_from_stuck(now)

        self._progress_target = target
        self._progress_position = position
        self._progress_distance = distance
        self._progress_started_at = now

    def _reset_progress(
        self,
        now: float,
        target: Position | None,
    ) -> None:
        self._progress_target = target
        self._progress_position = self.rect.center
        self._progress_distance = (
            pygame.Vector2(target).distance_to(self.rect.center)
            if target is not None
            else 0.0
        )
        self._progress_started_at = now

    def _recover_from_stuck(self, now: float) -> None:
        self._stuck_recoveries += 1
        current_position = self.rect.center
        if self.path:
            failed_node = self.pathfinder.nearest_node(self.path[0])
            if failed_node is not None and failed_node not in self._failed_waypoint_nodes:
                self._failed_waypoint_nodes.append(failed_node)
                self._failed_waypoint_nodes = self._failed_waypoint_nodes[
                    -self.FAILED_WAYPOINT_LIMIT :
                ]

        target_node = (
            self.pathfinder.nearest_node(self.target_position)
            if self.target_position is not None
            else None
        )
        if target_node is None or self.target_position is None:
            self.path.clear()
            return

        planned = self._plan_path(current_position, target_node, now)
        if not planned:
            return
        if self.path:
            return

        alternatives = self.pathfinder.nearby_waypoints(current_position)
        alternatives.sort(
            key=lambda point: pygame.Vector2(point).distance_to(self.target_position)
        )
        for waypoint in alternatives:
            waypoint_node = self.pathfinder.nearest_node(waypoint)
            if waypoint_node is None or waypoint_node in self._failed_waypoint_nodes:
                continue
            if not self.pathfinder.line_clear(current_position, waypoint):
                continue
            if waypoint_node == target_node:
                continue
            self.path = [waypoint]
            self._planned_target_position = self.target_position
            self._path_target_node = target_node
            self._path_map_revision = self.pathfinder.revision
            self._path_is_fallback = True
            self._failed_waypoint_nodes.append(waypoint_node)
            self._failed_waypoint_nodes = self._failed_waypoint_nodes[
                -self.FAILED_WAYPOINT_LIMIT :
            ]
            return

    def _plan_path(
        self,
        start_position: Position,
        target_node: Node,
        now: float,
    ) -> bool:
        if self._path_plans_this_update >= 1:
            return False
        if (
            self._last_pathfinding_time is not None
            and now - self._last_pathfinding_time < PATHFINDING_RECALC_INTERVAL
        ):
            return False

        self._path_plans_this_update += 1
        self._last_pathfinding_time = now
        avoid = set(self._failed_waypoint_nodes)
        self.path = self.pathfinder.find_path(
            start_position,
            self.target_position or start_position,
            blocked_nodes=avoid,
        )
        self._path_target_node = target_node
        self._planned_target_position = self.target_position
        self._path_map_revision = self.pathfinder.revision
        self._path_is_fallback = False
        self._route_recalculations += 1
        return True

    def draw(self, surface: pygame.Surface) -> None:
        center = pygame.Vector2(self.rect.center)
        direction = self.facing if self.facing.length_squared() else pygame.Vector2(1, 0)
        side = pygame.Vector2(-direction.y, direction.x)

        def point(forward_distance: float, side_distance: float) -> tuple[int, int]:
            position = center + direction * forward_distance + side * side_distance
            return round(position.x), round(position.y)

        chasing = self.state is MonsterState.CHASE
        stalking = self.state in (
            MonsterState.SEARCH,
            MonsterState.INVESTIGATE,
            MonsterState.ADAPT,
        )
        cadence = 12.0 if chasing else 7.0 if stalking else 9.0
        gait = self._visual_animation_time * cadence
        stride = math.sin(gait)
        leg_swing = stride * (7 if chasing else 4)
        arm_swing = math.sin(gait + math.pi / 2) * (5 if chasing else 2)
        reach = 7 if chasing else 2 if stalking else 0

        pygame.draw.ellipse(surface, (5, 11, 22), self.rect.inflate(20, 13))

        for side_sign in (-1, 1):
            hip = point(-7, side_sign * 3)
            knee = point(-14 + leg_swing * side_sign, side_sign * 5)
            boot = point(-22 + leg_swing * side_sign, side_sign * 6)
            pygame.draw.line(surface, (13, 25, 42), hip, boot, 7)
            pygame.draw.line(surface, (35, 54, 75), hip, knee, 4)
            pygame.draw.line(surface, (70, 93, 118), knee, boot, 3)
            pygame.draw.line(surface, (9, 17, 29), boot, point(-24, side_sign * 9), 4)

        for side_sign in (-1, 1):
            shoulder = point(5, side_sign * 6)
            elbow = point(2 + arm_swing * side_sign, side_sign * 11)
            hand = point(-1 + reach * 0.35, side_sign * 16)
            pygame.draw.line(surface, (16, 33, 54), shoulder, hand, 7)
            pygame.draw.line(surface, POLICE_UNIFORM_COLOR, shoulder, elbow, 5)
            pygame.draw.line(surface, POLICE_HIGHLIGHT_COLOR, elbow, hand, 3)
            pygame.draw.circle(surface, (215, 224, 232), hand, 3)

        torso = [
            point(8, -6),
            point(5, -8),
            point(-5, -8),
            point(-10, -5),
            point(-11, 0),
            point(-10, 5),
            point(-5, 8),
            point(5, 8),
            point(8, 6),
        ]
        pygame.draw.polygon(surface, (14, 28, 47), torso)
        pygame.draw.polygon(surface, POLICE_UNIFORM_COLOR, torso)
        pygame.draw.polygon(surface, POLICE_HIGHLIGHT_COLOR, torso, 1)
        pygame.draw.line(surface, (162, 190, 215), point(5, 0), point(-7, 0), 1)
        pygame.draw.line(surface, (16, 35, 58), point(-7, -6), point(-7, 6), 2)
        pygame.draw.circle(surface, (223, 229, 233), point(2, -4), 2)
        pygame.draw.circle(surface, (192, 159, 78), point(2, 4), 2)
        pygame.draw.line(surface, (10, 20, 34), point(-7, -7), point(-7, 7), 2)

        head_center = point(16, 0)
        head = pygame.Rect(0, 0, 15, 17)
        head.center = head_center
        pygame.draw.ellipse(surface, (8, 18, 31), head.inflate(4, 4))
        pygame.draw.ellipse(surface, (207, 216, 223), head)
        pygame.draw.line(surface, (118, 142, 164), point(16, -3), point(16, 3), 2)

        cap = [
            point(23, 0),
            point(20, -8),
            point(13, -7),
            point(10, -3),
            point(13, 5),
            point(20, 7),
        ]
        pygame.draw.polygon(surface, (18, 43, 73), cap)
        pygame.draw.polygon(surface, POLICE_HIGHLIGHT_COLOR, cap, 1)
        pygame.draw.line(surface, (205, 217, 229), point(15, 0), point(22, 0), 2)

        blink = round(pygame.time.get_ticks() / 160) % 2 == 0
        red_light = (230, 64, 77) if blink else (113, 44, 57)
        blue_light = (71, 160, 238) if not blink else (43, 81, 127)
        if chasing:
            red_light = (246, 78, 88) if blink else (134, 47, 61)
            blue_light = (83, 181, 255) if not blink else (48, 91, 143)
        pygame.draw.circle(surface, red_light, point(4, -7), 2)
        pygame.draw.circle(surface, blue_light, point(4, 7), 2)

    def draw_debug(self, surface: pygame.Surface) -> None:
        overlay = self._debug_overlay
        overlay.fill((0, 0, 0, 0))
        center = self.rect.center
        pygame.draw.circle(
            overlay,
            (72, 140, 191, 24),
            center,
            round(self.perception.vision_radius),
        )
        pygame.draw.circle(
            overlay,
            (111, 178, 222, 130),
            center,
            round(self.perception.vision_radius),
            1,
        )
        half_fov = self.perception.field_of_view_degrees / 2
        for angle in (-half_fov, half_fov):
            ray = self.facing.rotate(angle)
            endpoint = pygame.Vector2(center) + ray * self.perception.vision_radius
            pygame.draw.line(overlay, (146, 202, 238, 150), center, endpoint, 1)

        if self.path:
            points = [center, *self.path]
            pygame.draw.lines(overlay, (111, 196, 241, 210), False, points, 2)
        if self.target_position is not None:
            pygame.draw.circle(overlay, (237, 86, 101, 220), self.target_position, 6, 2)
        if self.memory.last_known_player_position is not None:
            pygame.draw.circle(
                overlay,
                (246, 204, 91, 220),
                self.memory.last_known_player_position,
                7,
                2,
            )
        for position in self.memory.previous_search_locations[-8:]:
            pygame.draw.circle(overlay, (130, 176, 211, 180), position, 4, 1)
        surface.blit(overlay, (0, 0))

    def _move_toward(
        self,
        frame_time: float,
        target: pygame.Vector2,
    ) -> None:
        offset = target - pygame.Vector2(self.rect.center)
        if offset.length_squared() == 0:
            return

        self.facing = offset.normalize()
        frame_distance = self.speed * frame_time
        if offset.length() <= frame_distance:
            dx = round(offset.x)
            dy = round(offset.y)
            self._movement_remainder.update(0, 0)
        else:
            self._movement_remainder += self.facing * frame_distance
            dx = int(self._movement_remainder.x)
            dy = int(self._movement_remainder.y)
            self._movement_remainder.x -= dx
            self._movement_remainder.y -= dy

        previous_position = pygame.Vector2(self.rect.center)
        movement_walls = (
            [*self.world.walls, *self._avoidance_rects]
            if self._avoidance_rects
            else self.world.walls
        )
        blocked_x, blocked_y = move_rect(self.rect, dx, dy, movement_walls)
        if pygame.Vector2(self.rect.center).distance_squared_to(previous_position) > 0:
            self._visual_animation_time += frame_time
        if blocked_x:
            self._movement_remainder.x = 0
        if blocked_y:
            self._movement_remainder.y = 0
