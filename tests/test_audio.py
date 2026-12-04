"""Audio loading, playback gating, and game-event integration tests."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["SDL_VIDEODRIVER"] = "dummy"

import pygame

from ai.decision_engine import MonsterState
from game.audio import SOUND_FILES, GameAudio
from game.world import World
from main import Game
from learning_test_case import IsolatedLearningTestCase


class NoKeys:
    def __init__(self) -> None:
        self._pressed: dict[int, bool] = {}

    def __getitem__(self, key: int) -> bool:
        return self._pressed.get(key, False)


class AudioTests(IsolatedLearningTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        cls.screen = pygame.display.set_mode((800, 600))

    @classmethod
    def tearDownClass(cls) -> None:
        pygame.quit()

    def tearDown(self) -> None:
        if pygame.mixer.get_init() is not None:
            pygame.mixer.stop()
            pygame.mixer.music.stop()

    def test_audio_loads_original_effects_and_looping_background(self) -> None:
        audio = GameAudio()

        self.assertTrue(audio.available)
        self.assertEqual(
            audio.loaded_effects,
            frozenset((*SOUND_FILES, "coin")),
        )
        self.assertTrue(audio.background_music_started)
        self.assertTrue(pygame.mixer.music.get_busy())

    def test_missing_audio_assets_do_not_prevent_game_audio_creation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            audio = GameAudio(Path(temporary_directory))

        self.assertTrue(audio.available)
        self.assertEqual(audio.loaded_effects, frozenset({"coin"}))
        self.assertFalse(audio.background_music_started)

    def test_unsupported_audio_files_are_skipped_safely(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            sound_directory = Path(temporary_directory)
            (sound_directory / "key_pickup.wav").write_bytes(b"not a wav file")
            (sound_directory / "warehouse_ambience.wav").write_bytes(b"invalid")
            audio = GameAudio(sound_directory)

        self.assertTrue(audio.available)
        self.assertNotIn("key", audio.loaded_effects)
        self.assertFalse(audio.background_music_started)

    def test_mixer_initialization_failure_falls_back_to_silent_mode(self) -> None:
        with (
            patch.object(pygame.mixer, "get_init", return_value=None),
            patch.object(
                pygame.mixer,
                "init",
                side_effect=pygame.error("no audio device"),
            ),
        ):
            audio = GameAudio()

        self.assertFalse(audio.available)
        self.assertFalse(audio.play_effect("key"))
        self.assertTrue(audio.toggle_mute())

    def test_mute_toggle_changes_audio_state(self) -> None:
        audio = GameAudio()

        self.assertGreater(pygame.mixer.music.get_volume(), 0)
        self.assertTrue(audio.toggle_mute())
        self.assertEqual(pygame.mixer.music.get_volume(), 0)
        self.assertEqual(audio._effect_channels["key"].get_volume(), 0)
        self.assertFalse(audio.toggle_mute())
        self.assertGreater(pygame.mixer.music.get_volume(), 0)

    def test_background_music_start_is_not_called_from_frame_updates(self) -> None:
        with patch.object(GameAudio, "_start_background_music") as start_music:
            audio = GameAudio()
            for _ in range(120):
                audio.update_monster_state(MonsterState.PATROL)

        start_music.assert_called_once_with()

    def test_busy_effect_channel_suppresses_duplicate_playback(self) -> None:
        audio = GameAudio()
        channel = Mock()
        channel.get_busy.return_value = True
        audio._effect_channels["key"] = channel
        audio.sounds["key"] = Mock()

        self.assertFalse(audio.play_effect("key"))
        channel.play.assert_not_called()

    def test_chase_starts_one_siren_and_leaving_chase_stops_it(self) -> None:
        audio = GameAudio()
        siren_channel = Mock()
        siren = Mock()
        detection_channel = Mock()
        detection_channel.get_busy.return_value = False
        audio._siren_channel = siren_channel
        audio._effect_channels["detection"] = detection_channel
        audio.sounds["siren"] = siren
        audio.sounds["detection"] = Mock()

        for _ in range(3):
            audio.update_monster_state(MonsterState.CHASE)
        siren_channel.play.assert_called_once_with(siren, loops=-1)
        detection_channel.play.assert_called_once()
        self.assertTrue(audio.siren_active)

        audio.update_monster_state(MonsterState.SEARCH)
        siren_channel.stop.assert_called_once()
        self.assertFalse(audio.siren_active)
        audio.update_monster_state(MonsterState.CHASE)
        audio.end_pursuit()
        audio.toggle_mute()
        audio.toggle_mute()
        self.assertFalse(audio.siren_active)

    def test_unmuting_during_chase_starts_the_siren(self) -> None:
        audio = GameAudio()
        siren_channel = Mock()
        audio._siren_channel = siren_channel
        audio.sounds["siren"] = Mock()
        audio.toggle_mute()

        audio.update_monster_state(MonsterState.CHASE)
        self.assertFalse(audio.siren_active)

        audio.toggle_mute()
        self.assertTrue(audio.siren_active)
        siren_channel.play.assert_called_once_with(
            audio.sounds["siren"],
            loops=-1,
        )

    def test_game_plays_pickup_victory_and_capture_effects_on_events(self) -> None:
        game = Game(self.screen)
        game.monster.update = Mock()
        game.audio.play_effect = Mock(return_value=True)
        game.player.rect.center = game.collectibles.keys[0].rect.center

        game.update(0.0, NoKeys())
        game.update(0.0, NoKeys())
        game.audio.play_effect.assert_called_once_with("key")

        victory_game = Game(self.screen)
        victory_game.audio.play_effect = Mock(return_value=True)
        for level_number in range(1, World.BUILT_IN_LEVEL_COUNT + 1):
            self.assertEqual(victory_game.level_number, level_number)
            for key in victory_game.collectibles.keys:
                key.collected = True
            victory_game.player.rect.center = victory_game.world.exit_rect.center
            victory_game.update(0.0, NoKeys())
            self.assertTrue(victory_game.level_transition)
            victory_game.handle_enter()
            for _ in range(100):
                victory_game.update(0.05, NoKeys())
                if victory_game.level_number != level_number:
                    break
            self.assertEqual(victory_game.level_number, level_number + 1)
        self.assertEqual(
            victory_game.audio.play_effect.call_args_list.count(call("victory")),
            World.BUILT_IN_LEVEL_COUNT,
        )
        self.assertEqual(
            victory_game.audio.play_effect.call_args_list.count(call("coin")),
            World.BUILT_IN_LEVEL_COUNT,
        )

        capture_game = Game(self.screen)
        capture_game.monster.update = Mock()
        capture_game.audio.play_effect = Mock(return_value=True)
        capture_game.monster.rect.center = capture_game.player.rect.center
        capture_game.update(0.0, NoKeys())
        self.assertTrue(capture_game.game_over)
        capture_game.audio.play_effect.assert_called_once_with("game_over")


if __name__ == "__main__":
    unittest.main()
