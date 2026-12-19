import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from norms import FORGET, Norms


class HistoryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "norms.json"
        self.now = int(time.time())

    def test_bad_rows_do_not_discard_valid_history(self):
        valid = [1, 200, 900, self.now]
        data = {"ok": valid, "null": None, "short": [1], "text": "1234",
                "negative": [1, 2, -1, self.now], "infinite": [1, float("inf"), 2, self.now],
                "invalid": [float("nan"), 2, 3, self.now], "old": [1, 2, 3, self.now - FORGET]}
        self.path.write_text(json.dumps(data), "utf-8")
        norms = Norms(self.path)
        self.assertEqual(norms.db, {"ok": valid})
        norms.save()
        self.assertEqual(Norms(self.path).db, {"ok": valid})

    def test_record_expires_while_running(self):
        norms = Norms(self.path)
        norms.db["app"] = [0, 1, 900, self.now]
        with patch("norms.time.time", return_value=self.now + FORGET):
            _, flags = norms.update(1, {"app": 0}, {"app": 2**30}, 16 * 2**30)
        self.assertFalse(flags)
        self.assertEqual(norms.db["app"][2], 1)

    def test_read_error_protects_original_until_reload(self):
        raw = json.dumps({"app": [1, 200, 900, self.now]}).encode()
        self.path.write_bytes(raw)
        with patch.object(Path, "read_bytes", side_effect=PermissionError):
            norms = Norms(self.path)
        norms.update(1, {"new": 1}, {"new": 5}, 1024)
        norms.save()
        self.assertEqual(self.path.read_bytes(), raw)
        restored = Norms(self.path)
        self.assertIn("app", restored.db)
        restored.db.clear()
        restored.save()
        self.assertEqual(self.path.read_bytes(), b"{}")

    def test_invalid_file_is_backed_up_before_reset(self):
        self.path.write_bytes(b"\xffbroken")
        Norms(self.path).save()
        backup, = self.path.parent.glob("*.bak")
        self.assertEqual(backup.read_bytes(), b"\xffbroken")
        self.assertEqual(self.path.read_bytes(), b"{}")

    def test_failed_backup_prevents_write(self):
        self.path.write_bytes(b"[]")
        with patch("norms.NamedTemporaryFile", side_effect=PermissionError):
            norms = Norms(self.path)
        norms.save()
        self.assertEqual(self.path.read_bytes(), b"[]")
