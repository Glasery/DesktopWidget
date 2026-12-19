"""Громкость устройств вывода и ввода Windows по умолчанию."""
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
_IID_METER = _guid("C02216F6-8C67-4B5B-9D00-D008E73E0064")


def _call(obj, index, *args):
    """Вызов метода COM-объекта по номеру в таблице. args: пары (тип, значение)."""
    table = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
    fn = C.WINFUNCTYPE(C.c_long, C.c_void_p, *(t for t, _ in args))(table[index])
    return fn(obj, *(v for _, v in args))


def _release(obj):
    if obj:
        _call(obj, 2)


class Volume:
    KEEP = 6  # с: поиск устройства - самая долгая часть, для показа хватит и такой давности

    def __init__(self, capture=False):
        self.capture = capture
        self.initialized = _ole.CoInitialize(None) >= 0
        self.enum = C.c_void_p()
        _ole.CoCreateInstance(_CLSID_ENUM, None, 1, _IID_ENUM, C.byref(self.enum))
        self.vol, self.found = C.c_void_p(), 0
        self.meter = C.c_void_p()

    def close(self):
        _release(self.meter)
        _release(self.vol)
        _release(self.enum)
        self.meter = self.vol = self.enum = None
        if self.initialized:
            _ole.CoUninitialize()
            self.initialized = False

    def _find(self):
        """Берёт устройство заново: наушники могли подключить только что."""
        _release(self.vol)
        _release(self.meter)
        self.meter = C.c_void_p()
        dev, self.vol = C.c_void_p(), C.c_void_p()
        self.found = time.monotonic()
        if not self.enum:
            return
        try:
            if not _call(self.enum, 4, (C.c_int, int(self.capture)), (C.c_int, 1),
                         (C.c_void_p, C.addressof(dev))):
                _call(dev, 3, (C.c_void_p, C.addressof(_IID_VOLUME)), (W.DWORD, 1),
                      (C.c_void_p, None), (C.c_void_p, C.addressof(self.vol)))
                if self.capture and self.vol:
                    _call(dev, 3, (C.c_void_p, C.addressof(_IID_METER)), (W.DWORD, 1),
                          (C.c_void_p, None), (C.c_void_p, C.addressof(self.meter)))
        finally:
            _release(dev)

    def _change(self, index, *args):
        if not self.capture:  # не включить другой микрофон при смене устройства
            self._find()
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

    def peak(self):
        """IAudioMeterInformation.GetPeakValue без открытия потока записи."""
        value = C.c_float()
        if self.meter and not _call(self.meter, 3, (C.c_void_p, C.addressof(value))):
            return value.value
        return None

    def set(self, level):
        self._change(7, (C.c_float, min(1.0, max(0.0, level))))

    def mute(self, on):
        self._change(14, (W.BOOL, bool(on)))
