from unittest.mock import patch

from qt_test_support import WidgetTestCase


class CurtainTests(WidgetTestCase):
    def setUp(self):
        super().setUp()
        self.curtain = self.w.curtain
        self.w.show()
        self.curtain.show()
        self.curtain.toggle_lock()

    def test_locked_windows_stay_visible(self):
        for window in self.w, self.curtain:
            self.curtain.strip.spare = 0
            self.assertFalse(window.close())
            self.assertGreater(self.curtain.strip.spare, 0)  # панель задач вернули целой
        self.assertTrue(self.w.isVisible())
        self.assertTrue(self.curtain.held())
        self.w.leave.assert_not_called()

    def test_unlocked_curtain_closes_alone(self):
        self.curtain.toggle_lock()
        self.w.dress.reset_mock()
        self.assertTrue(self.curtain.close())
        self.assertFalse(self.curtain.isVisible())
        self.assertTrue(self.w.isVisible())
        self.w.dress.assert_called_once()
        self.w.leave.assert_not_called()

    def test_unlocked_widget_quits(self):
        self.curtain.toggle_lock()
        self.assertTrue(self.w.close())
        self.assertFalse(self.w.isVisible())
        self.assertFalse(self.curtain.isVisible())
        self.w.leave.assert_called_once()

    def test_session_end_is_not_blocked(self):
        with patch.object(self.app, "isSavingSession", return_value=True):
            self.assertTrue(self.w.close())
            self.assertTrue(self.curtain.close())
        self.w.leave.assert_not_called()
