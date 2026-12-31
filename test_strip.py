"""Вырез в панели задач под рамкой сплошной шторки. Настоящую панель тест не трогает."""
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

Strip = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))["Strip"]


class StripTests(unittest.TestCase):
    def setUp(self):
        self.api, self.shapes, self.module = Mock(), Mock(), Strip.cover.__globals__
        self.shape, self.props = 0, {}
        self.frame = (50, 1040, 378, 1080)
        self.api.FindWindowW.return_value = 10
        self.api.IsHungAppWindow.return_value = False
        self.api.GetWindowRgnBox.side_effect = lambda *_: self.shape
        self.api.GetPropW.side_effect = lambda _, name: self.props.get(name)
        self.api.SetPropW.side_effect = lambda _, name, value: self.props.update({name: value})
        self.api.RemovePropW.side_effect = lambda _, name: self.props.pop(name, None)
        self.api.SetWindowRgn.side_effect = self.set_shape
        self.api.GetWindowRect.side_effect = self.rect
        change = patch.dict(self.module, user32=self.api, gdi32=self.shapes)
        change.start()
        self.addCleanup(change.stop)
        self.strip = Mock(hole=None, RADIUS=8)

    def rect(self, hwnd, ref):
        r = ref._obj
        r.left, r.top, r.right, r.bottom = (0, 1040, 1920, 1080) if hwnd == 10 else self.frame

    def set_shape(self, tray, region, redraw):
        self.shape = 3 if region else 0
        return True

    def cut(self):
        Strip.cut(self.strip, 10, 40, Mock(**{"devicePixelRatio.return_value": 1}))
        return self.api.SetWindowRgn.call_count

    def test_cut_once_and_mend(self):
        self.assertEqual([self.cut(), self.cut()], [1, 1])
        self.shapes.CreateRoundRectRgn.assert_called_once_with(50, 0, 379, 56, 16, 16)
        self.module["mend"]()
        self.assertEqual((self.shape, self.props), (0, {}))
        self.module["mend"]()
        self.assertEqual(self.api.SetWindowRgn.call_count, 2)

    def test_cut_again_when_moved_or_reset(self):
        self.cut()
        self.frame = (50, 1040, 500, 1080)
        self.assertEqual(self.cut(), 2)
        self.shape = 0  # Проводник вернул панели обычную форму
        self.assertEqual(self.cut(), 3)

    def test_foreign_shape_is_kept(self):
        self.shape = 3
        self.assertEqual(self.cut(), 0)
        self.module["mend"]()
        self.api.SetWindowRgn.assert_not_called()

    def test_hung_explorer_is_not_touched(self):
        self.api.IsHungAppWindow.return_value = True
        self.assertEqual(self.cut(), 0)

    def test_failed_cut_leaves_no_mark(self):
        self.api.SetWindowRgn.side_effect = None
        self.api.SetWindowRgn.return_value = 0
        self.cut()
        self.assertEqual(self.props, {})


if __name__ == "__main__":
    unittest.main()
