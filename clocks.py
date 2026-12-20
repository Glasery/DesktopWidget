"""Часы виджета: циферблаты со стрелками, в том числе с табло внутри, и электронные.

Рисуют в точке (0, 0) - это середина верхнего края часов. ink - цвета темы:
text, dim, faint, halo, accent, solid.
"""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPen, QPolygonF

import panels
import rims
from panels import AMBER, METAL, RED, faded, font, plate, seven

STYLES = (("classic", "Классические"), ("minimal", "Минимализм"), ("roman", "Римские цифры"),
          ("large", "Крупные цифры"), ("dots", "Точки"), ("light", "Светлый циферблат"),
          ("arcs", "Дуги"), ("tacho", "Тахометр из секций"), ("sport", "Спортивный прибор"),
          ("duo", "Стрелки и табло"), ("duo_light", "Светлые с табло"),
          ("duo_center", "Стрелки по краю"), ("rim_drops", "Капли на кольце"),
          ("rim_beads", "Кольцо точек"), ("rim_bare", "Без обода"), ("rim_rally", "Тахометр"),
          ("digital", "Электронные, 24 часа"), ("ampm", "Электронные, AM/PM"),
          ("board_green", "Табло, зелёное"), ("board_red", "Табло, красное"),
          ("board", "Табло в цвет темы"), ("alarm_green", "Будильник, зелёный"),
          ("alarm_red", "Будильник, красный"), ("alarm_cyan", "Будильник, бирюзовый"),
          ("alarm", "Будильник в цвет темы"),
          ("bricks", "Крупные секции"), ("bricks_fine", "Мелкие секции и секунды"),
          ("nixie", "Ламповые"))
LIVE = ("bricks_fine",)  # показывают секунды, поэтому рисуются каждую секунду
GROUPS = "tacho", "digital"  # перед ними в меню черта
CENTER = "duo_center", *rims.RIMS  # время в центре, стрелки у края: в своём подменю
DIAL, DIGITS, DATE = 144, 60, 20  # высота: циферблат, электронные, дата под ними
R = DIAL / 2
ROMAN = "I II III IV V VI VII VIII IX X XI XII".split()
NIGHT = QColor(28, 30, 34)  # стрелки и деления на светлом циферблате


def known(style):
    return style if style in dict(STYLES) else STYLES[0][0]


def electronic(style):
    return style in ("digital", "ampm") or style in panels.PANELS


def height(style, dated=False):
    if not electronic(style):
        return DIAL
    return (panels.PANELS[style][2] if style in panels.PANELS else DIGITS) + DATE * dated


def draw(p, style, now, ink, date=""):
    """date - строка под электронными часами; у циферблатов дата в подсказке."""
    p.save()
    if style in panels.PANELS:
        paint, color, tall = panels.PANELS[style]
        paint(p, now, color or ink.accent)
        _date(p, tall, date, ink)
    elif electronic(style):
        _digits(p, now, ink, style == "ampm", date)
    else:
        p.translate(0, R)
        if style in GAUGES:
            GAUGES[style](p, now, ink)
            return p.restore()
        FACES[style](p, ink)
        if style == "arcs":
            _arcs(p, now, ink)
        else:
            _hands(p, style, now, ink)
    p.restore()


# --- общее ----------------------------------------------------------------------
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


# --- приборы --------------------------------------------------------------------
def _needle(p, angle, length, half, color, tail=12):
    """Стрелка прибора: острая, с коротким хвостом."""
    p.save()
    p.rotate(angle)
    p.setPen(QPen(QColor(0, 0, 0, 110), 1))
    p.setBrush(color)
    p.drawPolygon(QPolygonF([QPointF(-.6, -length), QPointF(.6, -length),
                             QPointF(half, 0), QPointF(half * .8, tail),
                             QPointF(-half * .8, tail), QPointF(-half, 0)]))
    p.restore()


def _needles(p, now, color, hour=34, minute=52):
    _needle(p, 30 * (now.hour % 12 + now.minute / 60), hour, 3.6, color)
    _needle(p, 6 * now.minute, minute, 2.7, RED)
    p.setPen(QPen(METAL, 1))
    p.setBrush(QColor(34, 36, 41))
    p.drawEllipse(QPointF(0, 0), 6, 6)


def _tacho(p, now, ink):
    """По секции на минуту: горят те, что прошли. Последние двадцать минут - жёлтые и красные."""
    p.setPen(Qt.NoPen)
    for i in range(60):
        zone = RED if i >= 50 else AMBER if i >= 40 else None
        p.setBrush((zone or ink.accent) if i < now.minute else
                   faded(zone, 48) if zone else faded(ink.text, 28))
        p.save()
        p.rotate(6 * i + 3)
        p.drawRect(QRectF(-2.3, -R + 1, 4.6, 10))
        p.restore()
    _ticks(p, 12, lambda i: (ink.dim, 1.5, 4, 16) if i % 3 else (ink.text, 2, 6, 16))
    _labels(p, {n: str(n) for n in range(1, 13)}, R - 31, font(13, QFont.DemiBold), ink.text)
    _needles(p, now, ink.text, 30, 50)


def _sport(p, now, ink):
    """Сплошная дуга минут с красной зоной и наклонные цифры."""
    p.setBrush(Qt.NoBrush)
    r, box = R - 5, QRectF(5 - R, 5 - R, DIAL - 10, DIAL - 10)
    for start, end, color in ((0, 60, faded(ink.text, 26)), (50, 60, faded(RED, 100)),
                              (0, min(now.minute, 50), ink.accent), (50, now.minute, RED)):
        if end > start:
            p.setPen(QPen(color, 7, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(box, (90 - 6 * start) * 16, -6 * (end - start) * 16)
    _ticks(p, 60, lambda i: (ink.faint, 1, 3, 12) if i % 5 else
           (RED if i >= 50 else ink.text, 2, 6, 12))
    f = font(17, QFont.Bold)
    f.setItalic(True)
    _labels(p, {n: str(n) for n in (3, 6, 9, 12)}, r - 27, f, ink.text)
    _needles(p, now, ink.text, 33, 54)


def _screen(p, rect, back, edge):
    p.setPen(QPen(edge, 1))
    p.setBrush(back)
    p.drawRoundedRect(rect, 3, 3)


def _duo(p, now, ink, light=False):
    """Обычные часы с маленьким табло: сверху число, снизу время."""
    color = NIGHT if light else ink.text
    plate(p, R - 1, light)
    _ticks(p, 60, lambda i: (faded(color, 120), 1, 3, 5) if i % 5 else
           (color, 2.5 if i % 15 else 3.5, 8, 5))
    _labels(p, {n: str(n) for n in (3, 9, 12)}, R - 25, font(17, QFont.DemiBold), color)
    back, lit = (QColor(172, 184, 164), NIGHT) if light else (QColor(8, 10, 12), ink.accent)
    _screen(p, QRectF(-25, 22, 50, 22), back, faded(color, 90))
    seven(p, 25.5, f"{now:%H:%M}", 8.6, 15, 2.1, 2.9, lit, dim=16 if light else 28)
    _needles(p, now, color, 33, 54)


def _duo_center(p, now, ink):
    """Время в центре крупно, а стрелки идут по краю и его не закрывают."""
    plate(p, R - 1)
    _ticks(p, 60, lambda i: (ink.faint, 1, 3, 4) if i % 5 else (ink.text, 2, 6, 4))
    _labels(p, {n: str(n) for n in range(1, 13)}, R - 19, font(12, QFont.DemiBold), ink.dim)
    _screen(p, QRectF(-38, -17, 76, 34), QColor(8, 10, 12), faded(ink.text, 70))
    seven(p, -11.5, f"{now:%H:%M}", 13.4, 23, 3.1, 4.4, ink.accent, dim=26)
    for angle, inner, outer, half, color in (
            (30 * (now.hour % 12 + now.minute / 60), 41, 56, 5, ink.text),
            (6 * now.minute, 41, 69, 3, RED)):
        p.save()
        p.rotate(angle)
        p.setPen(QPen(QColor(0, 0, 0, 130), 1))
        p.setBrush(color)
        p.drawPolygon(QPolygonF([QPointF(0, -outer), QPointF(half, -inner), QPointF(-half, -inner)]))
        p.restore()


GAUGES = {**rims.RIMS, "tacho": _tacho, "sport": _sport, "duo": _duo, "duo_center": _duo_center,
          "duo_light": lambda p, now, ink: _duo(p, now, ink, True)}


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
    _date(p, DIGITS, date, ink)


def _date(p, y, date, ink):
    if date:
        p.setFont(font(13))
        p.setPen(ink.dim)
        p.drawText(QRectF(-110, y - 2, 220, DATE), Qt.AlignCenter, date)
