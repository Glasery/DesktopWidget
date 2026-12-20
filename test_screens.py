"""Дублирование экрана. Настоящие экраны тест не переключает."""
import unittest
from unittest.mock import patch

import screens


class ScreenTests(unittest.TestCase):
    def press(self, now, before, fails=()):
        done = []

        def switch(mode):
            done.append(mode)
            return screens.NO_SECOND if mode in fails else 0

        with patch.object(screens, "current", return_value=now), \
                patch.object(screens, "switch", side_effect=switch):
            return screens.toggle(before), done

    def test_current_mode_is_read(self):
        self.assertIn(screens.current(), (None, *screens.MODES))

    def test_clone_and_back(self):
        self.assertEqual(self.press("internal", "internal"), (0, ["clone"]))
        self.assertEqual(self.press("clone", "internal"), (0, ["internal"]))

    def test_returns_to_the_mode_used_before(self):
        self.assertEqual(self.press("clone", "extend"), (0, ["extend"]))
        for unknown in (None, "clone", "чужое"):
            self.assertEqual(self.press("clone", unknown), (0, ["internal"]))

    def test_second_screen_is_gone(self):
        self.assertEqual(self.press("internal", None, ["clone"]), (screens.NO_SECOND, ["clone"]))
        self.assertEqual(self.press("clone", "extend", ["extend"]), (0, ["extend", "internal"]))


if __name__ == "__main__":
    unittest.main()
