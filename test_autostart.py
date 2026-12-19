import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

SCRIPT = Path(__file__).with_name("widget.pyw")
OTHER = r'"Z:\Offline\DesktopWidget.exe"'


class AutostartTests(unittest.TestCase):
    def setUp(self):
        module = runpy.run_path(str(SCRIPT))
        self.enabled = module["autostart_on"]
        self.toggle = module["set_autostart"]
        self.registry = MagicMock()
        self.dialog = MagicMock(Yes=1, No=2)
        mocks = patch.dict(self.toggle.__globals__, winreg=self.registry, QMessageBox=self.dialog)
        mocks.start()
        self.addCleanup(mocks.stop)
        self.query = self.registry.QueryValueEx
        self.query.return_value = (OTHER, self.registry.REG_SZ)

    def test_other_copy_is_not_checked_or_removed(self):
        self.assertFalse(self.enabled())
        self.toggle(False)
        self.registry.DeleteValue.assert_not_called()
        self.dialog.question.assert_not_called()

    def test_replacement_requires_consent_and_unchanged_target(self):
        self.dialog.question.return_value = self.dialog.No
        self.toggle(True)
        self.registry.SetValueEx.assert_not_called()
        self.dialog.question.return_value = self.dialog.Yes
        self.query.side_effect = [(OTHER, self.registry.REG_SZ), ("changed", self.registry.REG_SZ)]
        self.toggle(True)
        self.registry.SetValueEx.assert_not_called()
        self.query.side_effect = None
        self.toggle(True)
        self.registry.SetValueEx.assert_called_once()
        self.query.return_value = (self.registry.SetValueEx.call_args.args[-1].upper(), self.registry.REG_SZ)
        self.assertTrue(self.enabled())
        self.toggle(False)
        self.registry.DeleteValue.assert_called_once()

    def test_frozen_copy_matches_only_its_exe(self):
        with patch.dict(self.toggle.__globals__, FROZEN=True):
            self.assertFalse(self.enabled())
            self.query.return_value = (f'"{sys.executable}"', self.registry.REG_SZ)
            self.assertTrue(self.enabled())

    def test_unreadable_is_not_missing(self):
        self.query.side_effect = PermissionError
        self.toggle(True)
        self.registry.SetValueEx.assert_not_called()
        self.query.side_effect = FileNotFoundError
        self.toggle(True)
        self.dialog.question.assert_not_called()
        self.registry.SetValueEx.assert_called_once()
