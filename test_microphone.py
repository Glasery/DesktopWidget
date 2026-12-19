"""Проверка управления входом без обращения к звуковым устройствам."""
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QTimer
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

Widget = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))["Widget"]


class MicrophoneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        w = self.w = Widget.__new__(Widget)
        QWidget.__init__(w)
        self.addCleanup(w.deleteLater)
        self.module = Widget.__init__.__globals__
        self.factory = Mock()
        replacement = patch.dict(self.module, Volume=self.factory)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.mic = self.factory.return_value
        self.mic.read.return_value = (.25, False)
        w.cfg = {"hidden": [], "extra": [], "meter": "solid", "thickness": 4}
        w.mic, w.peak, w.mic_timer = None, None, QTimer(w)
        self.addCleanup(w.mic_timer.stop)
        w.curtain, w.audio, w.gpu, w.back, w.reshape = Mock(), Mock(), Mock(), Mock(), Mock()
        w.data, w.armed = {}, None
        w.hits, w.pressed, w.hover = [], None, None
        w.f_text = w.f_icon = w.font()
        self.module["use_theme"](None)

    def draw(self):
        self.w.hits.clear()
        pixmap = QPixmap(236, 60)
        with QPainter(pixmap) as painter:
            self.w.draw_volume(painter, 0, "mic")
        return [key for _, key, _ in self.w.hits]

    def test_hidden_and_missing(self):
        w = self.w
        self.assertIsNone(w.read_mic())
        self.factory.assert_not_called()
        self.mic.read.return_value = None
        w.set_block("mic", True)
        self.factory.assert_called_once_with(capture=True)
        self.assertEqual(self.draw(), [])
        self.assertFalse(w.mic_timer.isActive())
        self.mic.read.return_value = (.25, False)
        w.data.update(w.devices())
        self.assertIn("mic_mute", self.draw())
        self.assertTrue(w.mic_timer.isActive())
        self.mic.peak.return_value = .35
        w.update_peak()
        self.assertEqual(w.peak, 35)
        w.set_block("mic", False)
        self.assertFalse(w.mic_timer.isActive())
        self.mic.close.assert_called_once()
        self.assertIsNone(w.mic)

    def test_muted_slider_does_not_unmute(self):
        w = self.w
        self.mic.read.return_value = (.25, True)
        w.set_block("mic", True)
        self.assertIn("mic", self.draw())
        w.set_volume(.75, "mic")
        self.mic.set.assert_called_once_with(.75)
        self.mic.mute.assert_not_called()
        w.audio.set.assert_not_called()
        self.mic.read.return_value = (.75, False)
        w.click("mic_mute")
        self.mic.mute.assert_called_once_with(False)
        self.assertTrue(w.mic_timer.isActive())
        w.audio.mute.assert_not_called()
