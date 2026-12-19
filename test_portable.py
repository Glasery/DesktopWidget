import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).with_name("widget.pyw")


class StartupTests(unittest.TestCase):
    def test_source_uses_pythonw(self):
        module = runpy.run_path(str(SCRIPT))
        exe = Path(sys.executable).with_name("pythonw.exe")
        self.assertEqual(module["startup_command"](), f'"{exe}" "{SCRIPT.resolve()}"')

    def test_portable_uses_only_executable_and_keeps_data_near_it(self):
        exe = SCRIPT.parent / "Моя папка" / "DesktopWidget.exe"
        with patch.object(sys, "frozen", True, create=True), patch.object(sys, "executable", str(exe)):
            module = runpy.run_path(str(SCRIPT))
            self.assertEqual(module["startup_command"](), f'"{exe}"')
            for key in ("CONFIG", "NORMS", "PID_FILE"):
                self.assertEqual(module[key].parent, exe.parent.resolve())
