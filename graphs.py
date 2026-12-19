"""Графики виджета: история показаний и несколько видов, в которых её видно.

series - [(номер значения, цвет)], zones - ((с какого значения жёлтый, красный), цвета)."""
import math
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen

SPAN, CORE_SPAN = 180, 60  # с: сколько времени на графике, у ядер клетки мелкие
BREAK = 25  # с: такой пропуск (сон компьютера) линией не соединяем
HEIGHT, CAPTION = 34, 14  # график и строка подписи над ним
CELL, CELL_GAP = 20, 4
STYLES = (("line", "Линия"), ("area", "Линия с заливкой"), ("steps", "Ступенчатая линия"),
          ("bars", "Столбики"), ("sections", "Столбики из мелких секций"),
          ("sections18", "Столбики из средних секций"),
          ("sections10", "Столбики из крупных секций"))
# Столбиков столько же, сколько секций у полосок того же вида. Дальше рядов и зазор между ними,
# то же для клетки ядра: примерная ширина столбика с зазором, рядов
SECTIONS = {"sections": (26, 7, 1, 4, 7), "sections18": (18, 5, 2, 6.5, 5),
            "sections10": (10, 4, 2, 10.5, 4)}
BACK, MIDDLE = QColor(255, 255, 255, 12), QColor(255, 255, 255, 22)
FAR = QColor(255, 255, 255)  # негорящая секция там, где цветных зон нет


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


    def columns(self, count):
        """Самое большое за каждый отрезок времени или None. Границы отрезков не движутся,
        поэтому столбики не дрожат, а сдвигаются целиком."""
        out = [None] * count
        if not self.points:
            return out
        size = self.span / count
        last = self.points[-1][0] // size
        for at, values in self.points:
            i = int(count - 1 - last + at // size)
            if i >= 0:
                out[i] = values if out[i] is None else tuple(map(max, out[i], values))
        seen = None  # опрос реже столбиков: между показаниями держим прежнее
        for i, values in enumerate(out):
            if values is not None:
                seen = i
            elif seen is not None and (i - seen) * size <= BREAK:
                out[i] = out[seen]
        return out


def line(p, rect, history, i, top, color, style="line"):
    """Линия i; верх графика - это top. Самое новое показание у правого края."""
    if not history.points:
        return
    last, path, before = history.points[-1][0], QPainterPath(), None
    fill, start = QPainterPath(), None
    for at, values in history.points:
        spot = QPointF(rect.right() - (last - at) / history.span * rect.width(),
                       rect.bottom() - min(max(values[i] / top, 0), 1) * rect.height())
        if before is None or at - before > BREAK:
            if start is not None:
                _close(fill, start, path, rect)
            path.moveTo(spot)
            start = path.elementCount() - 1
        else:
            if style == "steps":
                path.lineTo(spot.x(), path.currentPosition().y())
            path.lineTo(spot)
        before = at
    p.save()
    p.setClipRect(rect.adjusted(0, -1, 0, 1), Qt.IntersectClip)
    if style == "area":
        _close(fill, start, path, rect)
        shade = QColor(color)
        shade.setAlpha(60)
        p.fillPath(fill, shade)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(color, 1))  # толще одной точки Qt рисует в несколько раз дольше
    p.drawPath(path)
    p.restore()


def _close(fill, start, path, rect):
    """Добавляет в fill кусок линии, начиная с точки start, вместе с местом под ним."""
    spots = [path.elementAt(n) for n in range(start, path.elementCount())]
    fill.moveTo(spots[0].x, rect.bottom())
    for e in spots:
        fill.lineTo(e.x, e.y)
    fill.lineTo(spots[-1].x, rect.bottom())
    fill.closeSubpath()


def _bars(shapes, rect, columns, series, top, gap):
    """Сплошные столбики. Приём и отдача в одном столбике: меньшее поверх большего."""
    step = (rect.width() + gap) / len(columns)
    for c, values in enumerate(columns):
        left = round(rect.left() + c * step)
        width = round(rect.left() + (c + 1) * step) - gap - left
        for value, color in sorted(((values[i], color) for i, color in series),
                                   key=lambda x: -x[0]) if values else ():
            h = min(rect.height(), max(1, round(value / top * rect.height())))
            if value > 0:
                shapes.append((color, QRectF(left, rect.bottom() - h, width, h)))


def _marks(rect, rows, space, top, zones):
    """Ряды секций снизу вверх: [(с какого значения горит, цвет зоны, верх, низ)]."""
    tall = (rect.height() + space) / rows
    need = [(r + .5) / rows * top for r in range(rows)]
    levels = [sum(x >= limit for limit in zones[0]) if zones else 0 for x in need]
    if zones:  # рядов мало: верхний всё равно красный, под ним жёлтый, но горят с тех же границ
        for lvl, r in (2, rows - 1), (1, rows - 2):
            if lvl not in levels:
                levels[r], need[r] = lvl, zones[0][lvl - 1]
    need[0] = top * .01  # малая нагрузка тоже видна
    return [(need[r], zones[1][levels[r]] if zones else None,
             round(rect.bottom() - (r + 1) * tall) + space, round(rect.bottom() - r * tall))
            for r in range(rows)]


def _sections(lit, unlit, rect, columns, series, top, gap, rows, space, zones):
    """Столбики из секций снизу вверх, как индикатор уровня. Негорящие секции чуть видны."""
    step = (rect.width() + gap) / len(columns)
    marks = _marks(rect, rows, space, top, zones)
    for c, values in enumerate(columns):
        left = round(rect.left() + c * step)
        width = round(rect.left() + (c + 1) * step) - gap - left
        # от меньшего к большему: нижние секции показывают меньшую из двух скоростей
        order = sorted((values[i], k, color) for k, (i, color) in enumerate(series)) \
            if values else ()
        for need, zone, y, bottom in marks:
            own = next((color for value, _, color in order if value >= need), None)
            box = QRectF(left, y, width, bottom - y)
            if own is None:
                unlit.setdefault((zone or FAR).rgb(), []).append(box)
            else:
                lit.setdefault((zone or own).rgb(), []).append(box)


def _paint(p, groups, alpha=255):
    p.setPen(Qt.NoPen)
    for rgb, boxes in groups.items():
        color = QColor(rgb)
        color.setAlpha(alpha)
        p.setBrush(color)
        p.drawRects(boxes)


def plot(p, rect, history, series, top=100, style="line", zones=None):
    """Один график на всю ширину."""
    if style in SECTIONS:
        count, rows, space, *_ = SECTIONS[style]
        lit, unlit = {}, {}
        _sections(lit, unlit, rect, history.columns(count), series, top, 2, rows, space, zones)
        _paint(p, unlit, 32)
        _paint(p, lit)
        return
    p.setPen(Qt.NoPen)
    p.setBrush(BACK)
    p.drawRoundedRect(rect, 3, 3)
    p.setPen(QPen(MIDDLE, 1))
    y = round(rect.center().y()) + .5
    p.drawLine(QPointF(rect.left() + 2, y), QPointF(rect.right() - 2, y))
    if style == "bars":
        shapes = []
        _bars(shapes, rect, history.columns(52), series, top, 1)
        p.setPen(Qt.NoPen)
        for color, box in shapes:
            p.fillRect(box, color)
        return
    for i, color in series:
        line(p, rect.adjusted(0, 2, 0, -2), history, i, top, color, style)


def cells(x, y, width, count):
    """Клетки для ядер: ряды ровные, до 8 в ряду, а если ядер очень много - до 16."""
    lines = math.ceil(count / (8 if count <= 32 else 16))
    across = math.ceil(count / lines)
    w = (width - (across - 1) * CELL_GAP) / across
    return [QRectF(x + i % across * (w + CELL_GAP), y + i // across * (CELL + CELL_GAP), w, CELL)
            for i in range(count)]


def cores(p, rects, history, color, style="line", zones=None):
    """По графику на ядро: значение i рисуется в клетке i."""
    if not rects:
        return
    if style in SECTIONS:
        *_, step, rows = SECTIONS[style]
        count = max(2, round((rects[0].width() + 1) / step))
        lit, unlit, columns = {}, {}, history.columns(count)
        for i, rect in enumerate(rects):
            _sections(lit, unlit, rect, columns, [(i, color)], 100, 1, rows, 1, zones)
        _paint(p, unlit, 32)
        _paint(p, lit)
        return
    columns = history.columns(max(2, round((rects[0].width() + 1) / 3))) \
        if style == "bars" else None
    for i, rect in enumerate(rects):
        p.setPen(Qt.NoPen)
        p.setBrush(BACK)
        p.drawRoundedRect(rect, 2, 2)
        if columns:
            shapes = []
            _bars(shapes, rect, columns, [(i, color)], 100, 1)
            for shade, box in shapes:
                p.fillRect(box, shade)
        else:
            line(p, rect.adjusted(0, 1.5, 0, -1.5), history, i, 100, color, style)
