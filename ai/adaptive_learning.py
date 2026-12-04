"""Persistent, explainable feedback learning for player hiding locations."""

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import tempfile

from ai.perception import Position


logger = logging.getLogger(__name__)

LEARNING_DATA_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "monster_learning.json"
)
HIDING_AREA_SIZE = 80
MIN_ADAPTIVE_SEARCH_SCORE = 2.0
HIDING_EVENT_COOLDOWN = 1.0
FAILED_SEARCH_PENALTY = 0.5


@dataclass(frozen=True)
class HidingArea:
    """Aggregated observations for one coarse facility area."""

    position: Position
    observations: int
    unsuccessful_searches: int

    @property
    def score(self) -> float:
        return max(
            0.0,
            self.observations - FAILED_SEARCH_PENALTY * self.unsuccessful_searches,
        )

    @property
    def label(self) -> str:
        x, y = self.position
        if x <= 240:
            return "western corridor"
        if x >= 520:
            return "eastern corridor"
        if y >= 400:
            return "southern corridor"
        if y <= 220:
            return "northern corridor"
        return "central corridor"


class AdaptiveLearning:
    """Counts unique hiding encounters and adjusts scores after failed searches.

    Each new hiding encounter adds 1 point to its 80-pixel area. Completing a
    search there without finding the player subtracts 0.5 points, down to zero.
    Areas scoring at least 2 points are considered before ordinary search points.
    """

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else LEARNING_DATA_PATH
        self._areas: dict[Position, tuple[int, int]] = {}
        self._recent_encounters: list[int] = []
        self._last_hiding_time: float | None = None
        self.latest_decision = "No adaptive decisions yet."
        self._load()

    @property
    def location_count(self) -> int:
        return len(self._areas)

    @property
    def highest_priority_location(self) -> HidingArea | None:
        areas = self.ranked_locations()
        return areas[0] if areas else None

    def ranked_locations(
        self,
        *,
        minimum_score: float = 0.0,
    ) -> list[HidingArea]:
        areas = [
            HidingArea(position, observations, failures)
            for position, (observations, failures) in self._areas.items()
            if max(
                0.0,
                observations - FAILED_SEARCH_PENALTY * failures,
            )
            >= minimum_score
        ]
        return sorted(
            areas,
            key=lambda area: (
                -area.score,
                -area.observations,
                area.position[1],
                area.position[0],
            ),
        )

    def area_for(self, position: Position) -> HidingArea | None:
        counts = self._areas.get(self._area_key(position))
        if counts is None:
            return None
        return HidingArea(self._area_key(position), *counts)

    def record_hiding_location(
        self,
        position: Position,
        encounter_id: int,
        observed_at: float,
    ) -> HidingArea | None:
        """Record one sight-loss event, ignoring duplicate or rapid repeats."""
        if encounter_id in self._recent_encounters:
            return None
        self._recent_encounters.append(encounter_id)
        self._recent_encounters = self._recent_encounters[-64:]
        if (
            self._last_hiding_time is not None
            and observed_at - self._last_hiding_time < HIDING_EVENT_COOLDOWN
        ):
            return None

        self._last_hiding_time = observed_at
        key = self._area_key(position)
        observations, failures = self._areas.get(key, (0, 0))
        self._areas[key] = (observations + 1, failures)
        self._save()
        return HidingArea(key, observations + 1, failures)

    def record_unsuccessful_search(
        self,
        position: Position,
    ) -> HidingArea | None:
        """Lower the priority of a learned area after a completed failed search."""
        key = self._area_key(position)
        counts = self._areas.get(key)
        if counts is None:
            return None
        observations, failures = counts
        self._areas[key] = (observations, failures + 1)
        self._save()
        return HidingArea(key, observations, failures + 1)

    def reset(self) -> None:
        """Forget learned areas and remove the persisted learning file."""
        self._areas.clear()
        self._recent_encounters.clear()
        self._last_hiding_time = None
        self.latest_decision = "Learned hiding data was reset."
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        except OSError as error:
            logger.warning("Could not remove monster learning data %s: %s", self.path, error)

    def _load(self) -> None:
        try:
            raw_data = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        except OSError as error:
            logger.warning("Could not read monster learning data %s: %s", self.path, error)
            return
        if not raw_data.strip():
            return

        try:
            data = json.loads(raw_data)
        except json.JSONDecodeError as error:
            logger.warning("Ignoring corrupted monster learning data %s: %s", self.path, error)
            return
        if (
            not isinstance(data, dict)
            or data.get("version") != 1
            or not isinstance(data.get("locations"), list)
        ):
            logger.warning("Ignoring unsupported monster learning data in %s", self.path)
            return

        for item in data["locations"]:
            if not isinstance(item, dict):
                continue
            x = item.get("x")
            y = item.get("y")
            observations = item.get("observations")
            failures = item.get("unsuccessful_searches")
            if (
                type(x) is not int
                or type(y) is not int
                or type(observations) is not int
                or type(failures) is not int
                or observations < 0
                or failures < 0
            ):
                continue
            self._areas[(x, y)] = (observations, failures)

    def _save(self) -> None:
        temporary_path: Path | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=".monster-learning-",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                json.dump(
                    {
                        "version": 1,
                        "locations": [
                            {
                                "x": position[0],
                                "y": position[1],
                                "observations": counts[0],
                                "unsuccessful_searches": counts[1],
                            }
                            for position, counts in sorted(self._areas.items())
                        ],
                    },
                    temporary_file,
                    indent=2,
                    sort_keys=True,
                )
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_path, self.path)
        except OSError as error:
            logger.warning("Could not save monster learning data %s: %s", self.path, error)
        finally:
            if temporary_path is not None and temporary_path.exists():
                try:
                    temporary_path.unlink()
                except OSError as error:
                    logger.warning(
                        "Could not remove temporary learning file %s: %s",
                        temporary_path,
                        error,
                    )

    @staticmethod
    def _area_key(position: Position) -> Position:
        return (
            position[0] // HIDING_AREA_SIZE * HIDING_AREA_SIZE
            + HIDING_AREA_SIZE // 2,
            position[1] // HIDING_AREA_SIZE * HIDING_AREA_SIZE
            + HIDING_AREA_SIZE // 2,
        )
