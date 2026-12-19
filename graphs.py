"""Графики виджета: история показаний и тонкие линии по ней."""
import math
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen

SPAN, CORE_SPAN = 180, 60  # с: сколько времени на графике, у ядер клетки мелкие
BREAK = 25  # с: такой пропуск (сон компьютера) линией не соединяем
HEIGHT, CAPTION = 34, 14  # график и строка подписи над ним
CELL, CELL_GAP = 20, 4
BACK, MIDDLE = QColor(255, 255, 255, 12), QColor(255, 255, 255, 22)


class History:
    """Показания за последние span секунд: [(когда, (значение, ...))]."""

    def __init__(self, span=SPAN):
        self.span, self.points = span, deque()

    def add(self, at, values):
        self.points.append((at, tuple(values)))
        while at - self.points[0][0] > self.span + BREAK:  # запас, чтобы линия шла от края
            self.points.popleft()

    def clear(self):
        self.points.clear()

    def seen(self, i=0):
        """Значения одной линии, которые видны на графике."""
        last = self.points[-1][0] if self.points else 0
        return [v[i] for at, v in self.points if last - at <= self.span]


def line(p, rect, history, i, top, color):
    """Линия i; верх графика - это top. Самое новое показание у правого края."""
    if not history.points:
        return
    last, path, before = history.points[-1][0], QPainterPath(), None
    for at, values in history.points:
        spot = QPointF(rect.right() - (last - at) / history.span * rect.width(),
                       rect.bottom() - min(max(values[i] / top, 0), 1) * rect.height())
        if before is None or at - before > BREAK:
            path.moveTo(spot)
        else:
            path.lineTo(spot)
        before = at
    p.save()
    p.setClipRect(rect.adjusted(0, -1, 0, 1), Qt.IntersectClip)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(color, 1))  # толще одной точки Qt рисует в несколько раз дольше
    p.drawPath(path)
    p.restore()


def plot(p, rect, history, lines, top=100):
    """Подложка со средней линией и линии поверх. lines: [(номер значения, цвет)]."""
    p.setPen(Qt.NoPen)
    p.setBrush(BACK)
    p.drawRoundedRect(rect, 3, 3)
    p.setPen(QPen(MIDDLE, 1))
    y = round(rect.center().y()) + .5
    p.drawLine(QPointF(rect.left() + 2, y), QPointF(rect.right() - 2, y))
    for i, color in lines:
        line(p, rect.adjusted(0, 2, 0, -2), history, i, top, color)


def cells(x, y, width, count):
    """Клетки для ядер: ряды ровные, до 8 в ряду, а если ядер очень много - до 16."""
    lines = math.ceil(count / (8 if count <= 32 else 16))
    across = math.ceil(count / lines)
    w = (width - (across - 1) * CELL_GAP) / across
    return [QRectF(x + i % across * (w + CELL_GAP), y + i // across * (CELL + CELL_GAP), w, CELL)
            for i in range(count)]


def cores(p, rects, history, color):
    for i, rect in enumerate(rects):
        p.setPen(Qt.NoPen)
        p.setBrush(BACK)
        p.drawRoundedRect(rect, 2, 2)
        line(p, rect.adjusted(0, 1.5, 0, -1.5), history, i, 100, color)
