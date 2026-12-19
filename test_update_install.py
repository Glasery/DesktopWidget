"""Проверка помощника на тестовом EXE без доступа к установленному виджету."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from update_install import EXE, launch

# Небольшой EXE имитирует два запуска: с проверкой готовности и после отката.
_APP = """
using System;
using System.IO;
class FakeWidget {
    static void Main() {
        string stage = Environment.GetEnvironmentVariable("DESKTOPWIDGET_READY_DIR");
        if (Environment.GetEnvironmentVariable("PYINSTALLER_RESET_ENVIRONMENT") != "1") return;
        if (stage == null) File.WriteAllText("restored", "old");
        else if (File.Exists("hang")) System.Threading.Thread.Sleep(20000);
        else if (!File.Exists("fail")) File.WriteAllText(Path.Combine(stage, "ready"), "ok");
    }
}
"""
_RUN = """
import sys
from pathlib import Path
import update_install
from update_install import launch
exe, stage = map(Path, sys.argv[1:3])
if sys.argv[3] == 'timeout':
    update_install._INSTALL = update_install._INSTALL.replace('TotalSeconds -ge 60', 'TotalSeconds -ge 1')
launch(exe, stage, sys.argv[3] in ('single', 'timeout'))
if sys.argv[3] == 'missing':
    (stage / 'new' / 'LICENSE.txt').unlink()
(stage / 'proceed').touch(exist_ok=False)
"""


@unittest.skipUnless(sys.platform == "win32", "Windows PowerShell")
class InstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        csc = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework/v4.0.30319/csc.exe"
        if not csc.is_file():
            raise unittest.SkipTest("Requires the .NET Framework C# compiler")
        build = tempfile.TemporaryDirectory()
        cls.addClassCleanup(build.cleanup)
        cls.app = Path(build.name) / "stub.exe"
        source = cls.app.with_suffix(".cs")
        source.write_text(_APP, "utf-8")
        subprocess.run([str(csc), "/nologo", "/target:winexe", f"/out:{cls.app}", str(source)],
                       check=True, creationflags=subprocess.CREATE_NO_WINDOW)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "Папка [1] & ' $test"
        self.stage = self.root / ".dw-update-123"
        self.new = self.stage / "new"
        self.new.mkdir(parents=True)
        for directory in (self.root, self.new):
            shutil.copyfile(self.app, directory / EXE)
        with (self.new / EXE).open("ab") as out:
            out.write(b"new")
        (self.root / "config.json").write_bytes(b"untouched")
        (self.root / "other.txt").write_bytes(b"other")

    def wait(self, name):
        deadline = time.monotonic() + 15
        while not name.exists() and time.monotonic() < deadline:
            time.sleep(.1)
        self.assertTrue(name.exists(), str(name))

    def install(self, mode, marker):
        subprocess.run([sys.executable, "-B", "-c", _RUN, str(self.root / EXE), str(self.stage), mode],
                       cwd=Path(__file__).parent, check=True, timeout=15)
        self.wait(self.stage / marker)
        self.assertEqual((self.root / "config.json").read_bytes(), b"untouched")
        self.assertEqual((self.root / "other.txt").read_bytes(), b"other")

    def test_single_file(self):
        self.install("single", "installed")
        self.assertEqual((self.stage / "old" / EXE).read_bytes(), self.app.read_bytes())
        self.assertEqual((self.root / EXE).read_bytes(), self.app.read_bytes() + b"new")

    def test_timeout(self):
        (self.root / "hang").touch()
        self.install("timeout", "failed")
        self.wait(self.root / "restored")
        self.assertIn("timed out", (self.stage / "failed").read_text())
        self.assertEqual((self.root / EXE).read_bytes(), self.app.read_bytes())

    def test_missing_part(self):
        self.check_rollback("missing")

    def test_rollback(self):
        self.check_rollback("folder")

    def check_rollback(self, mode):
        (self.root / "fail").touch()
        for directory, contents in ((self.root, "old"), (self.new, "new")):
            for name in ("_internal", "licenses"):
                (directory / name).mkdir()
                (directory / name / contents).touch()
            (directory / "LICENSE.txt").write_text(contents)
        self.install(mode, "failed")
        self.wait(self.root / "restored")
        for name in ("_internal", "licenses"):
            self.assertTrue((self.root / name / "old").exists())
            self.assertTrue((self.new / name / "new").exists())
        self.assertEqual((self.root / "LICENSE.txt").read_text(), "old")

    def test_unrelated_or_used_directory(self):
        with self.assertRaises(ValueError):
            launch(self.root / EXE, self.root, True)
        (self.stage / "ready").touch()
        with self.assertRaises(ValueError):
            launch(self.root / EXE, self.stage, True)
