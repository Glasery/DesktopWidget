"""Окно без системных команд, мониторинга и пользовательских файлов."""
import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget

Widget = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))["Widget"]


class WidgetTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.module = Widget.__init__.__globals__
        paths = patch.dict(self.module, CONFIG=root / "config.json", NORMS=root / "norms.json",
                           PID_FILE=root / "widget.pid")
        paths.start()
        self.addCleanup(paths.stop)

        # Пропускаем запуск фонового потока и установку оконного перехватчика.
        w = self.w = Widget.__new__(Widget)
        QWidget.__init__(w)
        w.cfg = {"hidden": [], "extra": [], "front": False}
        w.run, w.sampler, w.leave, w.open_steam = Mock(), Mock(), Mock(), Mock()
        w.dress, w.stack, w.paintEvent = Mock(), Mock(), Mock()
        w.arm_timer = QTimer(w)
        w.armed = None
        w.curtain = self.module["Curtain"](w)
        w.curtain.dress, w.curtain.cover, w.curtain.paintEvent = Mock(), Mock(), Mock()
        self.addCleanup(self.cleanup_windows)

    def cleanup_windows(self):
        for window in (self.w.curtain.strip, self.w.curtain, self.w):
            for timer in window.findChildren(QTimer):
                timer.stop()
            window.hide()
            window.deleteLater()
