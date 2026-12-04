"""Optional, cached pygame audio for the thief-versus-police game."""

from array import array
import logging
import math
from pathlib import Path

import pygame

from ai.decision_engine import MonsterState


logger = logging.getLogger(__name__)

SOUND_DIRECTORY = Path(__file__).resolve().parents[1] / "assets" / "sounds"
MUSIC_FILE = "warehouse_ambience.wav"
SOUND_FILES = {
    "siren": "distant_siren.wav",
    "key": "key_pickup.wav",
    "detection": "police_alert.wav",
    "victory": "escape_success.wav",
    "game_over": "caught.wav",
}

MUSIC_VOLUME = 0.16
SIREN_VOLUME = 0.10
EFFECT_VOLUME = 0.58


class GameAudio:
    """Loads each clip once, tolerates unavailable audio, and gates duplicate SFX."""

    def __init__(self, sound_directory: Path | str = SOUND_DIRECTORY) -> None:
        self.sound_directory = Path(sound_directory)
        self.available = False
        self.muted = False
        self.sounds: dict[str, pygame.mixer.Sound] = {}
        self._effect_channels: dict[str, pygame.mixer.Channel] = {}
        self._siren_channel: pygame.mixer.Channel | None = None
        self._siren_active = False
        self._background_music_started = False
        self._last_monster_state: str | None = None
        self._initialize()

    @property
    def background_music_started(self) -> bool:
        return self._background_music_started

    @property
    def loaded_effects(self) -> frozenset[str]:
        return frozenset(self.sounds)

    @property
    def siren_active(self) -> bool:
        return self._siren_active

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        self._apply_volume()
        if not self.muted and self._last_monster_state == MonsterState.CHASE.value:
            self._start_siren()
        return self.muted

    def play_effect(self, name: str) -> bool:
        if not self.available or self.muted:
            return False
        sound = self.sounds.get(name)
        channel = self._effect_channels.get(name)
        if sound is None or channel is None or channel.get_busy():
            return False
        channel.play(sound)
        return True

    def update_monster_state(self, state: MonsterState) -> None:
        state_name = state.value
        if state_name == self._last_monster_state:
            return

        was_chasing = self._last_monster_state == MonsterState.CHASE.value
        self._last_monster_state = state_name
        if state is MonsterState.CHASE:
            self.play_effect("detection")
            self._start_siren()
        elif was_chasing:
            self._stop_siren()

    def end_pursuit(self) -> None:
        """Stop the chase siren when a run ends, without stopping background music."""
        self._last_monster_state = None
        self._stop_siren()

    def _initialize(self) -> None:
        try:
            if pygame.mixer.get_init() is None:
                pygame.mixer.init(
                    frequency=22050,
                    size=-16,
                    channels=1,
                    buffer=512,
                )
            if pygame.mixer.get_init() is None:
                raise pygame.error("The mixer did not initialize.")
            pygame.mixer.set_num_channels(max(8, pygame.mixer.get_num_channels()))
            self._siren_channel = pygame.mixer.Channel(0)
            self._effect_channels = {
                name: pygame.mixer.Channel(index + 1)
                for index, name in enumerate(
                    ("key", "detection", "victory", "game_over", "coin")
                )
            }
        except pygame.error as error:
            logger.warning("Audio is unavailable; continuing silently: %s", error)
            return

        self.available = True
        for name, filename in SOUND_FILES.items():
            try:
                self.sounds[name] = pygame.mixer.Sound(
                    str(self.sound_directory / filename)
                )
            except (pygame.error, OSError) as error:
                logger.warning(
                    "Could not load optional sound %s: %s",
                    self.sound_directory / filename,
                    error,
                )
        try:
            self.sounds["coin"] = self._create_coin_chime()
        except pygame.error as error:
            logger.warning("Could not create the optional coin chime: %s", error)

        self._start_background_music()
        self._apply_volume()

    @staticmethod
    def _create_coin_chime() -> pygame.mixer.Sound:
        sample_rate = 22050
        duration = 0.24
        samples = array("h")
        for index in range(round(sample_rate * duration)):
            elapsed = index / sample_rate
            envelope = (1 - elapsed / duration) ** 2
            tone = (
                math.sin(math.tau * 880 * elapsed)
                + 0.55 * math.sin(math.tau * 1320 * elapsed)
            )
            samples.append(round(10500 * envelope * tone / 1.55))
        return pygame.mixer.Sound(buffer=samples.tobytes())

    def _start_background_music(self) -> None:
        music_path = self.sound_directory / MUSIC_FILE
        try:
            pygame.mixer.music.load(str(music_path))
            pygame.mixer.music.set_volume(MUSIC_VOLUME)
            pygame.mixer.music.play(-1)
        except (pygame.error, OSError) as error:
            logger.warning(
                "Could not load optional background audio %s: %s",
                music_path,
                error,
            )
            return
        self._background_music_started = True

    def _start_siren(self) -> None:
        if (
            not self.available
            or self.muted
            or self._siren_active
            or self._siren_channel is None
        ):
            return
        siren = self.sounds.get("siren")
        if siren is None:
            return
        self._siren_channel.set_volume(SIREN_VOLUME)
        self._siren_channel.play(siren, loops=-1)
        self._siren_active = True

    def _stop_siren(self) -> None:
        if self._siren_channel is not None:
            self._siren_channel.stop()
        self._siren_active = False

    def _apply_volume(self) -> None:
        if not self.available:
            return
        music_volume = 0.0 if self.muted else MUSIC_VOLUME
        effect_volume = 0.0 if self.muted else EFFECT_VOLUME
        siren_volume = 0.0 if self.muted else SIREN_VOLUME
        try:
            pygame.mixer.music.set_volume(music_volume)
            for channel in self._effect_channels.values():
                channel.set_volume(effect_volume)
            if self._siren_channel is not None:
                self._siren_channel.set_volume(siren_volume)
        except pygame.error as error:
            logger.warning("Could not update audio volume: %s", error)
