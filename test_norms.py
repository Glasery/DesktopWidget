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
