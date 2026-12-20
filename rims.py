"""Часы со временем в центре: стрелки закреплены на ободе и смотрят внутрь.

Рисуют вокруг точки (0, 0), внешний радиус 72.
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainterPath, QPen, QPolygonF, QTransform

from panels import FINE, RED, faded, font

NIGHT, WHITE = QColor(28, 30, 34), QColor(244, 245, 247)
LCD = *FINE[:3], "11111000100010000010000011000101110", *FINE[4:]  # у тройки прямой верх


# --- общее ----------------------------------------------------------------------
def _numbers(p, at, f, color):
    p.setFont(f)
    p.setPen(color)
    for n in range(1, 13):
        a = math.radians(30 * n)
        p.drawText(QRectF(at * math.sin(a) - 15, -at * math.cos(a) - 10, 30, 20),
                   Qt.AlignCenter, str(n))


def _hands(p, now, hour, minute, edge, numbers=None):
    """hour и minute - (контур стрелки, направленной вверх, цвет). Минутная сверху.
    Цифры, на которые легла стрелка, видны на ней цветом потемнее или посветлее."""
    for angle, (path, color) in ((30 * (now.hour % 12 + now.minute / 60), hour),
                                 (6 * now.minute, minute)):
        path = QTransform().rotate(angle).map(path)
        p.setPen(QPen(edge, 1.5))
        p.setBrush(color)
        p.drawPath(path)
        if numbers:
            p.save()
            p.setClipPath(path, Qt.IntersectClip)
            numbers(NIGHT if color.lightness() > 110 else WHITE)
            p.restore()


def _drop(outer, inner, half):
    """Капля: скруглённый кончик внутри, широкий конец у обода."""
    path, depth = QPainterPath(QPointF(-half, -outer)), outer - inner
    path.cubicTo(QPointF(-half * .62, -outer + depth * .55), QPointF(-half * .62, -inner),
                 QPointF(0, -inner))
    path.cubicTo(QPointF(half * .62, -inner), QPointF(half * .62, -outer + depth * .55),
                 QPointF(half, -outer))
    path.closeSubpath()
    return path


def _blade(outer, inner, half):
    """Острая стрелка прибора: широкая у обода, остриём к центру."""
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(-half, -outer), QPointF(half, -outer),
                               QPointF(.7, -inner), QPointF(-.7, -inner)]))
    path.closeSubpath()
    return path


def _bar(outer, inner, half):
    path = QPainterPath()
    path.addRoundedRect(QRectF(-half, -outer, 2 * half, outer - inner), half, half)
    return path


def _time(p, now, f, color):
    p.setFont(f)
    p.setPen(color)
    p.drawText(QRectF(-50, -30, 100, 60), Qt.AlignCenter, f"{now:%H:%M}")


def _cells(now, font57, space, colon):
    """Время в сетке 5 x 7: горящие и погасшие клетки (столбец, строка) и ширина всего."""
    lit, unlit, x = [], [], 0
    for i, n in enumerate(f"{now:%H%M}"):
        for k, on in enumerate(font57[int(n)]):
            (lit if on == "1" else unlit).append((x + k % 5, k // 5))
        x += 5 + (colon if i == 1 else space)
        if i == 1:
            lit += [(x - (colon + 1) / 2, row) for row in (2, 4)]
    return lit, unlit, x - space


def _board(p, now, color):
    """Точечное табло: круглые лампочки, погасшие чуть видны."""
    lit, unlit, wide = _cells(now, FINE, .7, 2)
    for cells, shade, size in ((unlit, faded(WHITE, 26), 1.7), (lit, faded(color, 70), 3.6),
                               (lit, color, 2.3)):
        p.setPen(QPen(shade, size, Qt.SolidLine, Qt.RoundCap))
        p.drawPoints([QPointF(3 * (x - (wide - 1) / 2), 3 * y - 9) for x, y in cells])


def _screen(p, now, color):
    """Матричный экран автомобильной приборки: линия в одну точку, точки почти вплотную."""
    lit, _, wide = _cells(now, LCD, 1, 3)
    boxes = [QRectF(2.5 * (x - wide / 2), 3 * y - 11, 2.1, 2.6) for x, y in lit]
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(faded(color, 40), 1.6))
    p.drawRects(boxes)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRects(boxes)


# --- стили ----------------------------------------------------------------------
def drops(p, now, ink):
    """Кольцо, сплошные капли и точечное табло."""
    p.setPen(QPen(faded(ink.text, 46), 7))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(0, 0), 64, 64)
    _board(p, now, ink.accent)
    _hands(p, now, (_drop(69, 49, 7.5), ink.text), (_drop(69, 37, 3.4), ink.accent), ink.halo)


def beads(p, now, ink):
    """Кольцо точек, пройденные минуты цветные; стрелки - скруглённые полоски."""
    for i in range(60):
        p.setPen(QPen(ink.accent if i <= now.minute else faded(ink.text, 60),
                      2.4 if i % 5 else 4.2, Qt.SolidLine, Qt.RoundCap))
        p.drawPoint(QPointF(0, -63))
        p.rotate(6)
    _time(p, now, font(25, QFont.Light), ink.text)
    _hands(p, now, (_bar(71, 48, 3.5), ink.text), (_bar(71, 38, 1.5), ink.accent), ink.halo)


def bare(p, now, ink):
    """Без обода: по кругу одни цифры."""
    _time(p, now, font(26, QFont.Light), ink.text)

    def numbers(color):
        _numbers(p, 63, font(12), color)
    numbers(ink.dim)
    _hands(p, now, (_blade(71, 46, 6.5), ink.text), (_blade(71, 37, 3.2), ink.accent), ink.halo,
           numbers)


def rally(p, now, ink):
    """Тахометр: по секции на минуту, горят те, что прошли, а время - как на экране приборки."""
    p.setPen(Qt.NoPen)
    for i in range(60):
        p.setBrush(ink.accent if i < now.minute else faded(ink.text, 28))
        p.save()
        p.rotate(6 * i + 3)
        p.drawRect(QRectF(-2.1, -66, 4.2, 9))
        p.restore()
    _screen(p, now, ink.accent)
    _hands(p, now, (_blade(71, 46, 7), ink.text), (_blade(71, 41, 3), RED), ink.halo)


RIMS = {"rim_drops": drops, "rim_beads": beads, "rim_bare": bare, "rim_rally": rally}
