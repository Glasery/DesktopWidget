import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.json"

    def test_bad_file(self):
        defaults = settings.load(self.path)
        for text in ("{", "[]", "null", "42"):
            with self.subTest(text=text):
                self.path.write_text(text, "utf-8")
                self.assertEqual(settings.load(self.path), defaults)

    def test_invalid_interval_preserves_other_settings(self):
        for value in (None, 0, -1, 4, True, 1.0, "2", []):
            with self.subTest(value=value):
                settings.save(self.path, {"interval": value, "lang": "uk"})
                cfg = settings.load(self.path)
                self.assertEqual(cfg["interval"], 2)
                self.assertEqual(cfg["lang"], "uk")

    def test_intervals(self):
        for value in (1, 2, 3, 5, 10):
            settings.save(self.path, {"interval": value})
            self.assertEqual(settings.load(self.path)["interval"], value)

    def test_old_settings(self):
        settings.save(self.path, {"sections": True, "curtain": [10, 20, 800, 900]})
        cfg = settings.load(self.path)
        self.assertEqual(cfg["lang"], "ru")
        self.assertEqual(cfg["curtain"], 800)
        self.assertEqual((cfg["meter"], cfg["thickness"]), ("medium", 7))
        self.assertNotIn("sections", cfg)

    def test_invalid_fields(self):
        settings.save(self.path, {"pos": [1], "hidden": None, "unit": {}, "top_cpu": -1})
        cfg = settings.load(self.path)
        self.assertIsNone(cfg["pos"])
        self.assertEqual(cfg["hidden"], [])
        self.assertIsNone(cfg["unit"])
        self.assertEqual(cfg["top_cpu"], 5)

    def test_replace_failure_preserves_file(self):
        original = {"theme": "Графит"}
        settings.save(self.path, original)
        with patch.object(Path, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                settings.save(self.path, {"theme": "Кофе"})
        self.assertEqual(json.loads(self.path.read_text("utf-8")), original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
