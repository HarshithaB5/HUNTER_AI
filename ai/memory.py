"""Persistent observations used by the monster's search behaviour."""

from dataclasses import dataclass, field

from ai.perception import Position


@dataclass
class MonsterMemory:
    """Stores sightings, sounds, and locations already searched."""

    last_known_player_position: Position | None = None
    last_detected_time: float | None = None
    previous_sound_location: Position | None = None
    previous_search_locations: list[Position] = field(default_factory=list)

    def remember_player(self, position: Position, detected_time: float) -> None:
        self.last_known_player_position = position
        self.last_detected_time = detected_time

    def remember_sound(self, position: Position) -> None:
        self.previous_sound_location = position

    def remember_search_location(self, position: Position) -> None:
        if position not in self.previous_search_locations:
            self.previous_search_locations.append(position)
        if len(self.previous_search_locations) > 40:
            del self.previous_search_locations[:-40]
