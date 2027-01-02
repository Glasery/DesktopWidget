"""Виджет рабочего стола: часы, календарь, процессор, память, видеокарта, сеть, звук.

Перетаскивается мышью (временно, до возврата на место), щелчок по часам раскрывает календарь, правая кнопка - меню.
"""
import ctypes as C
import math
import os
import re
import subprocess
import sys
import threading
import time
import winreg
from collections import defaultdict
from ctypes import wintypes as W
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import lang
import settings
from lang import num, tr

try:
    from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal, Slot
    from PySide6.QtGui import (QActionGroup, QColor, QCursor, QFont, QGuiApplication, QIcon, QPainter,
                               QPainterPath, QPen, QPixmap, QPolygonF, QRegion)
    from PySide6.QtWidgets import (QApplication, QFileDialog, QMenu, QMessageBox,
                                   QSystemTrayIcon, QToolTip, QWidget)

    import clocks
    import graphs
except ImportError as e:  # у pythonw нет консоли, и ошибка осталась бы невидимой
    lang.use(None)
    C.windll.user32.MessageBoxW(None, tr("Не хватает компонентов виджета. Запустите setup.bat "
                                         "в его папке.\n\n{}").format(e),
                                tr("Виджет не запустился"), 0x30)
    sys.exit(1)

import reminders
import screens
import updates
import winstat
from audio import Volume
from norms import Norms

try:
    import pynvml
except ImportError:
    pynvml = None

FROZEN = getattr(sys, "frozen", False)  # собран в exe: настройки лежат рядом с ним
CHECK_PORTABLE = FROZEN and sys.argv[1:] == ["--check-portable"]
HERE = Path(sys.executable if FROZEN else __file__).resolve().parent
CONFIG = HERE / "config.json"
NORMS = HERE / "norms.json"
PID_FILE = HERE / "widget.pid"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "DesktopWidget"

WIDTH, PAD, ROW = 236, 14, 17
INNER = WIDTH - 2 * PAD
# Программ в списке: меньше TOP_MIN только по выбору человека, TOP_MAX - когда заполняют экран
TOP_MIN, TOP_MAX = 3, 40
TOP_CHOICE = 0, 1, 2, 3, 5, 7, 10, 15, 20  # на выбор, если виджет не на всю высоту
DISKS_MIN = 4  # ради стольких дисков виджет уменьшится, остальные - только если влезут
BAR = 32  # высота верхней полоски, если часы скрыты: в ней значки темы и закрытия
SNAP = 40  # отпустили ближе этого к своему месту - виджет встаёт точно на него
EDGE = 6  # отступ от края экрана, когда место не выбрано вручную: правый верхний угол
GAP = 13  # отступ под блоком до разделительной линии
# Темы: название, фон, акцент. Меняются по кругу значком слева от часов
THEMES = (("Графит", "#121418", "#f07828"), ("Уголь", "#1d1916", "#d9a066"),
          ("Кофе", "#2a1d15", "#d3a273"), ("Терракота", "#3d2518", "#d68a66"),
          ("Вино", "#2d131b", "#cf9186"), ("Слива", "#281e32", "#ab9aca"),
          ("Индиго", "#1c1f3a", "#96a2d8"), ("Полночь", "#10203a", "#83a9d8"),
          ("Океан", "#0f2b38", "#72b3c4"), ("Петроль", "#0f3231", "#74b8a9"),
          ("Хвоя", "#16301f", "#92b98f"), ("Олива", "#2b2d1a", "#bcb878"),
          ("Шалфей", "#2b3830", "#afc8b0"), ("Сланец", "#222c38", "#8fb2d4"),
          ("Сталь", "#2d3239", "#b3c0ce"), ("Чёрный", "#060708", "#b9a98c"))
LINE = QColor(255, 255, 255, 28)
TEXT, DIM = QColor(232, 234, 237), QColor(150, 156, 165)
FAINT = QColor(255, 255, 255, 75)
LEVELS = QColor(120, 200, 120), QColor(240, 180, 70), QColor(240, 95, 85)
# Индикаторы: вид, сколько секций на всю ширину (0 - сплошная), название
METERS = (("solid", 0, "Сплошная полоска"), ("zones", 0, "Сплошная с цветными зонами"),
          ("large", 10, "Крупные секции"), ("medium", 18, "Средние секции"),
          ("small", 26, "Мелкие секции"), ("dashes", 42, "Штрихи"))
SECTIONS, SECTION_GAP = {key: count for key, count, _ in METERS}, 2
THICKNESS = ((2, "Толщина: тонкая"), (4, "Толщина: обычная"), (7, "Толщина: толстая"),
             (10, "Толщина: очень толстая"))
TINTS = None, QColor(240, 180, 70, 45), QColor(240, 95, 85, 70)
LEFT, CENTER, RIGHT = Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignRight

# Когда подсвечивать: (жёлтый, красный)
GPU_TEMP = 80, 87
CPU_LOAD = 60, 85
MEM_LOAD = 75, 90
DISK_LOW = 50 * 2**30, 10 * 2**30  # пороги свободного места, см. disk_low

MONTHS = ("Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь "
          "Октябрь Ноябрь Декабрь")
MONTHS_GEN = ("января февраля марта апреля мая июня июля августа сентября "
              "октября ноября декабря")
DAYS = "понедельник вторник среда четверг пятница суббота воскресенье"
BLOCKS = (("clock", "Часы"), ("calendar", "Календарь"), ("cpu", "Процессор"),
          ("memory", "Память"), ("page", "Подкачка"), ("disks", "Диски"),
          ("gpu", "Видеокарта"), ("load", "Загрузка дисков"), ("plots", "Графики дисков"),
          ("net", "Интернет"), ("volume", "Громкость"), ("buttons", "Кнопки внизу"))
OPTIONAL = "load", "plots"  # блоки, которых нет, пока не включат
COMPRESSED = "MemCompression", "Memory Compression"

BUTTONS = (("curtain", "\ue746", "Шторка: скрыть рабочий стол на время звонка"),
           ("tasks", "\ue9d9", "Диспетчер задач"),
           ("steam", "\ue7fc", "Steam"),
           ("panel", "\ue713", "Панель управления"),
           ("netcenter", "\ue968", "Центр управления сетями и общим доступом"),
           ("startup", "\ue768", "Автозагрузка программ"),
           ("settings", "\ue9e9", "Параметры Windows"),
           ("apps", "\ue71d", "Установленные программы"),
           ("computer", "\ue7f8", "Этот компьютер"),
           ("recycle", "\ue74d", "Корзина"),
           ("display", "\ue7f4", "Экран"),
           ("mirror", "\uebc6", "Дублировать экран: на телевизор или второй монитор"),
           ("sound", "\ue7f6", "Звук"),
           ("power", "\ue945", "Питание и спящий режим"),
           ("update", "\ue895", "Центр обновления Windows"),
           ("devices", "\ue772", "Диспетчер устройств"),
           ("volumes", "\ueda2", "Управление дисками"),
           ("about", "\ue946", "Сведения о системе"),
           ("lock", "\ue72e", "Заблокировать компьютер"),
           ("shutdown", "\ue7e8", "Выключить"),
           ("restart", "\ue72c", "Перезагрузить"))
# Кнопки, которые видны сразу; остальные включаются в меню
USUAL = "curtain", "tasks", "steam", "panel", "netcenter", "restart"
# Графики и скорость: всё выключено, пока не включат в меню. Ключ, блок, в котором живёт, название
DETAILS = (("cpu_line", "cpu", "График процессора"), ("cores", "cpu", "Графики по ядрам"),
           ("memory_line", "memory", "График памяти"), ("net_line", "net", "График сети"),
           ("speed", "net", "Скорость интернета"))
UNITS = (("bits", "Автоматически, в битах"), ("bytes", "Автоматически, в байтах"),
         ("kbit", "Кбит/с"), ("mbit", "Мбит/с"), ("gbit", "Гбит/с"),
         ("kb", "КБ/с"), ("mb", "МБ/с"))
RATES = {"kbit": 125, "mbit": 125e3, "gbit": 125e6, "kb": 2**10, "mb": 2**20}  # байт в секунду
QUIET = 125e3  # пик меньше этого не растягиваем на весь график: в покое он был бы забором
DOWN, UP = QColor(120, 200, 120), QColor(120, 170, 225)  # приём и отдача
# Движки громкости: (значок, выключен, подсказка включить, подсказка выключить)
SLIDERS = {"volume": ("\ue767", "\ue74f", "Включить звук", "Выключить звук"),
           "mic": ("\ue720", "\uec54", "Включить микрофон", "Выключить микрофон")}
CONFIRM = {"shutdown": "Выключить?", "restart": "Перезагрузить?"}  # сначала переспросить
IN_ROW, BUTTON_ROWS = 6, 2
ICONS = {key: icon for key, icon, _ in BUTTONS}
# Что открывает Windows сама; остальное запускает run_action
PAGES = {"tasks": "taskmgr.exe", "startup": "ms-settings:startupapps", "settings": "ms-settings:",
         "apps": "ms-settings:appsfeatures", "computer": "shell:MyComputerFolder",
         "recycle": "shell:RecycleBinFolder", "display": "ms-settings:display",
         "sound": "ms-settings:sound", "power": "ms-settings:powersleep",
         "update": "ms-settings:windowsupdate", "devices": "devmgmt.msc",
         "volumes": "diskmgmt.msc", "about": "ms-settings:about"}

user32 = C.WinDLL("user32", use_last_error=True)
user32.FindWindowW.restype = W.HWND
user32.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]
user32.FindWindowExW.restype = W.HWND
user32.FindWindowExW.argtypes = [W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR]
user32.GetWindowRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
user32.IsWindow.argtypes = [W.HWND]
user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [W.POINT], W.HWND
user32.GetAncestor.argtypes, user32.GetAncestor.restype = [W.HWND, W.UINT], W.HWND
user32.GetClassNameW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
user32.GetWindow.argtypes = [W.HWND, W.UINT]
user32.GetWindow.restype = user32.GetForegroundWindow.restype = W.HWND
user32.SetForegroundWindow.argtypes = [W.HWND]
user32.IsWindowVisible.argtypes = user32.IsIconic.argtypes = [W.HWND]
user32.ShowWindow.argtypes = user32.GetWindowLongW.argtypes = [W.HWND, C.c_int]
WINEVENTPROC = C.WINFUNCTYPE(None, W.HANDLE, W.DWORD, W.HWND, W.LONG, W.LONG, W.DWORD, W.DWORD)
user32.SetWinEventHook.argtypes = [W.UINT, W.UINT, W.HMODULE, WINEVENTPROC, W.DWORD, W.DWORD,
                                   W.UINT]
user32.SetWinEventHook.restype = W.HANDLE
user32.SetWindowPos.argtypes = [W.HWND, W.HWND] + [C.c_int] * 4 + [W.UINT]
user32.SetWindowRgn.argtypes = [W.HWND, W.HANDLE, W.BOOL]
user32.GetWindowRgnBox.argtypes = [W.HWND, C.POINTER(W.RECT)]
user32.SetPropW.argtypes = [W.HWND, W.LPCWSTR, W.HANDLE]
user32.GetPropW.argtypes = user32.RemovePropW.argtypes = [W.HWND, W.LPCWSTR]
user32.GetPropW.restype = user32.RemovePropW.restype = W.HANDLE
gdi32 = C.WinDLL("gdi32")
gdi32.CreateRectRgn.restype = gdi32.CreateRoundRectRgn.restype = W.HANDLE
gdi32.CombineRgn.argtypes = [W.HANDLE] * 3 + [C.c_int]
gdi32.DeleteObject.argtypes = [W.HANDLE]
kernel32 = C.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.restype = W.HANDLE
kernel32.CreateMutexW.argtypes = [C.c_void_p, W.BOOL, W.LPCWSTR]
kernel32.CloseHandle.argtypes = [W.HANDLE]


def use_theme(name):
    """Перекрашивает всё; незнакомое название - первая тема. Возвращает, какая включена."""
    global SOLID, BG, FROSTED, HALO, ACCENT, ON_ACCENT
    name, back, accent = next((t for t in THEMES if t[0] == name), THEMES[0])

    def shade(alpha):
        c = QColor(back)
        c.setAlpha(alpha)
        return c

    # За часами и календарём. На глаз сплошной, но при ровно 255 Qt рисует текст с каймой
    SOLID, BG, FROSTED, HALO = shade(254), shade(215), shade(170), shade(150)
    ACCENT = QColor(accent)
    r, g, b = (x ** 2.2 for x in (ACCENT.redF(), ACCENT.greenF(), ACCENT.blueF()))
    ON_ACCENT = SOLID if .2126 * r + .7152 * g + .0722 * b > .33 else TEXT
    return name


use_theme(None)


def fmt_mb(n):
    mb = n / 2**20
    return f"{num(mb / 1024)} {tr('ГБ')}" if mb >= 1000 else f"{mb:.0f} {tr('МБ')}"


def fmt_disk(n):
    gb = n / 2**30
    if gb < 1:
        mb = n / 2**20
        return f"{'<1' if 0 < mb < 1 else round(mb)} {tr('МБ')}"
    if gb >= 1000:
        return f"{num(gb / 1024)} {tr('ТБ')}"
    return f"{num(gb) if gb < 100 else round(gb)} {tr('ГБ')}"


def disk_low(disk):
    _, free, total = disk
    # На небольшом разделе абсолютный порог сам по себе даёт ложную тревогу.
    return free < DISK_LOW[0] and (free < total / 10 or free < min(DISK_LOW[1], total / 5))


def fmt_speed(rate, unit):
    """rate - байт в секунду."""
    if unit in ("bits", "bytes"):
        steps = ("gbit", "mbit", "kbit") if unit == "bits" else ("mb", "kb")
        unit = next((u for u in steps if rate >= RATES[u]), steps[-1])
    value = rate / RATES[unit]
    small = {"kbit": 0, "kb": 1, "gbit": 3}.get(unit, 2)
    digits = 0 if value >= 100 or not value else min(1, small) if value >= 10 else small
    return f"{num(value, digits)} {tr(dict(UNITS)[unit])}"


def level(value, limits):
    return 2 if value >= limits[1] else 1 if value >= limits[0] else 0


def run_action(what):
    """Кнопки. Выключение без /f: программы успеют спросить о несохранённом."""
    if what in PAGES:
        os.startfile(PAGES[what])
    elif what == "lock":
        if not user32.LockWorkStation():
            raise C.WinError(C.get_last_error())
    else:
        exe, *args = {"panel": ["control.exe"],
                      "netcenter": ["control.exe", "/name", "Microsoft.NetworkAndSharingCenter"],
                      "shutdown": ["shutdown.exe", "/s", "/t", "0"],
                      "restart": ["shutdown.exe", "/r", "/t", "0"]}[what]
        subprocess.Popen([str(Path(os.environ["SystemRoot"]) / "System32" / exe), *args],
                         creationflags=subprocess.CREATE_NO_WINDOW)


# Запускает Steam, а если он уже работает, открывает его окно
STEAM_ARGS = "-- steam://open/main"


def find_steam():
    """Путь, который Steam сам записал в реестр; None, если его там нет или файл пропал."""
    for root, key, name, tail in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamExe", ""),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath",
             "steam.exe")):
        try:
            with winreg.OpenKey(root, key) as k:
                path = Path(winreg.QueryValueEx(k, name)[0]) / tail
        except OSError:
            continue
        if path.is_file():
            return path.resolve()  # с настоящими заглавными буквами
    return None


# --- данные -------------------------------------------------------------------
class Gpu:
    """Показания NVIDIA. Чего карта не отдаёт, то остаётся None.

    Для других карт, в том числе встроенных, - загрузка и память по счётчикам Windows:
    температуру и питание без сторонних программ у них не узнать."""

    def __init__(self):
        self.dev, self.other, self.retry = None, None, 0
        self.connect()

    def connect(self):
        self.retry = time.monotonic() + 30
        if pynvml:
            initialized = False
            try:
                pynvml.nvmlInit()
                initialized = True
                dev = pynvml.nvmlDeviceGetHandleByIndex(0)
                name = pynvml.nvmlDeviceGetName(dev)
                self.name = name.replace("NVIDIA ", "").replace("GeForce ", "")
                self.dev = dev
                return
            except pynvml.NVMLError:
                if initialized:
                    self.disconnect()
        card = winstat.video_card()
        if card and card.vendor != 0x10DE:  # у NVIDIA просто ещё не готов драйвер
            self.name = " ".join(re.sub(r"\((R|TM|C)\)", " ", card.name, flags=re.I).split())
            self.other = winstat.CardCounters(card)

    def disconnect(self):
        self.dev = None
        self.retry = time.monotonic() + 30
        try:
            pynvml.nvmlShutdown()
        except pynvml.NVMLError:
            pass

    def _get(self, fn, *args):
        try:
            return fn(self.dev, *args)
        except pynvml.NVMLError as e:
            if e.value in (pynvml.NVML_ERROR_GPU_IS_LOST, pynvml.NVML_ERROR_UNINITIALIZED):
                raise
            return None

    def read(self):
        if self.other:
            util, used = self.other.read()
            return {"temp": None, "util": util, "used": used, "total": self.other.total,
                    "power": None, "fan": None}
        if not self.dev and time.monotonic() >= self.retry:
            self.connect()  # при входе в Windows драйвер мог быть ещё не готов
        if not self.dev:
            return None
        try:
            return self.read_nvidia()
        except pynvml.NVMLError:
            self.disconnect()
            return None

    def read_nvidia(self):
        util = self._get(pynvml.nvmlDeviceGetUtilizationRates)
        mem = self._get(pynvml.nvmlDeviceGetMemoryInfo)
        power = self._get(pynvml.nvmlDeviceGetPowerUsage)
        return {
            "temp": self._get(pynvml.nvmlDeviceGetTemperature, pynvml.NVML_TEMPERATURE_GPU),
            "util": util.gpu if util else None,
            "used": mem.used if mem else None,
            "total": mem.total if mem else None,
            "power": round(power / 1000) if power is not None else None,
            "fan": self._get(pynvml.nvmlDeviceGetFanSpeed),
        }


class Sampler:
    """Считает нагрузку между двумя опросами."""

    def __init__(self):
        self.prev = {p.pid: p for p in winstat.processes()}
        self.times, self.at = winstat.cpu_times(), time.monotonic()
        self.freq, self.norms = winstat.CpuFreq(), Norms(NORMS)

    def read(self):
        procs, at = winstat.processes(), time.monotonic()
        idle, total = winstat.cpu_times()
        d_idle, d_total = idle - self.times[0], total - self.times[1]
        if d_total < winstat.CPU_COUNT * 500_000:  # прошло меньше 50 мс: проценты были бы любыми
            d_idle = d_total = math.inf
        dt, self.times, self.at = at - self.at, (idle, total), at
        cpu, mem = defaultdict(float), defaultdict(int)
        compressed = 0
        for p in procs:
            if p.name in COMPRESSED:
                compressed += p.private
                continue
            cpu[p.name] += 100 * winstat.cpu_delta(p, self.prev.get(p.pid)) / d_total
            mem[p.name] += p.private
        self.prev = {p.pid: p for p in procs}
        used, size = winstat.memory()
        cpu_flags, mem_flags = self.norms.update(dt, cpu, mem, size)

        def top(values, flags, fmt):
            names = sorted(values, key=values.get, reverse=True)[:TOP_MAX]
            return [(n, fmt(values[n]), *flags.get(n, (0, ""))) for n in names]

        return {
            "cpu": 0.0 if d_total == math.inf else max(0.0, 100 * (1 - d_idle / d_total)),
            "freq": self.freq.read(),
            "cpu_top": top(cpu, cpu_flags, lambda v: num(v) + "%"),
            "cpu_parts": sorted((round(v, 1) for v in cpu.values()), reverse=True)[:TOP_MAX],
            "mem": (used, size),
            "mem_top": top(mem, mem_flags, fmt_mb),
            "compressed": compressed,
            "pagefile": winstat.pagefile(),
        }


class Background(threading.Thread):
    """Пинг и диски могут ждать ответа, поэтому они в стороне от окна."""

    @property
    def disks(self):
        return self._disks

    @disks.setter
    def disks(self, rows):
        old, self._disks = self._disks, rows
        if self.disks_changed and {r[0] for r in old} != {r[0] for r in rows}:
            self.disks_changed()

    def __init__(self, disks_changed=None):
        super().__init__(daemon=True)
        self.ping = self.ip = None
        self.ready, self._disks = False, []
        self.disks_changed = disks_changed
        self.hidden, self.wake = (), threading.Event()  # скрытое не опрашиваем

    def run(self):
        while True:
            self.step()
            self.wake.wait(10)
            self.wake.clear()

    def step(self):
        if "disks" not in self.hidden:
            self.disks = winstat.disks()
        if "net" not in self.hidden:
            self.ip, self.ping = winstat.local_ip(), winstat.ping()
            self.ready = True


# --- шторка -------------------------------------------------------------------
class _Accent(C.Structure):
    _fields_ = [("state", C.c_int), ("flags", C.c_int), ("color", C.c_uint), ("anim", C.c_int)]


class _Composition(C.Structure):
    _fields_ = [("attribute", C.c_int), ("data", C.c_void_p), ("size", C.c_size_t)]


CLEAR, BLUR, GLASS = 0, 3, 4  # без эффекта, простое размытие, матовое стекло


def frost(hwnd, kind=GLASS):
    """Размывает всё, что позади окна. False, если Windows этого не умеет или это отключено."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows"
                            r"\CurrentVersion\Themes\Personalize") as k:
            if not winreg.QueryValueEx(k, "EnableTransparency")[0]:
                return False
        done = False
        # С простого размытия на матовое Windows молча не переключается, только через «без эффекта»
        for state in (CLEAR, GLASS) if kind == GLASS else (kind,):
            accent = _Accent(state, 0, 0x01181412, 0)
            data = _Composition(19, C.cast(C.byref(accent), C.c_void_p), C.sizeof(accent))
            done = bool(user32.SetWindowCompositionAttribute(W.HWND(hwnd), C.byref(data)))
        return done
    except (OSError, AttributeError):
        return False


def above(high, low):
    """Лежит ли окно high выше окна low."""
    while low and low != high:
        low = user32.GetWindow(low, 3)  # следующее окно выше
    return bool(low)


def desktop():
    """По Win+D проводник поднимает окно со значками. Не всякое WorkerW принадлежит столу."""
    shell = user32.FindWindowW("Progman", None)
    if shell and not user32.IsWindowVisible(shell):
        shell = None
    if shell and user32.FindWindowExW(shell, None, "SHELLDLL_DefView", None):
        return shell
    w = None
    while w := user32.FindWindowExW(None, w, "WorkerW", None):
        if user32.IsWindowVisible(w) and user32.FindWindowExW(w, None, "SHELLDLL_DefView", None):
            return w
    return shell


def top_of_desktop(floor):
    """Нижнее из окон «поверх всех» над рабочим столом, 0 - если таких нет.
    None, если стол не поднят: между ними видны обычные программы."""
    ours, pid = os.getpid(), W.DWORD()
    while floor := user32.GetWindow(floor, 3):
        if user32.GetWindowLongW(W.HWND(floor), -20) & 8:
            return floor
        user32.GetWindowThreadProcessId(W.HWND(floor), C.byref(pid))
        if pid.value != ours and on_screen(floor):
            return None
    return 0


def stay_in_peek(hwnd):
    """Не прятать окно, пока мышь наведена на кнопку «Свернуть все окна»."""
    C.windll.dwmapi.DwmSetWindowAttribute(W.HWND(hwnd), 12, C.byref(W.BOOL(True)), 4)


def on_screen(hwnd):
    """Видно ли окно: показано, не свёрнуто, не спрятано системой и не пустое."""
    if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    r, hidden = W.RECT(), W.DWORD()
    C.windll.dwmapi.DwmGetWindowAttribute(W.HWND(hwnd), 14, C.byref(hidden), 4)
    user32.GetWindowRect(hwnd, C.byref(r))
    return not hidden.value and r.right - r.left > 1 and r.bottom - r.top > 1


CUT = "DesktopWidgetCut"  # метка на панели задач: вырез в ней наш


def mend():
    """Возвращает панели задач вырезанный участок. Чужой вырез не трогает."""
    tray = user32.FindWindowW("Shell_TrayWnd", None)
    if tray and user32.GetPropW(tray, CUT):
        user32.SetWindowRgn(tray, None, True)
        user32.RemovePropW(tray, CUT)


def resting(tray):
    """Мышь и клавиатуру полминуты не трогали, и превью окон на экране нет."""
    last = (W.DWORD * 2)(8)  # LASTINPUTINFO: размер и время
    if not user32.GetLastInputInfo(last) or \
            (kernel32.GetTickCount() - last[1]) % 2**32 < Strip.REST * 1000:
        return False
    at, pid, other, kind = W.POINT(), W.DWORD(), W.DWORD(), C.create_unicode_buffer(64)
    user32.GetWindowThreadProcessId(W.HWND(tray), C.byref(pid))
    under = user32.WindowFromPoint(at) if user32.GetCursorPos(C.byref(at)) else None
    for hwnd in under and user32.GetAncestor(under, 2), user32.GetForegroundWindow():
        if hwnd:  # панель, превью и меню «Пуск» - Проводника, но стол и папки тоже его
            user32.GetWindowThreadProcessId(W.HWND(hwnd), C.byref(other))
            user32.GetClassNameW(hwnd, kind, 64)
            if other.value == pid.value and \
                    kind.value not in ("Progman", "WorkerW", "CabinetWClass"):
                return False
    return True


class Strip(QWidget):
    """Рамка поверх панели задач, пока шторка сплошная: от кнопки «Пуск» до края шторки.

    Окно само следит, чтобы быть выше панели. Делать панель его владельцем нельзя: это связывает
    ввод двух программ, и зависание одной вешает другую, вместе со всем проводником.

    Но пока мышь на превью окна, Windows переносит панель в слой выше любых программ. Поэтому
    закрытый участок ещё и вырезан из самой панели: показывать там нечего.

    Вырез переживает виджет: если Windows снимет его, вернуть панель будет некому. Поэтому без
    нужды его не держим: пока за компьютером никого нет или виджет просят закрыться."""
    RADIUS, REST = 8, 30

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("DesktopWidgetStrip")
        self.hole = None  # какой вырез сделан
        self.spare = 0  # до этого времени не вырезать

    @staticmethod
    def spot(tray, screen, right):
        """Место рамки; None, если панель не внизу и не вверху этого экрана или места мало."""
        bar, start = W.RECT(), W.RECT()
        if not tray or not user32.GetWindowRect(tray, C.byref(bar)):
            return None
        button = user32.FindWindowExW(tray, None, "Start", None)
        if not button or not user32.GetWindowRect(button, C.byref(start)):
            start.right = bar.left + 48
        k = screen.devicePixelRatio()
        left, top, bottom = (round(x / k) for x in (start.right, bar.top, bar.bottom))
        rect = QRect(left + 2, top, right - left - 2, bottom - top)
        wide = bar.right - bar.left > bar.bottom - bar.top
        return rect if wide and rect.width() >= 40 and screen.geometry().contains(rect) else None

    @staticmethod
    def sunk(tray, screen):
        """Активная программа развёрнута на весь экран, и панель задач ушла под неё."""
        front, r, kind = user32.GetForegroundWindow(), W.RECT(), C.create_unicode_buffer(64)
        if not front or not user32.GetWindowRect(front, C.byref(r)):
            return False
        user32.GetClassNameW(front, kind, 64)
        g, k = screen.geometry(), screen.devicePixelRatio()
        if kind.value in ("Progman", "WorkerW") or r.left > g.left() * k \
                or r.top > g.top() * k or r.right < (g.right() + 1) * k \
                or r.bottom < (g.bottom() + 1) * k:
            return False
        return not above(tray, front)

    def cover(self, screen, right):
        tray = user32.FindWindowW("Shell_TrayWnd", None)
        rect = self.spot(tray, screen, right)
        if not rect or self.sunk(tray, screen):
            self.hide()
            return
        if rect != self.geometry():
            self.setGeometry(rect)
        if not self.isVisible():
            self.show()
            stay_in_peek(int(self.winId()))
        hwnd = int(self.winId())
        if self.isMinimized():
            user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        if above(tray, hwnd):  # по панели щёлкнули, и она поднялась
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x13)
        if time.monotonic() < self.spare or resting(tray):
            mend()
            self.hole = None
        else:  # мышь тронули: до появления превью ещё полсекунды
            self.cut(tray, hwnd, screen)

    def refused(self):
        """Замок не дал закрыть окно. Так нас просит и Windows, а через полминуты снимает."""
        self.spare = time.monotonic() + 60
        mend()

    def cut(self, tray, hwnd, screen):
        """Вырезает из панели то, что под рамкой. Проводник может вырез сбросить - повторим."""
        bar, r = W.RECT(), W.RECT()
        shaped, ours = user32.GetWindowRgnBox(tray, C.byref(bar)), user32.GetPropW(tray, CUT)
        if shaped and not ours or user32.IsHungAppWindow(W.HWND(tray)):
            return  # форму панели уже изменила другая программа, или Проводник завис
        user32.GetWindowRect(tray, C.byref(bar))
        user32.GetWindowRect(hwnd, C.byref(r))
        x, y = bar.left, bar.top
        hole = tray, r.left - x, r.top - y, r.right - x, r.bottom - y, bar.right - x, bar.bottom - y
        if shaped and hole == self.hole:
            return
        rest = gdi32.CreateRectRgn(0, 0, *hole[5:])
        # углы как у рамки: снизу скругление уходит за край панели
        turn = round(2 * self.RADIUS * screen.devicePixelRatio())
        gone = gdi32.CreateRoundRectRgn(*hole[1:3], hole[3] + 1, hole[4] + turn, turn, turn)
        gdi32.CombineRgn(rest, rest, gone, 4)  # RGN_DIFF
        gdi32.DeleteObject(gone)
        user32.SetPropW(tray, CUT, 1)
        if user32.SetWindowRgn(tray, rest, True):  # дальше областью владеет Windows
            self.hole = hole
        else:
            gdi32.DeleteObject(rest)
            user32.RemovePropW(tray, CUT)

    def hide(self):
        mend()
        super().hide()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        # Заливка до самого края и ниже: сглаженная граница просвечивала, и сквозь нижний ряд
        # точек было видно синее подчёркивание запущенных программ
        area = QRectF(self.rect()).adjusted(0, 0, 0, 20)
        p.setPen(Qt.NoPen)
        p.setBrush(SOLID)
        p.drawRoundedRect(area, self.RADIUS, self.RADIUS)
        p.setPen(QPen(QColor(255, 255, 255, 50), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(area.adjusted(.5, .5, -.5, 0), self.RADIUS, self.RADIUS)


def ending_session():
    """Замок шторки не должен препятствовать завершению сеанса Windows."""
    return QApplication.closingDown() or QApplication.instance().isSavingSession()


class Curtain(QWidget):
    """Матовая панель поверх значков рабочего стола, но под всеми программами.

    Одной прозрачности мало: названия файлов сквозь неё читаются. Поэтому фон размыт,
    а если размыть не вышло или так выбрано кнопкой, шторка сплошная.
    Ширина в настройках: None - треть экрана, "full" - до виджета, число - отступ справа.
    """
    GRIP, MIN, STICK, RADIUS = 12, 120, 12, 12
    BUTTONS = {key: QRectF(16 + 30 * i, 16, 24, 24) for i, key in
               enumerate(("close", "full", "solid"))}

    def __init__(self, widget):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnBottomHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.setMouseTracking(True)
        self.setWindowTitle("DesktopWidgetCurtain")
        self.widget, self.strip = widget, Strip()
        self.right = 0  # отступ от правого края экрана
        self.back = None  # ширина, к которой вернёт вторая кнопка
        self.pull = self.target = self.over = self.down = None
        self.frosted = self.light = False
        self.locked = False  # замок закрыт: шторку не убрать и не изменить, виджет не сдвинуть
        self.f_icon = Widget._font(11, family="Segoe MDL2 Assets")
        # Не чаще раза за кадр; обычный таймер грубый и пропускал бы каждый четвёртый
        self.frame = QTimer(self, singleShot=True, interval=12, timerType=Qt.PreciseTimer)
        self.frame.timeout.connect(self.follow)
        # Пока панель задач закрыта: держать рамку выше неё и прятать под полноэкранными
        self.guard = QTimer(self, interval=50)
        self.guard.timeout.connect(self.cover)

    # --- размер -------------------------------------------------------------
    def room(self):
        screen = QGuiApplication.screenAt(self.widget.geometry().center())
        return (screen or QGuiApplication.primaryScreen()).availableGeometry()

    def reach(self):
        """Отступ справа, при котором шторка доходит до виджета с зазором EDGE."""
        area, edge = self.room(), self.widget.home().x() - EDGE
        # виджет отодвинули на другой монитор, а его место осталось на прежнем: там не мешает
        inside = area.left() + self.MIN <= edge <= area.right() + 1 - EDGE
        return area.right() + 1 - edge if inside else EDGE

    def wanted(self):
        area, saved = self.room(), self.widget.cfg["curtain"]
        if isinstance(saved, list):  # прежние настройки: [слева, (сверху,) справа(, снизу)]
            saved = saved[len(saved) // 2]
        third = area.width() - area.width() // 3
        if saved == "full":
            return self.reach()
        if saved is None or area.width() - saved < self.MIN:
            saved = third
        return max(saved, self.reach())

    def place(self):
        area = self.room()
        if not self.pull:
            self.right = self.wanted()
        # верх и низ вровень с виджетом, но уменьшенный виджет не должен открыть низ стола
        bottom, level = area.bottom() + 1 - EDGE, area.top() + EDGE + self.widget.height()
        if bottom - ROW <= level < bottom:
            bottom = level
        rect = QRect(area.left(), area.top() + EDGE,
                     area.width() - self.right, bottom - area.top() - EDGE)
        if rect != self.geometry():
            self.setGeometry(rect)
            self.update()
        self.cover()

    def cover(self):
        """Сплошная шторка закрывает и панель задач, матовая - нет."""
        if self.strip.testAttribute(Qt.WA_WState_Created) \
                and not user32.IsWindow(int(self.strip.winId())):
            self.strip = Strip()  # окно рамки пропало, нужно новое
        if self.isVisible() and self.widget.cfg["curtain_solid"]:
            screen = QGuiApplication.screenAt(self.geometry().center())
            self.strip.cover(screen or QGuiApplication.primaryScreen(), self.geometry().right() + 1)
            if not self.guard.isActive():
                self.guard.start()
        else:
            self.guard.stop()
            self.strip.hide()

    def remember(self, width):
        if width == "full" and self.widget.cfg["curtain"] != "full":
            self.back = self.widget.cfg["curtain"]
        self.widget.cfg["curtain"] = width
        self.widget.save()
        self.place()
        self.update()

    def held(self):
        return self.locked and self.isVisible()

    def toggle_lock(self):
        QToolTip.hideText()
        self.locked = not self.locked
        self.set_over(None)
        self.update()
        self.widget.update()

    def toggle_full(self):
        self.remember(self.back if self.widget.cfg["curtain"] == "full" else "full")

    # --- вид ----------------------------------------------------------------
    def dress(self):
        """Матовая или сплошная, как выбрано кнопкой."""
        solid, hwnd = self.widget.cfg["curtain_solid"], int(self.winId())
        self.frosted = frost(hwnd, CLEAR if solid else GLASS) and not solid
        self.update()

    def toggle_solid(self):
        self.widget.cfg["curtain_solid"] = not self.widget.cfg["curtain_solid"]
        self.widget.save()
        self.dress()
        self.widget.dress()
        self.cover()

    def showEvent(self, _):
        self.dress()
        self.cover()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.WindowStateChange and self.isMinimized():
            QTimer.singleShot(0, self.widget.stack)

    def hideEvent(self, _):
        self.guard.stop()
        self.strip.hide()

    def closeEvent(self, e):
        if ending_session():
            return
        if self.held():
            self.strip.refused()
            e.ignore()
        elif self.isVisible():
            self.widget.toggle_curtain()

    def outline(self):
        """Слева шторка упирается в край экрана, поэтому скруглены только правые углы."""
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(-2 * self.RADIUS, 0, 0, 0),
                            self.RADIUS, self.RADIUS)
        return path

    def resizeEvent(self, _):
        self.setMask(QRegion(self.outline().toFillPolygon().toPolygon())
                     & QRegion(self.rect()))

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), FROSTED if self.frosted else SOLID)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 50), 2))
        p.drawPath(self.outline())
        self.draw_badge(p)
        p.setOpacity(.3 if self.locked else 1)  # под замком ручка и кнопки не работают
        p.setPen(Qt.NoPen)
        p.setBrush(ACCENT if self.over == "edge" else QColor(255, 255, 255, 60))
        p.drawRoundedRect(QRectF(self.width() - 8, self.height() / 2 - 24, 4, 48), 2, 2)
        p.setFont(self.f_icon)
        for key, rect in self.BUTTONS.items():
            hot = self.over == key
            p.setPen(Qt.NoPen)
            p.setBrush(LEVELS[2] if hot and key == "close"
                       else QColor(255, 255, 255, 60 if hot else 25))
            p.drawRoundedRect(rect, 6, 6)
            p.setPen(QPen(TEXT, 1.2))
            if key == "solid":  # кружок: наполовину пустой - матовая, целый - сплошная
                dot = QRectF(rect.center().x() - 5, rect.center().y() - 5, 10, 10)
                p.setBrush(TEXT if self.widget.cfg["curtain_solid"] else Qt.NoBrush)
                p.drawEllipse(dot)
                p.setBrush(TEXT)
                p.drawPie(dot, 90 * 16, 180 * 16)
            else:
                full = self.widget.cfg["curtain"] == "full"
                p.drawText(rect, Qt.AlignCenter, "\ue711" if key == "close"
                           else "\ue73f" if full else "\ue740")

    def badge(self):
        """Место замка в середине шторки: на узкой он меньше."""
        width = min(self.width() * .6, 132)
        area = QRectF(0, 0, width, width * 184 / 120)
        area.moveCenter(QPointF(self.width() / 2, self.height() * .47))
        return area

    def draw_badge(self, p):
        """Навесной замок 120 x 184: дужка, корпус, в нём прорезаны скважина и слово private.

        Когда замок открыт, дужка поднята и правый её конец висит над корпусом."""
        area = self.badge()
        p.save()
        p.translate(area.topLeft())
        p.scale(area.width() / 120, area.width() / 120)
        p.translate(0, 24)
        lift = 0 if self.locked else 15
        arch = QPainterPath(QPointF(31, 64))
        arch.lineTo(31, 37 - lift)
        arch.arcTo(QRectF(31, 8 - lift, 58, 58), 180, -180)
        arch.lineTo(89, 64 - lift)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 16), 14, Qt.SolidLine, Qt.FlatCap))
        p.drawPath(arch)
        body, hole, word = QPainterPath(), QPainterPath(), QPainterPath()
        body.addRoundedRect(QRectF(0, 64, 120, 96), 14, 14)
        hole.addEllipse(QPointF(60, 91), 9, 9)
        slot = QPainterPath()
        slot.addPolygon(QPolygonF([QPointF(56, 95), QPointF(64, 95), QPointF(67, 115),
                                   QPointF(53, 115), QPointF(56, 95)]))
        word.addText(0, 0, Widget._font(20, QFont.DemiBold), "private")
        ink = word.boundingRect()
        word.translate(60 - ink.center().x(), 143)
        p.fillPath(body.subtracted(hole.united(slot)).subtracted(word), QColor(255, 255, 255, 24))
        p.restore()

    # --- мышь ---------------------------------------------------------------
    def spot(self, pos):
        """Что под мышью: правый край, кнопка или ничего. Под замком всегда ничего."""
        if self.locked:
            return None
        if pos.x() >= self.width() - self.GRIP:
            return "edge"
        return next((k for k, rect in self.BUTTONS.items() if rect.contains(pos)), None)

    def set_over(self, over):
        if over == self.over:
            return
        self.over = over
        cfg = self.widget.cfg
        self.setToolTip({
            "close": tr("Убрать шторку"),
            "full": tr("Вернуть прежнюю ширину" if cfg["curtain"] == "full"
                       else "Развернуть до виджета"),
            "solid": tr("Сделать матовой" if cfg["curtain_solid"] else "Сделать непрозрачной"),
        }.get(over, ""))
        self.setCursor(Qt.SizeHorCursor if over == "edge"
                       else Qt.PointingHandCursor if over else Qt.ArrowCursor)
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.down = self.spot(e.position())
            if self.down == "edge":
                self.pull = e.globalPosition().toPoint().x(), self.right

    def mouseMoveEvent(self, e):
        if self.pull:
            self.target = e.globalPosition().toPoint().x()
            if not self.frame.isActive():
                self.follow()
        else:
            self.set_over(self.spot(e.position()))

    def follow(self):
        """Догоняет мышь. Матовое стекло при смене размера даёт 20 кадров в секунду,
        простое размытие - 60, поэтому на время движения переключаемся на него."""
        if not self.pull or self.target is None:
            return
        if self.frosted and not self.light:
            self.light = frost(int(self.winId()), BLUR)
        at, start = self.pull
        value, self.target = start + at - self.target, None
        value, full = min(value, self.room().width() - self.MIN), self.reach()
        self.right = full if value < full + self.STICK else value
        self.place()
        self.frame.start()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        down, self.down = self.down, None
        if self.pull:
            self.follow()
            self.frame.stop()
            moved, self.pull = self.right != self.pull[1], None
            if self.light:
                self.light = False
                self.dress()
            if moved:
                self.remember("full" if self.right == self.reach() else self.right)
        elif down and down == self.spot(e.position()):
            self.set_over(None)
            {"close": self.widget.toggle_curtain, "full": self.toggle_full,
             "solid": self.toggle_solid}[down]()

    def leaveEvent(self, _):
        if not self.pull:
            self.set_over(None)

    def contextMenuEvent(self, e):
        if self.locked:
            return
        menu = QMenu(self)
        menu.addAction(tr("Вернуть исходный размер"), lambda: self.remember(None))
        menu.addAction(tr("Убрать шторку"), self.widget.toggle_curtain)
        menu.exec(e.globalPos())
        menu.deleteLater()


# --- окно ---------------------------------------------------------------------
class StayMenu(QMenu):
    """Меню с галочками, которое не закрывается от щелчка: можно отметить сразу несколько."""

    def mouseReleaseEvent(self, e):
        a = self.activeAction()
        if a and a.isEnabled() and a.isCheckable():
            a.trigger()
        else:
            super().mouseReleaseEvent(e)


class Widget(QWidget):
    disks_changed = Signal()
    mirrored = Signal(int)

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnBottomHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.setMouseTracking(True)
        self.setWindowTitle("DesktopWidget")
        defaults = {"pos": None, "corner": None, "interval": 2,
                    "curtain": None, "curtain_solid": False,
                    "theme": None, "steam": None, "pc": None,
                    "lang": None, "clock": None,
                    "hidden": [], "extra": [], "compact": False,
                    "top_cpu": 5, "top_memory": 5,
                    "details": [], "unit": None, "graph": "line",
                    "meter": "solid", "thickness": 4, "rest": False, "ip": True, "mic": False,
                    "front": False, "tray": False, "plots_off": [], "screens": None,
                    "fixed": False, "plans": []}
        self.cfg, self.can_save = settings.load(CONFIG, defaults)
        for old in "locked", "calendar":  # осталось от прежних версий
            self.cfg.pop(old, None)
        if self.cfg.pop("sections", False):  # прежняя галочка «Полоски секциями»
            self.cfg.update(meter="medium", thickness=7)
        if self.cfg["meter"] not in SECTIONS:
            self.cfg["meter"] = "solid"
        if self.cfg["thickness"] not in dict(THICKNESS):
            self.cfg["thickness"] = 4
        self.cfg["plans"] = reminders.clean(self.cfg["plans"])
        self.cfg["lang"] = lang.use(self.cfg["lang"])
        self.cfg["clock"] = clocks.known(self.cfg["clock"])
        if self.cfg["graph"] not in dict(graphs.STYLES):
            self.cfg["graph"] = "line"
        if self.cfg["unit"] not in dict(UNITS):
            self.cfg["unit"] = "bits"
        self.settle()
        self.away = None  # куда виджет временно отодвинули; после перезапуска он снова дома
        self.f_arrow = self._font(11, family="Segoe MDL2 Assets")
        self.f_head = self._font(13, QFont.DemiBold)
        self.f_text = self._font(12)
        self.f_icon = self._font(17, family="Segoe MDL2 Assets")
        self.f_small = self._font(11)
        self.gpu, self.sampler = Gpu(), Sampler()
        self.audio, self.mic = Volume(), Volume(True)
        self.traffic, self.cores = winstat.Traffic(), winstat.Cores()
        self.past = {"cpu": graphs.History(), "memory": graphs.History(),
                     "net": graphs.History(), "cores": graphs.History(graphs.CORE_SPAN),
                     "disks": graphs.History()}
        self.disk_load, self.drives = winstat.DiskLoad(lambda: self.drives), []
        self.disks_changed.connect(self.refresh_disks, Qt.QueuedConnection)
        self.mirroring = False  # экран переключается прямо сейчас
        self.mirrored.connect(self.mirror_done, Qt.QueuedConnection)
        self.back = Background(self.disks_changed.emit)
        self.back.hidden = tuple(self.cfg["hidden"])
        self.cfg["curtain_solid"] = False  # первый раз шторка всегда открывается матовой
        self.curtain = Curtain(self)  # при запуске всегда убрана
        self.cfg["theme"] = use_theme(self.cfg["theme"])
        self.base = BG  # фон под показателями
        self.hits, self.hover, self.armed, self.armed_at = [], None, None, 0
        self.pressed = self.grip = self.press_at = None
        self.moved = False
        self.layout_key = None
        self.k = 1.0  # во сколько раз виджет уменьшен, чтобы влезть в экран
        self.full = self.cpu_n = self.mem_n = self.disk_n = self.plot_n = 0  # высота и строки
        self.plot_at, self.plot_slim = 0, False  # первый видимый график диска; подпись на нём
        self.plot_area = None  # где колёсико листает графики дисков
        self.split = 0  # где кончается календарь и начинается полупрозрачная часть
        self.month = None  # (год, месяц), если в календаре открыт не текущий
        self.arm_timer = QTimer(self, singleShot=True, interval=6000)
        self.arm_timer.timeout.connect(self.disarm)
        self.seconds = QTimer(self, singleShot=True)
        self.seconds.timeout.connect(self.beat)
        self.clock_area = QRect()  # её одну и перерисовываем, когда идут секунды
        self.tray = None
        self.planner = None  # окно напоминания
        self.updater = self.fresh = None  # окно обновления; папка с готовой новой версией
        self.data = self.collect()
        self.fit()
        if CHECK_PORTABLE:
            return  # для первого кадра не нужны фоновый поток и перехватчик окон
        self.back.start()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(self.cfg["interval"] * 1000)
        self.beat()
        self.front_proc = WINEVENTPROC(self.on_front)  # ссылку держим, пока жив виджет
        self.hook = user32.SetWinEventHook(3, 3, None, self.front_proc, 0, 0, 0)
        self.show_tray()

    def settle(self):
        """Папку перенесли на другой компьютер: место, размеры, путь и нормы там свои."""
        pc = os.environ.get("COMPUTERNAME", "")
        if self.cfg["pc"] == pc:
            return
        if self.cfg["pc"]:
            self.cfg.update(pos=None, corner=None, curtain=None, steam=None)
            try:
                NORMS.unlink(missing_ok=True)
            except OSError:
                pass
        self.cfg["pc"] = pc
        self.save()

    _font = staticmethod(clocks.font)

    def collect(self):
        data = {"now": datetime.now(), **self.devices(), **self.sampler.read()}
        at, (used, size) = time.monotonic(), data["mem"]
        self.past["cpu"].add(at, (data["cpu"],))
        self.past["memory"].add(at, (100 * used / size,))
        # сеть, ядра и загрузку дисков опрашиваем, только пока их показывают
        for name, source, on in (("net", self.traffic, self.has("speed") or self.has("net_line")),
                                 ("cores", self.cores, self.has("cores")),
                                 ("disks", self.disk_load, self.busy_disks())):
            data["now_" + name] = values = source.read() if on else source.forget()
            if values:
                self.past[name].add(at, values)
            elif not on:
                self.past[name].clear()
        return data

    def busy_disks(self):
        """Нужна ли занятость дисков: числами или графиками."""
        return any(map(self.shows, OPTIONAL))

    def has(self, detail):
        """Включён ли график или скорость: сам и блок, в котором он живёт."""
        return detail in self.cfg["details"] and \
            any(key == detail and self.shows(block) for key, block, _ in DETAILS)

    def set_detail(self, detail, on):
        self.cfg["details"] = [k for k, *_ in DETAILS
                               if (on if k == detail else k in self.cfg["details"])]
        if on and detail in ("speed", "net_line"):
            self.traffic.read()  # точка отсчёта: скорость будет уже при следующем обновлении
        if on and detail == "cores":
            self.cores.read()
        self.reshape()

    def set_disk_graph(self, letter, on):
        off = {*self.cfg["plots_off"]}
        self.cfg["plots_off"] = sorted(off - {letter} if on else off | {letter})
        self.reshape()

    def set_graph(self, style):
        self.cfg["graph"] = style
        self.save()
        self.update()

    def set_unit(self, unit):
        self.cfg["unit"] = unit
        self.reshape()

    def shows(self, block):
        if block in OPTIONAL or block in ICONS and block not in USUAL:
            return block in self.cfg["extra"]
        return block not in self.cfg["hidden"]

    def bar(self):
        """Кнопки внизу, сколько их поместится."""
        shown = [b for b in BUTTONS if self.shows(b[0])] if self.shows("buttons") else []
        return shown[:IN_ROW * BUTTON_ROWS]

    def devices(self):
        """Всё, кроме программ. Скрытое не опрашиваем."""
        b, drives = self.back, winstat.drives() if self.busy_disks() else []
        if drives != self.drives:  # показания лежат по порядку букв, а он сменился
            self.drives = drives
            self.past["disks"].clear()
        return {"gpu": self.gpu.read() if self.shows("gpu") else None,
                "volume": self.audio.read() if self.shows("volume") else None,
                "mic": self.mic.read() if self.cfg["mic"] else None,
                "net": (b.ready, b.ping, b.ip), "disks": b.disks if self.shows("disks") else [],
                "drives": drives, "mirror": self.mirror_on()}

    def set_block(self, block, on):
        """Показать или скрыть блок либо кнопку. False, если для кнопки нет места."""
        if on and block in ICONS and not self.shows(block) \
                and sum(self.shows(k) for k in ICONS) >= IN_ROW * BUTTON_ROWS:
            return False
        if block == "disks" and not on:
            self.back.disks = []
        if not on and block in ("buttons", self.armed):
            self.disarm()  # вопрос о перезагрузке исчезает вместе с кнопкой
        seen = {k: on if k == block else self.shows(k) for k, *_ in BLOCKS + BUTTONS}
        extra = [*OPTIONAL] + [k for k in ICONS if k not in USUAL]  # пока не включат, их нет
        hidden = [k for k in seen if not seen[k] and k not in extra]
        self.cfg["extra"] = [k for k in extra if seen[k]]
        self.cfg["hidden"], self.back.hidden = hidden, tuple(hidden)
        self.back.wake.set()
        if on and block in OPTIONAL and not self.past["disks"].seen():
            self.disk_load.read()  # точка отсчёта: проценты будут уже при следующем обновлении
        self.data.update(self.devices())
        self.reshape()
        return True

    def set_clock(self, style):
        self.cfg["clock"] = style
        self.reshape()

    def set_lang(self, code):
        self.cfg["lang"] = lang.use(code)
        self.reshape()
        QTimer.singleShot(300, self.tick)  # размеры и проценты программ уже готовы на прежнем

    def set_top(self, block, count):
        self.cfg["top_" + block] = count
        self.reshape()

    def set_row(self, name, on):
        """Необязательные строки: rest - «Остальное», ip - «Локальный IP», mic - микрофон."""
        self.cfg[name] = on
        if name == "mic":
            self.data["mic"] = self.mic.read() if on else None
        self.reshape()

    def set_meter(self, name, value):
        """name: meter - вид индикаторов, thickness - толщина."""
        self.cfg[name] = value
        self.reshape()

    def set_compact(self, on):
        self.cfg["compact"] = on
        self.reshape()

    def reshape(self):
        QToolTip.hideText()
        self.save()
        self.fit()
        if self.curtain.isVisible():
            self.curtain.place()
        self.update()
        self.beat()

    @Slot()
    def refresh_disks(self):
        """Показываем первые данные, даже если следующий общий замер через 10 секунд."""
        if self.shows("disks"):
            self.data["disks"] = self.back.disks
            self.fit()
            if self.curtain.isVisible() and not self.curtain.pull:
                self.curtain.place()
            self.update()

    def tick(self):
        self.stack()
        if self.curtain.isVisible() and not self.curtain.pull:
            self.curtain.place()
        self.data = self.collect()
        self.fit()
        if self.grip is None:
            self.place()
        self.update()

    def beat(self):
        """Секунды на часах. Рисуются только часы и только если этот вид показывает секунды."""
        if not self.shows("clock") or self.cfg["clock"] not in clocks.LIVE:
            self.seconds.stop()
            return
        self.data["now"] = now = datetime.now()
        self.update(self.clock_area)
        self.seconds.start(1005 - now.microsecond // 1000)

    def shown_month(self):
        now = self.data["now"]
        return self.month or (now.year, now.month)

    def calendar_days(self):
        """Всегда 6 недель: месяц и дни соседних вокруг него, поэтому высота не скачет."""
        first = date(*self.shown_month(), 1)
        start = first - timedelta(days=first.weekday() or 7)
        return [start + timedelta(days=i) for i in range(42)]

    def flip_month(self, step):
        year, month = self.shown_month()
        n = year * 12 + month - 1 + step
        now, target = self.data["now"], (n // 12, n % 12 + 1)
        self.month = None if target == (now.year, now.month) else target

    def fit(self):
        """Подбирает высоту: прогоняет то же рисование вхолостую, когда состав меняется.
        Строки, что влезают в экран, делят диски и программы; совсем мало - уменьшает всё.
        compact: не растягивать списки программ на всю высоту экрана."""
        room = self.curtain.room().height() - 2 * EDGE
        key = (room, tuple(self.cfg["hidden"]), tuple(self.cfg["extra"]), self.cfg["clock"],
               tuple(self.cfg["details"]), self.cfg["thickness"], self.cfg["rest"],
               self.cfg["ip"], self.cfg["mic"], self.cfg["compact"],
               self.cfg["top_cpu"], self.cfg["top_memory"],
               bool(self.data["gpu"]), bool(self.gpu.other),
               self.data["volume"] is None, len(self.data["disks"]),
               tuple(self.data["drives"]), tuple(self.cfg["plots_off"]))
        if key == self.layout_key:
            return
        self.layout_key = key
        blank = QPixmap(1, 1)
        p = QPainter(blank)
        self.cpu_n = self.mem_n = self.disk_n = 0
        disks = len(self.data["disks"])
        want = {x: self.cfg["top_" + x] if self.cfg["compact"] else TOP_MAX
                for x in ("memory", "cpu") if self.shows(x)}
        tops = {x: min(TOP_MIN, n) for x, n in want.items()}
        least = sum(tops.values())
        rows = ROW * (least + min(disks, DISKS_MIN))
        # Прежде чем уменьшать шрифт, ужимаем отступы и высоту графиков, потом подписи
        # графиков дисков кладём на сами графики, а если и так тесно - диски листаются.
        plots = len(self.plotted()) if self.shows("plots") else 0
        for self.gap, self.plot_height, self.plot_slim, self.plot_n in (
                (GAP, graphs.HEIGHT, False, plots), (8, graphs.CELL, False, plots),
                *((8, graphs.CELL, True, n) for n in range(plots, 0, -1))):
            bare = math.ceil(self.draw(p)) + ROW * bool(self.cfg["rest"] and want.get("cpu"))
            if bare + rows <= room:
                break
        self.k = min(1.0, room / (bare + rows))
        lines = int((room / self.k - bare) / ROW + .001)
        self.disk_n = min(disks, lines - least)
        for _ in range(lines - self.disk_n - least):  # остаток - по строке тому, кто короче
            short = [x for x in tops if tops[x] < want[x]]
            if not short:
                break
            tops[min(short, key=tops.get)] += 1
        self.cpu_n, self.mem_n = tops.get("cpu", 0), tops.get("memory", 0)
        self.full = math.ceil(self.draw(p))
        p.end()
        self.setFixedSize(round(WIDTH * self.k), int(self.full * self.k))
        self.place()

    def fitted(self, x, y):
        """Ближайшее место, где виджет целиком на экране; None, если такого экрана нет."""
        g = QRect(x, y, self.width(), self.height())
        points = g.center(), g.topLeft(), g.topRight(), g.bottomLeft(), g.bottomRight()
        screen = next(filter(None, map(QGuiApplication.screenAt, points)), None)
        if not screen:
            return None
        area = screen.availableGeometry()
        return QPoint(max(area.left(), min(x, area.right() + 1 - self.width())),
                      max(area.top(), min(y, area.bottom() + 1 - self.height())))

    def corner(self, point=None):
        """Правый верхний угол монитора с этой точкой, а если такого нет - основного."""
        screen = point and QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        return self.fitted(area.right() + 1 - self.width() - EDGE, area.top() + EDGE)

    def home(self):
        """Постоянное место: выбранное вручную или угол выбранного монитора."""
        corner = self.cfg["corner"]
        return self.cfg["pos"] and self.fitted(*self.cfg["pos"]) \
            or self.corner(corner and QPoint(*corner))

    def place(self):
        """Ставит куда положено, даже если окно сдвинула Windows."""
        at = self.away and self.fitted(self.away.x(), self.away.y()) or self.home()
        if at != self.pos():
            self.move(at)
            self.fit()  # это мог быть другой монитор, а высота там своя

    def drop(self):
        """Отпустили мышью: рядом со своим местом или с углом - прилипает, иначе стоит тут."""
        def near(a, b):
            return max(abs(a.x() - b.x()), abs(a.y() - b.y())) <= SNAP

        at = self.fitted(self.x(), self.y())
        if at:
            corner = self.corner(QRect(at, self.size()).center())
            self.away = None if near(at, self.home()) else corner if near(at, corner) else at
        self.place()

    def pin(self):
        """Правый верхний угол того монитора, где виджет сейчас."""
        screen, main = QGuiApplication.screenAt(self.geometry().center()), \
            QGuiApplication.primaryScreen()
        self.away = self.cfg["pos"] = self.cfg["corner"] = None
        if screen and screen != main:  # монитор помним по его середине: имена бывают одинаковые
            middle = screen.geometry().center()
            self.cfg["corner"] = [middle.x(), middle.y()]
        self.save()
        self.place()

    def make_home(self):
        if self.pos() == self.corner(self.geometry().center()):
            return self.pin()
        self.cfg["pos"] = [self.x(), self.y()]
        self.away = None
        self.save()

    def set_fixed(self, on):
        """Запрет перетаскивания. Виджет остаётся там, где стоит, и после перезапуска тоже."""
        self.cfg["fixed"] = on
        if on and self.away:
            self.make_home()
        self.save()

    def showEvent(self, _):
        stay_in_peek(int(self.winId()))
        self.let_rise()
        QTimer.singleShot(0, self.stack)

    def let_rise(self):
        """Без этого Qt при каждом щелчке отправляет окно в самый низ. Окно не пересоздаётся."""
        self.windowHandle().setFlag(Qt.WindowStaysOnBottomHint, not self.cfg["front"])

    def set_front(self, on):
        """Поверх всех окон или, как обычно, на рабочем столе."""
        self.cfg["front"] = on
        self.save()
        self.let_rise()
        if not on:
            user32.SetWindowPos(int(self.winId()), -2, 0, 0, 0, 0, 0x413)  # HWND_NOTOPMOST
        self.stack()

    def rise(self, hwnd):
        """Держит виджет поверх окон, но под игрой или видео на весь экран."""
        tray, front = user32.FindWindowW("Shell_TrayWnd", None), user32.GetForegroundWindow()
        if tray and Strip.sunk(tray, self.screen()):
            if above(hwnd, front):
                user32.SetWindowPos(hwnd, front, 0, 0, 0, 0, 0x413)
        elif not user32.GetWindowLongW(hwnd, -20) & 8:  # WS_EX_TOPMOST
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x413)

    def set_tray(self, on):
        self.cfg["tray"] = on
        self.save()
        self.show_tray()

    def show_tray(self):
        """Значок возле часов Windows: по щелчку то же меню, что у виджета."""
        if self.cfg["tray"] and not self.tray:
            self.tray = QSystemTrayIcon(self.tray_icon(), self)
            self.tray.setToolTip("DesktopWidget")
            self.tray.activated.connect(self.tray_menu)
            self.tray.show()
        elif not self.cfg["tray"] and self.tray:
            self.tray.hide()
            self.tray.deleteLater()
            self.tray = None

    @staticmethod
    def tray_icon():
        image = QPixmap(32, 32)
        image.fill(Qt.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(ACCENT, 3))
        p.setBrush(QColor(28, 30, 34))
        p.drawEllipse(QRectF(2, 2, 28, 28))
        p.setPen(QPen(QColor(255, 255, 255), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawPolyline([QPointF(16, 8), QPointF(16, 16), QPointF(22, 19)])
        p.end()
        return QIcon(image)

    def tray_menu(self, reason):
        if reason in (QSystemTrayIcon.Context, QSystemTrayIcon.Trigger):
            user32.SetForegroundWindow(int(self.winId()))  # иначе меню не закроется щелчком мимо
            self.open_menu(QCursor.pos())

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.WindowStateChange and self.isMinimized():
            QTimer.singleShot(0, self.stack)

    def layers(self):
        """Окна виджета снизу вверх."""
        return ([self.curtain] if self.curtain.isVisible() else []) + [self]

    def stack(self):
        """Кладёт окна прямо на рабочий стол, под все программы. Делать рабочий стол владельцем
        окон нельзя: это связывает ввод двух программ, и зависание одной вешает другую."""
        if not self.isVisible():
            return
        ours = [int(x.winId()) for x in self.layers()]
        for hwnd in ours:  # свернули вместе с программами; фокус не забираем
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 4)
        if self.cfg["front"]:
            self.rise(ours.pop())
        floor = desktop()  # пока Проводник перезапускается, стола нет
        if not floor or self.stacked(floor, ours):
            return
        for hwnd in ours:
            after = user32.GetWindow(floor, 3)
            if after != hwnd:
                # Не наследовать «поверх всех окон» от соседа над рабочим столом.
                if after and user32.GetWindowLongW(after, -20) & 8:  # WS_EX_TOPMOST
                    after = None  # HWND_TOP среди обычных окон
                # 0x400: в обход Qt, которая любое перемещение превращает в «на самый низ»
                user32.SetWindowPos(hwnd, after, 0, 0, 0, 0, 0x413)
                # В Windows 11 прямо над поднятый стол окно может не лечь, тогда - выше всех обычных
                if not above(hwnd, floor) and (after := top_of_desktop(floor)) is not None:
                    user32.SetWindowPos(hwnd, after, 0, 0, 0, 0, 0x413)
            floor = hwnd

    @staticmethod
    def stacked(floor, ours):
        """Верно ли лежат: над столом, в своём порядке, и ни одной программы под ними."""
        ours, hwnd = list(ours), floor
        while ours:
            hwnd = user32.GetWindow(hwnd, 3)
            if not hwnd:
                return False
            if hwnd == ours[0]:
                ours.pop(0)
            elif on_screen(hwnd):
                return False
        return True

    def on_front(self, *_):
        """Сменилось активное окно, в том числе по Win+D. Проводник двигает окна не сразу."""
        for ms in 0, 60, 200, 500:
            QTimer.singleShot(ms, self.stack)

    def toggle_curtain(self):
        if self.curtain.isVisible():
            self.curtain.hide()
            self.dress()
            self.stack()
        else:
            self.curtain.locked = False  # открывается всегда с открытым замком
            self.curtain.place()
            self.curtain.show()
            stay_in_peek(int(self.curtain.winId()))
            self.dress()
            self.stack()

    def dress(self):
        """Фон под показателями: вместе со шторкой матовый или сплошной, без неё обычный."""
        QToolTip.hideText()
        on, hwnd = self.curtain.isVisible(), int(self.winId())
        glass = on and not self.cfg["curtain_solid"] and frost(hwnd)
        if glass:  # размытие заливает и углы окна, поэтому их приходится срезать
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), 12 * self.k, 12 * self.k)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))
        else:
            frost(hwnd, CLEAR)
            self.clearMask()
        self.base = FROSTED if glass else SOLID if on else BG
        self.update()

    def resizeEvent(self, _):
        self.dress()

    def save(self):
        """True, если записали."""
        if not self.can_save:
            return False
        try:
            settings.save(CONFIG, self.cfg)
        except OSError:  # папка только для чтения: работаем, просто не запоминаем
            return False
        return True

    # --- рисование ----------------------------------------------------------
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self.k, self.k)
        frame = QRectF(0, 0, WIDTH, self.full).adjusted(.5, .5, -.5, -.5)
        for top, bottom, color in (0, self.split, SOLID), (self.split, self.full + 2, self.base):
            p.setClipRect(0, top, WIDTH, bottom - top)
            self.box(p, frame, color, 12)
        p.setClipping(False)
        p.setPen(QPen(LINE, 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(frame, 12, 12)
        if self.clock_area.contains(e.rect()):  # прошла секунда: остальное не изменилось
            known, self.hits = self.hits, []
            self.draw_clock(p, PAD)
            self.hits = known
        else:
            self.draw(p)

    def draw(self, p):
        """Рисует всё и возвращает нижний край. Заодно запоминает, куда можно нажать."""
        self.hits, self.plot_area = [], None
        y = self.draw_clock(p, PAD)
        if self.shows("calendar"):
            y = self.draw_calendar(p, y)
        self.split = round(y)
        if self.curtain.isVisible() and self.cfg["curtain_solid"]:
            # сплошная шторка прячет и показатели; место остаётся, чтобы кнопки не прыгали
            blank, known = QPixmap(1, 1), len(self.hits)
            q = QPainter(blank)
            y = self.draw_data(q, y)
            q.end()
            del self.hits[known:]  # иначе всё было бы видно в подсказках
            self.plot_area = None
        else:
            y = self.draw_data(p, y)
        y = self.draw_volume(p, y)
        return self.draw_buttons(p, y) + 10

    def draw_data(self, p, y):
        for part, *blocks in ((self.draw_cpu, "cpu"), (self.draw_memory, "memory"),
                              (self.draw_storage, "page", "disks"), (self.draw_gpu, "gpu"),
                              (self.draw_load, "load"), (self.draw_plots, "plots"),
                              (self.draw_net, "net")):
            if any(map(self.shows, blocks)):
                y = part(p, y)
        return y

    def put(self, p, y, h, text, color, font, align=LEFT, x=PAD, w=INNER):
        p.setFont(font)
        p.setPen(color)
        p.drawText(QRectF(x, y, w, h), int(align | Qt.AlignVCenter), text)

    def box(self, p, rect, color, radius=5):
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(rect, radius, radius)

    def bar_line(self, p, x, y, w, pct, color, limits, dim=False):
        """Полоска вокруг линии y: сплошная цвета color или зоны либо секции, где жёлтые
        и красные - только те части, что лежат за границами limits."""
        kind, h = self.cfg["meter"], self.cfg["thickness"]
        y, pct = y - h // 2, min(pct, 100)
        if kind == "solid":
            self.box(p, QRectF(x, y, w, h), LINE, h / 2)
            if pct > 0:
                self.box(p, QRectF(x, y, w * pct / 100, h), color, h / 2)
            return
        groups = {}  # (уровень, горит ли): прямоугольники
        if kind == "zones":
            stops = sorted({0, *limits, pct, 100})
            for a, b in zip(stops, stops[1:]):
                groups.setdefault((level(a, limits), b <= pct), []).append(
                    QRectF(x + w * a / 100, y, w * (b - a) / 100, h))
        else:
            size = (INNER + SECTION_GAP) / SECTIONS[kind]  # у громкости секции такие же
            count = round((w + SECTION_GAP) / size)
            step = (w + SECTION_GAP) / count
            for i in range(count):
                at, left = 100 * (i + .5) / count, round(x + i * step)
                groups.setdefault((level(at, limits), at <= pct), []).append(
                    QRectF(left, y, round(x + (i + 1) * step) - SECTION_GAP - left, h))
        p.setPen(Qt.NoPen)
        for (lvl, lit), rects in groups.items():
            shade = QColor(DIM if dim else LEVELS[lvl])
            shade.setAlpha(255 if lit else 45)
            p.setBrush(shade)
            p.drawRects(rects)

    def head(self, p, y, title, value, pct=None, lvl=0, alert=0, rows=0, value_color=None,
             limits=CPU_LOAD):
        """Заголовок блока. alert подсвечивает весь блок вместе с rows строками под ним."""
        p.setPen(QPen(LINE, 1))
        p.drawLine(PAD, y, WIDTH - PAD, y)
        more = max(0, self.cfg["thickness"] - 7)  # самой толстой полоске нужно место
        h = 30 if pct is None else 40 + more
        if alert:
            self.box(p, QRectF(5, y + 5, WIDTH - 10, h + rows * ROW), TINTS[alert], 7)
        p.setFont(self.f_head)
        fm = p.fontMetrics()
        room = max(0, INNER - fm.horizontalAdvance(value) - 8) if value else INNER
        short = fm.elidedText(title, Qt.ElideRight, room)
        if short != title:
            self.hits.append((QRectF(PAD, y + 10, room, 18), None, title))
        self.put(p, y + 10, 18, short, TEXT, self.f_head, w=room)
        self.put(p, y + 10, 18, value, value_color or TEXT, self.f_head, RIGHT)
        if pct is not None:
            # от 1% виден хотя бы кружок или одна секция
            self.bar_line(p, PAD, y + 33 + more, INNER, max(pct, 2) if pct >= 1 else 0,
                          LEVELS[lvl], limits)
        return y + h

    def rows(self, p, y, items):
        """items: (название, значение[, уровень, подсказка])."""
        for name, value, *flag in items:
            lvl, why = flag or (0, "")
            rect = QRectF(PAD - 5, y, INNER + 10, ROW)
            if lvl:
                self.box(p, rect.adjusted(0, .5, 0, -.5), TINTS[lvl], 4)
            if why:
                self.hits.append((rect, None, f"{name}\n{why}"))
            p.setFont(self.f_text)
            fm = p.fontMetrics()
            room = INNER - fm.horizontalAdvance(value) - 8
            self.put(p, y, ROW, fm.elidedText(name, Qt.ElideRight, room),
                     LEVELS[lvl] if lvl else DIM, self.f_text)
            self.put(p, y, ROW, value, LEVELS[lvl] if lvl else TEXT, self.f_text, RIGHT)
            y += ROW
        return y

    def draw_clock(self, p, y):
        """Часы, а если они скрыты - полоска. Двойной щелчок по ним запирает шторку."""
        now, dated = self.data["now"], not self.shows("calendar")
        day = (f"{tr(DAYS).split()[now.weekday()]}, "
               f"{now.day} {tr(MONTHS_GEN).split()[now.month - 1]}")
        if self.shows("clock"):
            style, w = self.cfg["clock"], clocks.DIAL
            h = clocks.height(style, dated)
            p.save()
            p.translate(WIDTH / 2, y)
            clocks.draw(p, style, now, SimpleNamespace(
                text=TEXT, dim=DIM, faint=FAINT, halo=HALO, accent=ACCENT), day if dated else "")
            p.restore()
            self.clock_area = QRectF(0, y * self.k, WIDTH * self.k, h * self.k).toAlignedRect()
            spot, tip = QRectF((WIDTH - w) / 2, y, w, h), f"{day} {now.year}"
            y += h + (self.gap if dated else 24 if h == clocks.DIAL else 10)
        else:
            self.clock_area = QRect()
            spot, tip, y = QRectF(32, 2, WIDTH - 64, BAR - 2), "", BAR + 2
        if not self.curtain.held():  # под замком этих значков нет
            for key, icon, x, icon_tip in (("theme", "\ue790", 8, self.theme_tip()),
                                           ("quit", "\ue711", WIDTH - 28, tr("Закрыть виджет"))):
                rect = QRectF(x, 8, 20, 20)
                self.put(p, rect.y(), rect.height(), icon,
                         TEXT if self.hover == key else QColor(255, 255, 255, 50),
                         self.f_arrow, CENTER, rect.x(), rect.width())
                self.hits.append((rect, key, icon_tip))
        self.hits.append((spot, "clock", tip))
        return y

    def draw_calendar(self, p, y):
        year, month = self.shown_month()
        title = QRectF(PAD + 30, y, INNER - 60, 20)
        now, months = self.data["now"], tr(MONTHS).split()
        if self.month:  # у чужого месяца нет «сегодня», поэтому месяц с годом: 01.2027
            number, name = f"{month:02}.{year}", months[month - 1]
        else:
            number, name = f"{now.day:02}.{month:02}", f"{months[month - 1]} {year}"
        p.setFont(self.f_head)
        nw = p.fontMetrics().horizontalAdvance(number)
        x = (WIDTH - nw - 8 - p.fontMetrics().horizontalAdvance(name)) / 2
        self.put(p, y, 20, number, ACCENT, self.f_head, x=x, w=nw + 4)
        self.put(p, y, 20, name, ACCENT if self.hover == "today" else TEXT, self.f_head,
                 x=x + nw + 8)
        if self.month:
            self.hits.append((title, "today", tr("Вернуться к текущему месяцу")))
        for key, icon, x, tip in (("prev", "\ue76b", PAD, tr("Предыдущий месяц")),
                                  ("next", "\ue76c", WIDTH - PAD - 30, tr("Следующий месяц"))):
            self.put(p, y, 20, icon, ACCENT if self.hover == key else DIM, self.f_arrow,
                     CENTER, x, 30)
            self.hits.append((QRectF(x, y - 2, 30, 24), key, tip))
        y += 24
        cw = INNER / 7
        for i, n in enumerate(tr("Пн Вт Ср Чт Пт Сб Вс").split()):
            self.put(p, y, ROW, n, DIM, self.f_text, CENTER, PAD + i * cw, cw)
        y += ROW
        today, days = self.data["now"].date(), self.calendar_days()
        # сплошную шторку ставят от чужих глаз, значит и планы показывать нельзя
        plans = {} if self.curtain.isVisible() and self.cfg["curtain_solid"] else \
            reminders.on_days(self.cfg["plans"], days[0], days[-1])
        mark = QColor(ACCENT)
        mark.setAlpha(60)
        for i, day in enumerate(days):
            x, yy = PAD + i % 7 * cw, y + i // 7 * ROW
            spot = QRectF(x + 3, yy, cw - 6, ROW)
            if day == today:
                self.box(p, spot, ACCENT, 4)
                if day in plans:  # день и так закрашен, поэтому точка в углу
                    self.box(p, QRectF(spot.right() - 6, yy + 3, 3, 3), ON_ACCENT, 1.5)
            elif day in plans:
                self.box(p, spot.adjusted(0, .5, 0, -.5), mark, 4)
            self.hits.append((QRectF(x, yy, cw, ROW - .01), f"day {day}",
                              self.plan_tip(day, plans.get(day))))
            color = ON_ACCENT if day == today else FAINT if day.month != month else \
                ACCENT if i % 7 > 4 else TEXT
            self.put(p, yy, ROW, str(day.day), color, self.f_text, CENTER, x, cw)
        return y + 6 * ROW + self.gap + 3

    @staticmethod
    def day_name(day):
        return f"{day.day} {tr(MONTHS_GEN).split()[day.month - 1]}"

    def plan_tip(self, day, texts):
        if not texts:
            return ""
        # размеченный текст подсказка переносит по строкам, обычный - нет
        lines = [x.replace("&", "&amp;").replace("<", "&lt;") for x in texts]
        return f"<b>{self.day_name(day)}</b><br>" + "<br>".join(lines)

    def draw_cpu(self, p, y):
        d = self.data
        freq = f"{num(d['freq'] / 1000)} {tr('ГГц')}  ·  " if d["freq"] else ""
        y = self.head(p, y, tr("Процессор"), f"{freq}{num(d['cpu'])}%", d["cpu"],
                      level(d["cpu"], CPU_LOAD))
        if self.has("cpu_line"):
            y = self.draw_line(p, y, "cpu", CPU_LOAD)
        if self.has("cores") and self.cores.count:
            spots = graphs.cells(PAD, y + 2, INNER, self.cores.count)
            graphs.cores(p, spots, self.past["cores"], ACCENT, self.cfg["graph"],
                         (CPU_LOAD, LEVELS))
            for i, spot in enumerate(spots):
                now = num(d["now_cores"][i], 0) if d["now_cores"] else "—"
                self.hits.append((spot, None, tr("Логическое ядро {}: {}%").format(i + 1, now)))
            y = spots[-1].bottom() + 7
        y = self.rows(p, y, d["cpu_top"][:self.cpu_n])
        if self.cpu_n and self.cfg["rest"]:
            # программа, которая закрылась между опросами, есть только в общей нагрузке
            rest = max(0.0, round(d["cpu"], 1) - sum(d["cpu_parts"][:self.cpu_n]))
            y = self.rows(p, y, [(
                tr("Остальное"), f"{num(rest)}%", 0,
                tr("Процессы ниже в списке, сама Windows и программы,\n"
                   "которые закрылись между обновлениями"))])
        return y + self.gap

    def draw_memory(self, p, y):
        d = self.data
        used, size = d["mem"]
        pct = 100 * used / size
        y = self.head(p, y, tr("Память"),
                      f"{num(used / 2**30)} / {size / 2**30:.0f} {tr('ГБ')}", pct,
                      level(pct, MEM_LOAD), limits=MEM_LOAD)
        if self.has("memory_line"):
            y = self.draw_line(p, y, "memory", MEM_LOAD)
        self.rows(p, y, d["mem_top"][:self.mem_n])
        return y + ROW * self.mem_n + self.gap

    def draw_line(self, p, y, name, limits):
        """График в процентах: процессор или память."""
        rect, past = QRectF(PAD, y + 2, INNER, self.plot_height), self.past[name]
        graphs.plot(p, rect, past, [(0, ACCENT)], 100, self.cfg["graph"], (limits, LEVELS))
        if seen := past.seen():
            self.hits.append((rect, None, tr("За {} мин: в среднем {}%, пик {}%").format(
                graphs.SPAN // 60, num(sum(seen) / len(seen), 0), num(max(seen), 0))))
        return rect.bottom() + 7

    def draw_traffic(self, p, y):
        """Приём и отдача на одном графике; масштаб по самой большой скорости на нём."""
        past, unit = self.past["net"], self.cfg["unit"]
        peaks = [max(past.seen(i), default=0) for i in (0, 1)]
        x = PAD
        for text, color in (tr("↓ приём"), DOWN), (tr("↑ отдача"), UP):
            self.put(p, y, graphs.CAPTION, text, color, self.f_small, x=x)
            x += p.fontMetrics().horizontalAdvance(text) + 9
        self.put(p, y, graphs.CAPTION, tr("пик {}").format(fmt_speed(max(peaks), unit)),
                 DIM, self.f_small, RIGHT)
        rect = QRectF(PAD, y + graphs.CAPTION + 2, INNER, self.plot_height)
        # отдача под приёмом: он обычно важнее
        graphs.plot(p, rect, past, [(1, UP), (0, DOWN)], max(QUIET, 1.05 * max(peaks)),
                    self.cfg["graph"])
        self.hits.append((rect, None, tr("За {} мин\nПриём: пик {}\nОтдача: пик {}").format(
            graphs.SPAN // 60, *(fmt_speed(x, unit) for x in peaks))))
        return rect.bottom() + 7

    def draw_storage(self, p, y):
        d = self.data
        page_used, page_size = d["pagefile"]
        page = f"{fmt_mb(page_used)} / {page_size / 2**30:.0f} {tr('ГБ')}" if page_size \
            else tr("выключен")
        items, title = [], "Диски"
        if self.shows("page"):
            items += [(tr("Сжатая память"), fmt_mb(d["compressed"])),
                      (tr("Файл подкачки"), page)]
            title = "Подкачка и диски" if self.shows("disks") else "Подкачка"

        # Влезли не все: сначала те, где кончается место, но по-прежнему в порядке букв
        shown = sorted(sorted(d["disks"], key=disk_low, reverse=True)[:self.disk_n])
        extra = len(d["disks"]) - len(shown)
        for disk in shown:
            name, free, total = disk
            a, b = fmt_disk(free), fmt_disk(total)
            items.append((tr("Диск {}:").format(name), f"{a} / {b}", int(disk_low(disk)),
                          tr("Свободно {} из {} ({}%)").format(a, b, round(100 * free / total))))
        y = self.head(p, y, tr(title), tr("ещё {}").format(extra) if extra and self.disk_n else "")
        return self.rows(p, y, items) + self.gap

    def disk_label(self, p, i, x, y, backed=False):
        """Буква и занятость диска; возвращает начало подсказки."""
        letters, now = self.data["drives"], self.data.get("now_disks")
        known = now and len(now) == len(letters)
        value, name = f"{num(now[i], 0)}%" if known else "…", letters[i] + ":"
        lvl = level(now[i], CPU_LOAD) if known else 0
        p.setFont(self.f_small)
        at = x + p.fontMetrics().horizontalAdvance(name) + 4
        if backed:  # подпись лежит на графике
            w = at - x + p.fontMetrics().horizontalAdvance(value) + 6
            self.box(p, QRectF(x - 3, y, w, graphs.CAPTION), clocks.faded(HALO, 235), 3)
        self.put(p, y, graphs.CAPTION, name, DIM, self.f_small, x=x)
        self.put(p, y, graphs.CAPTION, value, LEVELS[lvl] if lvl else TEXT, self.f_small, x=at)
        return tr("Диск {} занят {} времени").format(letters[i], value)

    def draw_load(self, p, y):
        """Занятость всех дисков числами, по четыре в строке."""
        count, w = len(self.data["drives"]), INNER / 4
        y = self.head(p, y, tr("Загрузка дисков"), "")
        for i in range(count):
            spot = QRectF(PAD + i % 4 * w, y + i // 4 * ROW, w, ROW)
            self.hits.append((spot, None, self.disk_label(p, i, spot.x(), spot.y() + 1)))
        return y + math.ceil(count / 4) * ROW + self.gap

    def plotted(self):
        """Номера дисков, отмеченных для графиков."""
        return [i for i, x in enumerate(self.data["drives"]) if x not in self.cfg["plots_off"]]

    def draw_plots(self, p, y):
        """Графики занятости на всю ширину. Если места мало, подпись ложится на сам график,
        а когда не помещаются и такие, диски листаются стрелками или колёсиком."""
        picked, past, top, n = self.plotted(), self.past["disks"], y, self.plot_n
        self.plot_at = max(0, min(self.plot_at, len(picked) - n))
        y = self.head(p, y, tr("Графики дисков"), "")
        if len(picked) > n:
            self.draw_pager(p, top + 9, self.plot_at + 1, self.plot_at + n, len(picked))
        for i in picked[self.plot_at:self.plot_at + n]:
            seen = past.seen(i)
            peak = num(max(seen), 0) if seen else ""
            rect = QRectF(PAD, y if self.plot_slim else y + graphs.CAPTION + 3, INNER,
                          self.plot_height)
            graphs.plot(p, rect, past, [(i, ACCENT)], 100, self.cfg["graph"], (CPU_LOAD, LEVELS))
            if self.plot_slim:
                tip = self.disk_label(p, i, PAD + 4, y + 3, True)
            else:
                tip = self.disk_label(p, i, PAD, y + 1)
                if seen:
                    self.put(p, y + 1, graphs.CAPTION, tr("пик {}").format(peak + "%"), DIM,
                             self.f_small, RIGHT)
            if seen:
                tip += "\n" + tr("За {} мин: в среднем {}%, пик {}%").format(
                    graphs.SPAN // 60, num(sum(seen) / len(seen), 0), peak)
            self.hits.append((QRectF(PAD, y, INNER, rect.bottom() - y), None, tip))
            y = rect.bottom() + (3 if self.plot_slim else 5)
        if not picked:
            y = self.rows(p, y, [(tr("диски не выбраны"), "")])
        if len(picked) > n:
            self.plot_area = QRectF(0, top, WIDTH, y - top)
        return y + self.gap

    def draw_pager(self, p, y, first, last, count):
        """Справа в заголовке: стрелки и какие диски сейчас видны."""
        span = f"{first}–{last}" if last > first else str(first)
        text = tr("{} из {}").format(span, count)
        p.setFont(self.f_small)
        w = p.fontMetrics().horizontalAdvance(text) + 4
        x = WIDTH - PAD - w - 34
        self.put(p, y, 20, text, DIM, self.f_small, CENTER, x + 17, w)
        for key, icon, x, tip in (("plots prev", "\ue76b", x - 3, tr("Предыдущие диски")),
                                  ("plots next", "\ue76c", x + w + 17, tr("Следующие диски"))):
            self.put(p, y, 20, icon, ACCENT if self.hover == key else DIM, self.f_arrow,
                     CENTER, x, 20)
            self.hits.append((QRectF(x, y - 2, 20, 24), key, tip))

    def flip_plots(self, step):
        """Следующие или предыдущие диски, по кругу."""
        last = len(self.plotted()) - self.plot_n
        at = self.plot_at + step * self.plot_n
        if step > 0:
            self.plot_at = 0 if self.plot_at >= last else min(at, last)
        else:
            self.plot_at = last if self.plot_at <= 0 else max(at, 0)
        self.update()

    def draw_gpu(self, p, y):
        g = self.data["gpu"]
        if not g:
            return self.rows(p, self.head(p, y, tr("Видеокарта"), ""),
                             [(tr("нет данных"), "")]) + self.gap
        t, util = g["temp"], g["util"] or 0
        lvl = level(t or 0, GPU_TEMP)

        def val(x, unit):
            return "—" if x is None else f"{x}{unit}"

        vram = "—" if g["used"] is None else \
            f"{num(g['used'] / 2**30)} / {g['total'] / 2**30:.0f} {tr('ГБ')}"
        if self.gpu.other:
            y = self.head(p, y, self.gpu.name, val(g["util"], "%"), util)
            return self.rows(p, y, [(tr("Видеопамять"), vram)]) + self.gap
        y = self.head(p, y, self.gpu.name, val(t, " °C"), util, 0, lvl, 3,
                      TEXT if t is None else LEVELS[lvl])
        return self.rows(p, y, [
            (tr("Загрузка"), val(g["util"], "%")), (tr("Видеопамять"), vram),
            (tr("Питание / вентилятор"),
             f"{val(g['power'], ' ' + tr('Вт'))} / {val(g['fan'], '%')}")]) + self.gap

    def draw_net(self, p, y):
        ready, ping, ip = self.data["net"]
        offline = ready and ping is None
        value = "…" if not ready else tr("нет") if offline else \
            tr("есть  ·  {} мс").format(ping or "<1")
        graph, speed = self.has("net_line"), self.has("speed")
        tall = (graphs.CAPTION + self.plot_height + 9) / ROW if graph else 0
        y = self.head(p, y, tr("Интернет"), value, alert=2 if offline else 0,
                      rows=self.cfg["ip"] + 2 * speed + tall,
                      value_color=LEVELS[2] if offline else LEVELS[0] if ready else DIM)
        if graph:
            y = self.draw_traffic(p, y)
        items = []
        if speed:
            now = self.data["now_net"]
            items = [(tr(name), fmt_speed(now[i], self.cfg["unit"]) if now else "…")
                     for i, name in enumerate(("Приём", "Отдача"))]
        if self.cfg["ip"]:
            items.append((tr("Локальный IP"), ip or (tr("нет сети") if ready else "…")))
        return self.rows(p, y, items) + self.gap

    def draw_volume(self, p, y):
        shown = [x for x in SLIDERS if (self.cfg["mic"] if x == "mic" else self.data[x])]
        if not shown:
            return y
        p.setPen(QPen(LINE, 1))
        p.drawLine(PAD, y, WIDTH - PAD, y)
        y += 9
        for name in shown:
            self.draw_slider(p, y, name)
            y += 26
        return y + 9

    def draw_slider(self, p, y, name):
        icon, off, turn_on, turn_off = SLIDERS[name]
        x, w = self.slider()
        if not self.data[name]:  # строку микрофона просили показать, а его нет
            self.put(p, y, 26, off, DIM, self.f_icon, x=PAD, w=24)
            self.put(p, y, 26, tr("микрофон не найден"), DIM, self.f_text, x=x, w=INNER + PAD - x)
            return
        value, muted = self.data[name]
        self.put(p, y, 26, off if muted else icon,
                 LEVELS[2] if muted else ACCENT if self.hover == "mute " + name else TEXT,
                 self.f_icon, x=PAD, w=24)
        self.hits.append((QRectF(PAD - 4, y, 28, 26), "mute " + name,
                          tr(turn_on if muted else turn_off)))
        self.bar_line(p, x, y + 13, w, 100 * value, DIM if muted else LEVELS[0], CPU_LOAD, muted)
        r = 7 if name in (self.hover, self.pressed) else 6
        self.box(p, QRectF(x + w * value - r, y + 13 - r, 2 * r, 2 * r), TEXT, r)
        self.put(p, y, 26, f"{value * 100:.0f}%", DIM if muted else TEXT, self.f_text, RIGHT)
        self.hits.append((QRectF(x - 8, y, w + 16, 26), name, ""))

    @staticmethod
    def slider():
        return PAD + 34, INNER - 34 - 42

    def draw_buttons(self, p, y):
        shown = self.bar()
        if not shown:
            return y
        p.setPen(QPen(LINE, 1))
        p.drawLine(PAD, y, WIDTH - PAD, y)
        y += 11
        gap, lines = 6, math.ceil(len(shown) / IN_ROW)
        bottom = y + lines * (32 + gap) - gap
        if self.armed:
            # «Да» слева, подальше от самих кнопок: двойной щелчок ничего не перезагрузит
            for key, label, x in (("yes", "Да", PAD), ("no", "Нет", WIDTH - PAD - 48)):
                rect = QRectF(x, y, 48, 32)
                color = LEVELS[2] if key == "yes" else QColor(255, 255, 255, 30)
                if self.hover == key:
                    color = color.lighter(115) if key == "yes" else QColor(255, 255, 255, 60)
                self.box(p, rect, color, 6)
                self.put(p, y, 32, tr(label), TEXT, self.f_head, CENTER, x, 48)
                self.hits.append((rect, key, ""))
            self.put(p, y, 32, tr(CONFIRM[self.armed]), TEXT, self.f_text, CENTER, PAD + 50,
                     INNER - 100)
            return bottom
        w = (INNER - (IN_ROW - 1) * gap) / IN_ROW  # размер один, сколько бы кнопок ни осталось
        each = math.ceil(len(shown) / lines)  # ряды ровные: 7 кнопок - это 4 и 3
        for i, (key, icon, tip) in enumerate(shown):
            line, place = divmod(i, each)
            count = min(each, len(shown) - line * each)
            left = (WIDTH - count * (w + gap) + gap) / 2
            rect = QRectF(left + place * (w + gap), y + line * (32 + gap), w, 32)
            hot = self.hover == key
            on = key == "curtain" and self.curtain.isVisible() or \
                key == "mirror" and self.data["mirror"]
            self.box(p, rect, ACCENT if on else QColor(255, 255, 255, 45 if hot else 16), 6)
            self.put(p, rect.y(), 32, icon, LEVELS[2] if hot and key in CONFIRM
                     else ON_ACCENT if on else TEXT,
                     self.f_icon, CENTER, rect.x(), w)
            self.hits.append((rect, key, tr(tip)))
        return bottom

    # --- мышь ---------------------------------------------------------------
    def hit(self, pos):
        pos = pos / self.k
        for rect, key, tip in self.hits:
            if rect.contains(pos):
                # QRectF включает нижнюю границу, а с неё уже начинается строка микрофона.
                if key in ("volume", "mute volume") and self.cfg["mic"] and pos.y() == rect.bottom():
                    continue
                return key, tip
        return None, ""

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            tip = self.hit(QPointF(e.pos()))[1]
            if tip:
                QToolTip.showText(e.globalPos(), tip, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    def set_hover(self, key):
        if key and (key == "clock" or key.startswith("day ") or
                    key == "curtain" and self.curtain.held()):
            key = None  # ничем не выдаёт, что здесь можно нажать
        if key != self.hover:
            self.hover = key
            self.setCursor(Qt.PointingHandCursor if key else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, _):
        self.set_hover(None)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self.pressed = self.hit(e.position())[0]
        if self.pressed in SLIDERS:
            self.drag_volume(e.position().x(), self.pressed)
            return
        self.press_at, self.moved = e.globalPosition().toPoint(), False
        if not self.curtain.held() and not self.cfg["fixed"]:  # под замком виджет не сдвинуть
            self.grip = self.press_at - self.pos()

    def mouseMoveEvent(self, e):
        if self.pressed in SLIDERS:
            self.drag_volume(e.position().x(), self.pressed)
        elif self.grip is None:
            self.set_hover(self.hit(e.position())[0])
        else:
            at = e.globalPosition().toPoint()
            if self.moved or (at - self.press_at).manhattanLength() > 4:
                if not self.moved and self.base == FROSTED:
                    frost(int(self.winId()), BLUR)  # матовое стекло в движении тормозит
                self.moved = True
                self.move(at - self.grip)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        key, self.pressed, self.grip = self.pressed, None, None
        if key in SLIDERS:
            self.update()
        elif self.moved:
            self.moved = False
            self.drop()
            self.dress()
        elif key and key == self.hit(e.position())[0]:
            self.click(key)

    def mouseDoubleClickEvent(self, e):
        """По часам - запирает и отпирает открытую шторку, по дню календаря - напоминание."""
        key = self.hit(e.position())[0] or ""
        if e.button() == Qt.LeftButton and key.startswith("day "):
            self.edit_plan(date.fromisoformat(key[4:]))
        elif e.button() != Qt.LeftButton or key != "clock":
            self.mousePressEvent(e)
        elif self.curtain.isVisible():
            self.curtain.toggle_lock()

    def wheelEvent(self, e):
        key = self.hit(e.position())[0] or ""
        name = key.replace("mute ", "")
        if name in SLIDERS and self.data[name]:
            self.set_volume(self.data[name][0] + e.angleDelta().y() / 120 * .02, name)
        elif key == "theme" and e.angleDelta().y():
            self.next_theme(-1 if e.angleDelta().y() > 0 else 1)
        elif self.plot_area and e.angleDelta().y() \
                and self.plot_area.contains(e.position() / self.k):
            self.flip_plots(-1 if e.angleDelta().y() > 0 else 1)

    def drag_volume(self, mouse_x, name="volume"):
        x, w = self.slider()
        self.set_volume((mouse_x / self.k - x) / w, name)

    def set_volume(self, value, name="volume"):
        if self.data[name] is None:  # устройство отключили прямо во время движения
            return
        source = self.mic if name == "mic" else self.audio
        value, muted = min(1.0, max(0.0, value)), self.data[name][1]
        if muted and value > 0 and name == "volume":  # микрофон сам не включаем: вдруг услышат
            source.mute(False)
            muted = False
        source.set(value)
        self.data[name] = value, muted
        self.update()

    def click(self, key):
        if key == "clock" or (key in ("curtain", "quit", "theme") and self.curtain.held()):
            return  # у часов есть только двойной щелчок
        if key.startswith("day "):
            return  # у дней тоже
        if key in ("prev", "next"):
            self.flip_month(1 if key == "next" else -1)
        elif key in ("plots prev", "plots next"):
            self.flip_plots(1 if key == "plots next" else -1)
        elif key == "today":
            self.month = None
        elif key.startswith("mute "):
            name = key[5:]
            source = self.mic if name == "mic" else self.audio
            if self.data[name]:
                source.mute(not self.data[name][1])
            self.data[name] = source.read()
            self.fit()
        elif key == "curtain":
            self.toggle_curtain()
        elif key == "quit":
            self.leave()
        elif key == "theme":
            self.next_theme(1)
        elif key in CONFIRM:
            self.armed, self.armed_at = key, time.monotonic()
            self.arm_timer.start()
        elif key == "yes" and time.monotonic() - self.armed_at < .5:
            pass  # второй щелчок из двойного: вопрос ещё не успели прочитать
        elif key in ("yes", "no"):
            what = self.armed
            self.disarm()
            if key == "yes" and what:
                self.sampler.norms.save()
                self.run(what)
        elif key == "steam":
            self.open_steam()
        elif key == "mirror":
            self.mirror()
        else:
            self.run(key)
        self.update()

    def theme_tip(self):
        i = [t[0] for t in THEMES].index(self.cfg["theme"])
        return tr("Тема: {} ({} из {})").format(tr(self.cfg["theme"]), i + 1, len(THEMES))

    def set_theme(self, name):
        self.cfg["theme"] = use_theme(name)
        if self.tray:
            self.tray.setIcon(self.tray_icon())
        self.save()
        self.dress()
        self.curtain.update()
        self.curtain.strip.update()

    def swatch(self, back, accent):
        """Образец темы для меню: её фон и акцент."""
        image = QPixmap(32, 32)
        image.fill(Qt.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        self.box(p, QRectF(1, 1, 30, 30), QColor(back), 7)
        self.box(p, QRectF(9, 9, 14, 14), QColor(accent), 7)
        p.end()
        return QIcon(image)

    def next_theme(self, step):
        names = [t[0] for t in THEMES]
        i = (names.index(self.cfg["theme"]) + step) % len(names)
        self.set_theme(names[i])
        if self.isVisible():
            QToolTip.showText(self.mapToGlobal(QPoint(8, 30)), self.theme_tip(), self)

    # --- запуск программ ----------------------------------------------------
    @staticmethod
    def ask(title, why):
        """Окно с ошибкой. Без родителя: иначе оно вытащило бы виджет поверх программ."""
        box = QMessageBox(QMessageBox.Warning, title, why)
        box.setTextFormat(Qt.PlainText)
        box.setWindowFlag(Qt.WindowStaysOnTopHint)
        return box

    def run(self, what):
        try:
            run_action(what)
        except OSError as e:
            if e.winerror != 1223:  # 1223: человек сам отказался в окне Windows
                name = next(tip for key, _, tip in BUTTONS if key == what)
                self.ask(tr("Не открылось"), tr("{}: Windows не смогла это выполнить.\n\n{}")
                         .format(tr(name), e.strerror)).exec()

    def mirror_on(self):
        return self.shows("buttons") and self.shows("mirror") and screens.current() == "clone"

    def mirror(self):
        """Дублирует экран или возвращает, как было. Экраны гаснут на секунду-другую,
        поэтому переключаем в стороне, чтобы виджет не замер."""
        if self.mirroring:
            return
        self.mirroring, now = True, screens.current()
        if now != "clone":
            self.cfg["screens"] = now
            self.save()
        threading.Thread(target=lambda before=self.cfg["screens"]:
                         self.mirrored.emit(screens.toggle(before)), daemon=True).start()

    @Slot(int)
    def mirror_done(self, code):
        self.mirroring = False
        self.data["mirror"] = self.mirror_on()
        self.update()
        if code:
            why = tr("Второй экран не найден. Подключите телевизор или монитор, включите его "
                     "и попробуйте ещё раз.") if code == screens.NO_SECOND else C.FormatError(code)
            self.ask(tr("Экран не дублируется"), why).exec()

    def open_steam(self):
        given = self.cfg["steam"]
        path = Path(given) if given else find_steam()
        if path and path.is_file():
            try:
                os.startfile(str(path), "open",
                             STEAM_ARGS if path.stem.lower() == "steam" else "")
                return
            except OSError as e:
                if e.winerror == 1223:
                    return
                why = tr("Файл есть, но не запускается:\n{}\n\n{}").format(path, e.strerror)
        elif given:
            why = tr("По указанному пути ничего нет:\n{}\n\n"
                     "Возможно, Steam перенесли или удалили.").format(given)
        else:
            why = tr("Steam на этом компьютере не найден.\n\n"
                     "Если он установлен, укажите файл steam.exe.")
        box, pick, auto = self.ask(tr("Steam не открылся"), why), None, None
        if not self.curtain.held():  # под замком выбор файла показал бы личные папки
            pick = box.addButton(tr("Указать путь…"), QMessageBox.AcceptRole)
            if given and find_steam():
                auto = box.addButton(tr("Найти автоматически"), QMessageBox.AcceptRole)
        box.addButton(tr("Закрыть"), QMessageBox.RejectRole)
        box.exec()
        chosen = box.clickedButton()
        if pick and chosen == pick:
            if self.pick_steam():
                self.open_steam()
        elif auto and chosen == auto:
            self.set_steam(None)
            self.open_steam()

    def set_steam(self, path):
        self.cfg["steam"] = path
        self.save()

    def pick_steam(self):
        """Выбор файла; True, если выбрали."""
        now = self.cfg["steam"] or find_steam() or os.environ.get("ProgramFiles(x86)", "")
        path = QFileDialog.getOpenFileName(None, tr("Где находится Steam"), str(now),
                                           tr("Программы и ярлыки (*.exe *.lnk)"))[0]
        if path:
            self.set_steam(str(Path(path)))
        return bool(path)

    # --- напоминания --------------------------------------------------------
    def edit_plan(self, day, plan=None):
        """Окно напоминания: новое на этот день или правка готового."""
        if self.curtain.held():
            return
        if not self.planner:
            from reminder_window import ReminderWindow
            self.planner = ReminderWindow(self.change_plan)
        self.planner.begin(day, plan)

    def change_plan(self, old, new):
        """Нет old - добавить, нет new - удалить."""
        plans = [x for x in self.cfg["plans"] if x is not old]
        self.cfg["plans"] = plans + [new] if new else plans
        saved = self.save()
        self.update()
        if not saved:
            self.ask(tr("Напоминание не сохранилось"), updates.stuck(HERE) or
                     tr("Не получилось записать файл настроек. После перезапуска виджета "
                        "изменение пропадёт.")).exec()

    def plan_menu(self, menu, day):
        """day - день под мышью, если меню открыли на календаре."""
        today = self.data["now"].date()
        plans = QMenu(tr("Напоминания"), menu)
        plans.addAction(tr("Добавить на {}…").format(self.day_name(day)) if day else
                        tr("Добавить…"), lambda: self.edit_plan(day or today))
        plans.addSeparator()
        for when, plan in reminders.ahead(self.cfg["plans"], today):
            year = "" if when.year == today.year else f" {when.year}"
            text = plan["text"] if len(plan["text"]) <= 40 else plan["text"][:39].rstrip() + "…"
            plans.addAction(f"{self.day_name(when)}{year}: {text}".replace("&", "&&"),
                            lambda plan=plan: self.edit_plan(today, plan))
        return plans

    def find_update(self):
        if not self.updater:
            from update_window import UpdateWindow
            self.updater = UpdateWindow(HERE, self.take_update)
        self.updater.begin()

    def take_update(self, new):
        """Новая версия скачана и проверена: закрываемся, заменит файлы запуск внизу."""
        if self.curtain.isVisible():  # перезапуск убрал бы её посреди звонка
            return tr("Шторка открыта, а при обновлении она закроется. Уберите её и обновите "
                      "виджет ещё раз.")
        self.fresh = new
        self.updater.hide()
        self.leave()

    def leave(self):
        QApplication.quit()

    def closeEvent(self, e):
        if ending_session():
            return
        if self.curtain.held():
            self.curtain.strip.refused()
            e.ignore()
            return
        self.curtain.hide()
        self.leave()

    def disarm(self):
        self.arm_timer.stop()
        self.armed = None
        self.update()

    # --- меню ---------------------------------------------------------------
    def set_interval(self, secs):
        self.cfg["interval"] = secs
        self.timer.start(secs * 1000)
        self.save()

    def toggle(self, action, key, on):
        """Галочка блока или кнопки. Для лишней кнопки места нет: вернуть как было и объяснить."""
        if self.set_block(key, on):
            return
        action.setChecked(False)
        for window in QApplication.topLevelWidgets():
            if window.windowType() == Qt.Popup:
                window.close()
        QTimer.singleShot(0, lambda: self.ask(
            tr("Кнопка не добавлена"),
            tr("В панели помещается не больше {} кнопок: два ряда по {}.\n\n"
               "Сначала отключите одну из лишних.").format(IN_ROW * BUTTON_ROWS, IN_ROW)).exec())

    def contextMenuEvent(self, e):
        self.open_menu(e.globalPos())

    def open_menu(self, pos):
        if self.curtain.held():
            return  # отсюда можно закрыть виджет вместе со шторкой
        menu = QMenu(self)

        def check(title, on, fn):
            a = menu.addAction(title)
            a.setCheckable(True)
            a.setChecked(on)
            a.triggered.connect(fn)

        menu.addAction(tr("Закрепить на месте"), self.pin).setEnabled(not self.cfg["fixed"])
        menu.addAction(tr("Сделать это место постоянным"),
                       self.make_home).setEnabled(bool(self.away))
        check(tr("Заблокировать перемещение"), self.cfg["fixed"], self.set_fixed)
        menu.addSeparator()
        under = self.hit(QPointF(self.mapFromGlobal(pos)))[0] or ""
        plans = self.plan_menu(menu, date.fromisoformat(under[4:])
                               if under.startswith("day ") else None)
        menu.addMenu(plans).setEnabled(self.shows("calendar"))

        blocks = StayMenu(tr("Блоки"), menu)
        menu.addMenu(blocks)
        toggles = {}

        def row(name, block, title):
            a = blocks.addAction(tr(title))
            a.setCheckable(True)
            a.setChecked(self.cfg[name])
            if block:
                a.setEnabled(self.shows(block))
                toggles[block].toggled.connect(a.setEnabled)
            a.toggled.connect(lambda on: self.set_row(name, on))

        for key, title in BLOCKS:
            a = toggles[key] = blocks.addAction(tr(title))
            a.setCheckable(True)
            a.setChecked(self.shows(key))
            a.toggled.connect(lambda on, a=a, key=key: self.toggle(a, key, on))
            if key == "calendar":
                a.toggled.connect(plans.menuAction().setEnabled)
            if key == "volume":  # микрофон рядом со звуком, от его галочки не зависит
                row("mic", None, "Громкость микрофона")
        blocks.addSeparator()
        height, tops = QActionGroup(blocks), []
        for title, compact in (("На всю высоту: больше программ", False),
                               ("Уменьшать виджет", True)):
            a = blocks.addAction(tr(title))
            a.setCheckable(True)
            a.setChecked(compact == self.cfg["compact"])
            a.triggered.connect(lambda _=False, c=compact: self.set_compact(c))
            height.addAction(a)
            if compact:
                small = a
        for block, title in (("cpu", "Программ в списке: процессор"),
                             ("memory", "Программ в списке: память")):
            top = StayMenu(tr(title), blocks)
            blocks.addMenu(top).setEnabled(self.cfg["compact"])
            small.toggled.connect(top.menuAction().setEnabled)
            group = QActionGroup(top)
            for n in TOP_CHOICE:
                a = top.addAction(str(n) if n else tr("Только общая загрузка"))
                a.setCheckable(True)
                a.setChecked(n == self.cfg["top_" + block])
                a.triggered.connect(lambda _=False, b=block, n=n: self.set_top(b, n))
                group.addAction(a)

        details = StayMenu(tr("Графики и скорость"), menu)
        menu.addMenu(details)
        for key, block, title in DETAILS:
            if key == "speed":
                details.addSeparator()
            a = details.addAction(tr(title))
            a.setCheckable(True)
            a.setChecked(key in self.cfg["details"])
            a.setEnabled(self.shows(block))  # живёт внутри блока, без него негде показать
            toggles[block].toggled.connect(a.setEnabled)
            a.toggled.connect(lambda on, key=key: self.set_detail(key, on))
        drives = StayMenu(tr("Диски на графиках"), details)
        details.addMenu(drives).setEnabled(self.shows("plots"))
        toggles["plots"].toggled.connect(drives.menuAction().setEnabled)
        for letter in winstat.drives():
            a = drives.addAction(tr("Диск {}").format(letter))
            a.setCheckable(True)
            a.setChecked(letter not in self.cfg["plots_off"])
            a.toggled.connect(lambda on, letter=letter: self.set_disk_graph(letter, on))
        views = StayMenu(tr("Вид графиков"), details)
        details.addMenu(views)
        group = QActionGroup(views)
        for style, title in graphs.STYLES:
            a = views.addAction(tr(title))
            a.setCheckable(True)
            a.setChecked(style == self.cfg["graph"])
            a.triggered.connect(lambda _=False, style=style: self.set_graph(style))
            group.addAction(a)
        units = StayMenu(tr("Единицы скорости"), details)
        details.addMenu(units).setEnabled(self.shows("net"))
        toggles["net"].toggled.connect(units.menuAction().setEnabled)
        group = QActionGroup(units)
        for unit, title in UNITS:
            if unit == "kbit":
                units.addSeparator()
            a = units.addAction(tr(title))
            a.setCheckable(True)
            a.setChecked(unit == self.cfg["unit"])
            a.triggered.connect(lambda _=False, unit=unit: self.set_unit(unit))
            group.addAction(a)

        row("rest", "cpu", "Строка «Остальное» у процессора")
        row("ip", "net", "Строка «Локальный IP»")

        buttons = StayMenu(tr("Кнопки внизу"), menu)
        menu.addMenu(buttons).setEnabled(self.shows("buttons"))
        toggles["buttons"].toggled.connect(buttons.menuAction().setEnabled)
        # сначала обычные, под чертой - которые включают сами
        for key, _, tip in sorted(BUTTONS, key=lambda b: b[0] not in USUAL):
            if key == next(k for k in ICONS if k not in USUAL):
                buttons.addSeparator()
            a = buttons.addAction(tr(tip).split(":")[0])
            a.setCheckable(True)
            a.setChecked(self.shows(key))
            a.toggled.connect(lambda on, a=a, key=key: self.toggle(a, key, on))

        faces = StayMenu(tr("Стиль часов"), menu)
        menu.addMenu(faces).setEnabled(self.shows("clock"))
        toggles["clock"].toggled.connect(faces.menuAction().setEnabled)
        group = QActionGroup(faces)
        center = StayMenu(tr("Время в центре"), faces)
        for style, title in clocks.STYLES:
            if style in clocks.GROUPS:
                faces.addSeparator()
            if style == clocks.CENTER[0]:
                faces.addMenu(center)
            a = (center if style in clocks.CENTER else faces).addAction(tr(title))
            a.setCheckable(True)
            a.setChecked(style == self.cfg["clock"])
            a.triggered.connect(lambda _=False, style=style: self.set_clock(style))
            group.addAction(a)

        themes = StayMenu(tr("Цвет"), menu)
        menu.addMenu(themes)
        colors = QActionGroup(themes)
        for name, back, accent in THEMES:
            a = themes.addAction(self.swatch(back, accent), tr(name))
            a.setCheckable(True)
            a.setChecked(name == self.cfg["theme"])
            a.triggered.connect(lambda _=False, name=name: self.set_theme(name))
            colors.addAction(a)

        meters = StayMenu(tr("Индикаторы"), menu)
        menu.addMenu(meters)
        for name, choices in (("meter", [(key, title) for key, _, title in METERS]),
                              ("thickness", THICKNESS)):
            group = QActionGroup(meters)
            for value, title in choices:
                a = meters.addAction(tr(title))
                a.setCheckable(True)
                a.setChecked(value == self.cfg[name])
                a.triggered.connect(lambda _=False, n=name, v=value: self.set_meter(n, v))
                group.addAction(a)
            meters.addSeparator()

        speed = menu.addMenu(tr("Обновлять каждые"))
        group = QActionGroup(speed)
        for s in settings.INTERVALS:
            a = speed.addAction(tr("{} с").format(s))
            a.setCheckable(True)
            a.setChecked(s == self.cfg["interval"])
            a.triggered.connect(lambda _=False, s=s: self.set_interval(s))
            group.addAction(a)
        steam, path = menu.addMenu("Steam"), self.cfg["steam"] or find_steam()
        steam.addAction(str(path or tr("не найден"))).setEnabled(False)
        steam.addAction(tr("Указать путь…"), self.pick_steam)
        a = steam.addAction(tr("Находить автоматически"), lambda: self.set_steam(None))
        a.setCheckable(True)
        a.setChecked(not self.cfg["steam"])
        tongue = menu.addMenu(tr("Язык / Language"))
        group = QActionGroup(tongue)
        for code, title in lang.NAMES:
            a = tongue.addAction(title)
            a.setCheckable(True)
            a.setChecked(code == self.cfg["lang"])
            a.triggered.connect(lambda _=False, code=code: self.set_lang(code))
            group.addAction(a)
        check(tr("Поверх всех окон"), self.cfg["front"], self.set_front)
        check(tr("Значок в трее"), self.cfg["tray"], self.set_tray)
        check(tr("Запускать вместе с Windows"), autostart_on(), set_autostart)
        menu.addSeparator()
        menu.addAction(tr("Проверить обновления (сейчас {})").format(updates.text(updates.VERSION)),
                       self.find_update)
        menu.addAction(tr("Закрыть виджет"), self.leave)
        menu.exec(pos)
        menu.deleteLater()


# --- запуск -------------------------------------------------------------------
def autostart_on():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return bool(winreg.QueryValueEx(k, RUN_NAME)[0])
    except OSError:
        return False


def set_autostart(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            exe = Path(sys.executable).with_name("pythonw.exe")
            command = f'"{sys.executable}"' if FROZEN else f'"{exe}" "{Path(__file__).resolve()}"'
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


def heal_autostart():
    """Папку виджета перенесли: автозапуск указывает на старое место, где его уже нет."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            paths = winreg.QueryValueEx(k, RUN_NAME)[0].split('"')[1::2]
        if not all(Path(x).is_file() for x in paths):
            set_autostart(True)
    except OSError:
        pass


if __name__ == "__main__":
    if CHECK_PORTABLE:
        from tempfile import TemporaryDirectory

        plugin = Path(sys._MEIPASS) / "PySide6/plugins/platforms/qwindows.dll"
        if not plugin.is_file() or pynvml is None or not HERE.samefile(Path(sys.executable).parent):
            sys.exit(1)
        with TemporaryDirectory() as temp:
            CONFIG, NORMS = Path(temp) / "config.json", Path(temp) / "norms.json"
            app = QApplication([sys.argv[0], "-platform", "windows"])
            w = Widget()
            w.hits.clear()
            frame = w.grab()
            if frame.isNull() or not w.hits or app.platformName() != "windows":
                sys.exit(1)
        sys.exit(0)

    mutex = kernel32.CreateMutexW(None, False, "DesktopWidget_single_instance")
    if C.get_last_error() == 183:  # уже запущен
        sys.exit()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    heal_autostart()
    mend()  # прошлый раз виджет могли снять вместе с открытой шторкой
    w = Widget()
    app.aboutToQuit.connect(w.sampler.norms.save)
    app.aboutToQuit.connect(mend)
    w.show()
    # python из .venv - это пара процессов: маленький загрузчик и сам виджет
    pids = [os.getpid()] + ([os.getppid()] if sys.prefix != sys.base_prefix else [])
    try:  # только после show: по этому файлу прежняя версия узнаёт, что обновление удалось
        PID_FILE.write_text(" ".join(map(str, pids)))
    except OSError:
        why = updates.stuck(HERE)
        if why:  # show, а не exec: виджет тем временем работает
            notice = w.ask(tr("Настройки не сохраняются"), why)
            notice.show()
    if FROZEN:
        threading.Thread(target=updates.clean, args=(HERE,), daemon=True).start()
    code = app.exec()
    if PID_FILE.exists() and PID_FILE.read_text().split()[0] == str(os.getpid()):
        PID_FILE.unlink()
    if w.fresh:
        w.hide()
        if w.tray:
            w.tray.hide()
        kernel32.CloseHandle(mutex)  # иначе новая версия решит, что виджет уже запущен
        if not updates.install(w.fresh, Path(sys.executable).resolve(), PID_FILE):
            why = tr("Новая версия не запустилась, поэтому возвращена прежняя. Настройки на месте.")
            box = threading.Thread(target=user32.MessageBoxW, args=(  # в этом потоке окно закроет Qt
                None, why, tr("Обновление виджета"), 0x40030))
            box.start()
            box.join()
    sys.exit(code)
