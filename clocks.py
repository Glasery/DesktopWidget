"""Часы виджета: семь циферблатов со стрелками и два электронных.

Рисуют в точке (0, 0) - это середина верхнего края часов. ink - цвета темы:
text, dim, faint, halo, accent, solid.
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPen, QPolygonF

STYLES = (("classic", "Классические"), ("minimal", "Минимализм"), ("roman", "Римские цифры"),
          ("large", "Крупные цифры"), ("dots", "Точки"), ("light", "Светлый циферблат"),
          ("arcs", "Дуги"), ("digital", "Электронные, 24 часа"), ("ampm", "Электронные, AM/PM"))
DIAL, DIGITS, DATE = 144, 60, 20  # высота: циферблат, электронные, дата под ними
R = DIAL / 2
ROMAN = "I II III IV V VI VII VIII IX X XI XII".split()
NIGHT = QColor(28, 30, 34)  # стрелки и деления на светлом циферблате


def known(style):
    return style if style in dict(STYLES) else STYLES[0][0]


def electronic(style):
    return style in ("digital", "ampm")


def height(style, dated=False):
    return DIGITS + DATE * dated if electronic(style) else DIAL


def draw(p, style, now, ink, date=""):
    """date - строка под электронными часами; у циферблатов дата в подсказке."""
    p.save()
    if electronic(style):
        _digits(p, now, ink, style == "ampm", date)
    else:
        p.translate(0, R)
        FACES[style](p, ink)
        if style == "arcs":
            _arcs(p, now, ink)
        else:
            _hands(p, style, now, ink)
    p.restore()


# --- общее ----------------------------------------------------------------------
def font(px, weight=QFont.Normal, family="Segoe UI"):
    f = QFont(family)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def _ring(p, fill=QColor(255, 255, 255, 12), edge=QColor(255, 255, 255, 60)):
    p.setPen(QPen(edge, 1.5))
    p.setBrush(fill)
    p.drawEllipse(QPointF(0, 0), R - 1, R - 1)


def _ticks(p, count, look):
    """look(i) - (цвет, толщина, длина, отступ от края) или None, если деления нет."""
    for i in range(count):
        if mark := look(i):
            color, width, length, inset = mark
            p.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(0, -R + inset), QPointF(0, -R + inset + length))
        p.rotate(360 / count)


def _labels(p, names, at, f, color):
    """names: {час: надпись} на расстоянии at от центра."""
    p.setFont(f)
    p.setPen(color)
    for n, name in names.items():
        a = math.radians(30 * n)
        x, y = at * math.sin(a), -at * math.cos(a)
        p.drawText(QRectF(x - 20, y - 15, 40, 30), Qt.AlignCenter, name)


def _hand(p, angle, length, half, color, halo):
    """Гладкая стрелка: чуть сужается к концу, углы скруглены обводкой."""
    p.save()
    p.rotate(angle)
    tip = half * .45
    shape = QPolygonF([QPointF(-tip, -length), QPointF(tip, -length),
                       QPointF(half, 9), QPointF(-half, 9)])
    for c, width in (halo, 4.5), (color, 2):  # ореол отделяет стрелку от цифр
        p.setPen(QPen(c, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(c)
        p.drawPolygon(shape)
    p.restore()


def _hands(p, style, now, ink):
    hour, minute, wide = {"minimal": (.46, .80, .55), "light": (.50, .80, 1.5),
                          "large": (.40, .62, 1.15)}.get(style, (.50, .76, 1))
    color, halo = (NIGHT, QColor(236, 238, 240, 150)) if style == "light" else (ink.text, ink.halo)
    _hand(p, 30 * (now.hour % 12 + now.minute / 60), R * hour, 2.2 * wide, color, halo)
    _hand(p, 6 * now.minute, R * minute, 1.5 * wide, color, halo)
    p.setPen(Qt.NoPen)
    p.setBrush(ink.accent)
    p.drawRoundedRect(QRectF(-3.5, -3.5, 7, 7), 3.5, 3.5)


# --- циферблаты -----------------------------------------------------------------
def _classic(p, ink):
    _ring(p)
    _ticks(p, 60, lambda i: (ink.faint, 1, 2, 5) if i % 5 else (ink.text, 2, 5, 5))
    _labels(p, {n: str(n) for n in range(1, 13)}, R - 20, font(15), ink.text)


def _minimal(p, ink):
    _ticks(p, 12, lambda i: (ink.dim, 1.5, 6, 4) if i % 3 else (ink.text, 2.5, 12, 4))


def _roman(p, ink):
    _ring(p)
    _ring(p, Qt.NoBrush, QColor(255, 255, 255, 25))
    p.setPen(QPen(QColor(255, 255, 255, 35), 1))
    p.drawEllipse(QPointF(0, 0), R - 9, R - 9)
    _ticks(p, 60, lambda i: (ink.faint, 1, 3, 4) if i % 5 else (ink.text, 1.8, 3, 4))
    _labels(p, {n: ROMAN[n - 1] for n in range(1, 13)}, R - 21,
            font(13, family="Georgia"), ink.text)


def _large(p, ink):
    _ring(p)
    _ticks(p, 12, lambda i: (ink.dim, 2, 5, 7) if i % 3 else None)
    _labels(p, {n: str(n) for n in (3, 6, 9, 12)}, R - 19, font(24, QFont.DemiBold), ink.text)


def _dots(p, ink):
    _ring(p)
    p.setPen(Qt.NoPen)
    for i in range(12):
        main = i % 3 == 0
        p.setBrush(ink.accent if main else ink.dim)
        p.drawEllipse(QPointF(0, -R + 13), *(2 * [3.6 if main else 2]))
        p.rotate(30)


def _light(p, ink):
    _ring(p, QColor(222, 224, 227), QColor(255, 255, 255, 90))
    _ticks(p, 60, lambda i: (QColor(28, 30, 34, 130), 1, 3, 6) if i % 5
           else (NIGHT, 3 if i % 15 else 4, 8 if i % 15 else 13, 7))


def _arcs_face(p, ink):
    p.setBrush(Qt.NoBrush)
    for r in R - 7, R - 23:
        p.setPen(QPen(QColor(255, 255, 255, 24), 9))
        p.drawEllipse(QPointF(0, 0), r, r)


FACES = {"classic": _classic, "minimal": _minimal, "roman": _roman, "large": _large,
         "dots": _dots, "light": _light, "arcs": _arcs_face}


def _arcs(p, now, ink):
    """Внешняя дуга - минуты, внутренняя - часы; время цифрами в середине."""
    for r, part, color in ((R - 7, now.minute / 60, ink.accent),
                           (R - 23, (now.hour % 12 + now.minute / 60) / 12, ink.text)):
        if part:
            p.setPen(QPen(color, 9, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), 90 * 16, round(-part * 360 * 16))
    p.setPen(ink.text)
    p.setFont(font(24, QFont.DemiBold))
    p.drawText(QRectF(-40, -20, 80, 40), Qt.AlignCenter, f"{now:%H:%M}")


# --- электронные ----------------------------------------------------------------
def _digits(p, now, ink, half_day, date):
    main, small = font(52, QFont.Light), font(16, QFont.DemiBold)
    time = f"{now.hour % 12 or 12}:{now:%M}" if half_day else f"{now:%H:%M}"
    tail = ("AM" if now.hour < 12 else "PM") if half_day else ""
    w = QFontMetricsF(main).horizontalAdvance(time)
    tw = QFontMetricsF(small).horizontalAdvance(tail) + 6 if tail else 0
    x = -(w + tw) / 2
    p.setFont(main)
    p.setPen(ink.text)
    p.drawText(QPointF(x, 47), time)
    if tail:
        p.setFont(small)
        p.setPen(ink.accent)
        p.drawText(QPointF(x + w + 6, 47), tail)
    if date:
        p.setFont(font(13))
        p.setPen(ink.dim)
        p.drawText(QRectF(-110, DIGITS - 2, 220, DATE), Qt.AlignCenter, date)
