import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import graphs
import winstat


Widget = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))["Widget"]


class CoreTests(unittest.TestCase):
    def test_resize(self):
        for before, after in ((8, 16), (16, 8), (0, 4)):
            with self.subTest(before=before, after=after):
                initial = [(0, 0)] * before
                samples = [initial, initial, [(1, 2)] * after, [(2, 4)] * after]
                history = graphs.History()
                if before:
                    history.add(0, [10] * before)
                with patch.object(winstat.Cores, "_times", side_effect=samples), \
                        patch.object(winstat.time, "monotonic", side_effect=[1, 2, 3]):
                    w = SimpleNamespace(cores=winstat.Cores(), past={"cores": history})
                    Widget.read_cores(w)
                    self.assertIsNone(Widget.read_cores(w))
                    self.assertEqual(w.cores.count, after)
                    self.assertFalse(history.points)
                    self.assertEqual(Widget.read_cores(w), [50] * after)

    def test_failed_query_keeps_grid(self):
        with patch.object(winstat.Cores, "_times", side_effect=[[(0, 0)] * 8, []]):
            cores = winstat.Cores()
            self.assertIsNone(cores.read())
            self.assertEqual(cores.count, 8)
