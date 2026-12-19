"""Проверки меню без запуска мониторинга, чтения настроек и системных команд."""
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QWidget

Widget = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))["Widget"]


class MenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])

    def setUp(self):
        w = self.w = Widget.__new__(Widget)
        QWidget.__init__(w)
        w.cfg = {"hidden": [], "extra": []}
        w.curtain = Mock()
        w.curtain.held.return_value = False
        w.run, w.sampler = Mock(), Mock()
        w.arm_timer = QTimer(w)

    def test_actions_follow_buttons(self):
        menu = QMenu()
        self.w.refresh_actions(menu)
        self.assertIn("tasks", [a.data() for a in menu.actions()])
        self.w.cfg["hidden"].append("tasks")
        self.w.refresh_actions(menu)
        self.assertNotIn("tasks", [a.data() for a in menu.actions()])
        self.w.menu_action("tasks")
        self.w.run.assert_not_called()
        self.w.cfg["hidden"].append("buttons")
        self.w.refresh_actions(menu)
        self.assertFalse(menu.menuAction().isEnabled())

    def test_escape_cancels_panel_confirmation(self):
        self.w.click("restart")
        QTest.keyClick(self.w, Qt.Key_Escape)
        self.assertIsNone(self.w.armed)
        self.assertFalse(self.w.arm_timer.isActive())
        self.w.run.assert_not_called()

    def test_restart_requires_explicit_confirmation(self):
        def confirm(answer):
            box = Widget.ask("DesktopWidget", "Restart?")
            self.w.ask = Mock(return_value=box)
            QTimer.singleShot(1000, box.reject)
            QTimer.singleShot(0, lambda: answer(box))
            self.w.menu_action("restart")
            self.assertIsNotNone(box.clickedButton())

        def yes(box):
            next(b for b in box.buttons() if box.buttonRole(b) == QMessageBox.YesRole).click()

        for key in (Qt.Key_Return, Qt.Key_Escape):
            confirm(lambda box: QTest.keyClick(box, key))
            self.w.run.assert_not_called()
        confirm(yes)
        self.w.run.assert_called_once_with("restart")
