import unittest
from datetime import datetime
from types import SimpleNamespace

from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

import clocks
import lang
import panels


class ClocksTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["test", "-platform", "offscreen"])
        white = QColor(255, 255, 255)
        cls.ink = SimpleNamespace(text=white, dim=white, faint=white, halo=QColor(0, 0, 0),
                                  accent=QColor(240, 120, 40))

    def picture(self, style, hour, minute, scale=1.0, second=0):
        image = QImage(round(236 * scale), round(200 * scale), QImage.Format_ARGB32_Premultiplied)
        image.fill(0)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(scale, scale)
        p.translate(118, 10)
        clocks.draw(p, style, datetime(2026, 12, 20, hour, minute, second), self.ink)
        p.end()
        return image

    def test_every_style_fits_its_height_and_shows_every_minute(self):
        for style, title in clocks.STYLES:
            with self.subTest(style=style):
                self.assertIn(title, lang.TEXTS)
                self.assertEqual(clocks.known(style), style)
                if style in ("digital", "ampm", "nixie") and self.app.platformName() == "offscreen":
                    continue  # без экрана у Qt нет шрифтов, вместо цифр прямоугольники
                pictures = [self.picture(style, *at) for at in
                            ((0, 0), (0, 1), (9, 41), (12, 59), (23, 58), (23, 59))]
                for a, b in zip(pictures, pictures[1:]):
                    self.assertNotEqual(a, b)
                low = 10 + clocks.height(style) + 1
                for image in pictures:
                    for y in (*range(9), *range(low, 200)):
                        self.assertFalse(any(image.pixelColor(x, y).alpha() > 40
                                             for x in range(236)), (style, y))

    def test_live_styles_show_every_second(self):
        for style in clocks.LIVE:
            pictures = [self.picture(style, 10, 8, second=i) for i in range(60)]
            for a, b in zip(pictures, pictures[1:]):
                self.assertNotEqual(a, b)

    def test_lamps_are_cached_for_a_minute(self):
        first = self.picture("nixie", 10, 8)
        kept = next(iter(panels._lamps.values()))
        self.assertEqual(self.picture("nixie", 10, 8), first)
        self.assertIs(next(iter(panels._lamps.values())), kept)
        self.assertEqual(self.picture("nixie", 10, 8, 1.5).size().width(), 354)
        self.assertEqual(len(panels._lamps), 1)
