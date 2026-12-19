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

    def test_missing_file(self):
        store = settings.Store(self.path)
        self.assertIsNone(store.error)
        self.assertIsNone(store.backup)
        store.save()
        self.assertTrue(self.path.exists())

    def test_unreadable_file(self):
        self.path.write_bytes(b'{"interval": 10}')
        with patch.object(Path, "read_bytes", side_effect=PermissionError("busy")):
            store = settings.Store(self.path)
        self.assertEqual(store.error, "busy")
        store.save()
        self.assertEqual(self.path.read_bytes(), b'{"interval": 10}')

    def test_backup_failure(self):
        self.path.write_bytes(b"bad")
        with patch.object(settings, "NamedTemporaryFile", side_effect=PermissionError("busy")):
            store = settings.Store(self.path)
        self.assertEqual(store.error, "busy")
        store.save()
        self.assertEqual(self.path.read_bytes(), b"bad")

    def test_surrogate(self):
        self.path.write_bytes(br'{"steam":"\ud800"}')
        store = settings.Store(self.path)
        store.save()
        self.assertEqual(settings.Store(self.path).cfg["steam"], "\ud800")

    def test_unknown_or_same_machine(self):
        settings.save(self.path, {"pc": "Office", "pos": [30, 60], "steam": "test.exe"})
        store = settings.Store(self.path)
        before = store.cfg.copy()
        for name in (None, "", "OFFICE", "office"):
            self.assertFalse(store.settle(name))
            self.assertEqual(store.cfg, before)

    def test_move_and_return(self):
        history = self.path.with_name("norms.json")
        history.write_bytes(b'{"original": [1,2,3,4]}')
        settings.save(self.path, {"pc": "Office", "pos": [30, 60], "steam": "test.exe"})
        store = settings.Store(self.path)
        self.assertTrue(store.settle("Home"))
        self.assertIsNone(store.cfg["pos"])
        self.assertIsNone(store.cfg["steam"])
        other = store.history(history)
        self.assertFalse(other.exists())
        with patch.object(Path, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                store.save()
        self.assertEqual(settings.Store(self.path).cfg["pc"], "Office")
        self.assertEqual(history.read_bytes(), b'{"original": [1,2,3,4]}')

        store = settings.Store(self.path)
        store.settle("HOME")
        store.save()
        self.assertEqual(store.history(history), other)
        store.settle("office")
        store.save()
        self.assertNotEqual(store.history(history), history)
        self.assertEqual(store.history(history).read_bytes(), history.read_bytes())
        self.assertEqual(history.read_bytes(), b'{"original": [1,2,3,4]}')

    def test_reset_after_move(self):
        history = self.path.with_name("norms.json")

        def visit(pc):
            store = settings.Store(self.path)
            if store.settle(pc):
                store.save()
            return store.history(history)

        first = visit("A")
        first.write_bytes(b'{"A": []}')
        second = visit("B")
        self.assertFalse(second.exists())
        second.write_bytes(b'{"B": []}')
        self.path.rename(self.path.with_suffix(".backup"))
        self.assertEqual(visit("B").read_bytes(), b'{"B": []}')
        self.path.write_bytes(b"bad")
        self.assertEqual(visit("b").read_bytes(), b'{"B": []}')
        self.assertEqual(visit("A").read_bytes(), b'{"A": []}')

    def test_migrate_previous_owner_only_once(self):
        history = self.path.with_name("norms.json")
        history.write_bytes(b'{"A": []}')
        settings.save(self.path, {"pc": "B", "norms_pc": "A"})
        store = settings.Store(self.path)
        store.settle("B")
        self.assertFalse(store.history(history).exists())
        store.settle("A")
        target = store.history(history)
        self.assertEqual(target.read_bytes(), history.read_bytes())
        target.write_bytes(b"{}")
        self.assertEqual(store.history(history).read_bytes(), b"{}")

    def test_unknown_owner_after_reset(self):
        history = self.path.with_name("norms.json")
        history.write_bytes(b'{"old": []}')
        for _ in range(2):
            store = settings.Store(self.path)
            store.settle("B")
            store.save()
            self.assertFalse(store.history(history).exists())
        self.assertEqual(history.read_bytes(), b'{"old": []}')

    def test_failed_migration_or_unknown_pc(self):
        history = self.path.with_name("norms.json")
        history.write_bytes(b'{"old": []}')
        settings.save(self.path, {"pc": "A"})
        for pc in ("", "A"):
            store = settings.Store(self.path)
            store.settle(pc)
            with patch.object(Path, "rename", side_effect=PermissionError):
                temporary = store.history(history)
            self.addCleanup(store.session.cleanup)
            self.assertNotEqual(temporary.parent, history.parent)
            temporary.write_bytes(b"{}")
            self.assertEqual(history.read_bytes(), b'{"old": []}')
        self.assertEqual(store.history(history).read_bytes(), history.read_bytes())

    def test_unreadable_config_does_not_block_retry(self):
        history = self.path.with_name("norms.json")
        history.write_bytes(b'{"A": []}')
        settings.save(self.path, {"pc": "A"})
        with patch.object(Path, "read_bytes", side_effect=PermissionError):
            store = settings.Store(self.path)
        store.settle("A")
        temporary = store.history(history)
        self.addCleanup(store.session.cleanup)
        temporary.write_bytes(b"{}")
        store = settings.Store(self.path)
        store.settle("A")
        self.assertEqual(store.history(history).read_bytes(), history.read_bytes())

    def test_bad_file(self):
        defaults = settings.Store(self.path).cfg
        copies = {}
        for raw in (b"{", b"[]", b"null", b"42", b"\xff"):
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                store = settings.Store(self.path)
                self.assertEqual(store.cfg, defaults)
                store.save()
                copies[raw] = Path(store.backup)
        for raw, backup in copies.items():
            self.assertEqual(backup.read_bytes(), raw)

    def test_invalid_interval_preserves_other_settings(self):
        for value in (None, 0, -1, 4, True, 1.0, "2", []):
            with self.subTest(value=value):
                settings.save(self.path, {"interval": value, "lang": "uk"})
                cfg = settings.Store(self.path).cfg
                self.assertEqual(cfg["interval"], 2)
                self.assertEqual(cfg["lang"], "uk")

    def test_microphone_is_opt_in(self):
        for config, expected in (({}, False), ({"mic": True}, True), ({"mic": "false"}, False)):
            with self.subTest(config=config):
                settings.save(self.path, config)
                self.assertIs(settings.Store(self.path).cfg["mic"], expected)

    def test_intervals(self):
        for value in (1, 2, 3, 5, 10):
            settings.save(self.path, {"interval": value})
            self.assertEqual(settings.Store(self.path).cfg["interval"], value)

    def test_old_settings(self):
        settings.save(self.path, {"sections": True, "curtain": [10, 20, 800, 900]})
        cfg = settings.Store(self.path).cfg
        self.assertEqual(cfg["lang"], "ru")
        self.assertEqual(cfg["curtain"], 800)
        self.assertEqual((cfg["meter"], cfg["thickness"]), ("medium", 7))
        self.assertNotIn("sections", cfg)

    def test_invalid_fields(self):
        settings.save(self.path, {"pos": [1], "hidden": None, "unit": {}, "top_cpu": -1})
        cfg = settings.Store(self.path).cfg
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
