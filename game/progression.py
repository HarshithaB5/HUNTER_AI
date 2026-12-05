"""Persistent player progression and one-time level completion rewards."""

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import tempfile


logger = logging.getLogger(__name__)
PROGRESSION_DATA_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "player_progress.json"
)


@dataclass(frozen=True)
class LevelReward:
    """Transparent coin and star results for one completed facility."""

    coins_earned: int
    stars_earned: int
    best_stars: int
    attempts: int
    is_first_completion: bool
    bonus_objectives: int
    objective_bonus: int
    key_bonus: int
    time_bonus: int
    stealth_bonus: int
    star_bonus: int
    alarm_bonus: int
    completion_time: float
    detections: int
    alarms_triggered: int


class PlayerProgression:
    """Persists progression, attempt counts, and per-level completion summaries."""

    VERSION = 1
    BASE_LEVEL_COINS = 20
    COINS_PER_STAR = 12
    COINS_PER_KEY = 5
    NO_ALARM_BONUS = 10

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else PROGRESSION_DATA_PATH
        self.unlocked_level = 1
        self.current_level = 1
        self.highest_completed_level = 0
        self.first_completion_rewarded_through = 0
        self.total_coins = 0
        self.total_stars = 0
        self.best_stars_per_level: dict[int, int] = {}
        self.attempts_per_level: dict[int, int] = {}
        self.level_completion_history: dict[int, dict[str, int]] = {}
        self.unlocked_districts = {"Training Warehouse"}
        self.tutorial_completed = False
        self.story_watched = False
        self._load()

    @property
    def completed_levels(self) -> range:
        """Return the contiguous completed history without storing every level."""
        return range(1, self.highest_completed_level + 1)

    def complete_level(
        self,
        level_number: int,
        completion_time: float,
        detections: int,
        keys_collected: int,
        alarms_triggered: int = 0,
        bonus_objectives: int = 0,
    ) -> LevelReward | None:
        """Record one completion; award coins only for the first completion."""
        if (
            level_number < 1 or completion_time < 0
            or detections < 0
            or alarms_triggered < 0
            or bonus_objectives < 0
            or not 0 <= keys_collected <= 3
        ):
            raise ValueError("Completion statistics must be non-negative and valid.")

        if level_number > self.unlocked_level:
            raise ValueError("Only an unlocked level can be completed.")
        if (
            level_number < self.unlocked_level
            and level_number > self.highest_completed_level
        ):
            raise ValueError("Levels must be completed in sequence.")

        attempts = self.attempts_per_level.get(level_number, 0)
        if attempts == 0:
            attempts = self.start_level_attempt(level_number)
        history = self.level_completion_history.get(level_number, {})
        if attempts <= history.get("last_attempt", 0):
            return None

        is_first_completion = level_number == self.unlocked_level
        stars_earned = self.calculate_stars(attempts)
        best_stars = max(
            self.best_stars_per_level.get(level_number, 0),
            stars_earned,
        )
        key_bonus = (
            keys_collected * self.COINS_PER_KEY
            if is_first_completion
            else 0
        )
        time_bonus = (
            (10 if completion_time <= 90 else 5 if completion_time <= 180 else 0)
            if is_first_completion
            else 0
        )
        stealth_bonus = 10 if is_first_completion and detections == 0 else 0
        alarm_bonus = (
            self.NO_ALARM_BONUS
            if is_first_completion and alarms_triggered == 0
            else 0
        )
        star_bonus = (
            stars_earned * self.COINS_PER_STAR
            if is_first_completion
            else 0
        )
        objective_bonus = bonus_objectives * 5 if is_first_completion else 0
        coins_earned = (
            self.BASE_LEVEL_COINS + key_bonus + time_bonus + stealth_bonus
            + star_bonus + alarm_bonus + objective_bonus
            if is_first_completion
            else 0
        )

        reward = LevelReward(
            coins_earned=coins_earned,
            stars_earned=stars_earned,
            best_stars=best_stars,
            attempts=attempts,
            is_first_completion=is_first_completion,
            bonus_objectives=bonus_objectives,
            objective_bonus=objective_bonus,
            key_bonus=key_bonus,
            time_bonus=time_bonus,
            stealth_bonus=stealth_bonus,
            star_bonus=star_bonus,
            alarm_bonus=alarm_bonus,
            completion_time=completion_time,
            detections=detections,
            alarms_triggered=alarms_triggered,
        )
        completion_count = history.get("completion_count", 0) + 1
        self.level_completion_history[level_number] = {
            "completion_count": completion_count,
            "last_attempt": attempts,
            "last_stars": stars_earned,
            "best_stars": best_stars,
            "last_bonus_objectives": bonus_objectives,
            "first_completion_coins": history.get(
                "first_completion_coins",
                coins_earned,
            ),
        }
        self.best_stars_per_level[level_number] = best_stars
        if is_first_completion:
            self.highest_completed_level = level_number
            self.unlocked_level = level_number + 1
            self.first_completion_rewarded_through = level_number
            self.total_coins += coins_earned
            self.total_stars += stars_earned
        self.current_level = min(level_number + 1, self.unlocked_level)
        self._save()
        return reward

    def start_level_attempt(self, level_number: int) -> int:
        """Persist a new attempt as soon as the player begins an unlocked level."""
        if not 1 <= level_number <= self.unlocked_level:
            raise ValueError("Attempts can only start on an unlocked level.")
        attempts = self.attempts_per_level.get(level_number, 0) + 1
        self.attempts_per_level[level_number] = attempts
        self.current_level = level_number
        self._save()
        return attempts

    def set_current_level(self, level_number: int) -> None:
        if not 1 <= level_number <= self.unlocked_level:
            raise ValueError("Current level must be unlocked.")
        if self.current_level == level_number:
            return
        self.current_level = level_number
        self._save()

    def reset_for_testing(self) -> None:
        """Restore all player progression for an explicit, one-time test reset."""
        self.unlocked_level = 1
        self.current_level = 1
        self.highest_completed_level = 0
        self.first_completion_rewarded_through = 0
        self.total_coins = 0
        self.total_stars = 0
        self.best_stars_per_level.clear()
        self.attempts_per_level.clear()
        self.level_completion_history.clear()
        self.unlocked_districts = {"Training Warehouse"}
        self.tutorial_completed = False
        self.story_watched = False
        self._save()

    def unlock_district(self, district_name: str) -> None:
        normalized_name = district_name.strip()
        if not normalized_name:
            raise ValueError("District name must not be empty.")
        if normalized_name in self.unlocked_districts:
            return
        self.unlocked_districts.add(normalized_name)
        self._save()

    @staticmethod
    def calculate_stars(attempts: int) -> int:
        """Rate a level from its successful attempt count, from one to five stars."""
        if attempts < 1:
            raise ValueError("At least one attempt is required to award stars.")
        return max(1, 6 - attempts)

    def mark_tutorial_completed(self) -> None:
        if self.tutorial_completed:
            return
        self.tutorial_completed = True
        self._save()

    def mark_story_watched(self) -> None:
        if self.story_watched:
            return
        self.story_watched = True
        self._save()

    def _load(self) -> None:
        try:
            raw_data = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        except OSError as error:
            logger.warning("Could not read player progression %s: %s", self.path, error)
            return
        if not raw_data.strip():
            return

        try:
            data = json.loads(raw_data)
        except json.JSONDecodeError as error:
            logger.warning("Ignoring corrupted player progression %s: %s", self.path, error)
            return
        if not isinstance(data, dict) or data.get("version") != self.VERSION:
            logger.warning("Ignoring unsupported player progression in %s", self.path)
            return

        unlocked = data.get("unlocked_level")
        current = data.get("current_level", unlocked)
        completed = data.get("highest_completed_level")
        first_rewarded = data.get(
            "first_completion_rewarded_through",
            completed,
        )
        coins = data.get("total_coins")
        stars = data.get("total_stars")
        tutorial_completed = data.get("tutorial_completed")
        story_watched = data.get("story_watched", False)
        districts_data = data.get("unlocked_districts", ["Training Warehouse"])
        if (
            not isinstance(districts_data, list)
            or any(
                not isinstance(name, str) or not name.strip()
                for name in districts_data
            )
        ):
            logger.warning("Ignoring invalid unlocked districts in %s", self.path)
            return
        best_stars_data = data.get("best_stars_per_level", {})
        if not isinstance(best_stars_data, dict):
            logger.warning("Ignoring invalid best-star data in %s", self.path)
            return
        best_stars: dict[int, int] = {}
        for level_text, rating in best_stars_data.items():
            if (
                not isinstance(level_text, str)
                or not level_text.isdecimal()
                or type(rating) is not int
                or not 1 <= rating <= 5
            ):
                logger.warning("Ignoring invalid best-star data in %s", self.path)
                return
            best_stars[int(level_text)] = rating
        attempts_data = data.get("attempts_per_level", {})
        if not isinstance(attempts_data, dict):
            logger.warning("Ignoring invalid attempt data in %s", self.path)
            return
        attempts_per_level: dict[int, int] = {}
        for level_text, attempts in attempts_data.items():
            if (
                not isinstance(level_text, str)
                or not level_text.isdecimal()
                or int(level_text) < 1
                or type(attempts) is not int
                or attempts < 1
            ):
                logger.warning("Ignoring invalid attempt data in %s", self.path)
                return
            attempts_per_level[int(level_text)] = attempts

        history_data = data.get("level_completion_history", {})
        if not isinstance(history_data, dict):
            logger.warning("Ignoring invalid completion history in %s", self.path)
            return
        completion_history: dict[int, dict[str, int]] = {}
        history_fields = {
            "completion_count",
            "last_attempt",
            "last_stars",
            "best_stars",
            "last_bonus_objectives",
            "first_completion_coins",
        }
        previous_history_fields = history_fields - {"last_bonus_objectives"}
        for level_text, record in history_data.items():
            if (
                isinstance(record, dict)
                and set(record) == previous_history_fields
            ):
                record = {**record, "last_bonus_objectives": 0}
            if (
                not isinstance(level_text, str)
                or not level_text.isdecimal()
                or int(level_text) < 1
                or not isinstance(record, dict)
                or set(record) != history_fields
                or any(type(value) is not int for value in record.values())
                or record["completion_count"] < 1
                or record["last_attempt"] < 1
                or not 1 <= record["last_stars"] <= 5
                or not 1 <= record["best_stars"] <= 5
                or record["last_bonus_objectives"] < 0
                or record["first_completion_coins"] < 0
                or record["last_attempt"]
                > attempts_per_level.get(int(level_text), 0)
            ):
                logger.warning("Ignoring invalid completion history in %s", self.path)
                return
            completion_history[int(level_text)] = record
        if (
            type(unlocked) is not int
            or type(current) is not int
            or type(completed) is not int
            or type(first_rewarded) is not int
            or type(coins) is not int
            or type(stars) is not int
            or type(tutorial_completed) is not bool
            or type(story_watched) is not bool
            or unlocked < 1
            or not 1 <= current <= unlocked
            or completed < 0
            or first_rewarded != completed
            or coins < 0
            or stars < 0
            or unlocked != completed + 1
            or any(level > unlocked for level in attempts_per_level)
            or any(level > completed for level in completion_history)
        ):
            logger.warning("Ignoring invalid player progression in %s", self.path)
            return

        self.unlocked_level = unlocked
        self.current_level = current
        self.highest_completed_level = completed
        self.first_completion_rewarded_through = first_rewarded
        self.total_coins = coins
        self.total_stars = stars
        self.best_stars_per_level = best_stars
        self.attempts_per_level = attempts_per_level
        self.level_completion_history = completion_history
        self.unlocked_districts = set(districts_data)
        self.tutorial_completed = tutorial_completed
        self.story_watched = story_watched

    def _save(self) -> None:
        temporary_path: Path | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=".player-progression-",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                json.dump(
                    {
                        "version": self.VERSION,
                        "unlocked_level": self.unlocked_level,
                        "current_level": self.current_level,
                        "highest_completed_level": self.highest_completed_level,
                        "first_completion_rewarded_through": (
                            self.first_completion_rewarded_through
                        ),
                        "total_coins": self.total_coins,
                        "total_stars": self.total_stars,
                        "best_stars_per_level": {
                            str(level): rating
                            for level, rating in sorted(
                                self.best_stars_per_level.items()
                            )
                        },
                        "attempts_per_level": {
                            str(level): attempts
                            for level, attempts in sorted(
                                self.attempts_per_level.items()
                            )
                        },
                        "level_completion_history": {
                            str(level): record
                            for level, record in sorted(
                                self.level_completion_history.items()
                            )
                        },
                        "tutorial_completed": self.tutorial_completed,
                        "story_watched": self.story_watched,
                        "unlocked_districts": sorted(self.unlocked_districts),
                    },
                    temporary_file,
                    indent=2,
                    sort_keys=True,
                )
                temporary_file.flush()
                os.fsync(temporary_file.fileno())
            os.replace(temporary_path, self.path)
        except OSError as error:
            logger.warning("Could not save player progression %s: %s", self.path, error)
        finally:
            if temporary_path is not None and temporary_path.exists():
                try:
                    temporary_path.unlink()
                except OSError as error:
                    logger.warning(
                        "Could not remove temporary progression file %s: %s",
                        temporary_path,
                        error,
                    )
