"""Электронные часы: точечное табло, будильник, цифры из секций и лампы.

Рисуют в точке (0, 0) - это середина верхнего края часов."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPolygonF, QRadialGradient)

GREEN, RED, CYAN = QColor(60, 235, 150), QColor(255, 62, 48), QColor(96, 240, 225)
LED_GREEN = QColor(82, 165, 50)  # тёплый и неяркий, как у старых светодиодных часов
GLASS, WHITE = QColor(5, 9, 9), QColor(255, 255, 255)
SEGMENTS = "abcdef", "bc", "abged", "abgcd", "fgbc", "afgcd", "afgedc", "abc", "abcdefg", "abcdfg"
METAL, AMBER = QColor(150, 156, 164), QColor(255, 176, 46)


def faded(color, alpha):
    color = QColor(color)
    color.setAlpha(alpha)
    return color


def font(px, weight=QFont.Normal, family="Segoe UI"):
    f = QFont(family)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def plate(p, r, light=False):
    """Выпуклый циферблат с металлическим ободком."""
    g = QRadialGradient(0, -r * .3, r * 1.5)
    g.setColorAt(0, QColor(246, 246, 242) if light else QColor(58, 62, 68))
    g.setColorAt(1, QColor(186, 188, 190) if light else QColor(14, 15, 18))
    p.setPen(QPen(METAL, 1.6))
    p.setBrush(g)
    p.drawEllipse(QPointF(0, 0), r, r)


def glass(p, w, h, y=2, radius=6):
    p.setPen(Qt.NoPen)
    p.setBrush(GLASS)
    p.drawRoundedRect(QRectF(-w / 2, y, w, h), radius, radius)


# --- точечное табло ---------------------------------------------------------------
def _dots():
    """Точки каждого сегмента в сетке 7 x 12: линии в две точки, углы срезаны."""
    across = {s: [(c, r) for r in rows for c in range(1, 6)]
              for s, rows in (("a", (0, 1)), ("g", (5, 6)), ("d", (10, 11)))}
    down = {s: [(c, r) for r in rows for c in columns] for s, rows, columns in (
        ("f", range(1, 6), (0, 1)), ("b", range(1, 6), (5, 6)),
        ("e", range(6, 11), (0, 1)), ("c", range(6, 11), (5, 6)))}
    return {**across, **down}


DOTS = _dots()
GRID = sorted({dot for dots in DOTS.values() for dot in dots})


def board(p, now, color):
    step, gap, colon = 3.9, 11, 19
    digit = 6 * step
    total = 4 * digit + 2 * gap + colon
    glass(p, total + 26, 62)
    x, top, lit, unlit = -total / 2, 2 + (62 - 11 * step) / 2, [], []
    for i, n in enumerate(f"{now:%H%M}"):
        on = {dot for s in SEGMENTS[int(n)] for dot in DOTS[s]}
        for dot in GRID:
            (lit if dot in on else unlit).append(QPointF(x + dot[0] * step, top + dot[1] * step))
        x += digit + (colon if i == 1 else gap)
        if i == 1:
            lit += [QPointF(x - colon / 2 + (c - .5) * step, top + r * step)
                    for c in (0, 1) for r in (3, 4, 7, 8)]
    for dots, shade, size in ((unlit, faded(color, 38), 2.5), (lit, faded(color, 60), 4.6),
                              (lit, color, 2.9)):
        p.setPen(QPen(shade, size, Qt.SolidLine, Qt.RoundCap))
        p.drawPoints(dots)


# --- семь сегментов ---------------------------------------------------------------
def _segments(w, h, t):
    """Многоугольники сегментов: t - толщина, между ними тонкий зазор."""
    e, m = .7, h / 2

    def flat(y):
        return QPolygonF([QPointF(*at) for at in (
            (e + t / 2, y), (e + t, y - t / 2), (w - e - t, y - t / 2),
            (w - e - t / 2, y), (w - e - t, y + t / 2), (e + t, y + t / 2))])

    def tall(x, a, b):
        return QPolygonF([QPointF(*at) for at in (
            (x, a + e + t / 2), (x + t / 2, a + e + t), (x + t / 2, b - e - t),
            (x, b - e - t / 2), (x - t / 2, b - e - t), (x - t / 2, a + e + t))])

    left, right, top, low = t / 2, w - t / 2, (0, m + t / 2), (m - t / 2, h)
    return {"a": flat(t / 2), "g": flat(m), "d": flat(h - t / 2), "f": tall(left, *top),
            "b": tall(right, *top), "e": tall(left, *low), "c": tall(right, *low)}


def seven(p, y, text, w, h, t, space, color, glow=False, dim=24):
    """Время по центру в строке y. Негорящие сегменты чуть видны, как у настоящих."""
    shapes, size = _segments(w, h, t), {":": t}
    total = sum(size.get(c, w) + space for c in text) - space
    p.save()
    p.translate(-total / 2 - .045 * h, y + h)
    p.shear(-.09, 0)
    p.translate(0, -h)
    for c in text:
        if c == ":":
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            for at in .3, .7:
                p.drawRoundedRect(QRectF(0, h * at - t / 2, t, t), 1, 1)
        else:
            on = [shapes[s] for s in SEGMENTS[int(c)]]
            if glow:
                p.setPen(QPen(faded(color, 48), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.setBrush(Qt.NoBrush)
                for shape in on:
                    p.drawPolygon(shape)
            p.setPen(Qt.NoPen)
            for shape in shapes.values():
                p.setBrush(color if shape in on else faded(color, dim))
                p.drawPolygon(shape)
        p.translate(size.get(c, w) + space, 0)
    p.restore()


def alarm(p, now, color):
    glass(p, 164, 60, radius=8)
    seven(p, 10, f"{now:%H:%M}", 26, 44, 5.4, 8.5, color, glow=True)


# --- цифры из секций --------------------------------------------------------------
COARSE = ("111101101101111", "010110010010111", "111001111100111", "111001111001111",
          "101101111001001", "111100111001111", "111100111101111", "111001001001001",
          "111101111101111", "111101111001111")
FINE = ("01110100011000110001100011000101110", "00100011000010000100001000010001110",
        "01110100010000100010001000100011111", "11110000010000101110000010000111110",
        "00010001100101010010111110001000010", "11111100001111000001000011000101110",
        "01110100001000011110100011000101110", "11111000010001000100001000010000100",
        "01110100011000101110100011000101110", "01110100011000101111000010000101110")


def bricks(p, now, color, fine=False):
    columns, w, h, gap, digits = (5, 4.6, 5, 1.3, FINE) if fine else (3, 8.6, 7.6, 2, COARSE)
    wide, colon, top = columns * (w + gap) - gap, w + 18, 5
    total = 4 * wide + 18 + colon
    x, lit, unlit = -total / 2, [], []
    for i, n in enumerate(f"{now:%H%M}"):
        for k, on in enumerate(digits[int(n)]):
            (lit if on == "1" else unlit).append(QRectF(
                x + k % columns * (w + gap), top + k // columns * (h + gap), w, h))
        x += wide + (colon if i == 1 else 9)
        if i == 1:
            lit += [QRectF(x - (colon + w) / 2, top + r * (h + gap), w, h)
                    for r in ((2, 4) if fine else (1, 3))]
    p.setPen(Qt.NoPen)
    for boxes, shade in (unlit, faded(WHITE, 20)), (lit, color):
        p.setBrush(shade)
        p.drawRects(boxes)
    if fine:  # секунды: секция на две, на нечётной она горит вполсилы; последние десять красные
        size = (total + 1.5) / 30
        for i in range(30):
            late, gone = i >= 25, now.second - 2 * i
            shade = RED if late else color
            p.setBrush(shade if gone > 1 else faded(shade, 130) if gone == 1 else
                       faded(RED, 40) if late else faded(WHITE, 22))
            p.drawRect(QRectF(-total / 2 + i * size, top + 7 * (h + gap) + 4, size - 1.5, 5))


# --- лампы --------------------------------------------------------------------------
NEON, CORE = QColor(255, 112, 24), QColor(255, 214, 150)
SCENERY = .4  # насколько видны колбы и корпус: главное здесь цифры


def _wire(text, box):
    """Цифра из тонкой проволоки, вписанная в box по высоте и ширине."""
    f = QFont("Segoe UI")
    f.setPixelSize(60)
    f.setWeight(QFont.Light)
    path = QPainterPath()
    path.addText(0, 0, f, text)
    r = path.boundingRect()
    w = min(box.width(), r.width() * .9 * box.height() / r.height())
    path.translate(-r.center().x(), -r.center().y())
    return path, w / r.width(), box.height() / r.height()


_lamps = {}  # (время, масштаб): готовая картинка, только последняя


def nixie(p, now, _color=None):
    """Газоразрядные индикаторы. Рисовать их дольше всех часов, поэтому - раз в минуту."""
    t, text = p.deviceTransform(), f"{now:%H%M}"
    k = t.m11()
    if (text, k) not in _lamps:
        image = _layer(k, lambda q: _scenery(q, _tubes()))
        lit = _layer(k, lambda q: _lit(q, _tubes(), text))
        q = QPainter(image)
        # приглушаем готовый слой целиком, чтобы детали не просвечивали друг сквозь друга
        q.setCompositionMode(QPainter.CompositionMode_DestinationIn)
        q.fillRect(image.rect(), faded(WHITE, round(255 * SCENERY)))
        q.setCompositionMode(QPainter.CompositionMode_SourceOver)
        q.drawImage(0, 0, lit)
        q.end()
        _lamps.clear()
        _lamps[text, k] = image
    image = _lamps[text, k]
    # ровно по точкам экрана, иначе картинка чуть размоется
    x, y = round(t.dx() - 88 * k), round(t.dy())
    p.drawImage(QRectF((x - t.dx()) / k, (y - t.dy()) / k, image.width() / k, image.height() / k),
                image)


def _shade(x1, y1, x2, y2, *stops):
    """Плавный переход: stops - (место от 0 до 1, красный, зелёный, синий[, непрозрачность])."""
    g = QLinearGradient(x1, y1, x2, y2)
    for at, *color in stops:
        g.setColorAt(at, QColor(*color))
    return g


def _layer(k, paint):
    image = QImage(math.ceil(176 * k), math.ceil(83 * k), QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    q = QPainter(image)
    q.setRenderHint(QPainter.Antialiasing)
    q.scale(k, k)
    q.translate(88, 0)
    paint(q)
    q.end()
    return image


def _tubes():
    w, gap, colon = 34, 4, 13
    x, tubes = -(4 * w + 2 * gap + colon) / 2, []
    for i in range(4):
        tubes.append(QRectF(x, 1, w, 59))
        x += w + (colon if i == 1 else gap)
    return tubes


def _scenery(p, tubes):
    _case(p, tubes)
    for box in tubes:
        _socket(p, box)
        _tube(p, box)


def _lit(p, tubes, text):
    """Светящиеся цифры и двоеточие."""
    for box, digit in zip(tubes, text):
        _figure(p, box, digit, (8, faded(NEON, 34)), (5, faded(NEON, 80)), (2.6, NEON), (1, CORE))
    middle = (tubes[1].right() + tubes[2].left()) / 2
    for y in 24, 41:
        for size, shade in (9, faded(NEON, 50)), (5.5, NEON), (2.4, CORE):
            p.setPen(QPen(shade, size, Qt.SolidLine, Qt.RoundCap))
            p.drawPoint(QPointF(middle, y))


def _figure(p, box, digit, *pens):
    """Цифра из проволоки; pens - (толщина, цвет) от свечения к самой проволоке."""
    spot = QRectF(box.center().x() - 9.5, box.center().y() - 19.5, 19, 36)
    path, kx, ky = _wire(digit, spot)
    p.save()
    p.translate(spot.center())
    p.scale(kx, ky)
    p.setBrush(Qt.NoBrush)
    for size, color in pens:
        p.setPen(QPen(color, size / math.sqrt(kx * ky), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
    p.restore()


def _case(p, tubes):
    """Корпус из ореха: видны верхняя грань и передняя стенка с латунной полоской и ножками."""
    p.setPen(Qt.NoPen)
    p.setBrush(_shade(0, 77, 0, 81, (0, 30, 24, 20), (1, 12, 10, 9)))
    for x in -70, 70:
        p.drawRoundedRect(QRectF(x - 8, 76, 16, 5), 1.5, 1.5)
    top = QPolygonF([QPointF(-80, 57), QPointF(80, 57), QPointF(87, 65), QPointF(-87, 65)])
    p.setBrush(_shade(0, 57, 0, 65, (0, 44, 26, 15), (1, 104, 64, 36)))
    p.drawPolygon(top)
    p.save()  # лампы отсвечивают на лаке
    path = QPainterPath()
    path.addPolygon(top)
    p.setClipPath(path, Qt.IntersectClip)
    for box in tubes:
        for width, alpha in (22, 30), (14, 45):
            p.setBrush(faded(NEON, alpha))
            p.drawEllipse(QPointF(box.center().x(), 63), width, 4)
    p.restore()
    front = QRectF(-87, 65, 174, 13)
    p.setBrush(_shade(0, 65, 0, 78, (0, 128, 80, 46), (.12, 98, 59, 33), (.6, 74, 43, 23),
                      (1, 38, 21, 11)))
    p.drawRoundedRect(front, 2.5, 2.5)
    p.setBrush(_shade(-87, 0, 87, 0, (0, 0, 0, 0, 90), (.08, 0, 0, 0, 0), (.92, 0, 0, 0, 0),
                      (1, 0, 0, 0, 90)))  # к краям темнее, как у скруглённого бруска
    p.drawRoundedRect(front, 2.5, 2.5)
    for y, bend, alpha in (68.2, .5, 34), (74, -.6, 42), (76, .4, 30):  # волокна дерева
        line = QPainterPath(QPointF(-84, y))
        line.cubicTo(QPointF(-30, y + 2 * bend), QPointF(25, y - 2 * bend), QPointF(84, y + bend))
        p.setPen(QPen(QColor(24, 12, 5, alpha + 30), .6))
        p.setBrush(Qt.NoBrush)
        p.drawPath(line)
    p.setPen(Qt.NoPen)
    p.setBrush(_shade(-84, 0, 84, 0, (0, 120, 84, 38), (.3, 226, 184, 104), (.5, 250, 218, 146),
                      (.7, 226, 184, 104), (1, 120, 84, 38)))
    p.drawRect(QRectF(-84, 70.6, 168, 1.3))
    p.setPen(QPen(QColor(236, 178, 120, 120), .7))  # блик на ребре
    p.drawLine(QPointF(-85, 65.3), QPointF(85, 65.3))


def _socket(p, box):
    """Цоколь: тёмный карболит с латунным кольцом, в который вставлена колба."""
    c, left, right = box.center().x(), box.left() + 1, box.right() - 1
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 110))
    p.drawEllipse(QPointF(c, 63.2), 18, 2.6)
    body = QPainterPath(QPointF(left, 55))
    body.lineTo(left - .5, 61)
    body.quadTo(QPointF(c, 65.4), QPointF(right + .5, 61))
    body.lineTo(right, 55)
    body.closeSubpath()
    p.setBrush(_shade(left, 0, right, 0, (0, 14, 12, 12), (.25, 78, 70, 66), (.45, 40, 35, 33),
                      (1, 10, 9, 9)))
    p.drawPath(body)


def _ring(p, box):
    """Латунное кольцо поверх нижнего края колбы."""
    left, right, c = box.left() + .5, box.right() - .5, box.center().x()
    ring = QPainterPath(QPointF(left, 53.4))
    ring.quadTo(QPointF(c, 57.2), QPointF(right, 53.4))
    ring.lineTo(right, 56)
    ring.quadTo(QPointF(c, 59.8), QPointF(left, 56))
    ring.closeSubpath()
    p.setPen(Qt.NoPen)
    p.setBrush(_shade(left, 0, right, 0, (0, 92, 62, 28), (.22, 246, 212, 140), (.4, 186, 138, 66),
                      (.75, 140, 98, 44), (1, 74, 48, 22)))
    p.drawPath(ring)


def _tube(p, box):
    """Стеклянная колба с сеткой, выводами и погасшей цифрой."""
    c, r = box.center(), box.width() / 2
    bulb = QPainterPath()
    bulb.addRoundedRect(box.adjusted(0, 0, 0, 12), r, r)
    body = QPainterPath()
    body.addRect(box.adjusted(0, 0, 0, -3))
    bulb = bulb.intersected(body)
    back = QLinearGradient(box.left(), 0, box.right(), 0)
    for at, color in (0, (58, 44, 38)), (.18, (24, 16, 14)), (.82, (24, 16, 14)), (1, (50, 38, 34)):
        back.setColorAt(at, QColor(*color))
    p.setPen(QPen(QColor(190, 170, 160, 110), 1))
    p.setBrush(back)
    p.drawPath(bulb)
    p.save()
    p.setClipPath(bulb, Qt.IntersectClip)
    p.setPen(QPen(QColor(210, 170, 140, 20), .7))  # сетка анода
    for k in range(-4, 16):
        y = box.top() + k * 5
        p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y + 18))
        p.drawLine(QPointF(box.left(), y + 18), QPointF(box.right(), y))
    for k in range(-3, 4):  # выводы у дна
        p.setPen(QPen(QColor(190, 180, 170, 110), .7))
        p.drawLine(QPointF(c.x() + 2.2 * k, box.bottom() - 11), QPointF(c.x() + 3.6 * k, box.bottom()))
    p.setPen(Qt.NoPen)
    warm = QColor(255, 110, 30, 26)
    p.setBrush(warm)
    p.drawEllipse(c, r, 25)
    _figure(p, box, "8", (1, QColor(200, 150, 120, 34)))
    p.restore()
    p.setPen(QPen(QColor(255, 255, 255, 70), 1.6, Qt.SolidLine, Qt.RoundCap))  # блик
    p.drawLine(QPointF(box.left() + 5, box.top() + 16), QPointF(box.left() + 5, box.bottom() - 18))
    _ring(p, box)


# Вид: (рисует, цвет или None - в цвет темы, высота)
PANELS = {"board": (board, None, 64), "board_green": (board, GREEN, 64),
          "board_red": (board, RED, 64), "alarm": (alarm, None, 62),
          "alarm_green": (alarm, LED_GREEN, 62), "alarm_red": (alarm, RED, 62),
          "alarm_cyan": (alarm, CYAN, 62),
          "bricks": (bricks, None, 54),
          "bricks_fine": (lambda p, now, color: bricks(p, now, color, True), None, 60),
          "nixie": (nixie, NEON, 81)}
