import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch
from zipfile import ZipFile

from PySide6.QtWidgets import QApplication, QMenu, QWidget

from updates import Updates, signal_ready, unpack


class UpdatesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["widget", "-platform", "offscreen"])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.w = QWidget()
        self.w.save = Mock()
        self.w.leave = Mock()
        self.w.cfg = {}
        self.w.curtain = QWidget(self.w)
        self.w.pressed = self.w.armed = None

    def controller(self, single=True):
        folder = self.root / ("_MEI12345" if single else "_internal")
        with patch.object(sys, "_MEIPASS", str(folder), create=True), \
                patch.object(sys, "executable", str(self.root / "DesktopWidget.exe")):
            u = Updates(self.w)
        self.addCleanup(u.stop)
        self.assertEqual(u.single, single)
        return u

    def test_menu_disables_and_persists(self):
        u = self.controller()
        self.assertTrue(u.schedule.isActive())
        menu = QMenu(self.w)
        u.menu(menu)
        menu.actions()[0].menu().actions()[0].trigger()
        self.w.save.assert_called_once()
        self.assertFalse(u.schedule.isActive())
        self.assertFalse(self.controller(False).schedule.isActive())
        with patch("updates.fetch") as fetch:
            u.start()
            fetch.assert_not_called()

    def test_manual_check_without_enabling_background(self):
        self.w.cfg["auto_update"] = False
        u = self.controller()
        with patch("updates.fetch", return_value=None):
            u.start(manual=True)
            u.worker.join(5)
            u.finish()
        self.assertFalse(u.schedule.isActive())
        self.assertFalse(u.enabled)
        self.assertEqual(u.status, "Установлена последняя версия")

    @staticmethod
    def download(version, single, folder, cancel):
        exe = folder / "DesktopWidget.exe"
        exe.write_bytes(b"fixture")
        return "v1.0.1", exe

    def test_final_confirmation(self):
        with patch("updates.fetch", self.download), patch("updates.launch") as launch:
            u = self.controller()
            u.start()
            u.worker.join(5)
            u.finish()
        launch.assert_called_once_with(u.exe, u.stage, True)
        self.assertTrue((u.stage / "proceed").exists())
        self.w.leave.assert_called_once()
        self.assertEqual((u.stage / "tag").read_text("ascii"), "v1.0.1")
        with patch.dict(os.environ, DESKTOPWIDGET_READY_DIR=str(u.stage)), patch("updates.CURRENT", "1.0.1"):
            signal_ready(u.exe)
        self.assertTrue((u.stage / "ready").exists())

    def test_mismatched_version_never_signals_ready(self):
        stage = self.root / ".dw-update-test"
        stage.mkdir()
        (stage / "proceed").touch()
        (stage / "tag").write_text("v900.0.0", "ascii")
        with patch.dict(os.environ, DESKTOPWIDGET_READY_DIR=str(stage)), patch("updates.QApplication") as app:
            signal_ready(self.root / "DesktopWidget.exe")
            app.quit.assert_called_once()
        self.assertFalse((stage / "ready").exists())

    def test_cancel_or_curtain_after_download(self):
        for cancel in (True, False):
            with patch("updates.fetch", self.download), patch("updates.launch"):
                u = self.controller()
                u.start(manual=True)
                u.worker.join(5)
                if cancel:
                    u.toggle(False)
                else:
                    self.w.curtain.isVisible = lambda: True
                u.finish()
                self.w.leave.assert_not_called()
                self.assertEqual(list(self.root.iterdir()), [])

    def test_unexpected_archive_entries(self):
        for name in ("../escape", "config.json", "_internal/a:stream", "_internal/../x",
                     "_internal/CON", "C:/file"):
            path = self.root / "test.zip"
            with ZipFile(path, "w") as z:
                z.writestr("DesktopWidget/" + name, b"data")
            with self.assertRaises(ValueError):
                unpack(path, self.root / "new", Event())
            self.assertFalse((self.root / "new").exists())
