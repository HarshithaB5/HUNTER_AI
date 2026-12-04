"""Shared fixture that keeps default monster learning outside the workspace."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class IsolatedLearningTestCase(unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        patcher = patch(
            "ai.adaptive_learning.LEARNING_DATA_PATH",
            Path(temporary_directory.name) / "monster_learning.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        progression_patcher = patch(
            "game.progression.PROGRESSION_DATA_PATH",
            Path(temporary_directory.name) / "player_progress.json",
        )
        progression_patcher.start()
        self.addCleanup(progression_patcher.stop)
