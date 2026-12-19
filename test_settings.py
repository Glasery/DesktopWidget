import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import settings

DEFAULTS = {"pos": None, "curtain": None, "interval": 2, "lang": None, "theme": None,
            "hidden": [], "top_cpu": 5, "mic": False, "meter": "solid"}


class SettingsTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.json"

    def load(self, data):
        self.path.write_text(json.dumps(data), "utf-8")
        return settings.load(self.path, DEFAULTS)[0]

    def test_missing(self):
        self.assertEqual(settings.load(self.path, DEFAULTS), (DEFAULTS, True))

    def test_good_values_survive(self):
        good = {"pos": [-1920, 6], "curtain": "full", "interval": 10, "lang": "uk",
                "theme": "Вино", "hidden": ["page"], "top_cpu": 0, "mic": True,
                "meter": "large", "sections": True}
        self.assertEqual(self.load(good), good)
        self.assertEqual(self.load({"curtain": [10, 20, 800, 900]})["curtain"], [10, 20, 800, 900])
        self.assertEqual(self.load({})["lang"], "ru")
        self.assertIsNone(self.load({"lang": None})["lang"])

    def test_bad_values_fall_back_one_by_one(self):
        for key, values in {"interval": (None, 0, -1, 4, True, 2.0, "2", []),
                            "pos": ([1], [1, "2"], "x", [1.5, 2], [2**40, 0]),
                            "curtain": ([], True, "half"), "hidden": (None, "page", [1]),
                            "top_cpu": (-1, None, "5"), "mic": ("false", 1), "theme": ({}, 5),
                            "meter": (None, 3)}.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    cfg = self.load({key: value, "lang": "en"})
                    self.assertEqual((cfg[key], cfg["lang"]), (DEFAULTS[key], "en"))

    def test_damaged_file_is_kept_aside(self):
        for raw in b"", b"{", b"[]", b"null", b"42", b"\xff", b"\0" * 300:
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                self.assertEqual(settings.load(self.path, DEFAULTS), (DEFAULTS, True))
                self.assertEqual(self.path.with_suffix(".bak").read_bytes(), raw)

    def test_unreadable_file_is_not_overwritten(self):
        self.path.write_text("{}")
        with patch.object(Path, "read_bytes", side_effect=PermissionError):
            self.assertEqual(settings.load(self.path, DEFAULTS), (DEFAULTS, False))

    def test_failed_save_keeps_previous(self):
        settings.save(self.path, {"theme": "Графит"})
        with patch.object(settings.os, "fsync", side_effect=OSError):
            self.assertRaises(OSError, settings.save, self.path, {"theme": "Кофе"})
        self.assertEqual(json.loads(self.path.read_text("utf-8")), {"theme": "Графит"})
