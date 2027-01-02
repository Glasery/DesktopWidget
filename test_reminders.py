"""Напоминания: даты, хранение, окно, календарь."""
import json
import unittest
from datetime import date, datetime
from unittest.mock import Mock

from PySide6.QtCore import QDate, QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QMenu

import reminders
import settings
from qt_test_support import WidgetTestCase
from reminder_window import ReminderWindow

BIRTHDAY = reminders.make(date(1990, 1, 5), "День рождения", True)
DOCTOR = reminders.make(date(2027, 1, 20), "Врач", False)


class DateTests(unittest.TestCase):
    def test_once_and_every_year(self):
        self.assertEqual(reminders.occurs(BIRTHDAY, 2027), date(2027, 1, 5))
        self.assertIsNone(reminders.occurs(BIRTHDAY, 1989))
        self.assertEqual(reminders.occurs(DOCTOR, 2027), date(2027, 1, 20))
        self.assertIsNone(reminders.occurs(DOCTOR, 2028))

    def test_leap_day(self):
        plan = reminders.make(date(2024, 2, 29), "x", True)
        self.assertEqual(reminders.occurs(plan, 2027), date(2027, 2, 28))
        self.assertEqual(reminders.occurs(plan, 2028), date(2028, 2, 29))

    def test_days_across_new_year(self):
        party = reminders.make(date(2020, 12, 31), "Ёлка", True)
        again = reminders.make(date(2027, 1, 5), "Ещё", False)
        self.assertEqual(
            reminders.on_days([BIRTHDAY, party, again, DOCTOR], date(2026, 12, 28), date(2027, 1, 10)),
            {date(2027, 1, 5): ["День рождения", "Ещё"], date(2026, 12, 31): ["Ёлка"]})

    def test_order(self):
        past = reminders.make(date(2026, 5, 1), "Было", False)
        found = reminders.ahead([past, BIRTHDAY, DOCTOR], date(2027, 1, 6))
        self.assertEqual([(d, x["text"]) for d, x in found], [
            (date(2027, 1, 20), "Врач"), (date(2028, 1, 5), "День рождения"),
            (date(2026, 5, 1), "Было")])

    def test_damaged_items_do_not_spoil_the_rest(self):
        bad = [None, 5, {}, {"date": "вчера", "text": "x"}, {"date": "2027-01-01", "text": None},
               {"date": "2027-01-01", "text": "  "}]
        self.assertEqual(reminders.clean(bad + [BIRTHDAY]), [BIRTHDAY])


class WindowTests(WidgetTestCase):
    def setUp(self):
        super().setUp()
        self.change = Mock()
        self.window = ReminderWindow(self.change)
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.hide)

    def test_add(self):
        w = self.window
        w.begin(date(2027, 1, 2))
        self.assertFalse(w.keep.isEnabled())
        w.text.setText("  День   рождения ")
        w.day.setDate(QDate(1990, 1, 5))
        w.keep.click()
        self.change.assert_called_once_with(None, BIRTHDAY)
        self.assertFalse(w.isVisible())

    def test_edit_and_delete(self):
        w = self.window
        w.begin(date(2027, 1, 2), DOCTOR)
        self.assertEqual(w.filled(), (QDate(2027, 1, 20), "Врач", False))
        w.drop.click()
        self.change.assert_not_called()
        w.drop.click()
        self.change.assert_called_once_with(DOCTOR, None)

    def test_unfinished_text_is_kept(self):
        w = self.window
        w.begin(date(2027, 1, 2))
        w.text.setText("Черновик")
        w.begin(date(2027, 1, 3), DOCTOR)
        self.assertEqual((w.text.text(), w.plan), ("Черновик", None))


class CalendarTests(WidgetTestCase):
    def setUp(self):
        super().setUp()
        w = self.w
        w.cfg.update(plans=[BIRTHDAY, DOCTOR], curtain_solid=False, fixed=False)
        w.data, w.month, w.can_save, w.k = {"now": datetime(2027, 1, 2)}, None, True, 1.0
        w.hover = w.pressed = w.grip = w.planner = None
        w.moved, w.gap, w.hits = False, 13, []
        for name, size in ("f_head", 13), ("f_text", 12), ("f_arrow", 11):
            setattr(w, name, w._font(size))
        w.resize(236, 300)

    def tips(self):
        from PySide6.QtGui import QPainter, QPixmap
        canvas = QPixmap(236, 300)
        p = QPainter(canvas)
        self.w.hits = []
        self.w.draw_calendar(p, 0)
        p.end()
        return {key[4:]: tip for _, key, tip in self.w.hits if key.startswith("day ") and tip}

    def test_tips_and_solid_curtain(self):
        self.w.cfg["plans"].append(reminders.make(date(2027, 1, 5), "<b>A&B", False))
        tips = self.tips()
        self.assertEqual(set(tips), {"2027-01-05", "2027-01-20"})
        self.assertIn("День рождения<br>&lt;b>A&amp;B", tips["2027-01-05"])
        self.w.curtain.show()
        self.assertEqual(len(self.tips()), 2)
        self.w.cfg["curtain_solid"] = True
        self.assertEqual(self.tips(), {})

    def test_double_click(self):
        w = self.w
        self.tips()
        w.edit_plan = Mock()
        spot = next(r for r, key, _ in w.hits if key == "day 2027-01-20").center()
        event = QMouseEvent(QEvent.MouseButtonDblClick, spot, QPointF(spot), Qt.LeftButton,
                            Qt.LeftButton, Qt.NoModifier)
        w.mouseDoubleClickEvent(event)
        w.edit_plan.assert_called_once_with(date(2027, 1, 20))
        w.click("day 2027-01-20")
        w.run.assert_not_called()

    def test_change_is_saved(self):
        w, path = self.w, self.module["CONFIG"]
        new = reminders.make(date(2027, 3, 8), "Праздник", True)
        w.change_plan(BIRTHDAY, new)
        self.assertEqual(json.loads(path.read_text("utf-8"))["plans"], [DOCTOR, new])
        w.change_plan(new, None)
        self.assertEqual(settings.load(path, {"plans": []})[0]["plans"], [DOCTOR])

    def test_failed_save_is_told(self):
        self.w.can_save, self.w.ask = False, Mock()
        self.w.change_plan(None, BIRTHDAY)
        self.w.ask.return_value.exec.assert_called_once()

    def test_menu(self):
        menu = QMenu()
        plans = self.w.plan_menu(menu, date(2027, 1, 12))
        self.assertEqual([a.text() for a in plans.actions() if a.text()],
                         ["Добавить на любую дату…", "5 января: День рождения", "20 января: Врач"])
        self.w.edit_plan = Mock()
        plans.actions()[0].trigger()
        self.w.edit_plan.assert_called_once_with(date(2027, 1, 12))
        plans.actions()[-1].trigger()
        self.assertIs(self.w.edit_plan.call_args[0][1], DOCTOR)

    def test_locked_curtain(self):
        self.w.curtain.show()
        self.w.curtain.locked = True
        self.w.edit_plan(date(2027, 1, 2))
        self.assertIsNone(self.w.planner)


if __name__ == "__main__":
    unittest.main()
