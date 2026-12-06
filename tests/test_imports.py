"""Every module must import cleanly (catches renamed / removed names before the game is launched)."""
import importlib
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import pygame  # noqa: F401
except ImportError:                       # logic-only environment: stub the GUI library
    sys.modules["pygame"] = mock.MagicMock()

MODULES = ["settings", "gestures", "hand_tracking", "input_source", "ui", "audio", "duck",
           "effects", "camera_panel", "debug_overlay", "game", "main"]


class ImportTests(unittest.TestCase):
    def test_all_modules_import(self):
        for name in MODULES:
            with self.subTest(module=name):
                importlib.import_module(name)


if __name__ == "__main__":
    unittest.main()
