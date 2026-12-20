import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import winstat

widget = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))
Background = widget["Background"]


class DiskTests(unittest.TestCase):
    def test_small_volume_and_warning(self):
        mb = 2**20
        with patch.object(widget["lang"], "code", "ru"):
            self.assertEqual(widget["fmt_disk"](0), "0 МБ")
            self.assertEqual(widget["fmt_disk"](1), "<1 МБ")
            self.assertEqual(widget["fmt_disk"](536940544), "512 МБ")
            self.assertEqual(widget["fmt_disk"](575664128), "549 МБ")
            self.assertEqual(widget["fmt_disk"](10892894208), "10,1 ГБ")
        self.assertFalse(widget["disk_low"](("D", 512 * mb, 549 * mb)))
        self.assertTrue(widget["disk_low"](("D", 20 * mb, 549 * mb)))
        self.assertFalse(widget["disk_low"](("D", 2 * 2**30, 10 * 2**30)))
        self.assertTrue(widget["disk_low"](("D", 2 * 2**30 - 1, 10 * 2**30)))
        self.assertTrue(widget["disk_low"](("C", 2**30, 931 * 2**30)))
        self.assertFalse(widget["disk_low"](("E", 66 * 2**30, 2 * 2**40)))

    def test_only_hide_aliases_with_a_visible_source_volume(self):
        with patch.object(winstat, "_k32") as kernel, \
                patch.object(winstat.shutil, "disk_usage", return_value=Mock(total=100, free=10)), \
                patch.object(winstat, "_source", side_effect=lambda x: "E" if x == "P" else None):
            kernel.GetDriveTypeW.return_value = 3
            kernel.GetLogicalDrives.return_value = sum(1 << (ord(x) - 65) for x in "EIP")
            self.assertEqual([x[0] for x in winstat.disks()], ["E", "I"])
            self.assertEqual(winstat.drives(), ["E", "I"])
            kernel.GetLogicalDrives.return_value = 1 << (ord("P") - 65)
            self.assertEqual(winstat.disks(), [("P", 10, 100)])
            self.assertEqual(winstat.drives(), ["P"])

    def test_folder_of_another_volume_is_not_a_duplicate(self):
        sizes = {"E": Mock(total=100, free=10), "P": Mock(total=70, free=9)}
        with patch.object(winstat, "_fixed", return_value=["E", "P"]), \
                patch.object(winstat.shutil, "disk_usage", side_effect=lambda r: sizes[r[0]]), \
                patch.object(winstat, "_source", side_effect={"P": "E"}.get):
            self.assertEqual([x[0] for x in winstat.disks()], ["E", "P"])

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
