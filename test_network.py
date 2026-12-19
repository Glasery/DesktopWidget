import runpy
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import winstat

module = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))
Background = module["Background"]


class PollTests(unittest.TestCase):
    def setUp(self):
        def fake(name, result):
            mock = patch.object(winstat, name, return_value=result)
            self.addCleanup(mock.stop)
            return mock.start()

        self.scan = fake("disks", [])
        self.ping = fake("ping", 9)
        self.local_ip = fake("local_ip", "192.0.2.1")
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

    def test_network_failure_does_not_stop_disk_updates(self):
        w = self.worker
        self.local_ip.side_effect = self.ping.side_effect = OSError("network down")
        w.step()
        self.assertEqual(w.network(), (True, None, None))
        self.local_ip.side_effect = self.ping.side_effect = None
        w.next_disk = w.next_net = 0
        w.step()
        self.assertEqual(self.scan.call_count, 2)
        self.assertEqual(w.network(), (True, 9, "192.0.2.1"))

    def test_hide_and_restore_between_samples(self):
        w = Mock()
        w.has.return_value = False
        w.traffic = winstat.Traffic()
        w.traffic.prev = {1: (1, 2)}
        w.past = {"net": module["graphs"].History()}
        w.past["net"].add(1, (100, 20))
        w.data = {"now_net": (100, 20)}
        sync = module["Widget"].sync_traffic
        sync(w)
        self.assertIsNone(w.traffic.prev)
        self.assertIsNone(w.data["now_net"])
        self.assertFalse(w.past["net"].points)
        w.has.return_value = True
        with patch.object(winstat, "adapters", return_value={1: (600, 40)}):
            sync(w)
        self.assertEqual(w.traffic.prev, {1: (600, 40)})
        self.assertIsNone(w.data["now_net"])


class AddressTests(unittest.TestCase):
    def test_socket_creation_failure(self):
        with patch.object(winstat.socket, "socket", side_effect=OSError):
            self.assertIsNone(winstat.local_ip())
