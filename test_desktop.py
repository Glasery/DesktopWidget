"""Порядок окон без сворачивания программ на настоящем рабочем столе."""
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

Widget = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))["Widget"]


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.api.FindWindowW.return_value = 10
        self.api.IsWindowVisible.return_value = True
        self.api.IsIconic.return_value = False
        self.api.GetWindowLongW.return_value = 0
        self.module = Widget.stack.__globals__
        windows = patch.dict(self.module, user32=self.api)
        windows.start()
        self.addCleanup(windows.stop)

        self.widget = Mock(cfg={"front": False})
        self.widget.winId.return_value = 30
        self.widget.curtain.winId.return_value = 20
        self.widget.layers.side_effect = lambda: Widget.layers(self.widget)
        self.widget.stacked.side_effect = Widget.stacked

    def test_find_icons_in_shell_or_worker(self):
        def find(parent, after, name, title):
            if name == "WorkerW":
                return {None: 11, 11: 12}.get(after)
            if name == "SHELLDLL_DefView" and parent == host:
                return 99

        self.api.FindWindowExW.side_effect = find
        for host in (10, 12, None):
            with self.subTest(host=host):
                self.assertEqual(self.module["desktop"](), host or 10)

    def test_minimized_windows_in_correct_order(self):
        self.api.GetWindow.side_effect = [20, 30]
        self.api.IsIconic.return_value = True
        Widget.stack(self.widget)
        self.assertEqual(self.api.ShowWindow.call_args_list, [call(20, 4), call(30, 4)])
        self.api.SetWindowPos.assert_not_called()

    def test_hidden_shell_does_not_mask_visible_worker(self):
        def find(parent, after, name, title):
            if name == "SHELLDLL_DefView":
                return 99
            return 12 if not after else None

        self.api.IsWindowVisible.side_effect = lambda hwnd: hwnd == 12
        self.api.FindWindowExW.side_effect = find
        self.assertEqual(self.module["desktop"](), 12)
        self.api.IsWindowVisible.side_effect = lambda hwnd: False
        self.assertIsNone(self.module["desktop"]())

    def test_restore_during_shell_restart(self):
        self.api.FindWindowW.return_value = self.api.FindWindowExW.return_value = None
        self.api.IsIconic.return_value = True
        Widget.stack(self.widget)
        self.assertEqual(self.api.ShowWindow.call_args_list, [call(20, 4), call(30, 4)])
        self.api.SetWindowPos.assert_not_called()

    def test_restore_strip_only_when_covering_taskbar(self):
        strip = Mock(spare=0)
        strip.winId.return_value = 40
        strip.isVisible.return_value = strip.isMinimized.return_value = True
        strip.sunk.side_effect = [True, False]
        with patch.dict(self.module, above=lambda high, low: False,
                        resting=Mock(return_value=False)):
            cover = self.module["Strip"].cover
            cover(strip, None, 300)
            strip.hide.assert_called_once()
            self.api.ShowWindow.assert_not_called()
            cover(strip, None, 300)
            self.api.ShowWindow.assert_called_once_with(40, 4)

    def test_hidden_curtain_stays_hidden(self):
        self.widget.curtain.isVisible.return_value = False
        self.api.GetWindow.return_value = 30
        self.api.IsIconic.return_value = True
        Widget.stack(self.widget)
        self.api.ShowWindow.assert_called_once_with(30, 4)

    def test_raised_desktop_below_topmost_neighbor(self):
        self.api.GetWindow.return_value = 40
        self.api.GetWindowLongW.return_value = 8
        with patch.dict(self.module, on_screen=lambda hwnd: True, above=lambda high, low: True):
            Widget.stack(self.widget)
        self.assertEqual(self.api.SetWindowPos.call_args_list, [
            call(20, None, 0, 0, 0, 0, 0x413), call(30, None, 0, 0, 0, 0, 0x413)])
        self.api.ShowWindow.assert_not_called()
