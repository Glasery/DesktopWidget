"""Громкость Windows (звук и микрофон по умолчанию), без сторонних библиотек.

Сам микрофон при этом не включается: читается только его уровень в настройках Windows."""
import ctypes as C
import time
import uuid
from ctypes import wintypes as W

_ole = C.WinDLL("ole32")


def _guid(s):
    return C.create_string_buffer(uuid.UUID(s).bytes_le, 16)


_CLSID_ENUM = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_ENUM = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
_IID_VOLUME = _guid("5CDF2C82-841E-4546-9722-0CF74078229A")


def _call(obj, index, *args):
    """Вызов метода COM-объекта по номеру в таблице. args: пары (тип, значение)."""
    table = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
    fn = C.WINFUNCTYPE(C.c_long, C.c_void_p, *(t for t, _ in args))(table[index])
    return fn(obj, *(v for _, v in args))


def _release(obj):
    if obj:
        _call(obj, 2)


def _endpoint_id(dev):
    """IMMDevice.GetId: у двух микрофонов может быть одинаковое название."""
    ident = C.c_void_p()
    if _call(dev, 5, (C.c_void_p, C.addressof(ident))) or not ident:
        return None
    try:
        return C.wstring_at(ident)
    finally:
        _ole.CoTaskMemFree(ident)


class Volume:
    KEEP = 6  # с: поиск устройства - самая долгая часть, для показа хватит и такой давности

    def __init__(self, mic=False):
        self.flow = int(mic)  # 0 - куда звук выводится, 1 - откуда записывается
        _ole.CoInitialize(None)
        self.enum = C.c_void_p()
        _ole.CoCreateInstance(_CLSID_ENUM, None, 1, _IID_ENUM, C.byref(self.enum))
        self.vol, self.found = C.c_void_p(), 0
        self.endpoint = None

    def _find(self):
        """Берёт устройство заново: наушники могли подключить только что."""
        _release(self.vol)
        self.endpoint = None
        dev, self.vol = C.c_void_p(), C.c_void_p()
        self.found = time.monotonic()
        if not self.enum:
            return
        try:
            if not _call(self.enum, 4, (C.c_int, self.flow), (C.c_int, 1 - self.flow),
                         (C.c_void_p, C.addressof(dev))):
                if self.flow:
                    self.endpoint = _endpoint_id(dev)
                    if not self.endpoint:
                        return
                _call(dev, 3, (C.c_void_p, C.addressof(_IID_VOLUME)), (W.DWORD, 1),
                      (C.c_void_p, None), (C.c_void_p, C.addressof(self.vol)))
        finally:
            _release(dev)

    def _change(self, index, *args, endpoint=None):
        self._find()
        if self.flow and (not endpoint or endpoint != self.endpoint):
            return  # устройство ввода сменилось после отрисовки или во время перетаскивания
        if self.vol:
            _call(self.vol, index, *args, (C.c_void_p, None))

    def read(self):
        """(громкость 0..1, выключен ли звук) или None, если устройства нет."""
        level, mute = C.c_float(), W.BOOL()
        fresh = not self.vol or time.monotonic() - self.found > self.KEEP
        while True:
            if fresh:
                self._find()
            if self.vol and not _call(self.vol, 9, (C.c_void_p, C.addressof(level))) and \
                    not _call(self.vol, 15, (C.c_void_p, C.addressof(mute))):
                return level.value, bool(mute.value)
            if fresh:
                return None
            fresh = True  # устройство отключили: ищем, куда звук идёт теперь

    def set(self, level, endpoint=None):
        self._change(7, (C.c_float, min(1.0, max(0.0, level))), endpoint=endpoint)

    def mute(self, on, endpoint=None):
        self._change(14, (W.BOOL, bool(on)), endpoint=endpoint)
