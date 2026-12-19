import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

import winstat

Background = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))["Background"]


class PollTests(unittest.TestCase):
    def setUp(self):
        def fake(name, result):
            mock = patch.object(winstat, name, return_value=result)
            self.addCleanup(mock.stop)
            return mock.start()

        self.scan = fake("disks", [])
        self.ping = fake("ping", 9)
        fake("local_ip", "192.0.2.1")
        self.worker = Background()
        self.scan.reset_mock()

    def test_only_newly_visible_source_is_polled(self):
        w = self.worker
        w.step()
        self.assertEqual(w.network(), (True, 9, "192.0.2.1"))
        w.show_blocks(["gpu"])
        self.assertFalse(w.wake.is_set())
        w.show_blocks(["disks"])
        w.show_blocks([])
        w.step()
        self.assertEqual(self.scan.call_count, 2)
        self.ping.assert_called_once()
        w.show_blocks(["net"])
        w.show_blocks([])
        self.assertEqual(w.network(), (False, None, None))
        w.step()
        self.assertEqual(self.scan.call_count, 2)
        self.assertEqual(self.ping.call_count, 2)

    def test_ignore_late_result(self):
        w = self.worker

        def delayed():
            w.show_blocks(["net"])
            w.show_blocks([])
            return 500

        self.ping.side_effect = delayed
        w.step()
        self.assertEqual(w.network(), (False, None, None))
        self.ping.side_effect = None
        w.step()
        self.assertEqual(w.network(), (True, 9, "192.0.2.1"))
