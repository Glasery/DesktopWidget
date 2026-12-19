import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import winstat

Background = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))["Background"]


class DiskTests(unittest.TestCase):
    def test_disk_letters_trigger_updates_even_when_count_is_unchanged(self):
        changed = Mock()
        with patch.object(winstat, "disks") as scan:
            worker = Background(changed)
            worker.hidden = ("net", "disks")
            worker.step()
            scan.assert_not_called()
        worker.disks = [("D", 10, 100)]
        changed.assert_called_once()
        changed.reset_mock()
        worker.disks = [("D", 20, 100)]
        changed.assert_not_called()
        worker.disks = [("E", 20, 100)]
        changed.assert_called_once()
        worker.disks = []
        self.assertEqual(changed.call_count, 2)
