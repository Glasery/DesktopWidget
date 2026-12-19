import os
import unittest
from pathlib import Path
from unittest.mock import call, patch

import measure_startup as startup


class StartupTests(unittest.TestCase):
    def test_alternate_order_and_keep_first_sample(self):
        with patch.object(startup, "measure", side_effect=range(6)) as run:
            samples = startup.compare(["a", "b"], 2)
        self.assertEqual(run.call_args_list, [call(exe) for exe in "abbaab"])
        self.assertEqual(samples, {"a": [0, 3, 4], "b": [1, 2, 5]})

    def test_measure_frame_not_exit(self):
        folders = []

        def fake_run(args, *, cwd, env, check, timeout):
            self.assertEqual(args, ["widget.exe", "--check-portable", "--timing"])
            self.assertEqual(env["PATH"], str(Path(os.environ["SystemRoot"]) / "System32"))
            self.assertTrue(check)
            self.assertGreater(timeout, 0)
            self.assertNotIn(cwd, folders)
            folders.append(cwd)
            if len(folders) == 1:
                (Path(cwd) / "first-frame.ns").write_text("2500000000", encoding="ascii")

        with patch.object(startup.subprocess, "run", fake_run), \
                patch.object(startup.time, "perf_counter_ns", side_effect=[10**9, 4*10**9] * 2):
            self.assertEqual(startup.measure("widget.exe"), 1.5)
            with self.assertRaisesRegex(ValueError, "first-frame"):
                startup.measure("widget.exe")
        self.assertFalse(any(Path(p).exists() for p in folders))
