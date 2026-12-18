"""Громкость Windows (устройство вывода по умолчанию), без сторонних библиотек."""
import ctypes as C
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


class Volume:
    def __init__(self):
        _ole.CoInitialize(None)
        self.enum = C.c_void_p()
        _ole.CoCreateInstance(_CLSID_ENUM, None, 1, _IID_ENUM, C.byref(self.enum))

    def _with_endpoint(self, work):
        # Устройство берём заново каждый раз: наушники могли подключить только что
        dev, vol = C.c_void_p(), C.c_void_p()
        if not self.enum:
            return None
        try:
            if _call(self.enum, 4, (C.c_int, 0), (C.c_int, 1), (C.c_void_p, C.addressof(dev))):
                return None
            if _call(dev, 3, (C.c_void_p, C.addressof(_IID_VOLUME)), (W.DWORD, 1),
                     (C.c_void_p, None), (C.c_void_p, C.addressof(vol))):
                return None
            return work(vol)
        finally:
            _release(vol)
            _release(dev)

    def read(self):
        """(громкость 0..1, выключен ли звук) или None, если выводить некуда."""
        def work(vol):
            level, mute = C.c_float(), W.BOOL()
            if _call(vol, 9, (C.c_void_p, C.addressof(level))) or \
                    _call(vol, 15, (C.c_void_p, C.addressof(mute))):
                return None
            return level.value, bool(mute.value)
        return self._with_endpoint(work)

    def set(self, level):
        self._with_endpoint(lambda v: _call(
            v, 7, (C.c_float, min(1.0, max(0.0, level))), (C.c_void_p, None)))

    def mute(self, on):
        self._with_endpoint(lambda v: _call(v, 14, (W.BOOL, bool(on)), (C.c_void_p, None)))
