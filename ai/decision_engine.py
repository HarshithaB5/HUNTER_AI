"""Finite-state decisions for patrol, investigation, chase, search, and adaptation."""

from dataclasses import dataclass
from enum import Enum
from itertools import count
import math

from ai.adaptive_learning import (
    HIDING_AREA_SIZE,
    MIN_ADAPTIVE_SEARCH_SCORE,
    AdaptiveLearning,
    HidingArea,
)
from ai.memory import MonsterMemory
from ai.perception import Position
from config import MONSTER_SEARCH_TIMEOUT


class MonsterState(str, Enum):
    PATROL = "PATROL"
    INVESTIGATE = "INVESTIGATE"
    CHASE = "CHASE"
    SEARCH = "SEARCH"
    ADAPT = "ADAPT"


@dataclass(frozen=True)
class MonsterDecision:
    state: MonsterState
    target: Position | None


class DecisionEngine:
    """Selects state targets, including a learned counter-sweep after repeat hiding."""

    _encounter_ids = count(1)
    SEARCH_OFFSETS = ((0, 0), (48, 0), (0, 48), (-48, 0), (0, -48))
    ADAPT_SWEEP_OFFSETS = (
        (0, HIDING_AREA_SIZE),
        (-HIDING_AREA_SIZE, 0),
        (0, -HIDING_AREA_SIZE),
        (HIDING_AREA_SIZE, 0),
    )

    def __init__(
        self,
        patrol_points: tuple[Position, ...],
        memory: MonsterMemory | None = None,
        *,
        learning: AdaptiveLearning | None = None,
        search_timeout: float = MONSTER_SEARCH_TIMEOUT,
        arrival_distance: float = 18.0,
    ) -> None:
        if not patrol_points:
            raise ValueError("At least one patrol point is required.")
        if search_timeout <= 0 or arrival_distance <= 0:
            raise ValueError("Search timeout and arrival distance must be positive.")

        self.patrol_points = patrol_points
        self.memory = memory if memory is not None else MonsterMemory()
        self.learning = learning if learning is not None else AdaptiveLearning()
        self.search_timeout = search_timeout
        self.arrival_distance = arrival_distance
        self.state = MonsterState.PATROL
        self.patrol_index = 0
        self.decision_log = ["Patrolling between facility waypoints."]
        self._search_started_at: float | None = None
        self._search_locations: list[Position] = []
        self._search_index = 0
        self._ordinary_search_start_index = 0
        self._search_origin: Position | None = None
        self._adaptive_search_targets: set[Position] = set()
        self._confirmed_adaptive_targets: set[Position] = set()
        self._searched_adaptive_targets: list[Position] = []
        self._adaptive_anchor: Position | None = None
        self._adaptive_targets: list[Position] = []
        self._adaptive_target_index = 0
        self.adaptive_strategy = "No adaptive strategy selected."

    def update(
        self,
        monster_position: Position,
        player_position: Position,
        now: float,
        *,
        player_visible: bool,
        sound_location: Position | None,
    ) -> MonsterDecision:
        if player_visible:
            self.memory.remember_player(player_position, now)
            if self.state is MonsterState.ADAPT:
                self._record_adaptive(
                    "ADAPT ended because the player became visible; prioritizing CHASE."
                )
            if self.state is not MonsterState.CHASE:
                self._transition(MonsterState.CHASE, "Player detected through vision.")
            return MonsterDecision(self.state, player_position)

        if sound_location is not None:
            self.memory.remember_sound(sound_location)

        if self.state is MonsterState.PATROL:
            if sound_location is not None:
                self._transition(
                    MonsterState.INVESTIGATE,
                    "Investigating detected sound location.",
                )
                return MonsterDecision(self.state, self.memory.previous_sound_location)
            target = self.patrol_points[self.patrol_index]
            if self._distance(monster_position, target) <= self.arrival_distance:
                self.patrol_index = (self.patrol_index + 1) % len(self.patrol_points)
                target = self.patrol_points[self.patrol_index]
                self._record("Patrol point reached; moving to the next waypoint.")
            return MonsterDecision(self.state, target)

        if self.state is MonsterState.INVESTIGATE:
            target = self.memory.previous_sound_location
            if target is None:
                target = monster_position
            if self._distance(monster_position, target) <= self.arrival_distance:
                self._begin_search(now, target)
                self._transition(
                    MonsterState.SEARCH,
                    "Reached the sound location; searching nearby.",
                )
                return MonsterDecision(self.state, self._current_search_target())
            return MonsterDecision(self.state, target)

        if self.state is MonsterState.CHASE:
            last_known = self.memory.last_known_player_position or monster_position
            recorded_area = self.learning.record_hiding_location(
                last_known,
                next(self._encounter_ids),
                now,
            )
            hiding_area = recorded_area or self.learning.area_for(last_known)
            if hiding_area is not None:
                if hiding_area.observations > 1:
                    self._record_adaptive(
                        f"Player repeatedly hides in the {hiding_area.label}."
                    )
                else:
                    self._record_adaptive(
                        f"Recorded a hiding location in the {hiding_area.label}."
                    )
            self._begin_search(now, last_known)
            repeated_hiding = (
                hiding_area is not None and hiding_area.observations > 1
            )
            highest_priority = self.learning.highest_priority_location
            high_priority_memory = (
                highest_priority is not None
                and highest_priority.score >= MIN_ADAPTIVE_SEARCH_SCORE
            )
            if repeated_hiding or high_priority_memory:
                anchor = (
                    hiding_area
                    if repeated_hiding
                    else highest_priority
                )
                assert anchor is not None
                self._begin_adaptive_sweep(anchor)
                if repeated_hiding:
                    explanation = (
                        f"Repeated hiding identified in {anchor.label} "
                        f"({anchor.observations} observations, "
                        f"score {anchor.score:.1f}); entering ADAPT."
                    )
                else:
                    explanation = (
                        f"Learned hiding score {anchor.score:.1f} in "
                        f"{anchor.label} met the adaptation threshold; entering ADAPT."
                    )
                self._transition(MonsterState.ADAPT, explanation)
                target = self._current_adaptive_target()
                assert target is not None
                self._record_adaptive(
                    f"ADAPT selected {self.adaptive_strategy}; "
                    f"starting at flank {target}."
                )
                return MonsterDecision(self.state, target)

            self._transition(
                MonsterState.SEARCH,
                "Player lost from vision; moving toward the last known position.",
            )
            return MonsterDecision(self.state, self._current_search_target())

        if self.state is MonsterState.ADAPT:
            if sound_location is not None:
                self._record_adaptive(
                    "ADAPT ended after a new sound clue; switching to INVESTIGATE."
                )
                self._transition(
                    MonsterState.INVESTIGATE,
                    "Heard player movement during the adaptive sweep.",
                )
                return MonsterDecision(
                    self.state,
                    self.memory.previous_sound_location,
                )

            if (
                self._search_started_at is not None
                and now - self._search_started_at >= self.search_timeout
            ):
                self._update_failed_search_scores()
                self._record_adaptive(
                    "ADAPT ended when the search timer expired; returning to PATROL."
                )
                self._transition(
                    MonsterState.PATROL,
                    "ADAPT ended when the search timer expired; returning to PATROL.",
                )
                return MonsterDecision(
                    self.state,
                    self.patrol_points[self.patrol_index],
                )

            target = self._current_adaptive_target()
            if target is None:
                return self._finish_adaptive_sweep(
                    "Adaptive flank sweep completed."
                )
            if self._distance(monster_position, target) <= self.arrival_distance:
                return self._advance_adaptive_target(
                    target,
                    "Adaptive flank reached",
                    reached=True,
                )
            return MonsterDecision(self.state, target)

        if self.state is MonsterState.SEARCH:
            if sound_location is not None:
                self._transition(
                    MonsterState.INVESTIGATE,
                    "Heard player movement; investigating the sound.",
                )
                return MonsterDecision(self.state, self.memory.previous_sound_location)

            if (
                self._search_started_at is not None
                and now - self._search_started_at >= self.search_timeout
            ):
                self._update_failed_search_scores()
                self._transition(
                    MonsterState.PATROL,
                    "Returning to patrol after an unsuccessful search.",
                )
                return MonsterDecision(
                    self.state,
                    self.patrol_points[self.patrol_index],
                )

            target = self._current_search_target()
            if self._distance(monster_position, target) <= self.arrival_distance:
                if (
                    target in self._adaptive_search_targets
                    and target not in self._searched_adaptive_targets
                ):
                    self._searched_adaptive_targets.append(target)
                self._search_index = (self._search_index + 1) % len(self._search_locations)
                target = self._current_search_target()
                self.memory.remember_search_location(target)
                self._record("Checking another nearby search location.")
            return MonsterDecision(self.state, target)

        # Defensive fallback for an unknown state.
        return MonsterDecision(self.state, self.patrol_points[self.patrol_index])

    def skip_unreachable_target(
        self,
        now: float,
        monster_position: Position,
    ) -> MonsterDecision:
        """Advance to another state target after A* cannot produce a route."""
        if self.state is MonsterState.PATROL:
            self.patrol_index = (self.patrol_index + 1) % len(self.patrol_points)
            self._record("Unreachable patrol point skipped.")
            return MonsterDecision(
                self.state,
                self.patrol_points[self.patrol_index],
            )

        if self.state is MonsterState.INVESTIGATE:
            center = self.memory.previous_sound_location or monster_position
            self._begin_search(now, center)
            if len(self._search_locations) > 1:
                self._search_index = 1
            self._transition(
                MonsterState.SEARCH,
                "Sound location unreachable; searching nearby instead.",
            )
            return MonsterDecision(self.state, self._current_search_target())

        if self.state is MonsterState.SEARCH:
            if not self._search_locations:
                center = self.memory.last_known_player_position or monster_position
                self._begin_search(now, center)
            unreachable = self._current_search_target()
            self.memory.remember_search_location(unreachable)
            if self._search_index + 1 < len(self._search_locations):
                self._search_index += 1
                self._record("Unreachable search location skipped.")
                if unreachable in self._adaptive_search_targets:
                    self._record_adaptive(
                        "Selecting an alternative hiding location; "
                        "the learned area is unreachable."
                    )
                return MonsterDecision(self.state, self._current_search_target())

            self._transition(
                MonsterState.PATROL,
                "Search locations unreachable; returning to patrol.",
            )
            return MonsterDecision(
                self.state,
                self.patrol_points[self.patrol_index],
            )

        if self.state is MonsterState.ADAPT:
            target = self._current_adaptive_target()
            if target is None:
                return self._finish_adaptive_sweep(
                    "No adaptive flank targets remain."
                )
            return self._advance_adaptive_target(
                target,
                "A* could not reach adaptive flank",
            )

        if self.state is MonsterState.CHASE:
            return MonsterDecision(
                self.state,
                self.memory.last_known_player_position or monster_position,
            )

        return MonsterDecision(self.state, self.patrol_points[self.patrol_index])

    @property
    def recent_decisions(self) -> list[str]:
        return self.decision_log[-6:]

    def _begin_search(self, now: float, center: Position) -> None:
        self._search_started_at = now
        self._search_origin = center
        self._adaptive_anchor = None
        self._adaptive_targets.clear()
        self._adaptive_target_index = 0
        ordinary_locations = [
            (center[0] + offset_x, center[1] + offset_y)
            for offset_x, offset_y in self.SEARCH_OFFSETS
        ]
        learned_areas = self.learning.ranked_locations(
            minimum_score=MIN_ADAPTIVE_SEARCH_SCORE,
        )
        self._adaptive_search_targets = {
            area.position
            for area in learned_areas
        }
        learned_locations = [
            area.position
            for area in learned_areas
            if area.position != center
        ]
        self._search_locations = list(dict.fromkeys(
            (*learned_locations, *ordinary_locations)
        ))
        self._search_index = 0
        self._ordinary_search_start_index = len(learned_locations)
        self._confirmed_adaptive_targets.clear()
        self._searched_adaptive_targets.clear()
        self.memory.remember_search_location(center)

    def _begin_adaptive_sweep(self, anchor: HidingArea) -> None:
        position = anchor.position
        self._adaptive_anchor = position
        candidates = [
            (position[0] + offset_x, position[1] + offset_y)
            for offset_x, offset_y in self.ADAPT_SWEEP_OFFSETS
        ]
        unsearched = [
            candidate
            for candidate in candidates
            if candidate not in self.memory.previous_search_locations
        ]
        self._adaptive_targets = unsearched or candidates
        self._adaptive_target_index = 0
        self.adaptive_strategy = (
            f"Clockwise counter-sweep around {anchor.label} "
            f"(learned score {anchor.score:.1f})"
        )

    def _current_adaptive_target(self) -> Position | None:
        if self._adaptive_target_index >= len(self._adaptive_targets):
            return None
        return self._adaptive_targets[self._adaptive_target_index]

    def _advance_adaptive_target(
        self,
        target: Position,
        explanation: str,
        *,
        reached: bool = False,
    ) -> MonsterDecision:
        self.memory.remember_search_location(target)
        if (
            reached
            and self._adaptive_anchor is not None
            and self._adaptive_anchor not in self._searched_adaptive_targets
        ):
            self._searched_adaptive_targets.append(self._adaptive_anchor)
        self._adaptive_target_index += 1
        next_target = self._current_adaptive_target()
        if next_target is None:
            return self._finish_adaptive_sweep(
                f"{explanation}; no adaptive flank targets remain."
            )
        self._record_adaptive(
            f"ADAPT {explanation} at {target}; selecting next flank {next_target}."
        )
        return MonsterDecision(self.state, next_target)

    def _finish_adaptive_sweep(self, explanation: str) -> MonsterDecision:
        if not self._search_locations:
            self._record_adaptive(
                f"ADAPT ended: {explanation} No SEARCH route was initialized; returning to PATROL."
            )
            self._transition(
                MonsterState.PATROL,
                "No search locations remain after ADAPT; returning to PATROL.",
            )
            return MonsterDecision(
                self.state,
                self.patrol_points[self.patrol_index],
            )

        anchor = self._adaptive_anchor
        candidates = [
            index
            for index, target in enumerate(self._search_locations)
            if target != anchor
            and target not in self.memory.previous_search_locations
        ]
        if not candidates:
            candidates = [
                index
                for index, target in enumerate(self._search_locations)
                if target != anchor
            ]
        if candidates:
            self._search_index = candidates[0]
        else:
            self._search_index = min(
                self._ordinary_search_start_index,
                max(0, len(self._search_locations) - 1),
            )

        target = self._current_search_target()
        self._record_adaptive(
            f"ADAPT ended: {explanation} Resuming normal SEARCH at {target}."
        )
        self._transition(
            MonsterState.SEARCH,
            "Adaptive counter-sweep complete; returning to SEARCH.",
        )
        return MonsterDecision(self.state, target)

    def _current_search_target(self) -> Position:
        if not self._search_locations:
            return (
                self.memory.last_known_player_position
                or self.patrol_points[self.patrol_index]
            )
        return self._search_locations[self._search_index]

    def confirm_search_target(self, target: Position) -> None:
        """Log an adaptive preference only after movement accepts the route."""
        if (
            self.state is not MonsterState.SEARCH
            or target not in self._adaptive_search_targets
            or target in self._confirmed_adaptive_targets
        ):
            return
        area = self.learning.area_for(target)
        if area is None:
            return
        self._confirmed_adaptive_targets.add(target)
        self._record_adaptive(
            "Increasing search priority for frequently used hiding area: "
            f"{area.label} (score {area.score:.1f})."
        )

    def reset_adaptive_search(self) -> None:
        """Remove cached learned targets after the player resets learning data."""
        self._adaptive_search_targets.clear()
        self._confirmed_adaptive_targets.clear()
        self._searched_adaptive_targets.clear()
        self._adaptive_targets.clear()
        self._adaptive_anchor = None
        self._adaptive_target_index = 0
        if self.state is MonsterState.ADAPT and self._search_origin is not None:
            self._search_locations = [
                (self._search_origin[0] + offset_x, self._search_origin[1] + offset_y)
                for offset_x, offset_y in self.SEARCH_OFFSETS
            ]
            self._ordinary_search_start_index = 0
            self._search_index = 0
            self._transition(
                MonsterState.SEARCH,
                "ADAPT canceled because learned data was reset; resuming SEARCH.",
            )
        if self.state is MonsterState.SEARCH and self._search_origin is not None:
            self._search_locations = [
                (self._search_origin[0] + offset_x, self._search_origin[1] + offset_y)
                for offset_x, offset_y in self.SEARCH_OFFSETS
            ]
            self._search_index = 0

    def _update_failed_search_scores(self) -> None:
        for target in self._searched_adaptive_targets:
            area = self.learning.record_unsuccessful_search(target)
            if area is not None:
                self._record_adaptive(
                    "Search priority updated from previous encounters: "
                    f"{area.label} score {area.score:.1f}."
                )

    def _record_adaptive(self, message: str) -> None:
        self.learning.latest_decision = message
        self._record(message)

    def _transition(self, state: MonsterState, explanation: str) -> None:
        if self.state is state:
            return
        self.state = state
        self._record(explanation)

    def _record(self, explanation: str) -> None:
        self.decision_log.append(explanation)
        if len(self.decision_log) > 40:
            del self.decision_log[:-40]

    @staticmethod
    def _distance(first: Position, second: Position) -> float:
        return math.hypot(first[0] - second[0], first[1] - second[1])
