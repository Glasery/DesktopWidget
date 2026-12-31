"""«Заблокировать перемещение»: виджет не сдвинуть мышью."""
from unittest.mock import Mock

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent

from qt_test_support import WidgetTestCase


class FixedTests(WidgetTestCase):
    def setUp(self):
        super().setUp()
        w = self.w
        w.cfg.update(fixed=False, pos=None, corner=None)
        w.hit, w.drop, w.click, w.save = Mock(return_value=(None, "")), Mock(), Mock(), Mock()
        w.pressed = w.grip = w.press_at = w.away = w.hover = w.base = None
        w.moved = False
        w.move(100, 100)

    def drag(self):
        left, none = Qt.LeftButton, Qt.NoButton
        for kind, button, buttons, at in ((QEvent.MouseButtonPress, left, left, 110),
                                          (QEvent.MouseMove, none, left, 160),
                                          (QEvent.MouseButtonRelease, left, none, 160)):
            event = QMouseEvent(kind, QPointF(10, 10), QPointF(at, at), button, buttons,
                                Qt.NoModifier)
            {QEvent.MouseButtonPress: self.w.mousePressEvent,
             QEvent.MouseMove: self.w.mouseMoveEvent,
             QEvent.MouseButtonRelease: self.w.mouseReleaseEvent}[kind](event)
        return self.w.x(), self.w.y()

    def test_free_widget_moves(self):
        self.assertEqual(self.drag(), (150, 150))
        self.w.drop.assert_called_once()

    def test_fixed_widget_stays_but_buttons_work(self):
        self.w.set_fixed(True)
        self.w.hit.return_value = "tasks", ""
        self.assertEqual(self.drag(), (100, 100))
        self.w.drop.assert_not_called()
        self.w.click.assert_called_once_with("tasks")
        self.w.set_fixed(False)
        self.assertEqual(self.drag(), (150, 150))

    def test_temporary_place_becomes_permanent(self):
        self.w.away, self.w.corner = self.w.pos(), Mock(return_value=None)
        self.w.set_fixed(True)
        self.assertEqual((self.w.cfg["pos"], self.w.away), ([100, 100], None))
        self.w.save.assert_called()
