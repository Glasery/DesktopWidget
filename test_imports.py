"""Проверка установки без запуска окна и фоновых задач."""
import runpy
import unittest
from pathlib import Path


class ImportTests(unittest.TestCase):
    def test_widget(self):
        # При ошибке импорта сам виджет открывает диалог. Проверяем зависимости заранее.
        import PySide6.QtWidgets
        import pynvml
        import clocks
        import graphs

        module = runpy.run_path(str(Path(__file__).with_name("widget.pyw")))
        self.assertTrue(issubclass(module["Widget"], PySide6.QtWidgets.QWidget))
        self.assertIs(module["pynvml"], pynvml)
