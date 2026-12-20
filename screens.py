"""Режим экранов Windows: то же, что в меню Win+P, но прямым вызовом, без DisplaySwitch."""
import ctypes as C
from ctypes import wintypes as W

MODES = {"internal": 1, "clone": 2, "extend": 4, "external": 8}
NO_SECOND = 31  # ERROR_GEN_FAILURE: так Windows отвечает, когда второго экрана нет
_PATH, _MODE = 72, 64  # размеры DISPLAYCONFIG_PATH_INFO и DISPLAYCONFIG_MODE_INFO

_u32 = C.WinDLL("user32")


def current():
    """Название режима из MODES или None, если Windows его не сообщает."""
    paths, modes, mode = W.UINT(), W.UINT(), C.c_int()
    if _u32.GetDisplayConfigBufferSizes(4, C.byref(paths), C.byref(modes)):  # 4: режим из базы
        return None
    a, b = (C.create_string_buffer(max(1, n.value) * size)
            for n, size in ((paths, _PATH), (modes, _MODE)))
    if _u32.QueryDisplayConfig(4, C.byref(paths), a, C.byref(modes), b, C.byref(mode)):
        return None
    return next((name for name, value in MODES.items() if value == mode.value), None)


def switch(mode):
    """Включает режим. 0 или код ошибки Windows. Может занять пару секунд."""
    return _u32.SetDisplayConfig(0, None, 0, None, 0x80 | MODES[mode])  # SDC_APPLY


def toggle(before):
    """Дублирует экран, а если он уже дублируется, возвращает режим before."""
    if current() != "clone":
        return switch("clone")
    if before in MODES and before not in ("clone", "internal") and not switch(before):
        return 0
    return switch("internal")
