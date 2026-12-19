"""Проверка управления входом без обращения к звуковым устройствам."""
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

import audio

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
        self.mic.endpoint = "A"
        self.mic.name = "USB"
        self.mic.read.return_value = (.25, False)
        w.cfg = {"hidden": [], "extra": [], "meter": "solid", "thickness": 4}
        w.mic, w.peak, w.mic_timer = None, None, QTimer(w)
        w.mic_target = w.mic_gesture = None
        w.k, w.grip = 1, None
        self.addCleanup(w.mic_timer.stop)
        w.curtain, w.audio, w.gpu, w.back, w.reshape = Mock(), Mock(), Mock(), Mock(), Mock()
        w.curtain.held.return_value = False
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
        self.mic.set.assert_called_once_with(.75, "A")
        self.mic.mute.assert_not_called()
        w.audio.set.assert_not_called()
        self.mic.read.return_value = (.75, False)
        w.click("mic_mute")
        self.mic.mute.assert_called_once_with(False, "A")
        self.assertTrue(w.mic_timer.isActive())
        w.audio.mute.assert_not_called()

    def test_press_keeps_device_and_intent(self):
        w = self.w
        w.set_block("mic", True)
        self.draw()
        pos = next(rect.center() for rect, key, _ in w.hits if key == "mic_mute")
        event = SimpleNamespace(button=lambda: Qt.LeftButton, position=lambda: pos,
                                globalPosition=lambda: pos)
        w.mousePressEvent(event)
        self.mic.endpoint = "B"
        self.mic.read.return_value = (.75, True)
        w.data["mic"] = w.read_mic()
        self.draw()
        w.mouseReleaseEvent(event)
        self.mic.mute.assert_called_once_with(True, "A")

    def test_capture_checks_id_before_each_write(self):
        with patch.object(audio, "_ole") as ole, patch.object(audio, "_call") as call:
            ole.CoInitialize.return_value = 0
            mic = audio.Volume(capture=True)
            mic.vol = Mock()
            mic.endpoint = "A"
            with patch.object(mic, "_find", side_effect=lambda: setattr(mic, "endpoint", "B")) as find:
                mic.mute(False, "A")
                mic.set(.75, "A")
                call.assert_not_called()
                mic.mute(True, "B")
                call.assert_called_once()
                self.assertEqual(find.call_count, 3)

    def test_keyboard_menu_keeps_command(self):
        w = self.w
        w.set_block("mic", True)
        menu, title, mute, up, down = Mock(), Mock(), Mock(), Mock(), Mock()
        menu.addAction.side_effect = [title, mute, up, down]
        with patch.dict(self.module, QMenu=Mock(return_value=menu)):
            menu.exec.return_value = mute
            w.mic_menu()
        self.assertIn("USB", menu.setAccessibleName.call_args.args[0])
        self.mic.mute.assert_called_once_with(True, "A")
