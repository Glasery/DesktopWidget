"""Смена устройства во время жеста. COM и звуковые устройства не используются."""
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QPointF, Qt

import audio


Widget = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))["Widget"]


class MicrophoneTests(unittest.TestCase):
    def setUp(self):
        w = self.w = Mock()
        self.current = "A"
        mic = w.mic = audio.Volume.__new__(audio.Volume)
        mic.flow, mic.vol, mic.endpoint = 1, object(), self.current
        mic._find = lambda: setattr(mic, "endpoint", self.current)
        mic.read = Mock(return_value=(.5, True))
        w.data = {"mic": (.5, False)}
        w.mic_target, w.mic_gesture = ("A", True), None
        w.hit.return_value = ("mute mic", "")
        w.click = lambda key: Widget.click(w, key)
        w.set_volume = lambda *args: Widget.set_volume(w, *args)
        w.drag_volume = lambda *args: Widget.drag_volume(w, *args)
        w.k, w.slider.return_value = 1, (0, 100)
        self.event = Mock()
        self.event.button.return_value = Qt.LeftButton
        self.event.position.return_value = self.event.globalPosition.return_value = QPointF(25, 0)
        calls = patch.object(audio, "_call")
        self.call = calls.start()
        self.addCleanup(calls.stop)

    def test_device_switched_before_release(self):
        Widget.mousePressEvent(self.w, self.event)
        self.current = "B"  # Windows уже выбрала другой вход, очередного опроса ещё не было
        Widget.mouseReleaseEvent(self.w, self.event)
        self.call.assert_not_called()

    def test_refresh_does_not_reverse_mute(self):
        Widget.mousePressEvent(self.w, self.event)
        self.w.data["mic"] = (.5, True)
        self.w.mic_target = ("A", False)
        Widget.mouseReleaseEvent(self.w, self.event)
        self.call.assert_called_once_with(self.w.mic.vol, 14, (audio.W.BOOL, True),
                                          (audio.C.c_void_p, None))

    def test_release_does_not_unmute_new_device(self):
        Widget.mousePressEvent(self.w, self.event)
        self.current = self.w.mic.endpoint = "B"
        self.w.data["mic"] = (.5, True)
        self.w.mic_target = ("B", False)
        Widget.mouseReleaseEvent(self.w, self.event)
        self.call.assert_not_called()

    def test_drag_does_not_follow_new_device(self):
        self.w.hit.return_value = ("mic", "")
        Widget.mousePressEvent(self.w, self.event)
        self.call.assert_called_once()
        self.current = self.w.mic.endpoint = "B"
        self.w.mic_target = ("B", False)
        Widget.mouseMoveEvent(self.w, self.event)
        self.call.assert_called_once()
