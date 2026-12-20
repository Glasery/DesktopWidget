"""Данные о процессах и памяти прямыми вызовами Windows, без WMI.

Один вызов NtQuerySystemInformation отдаёт сразу все процессы, поэтому опрос
почти ничего не стоит (в отличие от WMI, через который работают старые гаджеты).
"""
import ctypes as C
import os
import re
import shutil
import socket
import struct
import time
import uuid
import winreg
from collections import namedtuple
from ctypes import wintypes as W

Proc = namedtuple("Proc", "pid name cpu private born")  # cpu: в единицах по 100 нс

CPU_COUNT = os.cpu_count() or 1


# SYSTEM_PROCESS_INFORMATION, только нужное: отступ до следующего, своя память, когда запущен,
# время в программе и в ядре, длина и адрес имени, номер
_PROC = struct.Struct("<I4xq16xqqqH6xQ8xQ")


class _MemStatus(C.Structure):
    _fields_ = [("dwLength", W.DWORD), ("dwMemoryLoad", W.DWORD)] + [
        (n, C.c_ulonglong) for n in ("total", "avail", "tpf", "apf", "tv", "av", "aev")]


_nt = C.WinDLL("ntdll").NtQuerySystemInformation
_nt.argtypes = [W.ULONG, C.c_void_p, W.ULONG, C.POINTER(W.ULONG)]
_nt.restype = C.c_ulong
_k32 = C.WinDLL("kernel32", use_last_error=True)
_buf = C.create_string_buffer(1 << 20)
_names = {}  # (номер, когда запущен): имя


def processes():
    """Список всех процессов, кроме «бездействия системы» (pid 0)."""
    global _buf, _names
    need = W.ULONG()
    while True:
        st = _nt(5, _buf, len(_buf), C.byref(need))
        if st == 0:
            break
        if st != 0xC0000004:  # STATUS_INFO_LENGTH_MISMATCH
            raise OSError(f"NtQuerySystemInformation: 0x{st:08X}")
        _buf = C.create_string_buffer(max(need.value, len(_buf)) + (1 << 18))
    out, off, names = [], 0, {}
    while True:
        step, private, born, user, kernel, size, text, pid = _PROC.unpack_from(_buf, off)
        if pid:
            key = pid, born  # имя не меняется, а читать его заново дорого
            name = names[key] = _names.get(key) or (
                C.wstring_at(text, size // 2) if text else "System")
            out.append(Proc(pid, name, user + kernel, private, born))
        if not step:
            _names = names
            return out
        off += step


def cpu_delta(current, previous):
    """Время ЦП с прошлого замера. Windows может выдать тот же PID даже одноимённой программе."""
    if (previous is not None and current.pid == previous.pid and current.born == previous.born
            and current.cpu >= previous.cpu):
        return current.cpu - previous.cpu
    return current.cpu


def memory():
    """(занято, всего) в байтах."""
    m = _MemStatus(dwLength=C.sizeof(_MemStatus))
    _k32.GlobalMemoryStatusEx(C.byref(m))
    return m.total - m.avail, m.total


def cpu_times():
    """(бездействие, всего) в единицах по 100 нс, по всем ядрам."""
    i, k, u = C.c_ulonglong(), C.c_ulonglong(), C.c_ulonglong()
    _k32.GetSystemTimes(C.byref(i), C.byref(k), C.byref(u))
    return i.value, k.value + u.value


# --- файл подкачки, частота, диски, сеть ----------------------------------------
def pagefile():
    """(занято, всего) в байтах по всем файлам подкачки."""
    buf, need = C.create_string_buffer(4096), W.ULONG()
    if _nt(18, buf, len(buf), C.byref(need)) or not need.value:
        return 0, 0
    used = total = off = 0
    while True:
        nxt, size, in_use = (W.ULONG * 3).from_buffer(buf, off)
        used, total = used + in_use * 4096, total + size * 4096
        if not nxt:
            return used, total
        off += nxt


class _PdhValue(C.Structure):
    _fields_ = [("status", W.DWORD), ("value", C.c_double)]


class CpuFreq:
    """Текущая частота в МГц, тем же способом, что диспетчер задач."""

    def __init__(self):
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            self.base = winreg.QueryValueEx(k, "~MHz")[0]
        self.pdh, self.query, self.counter = C.WinDLL("pdh"), W.HANDLE(), W.HANDLE()
        self.pdh.PdhOpenQueryW(None, None, C.byref(self.query))
        self.pdh.PdhAddEnglishCounterW(
            self.query, C.c_wchar_p(r"\Processor Information(_Total)\% Processor Performance"),
            None, C.byref(self.counter))
        self.pdh.PdhCollectQueryData(self.query)

    def read(self):
        v = _PdhValue()
        self.pdh.PdhCollectQueryData(self.query)
        # 0x8200: дробное число без обрезки до 100%, иначе не видно турбо-частоту
        bad = self.pdh.PdhGetFormattedCounterValue(self.counter, 0x8200, None, C.byref(v))
        return None if bad or not v.value else self.base * v.value / 100


class _AdapterDesc(C.Structure):
    _fields_ = [("name", W.WCHAR * 128), ("vendor", W.UINT), ("device", W.UINT),
                ("subsys", W.UINT), ("revision", W.UINT), ("dedicated", C.c_size_t),
                ("system", C.c_size_t), ("shared", C.c_size_t), ("luid_low", W.DWORD),
                ("luid_high", W.LONG), ("flags", W.UINT)]


def video_card():
    """Описание основной видеокарты от Windows или None."""
    def call(obj, index, *args):
        table = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
        return C.WINFUNCTYPE(C.c_ulong, C.c_void_p, *(type(x) for x in args))(table[index])(
            obj, *args)

    iid = C.create_string_buffer(
        uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le, 16)  # IDXGIFactory1
    factory = C.c_void_p()
    try:
        if C.WinDLL("dxgi").CreateDXGIFactory1(iid, C.byref(factory)) or not factory:
            return None
    except (OSError, AttributeError):
        return None
    try:
        for i in range(16):
            card, desc = C.c_void_p(), _AdapterDesc()
            if call(factory, 12, W.UINT(i), C.c_void_p(C.addressof(card))):  # EnumAdapters1
                return None
            failed = call(card, 10, C.c_void_p(C.addressof(desc)))  # GetDesc1
            call(card, 2)
            if not failed and not desc.flags & 2:  # 2: программная, не настоящая
                return desc
        return None
    finally:
        call(factory, 2)


class _PdhItem(C.Structure):
    _fields_ = [("name", W.LPWSTR), ("value", _PdhValue)]


class CardCounters:
    """Загрузка и память любой видеокарты, те же счётчики, что у диспетчера задач."""

    def __init__(self, card):
        self.card = card
        self.luid = f"luid_0x{card.luid_high & 0xFFFFFFFF:08x}_0x{card.luid_low:08x}_"
        # у встроенной своей памяти почти нет, она берёт общую с процессором
        self.own = card.dedicated >= 2 * 2**30
        self.total = card.dedicated if self.own else card.dedicated + card.shared
        self.pdh, self.query = C.WinDLL("pdh"), W.HANDLE()
        self.pdh.PdhOpenQueryW(None, None, C.byref(self.query))
        self.load = self._add(r"\GPU Engine(*)\Utilization Percentage")
        self.memory = [self._add(r"\GPU Adapter Memory(*)\Dedicated Usage")]
        if not self.own:
            self.memory.append(self._add(r"\GPU Adapter Memory(*)\Shared Usage"))
        self.pdh.PdhCollectQueryData(self.query)

    def _add(self, path):
        counter = W.HANDLE()
        self.pdh.PdhAddEnglishCounterW(self.query, C.c_wchar_p(path), None, C.byref(counter))
        return counter

    def _values(self, counter):
        """[(имя, значение)] этой видеокарты; None, если счётчик не работает."""
        size, count = W.DWORD(), W.DWORD()
        args = counter, 0x8200, C.byref(size), C.byref(count)
        buf = None
        for _ in range(3):  # между двумя вызовами программ могло стать больше
            st = self.pdh.PdhGetFormattedCounterArrayW(*args, buf) & 0xFFFFFFFF
            if st != 0x800007D2:  # PDH_MORE_DATA
                break
            buf = C.create_string_buffer(size.value)
        if st or buf is None:
            return None
        items = (_PdhItem * count.value).from_buffer(buf)
        return [(x.name.lower(), x.value.value) for x in items
                if x.value.status in (0, 1) and self.luid in x.name.lower() + "_"]

    def read(self):
        """(загрузка в % или None, занято памяти в байтах или None)"""
        self.pdh.PdhCollectQueryData(self.query)
        engines = {}
        for name, value in self._values(self.load) or ():
            key = name[name.index("luid_"):]  # без номера программы: складываем всех вместе
            engines[key] = engines.get(key, 0) + value
        parts = [self._values(c) for c in self.memory]
        used = None if any(not x for x in parts) else sum(v for x in parts for _, v in x)
        return (min(100, round(max(engines.values()))) if engines else None,
                None if used is None else int(used))


def _fixed():
    """Буквы всех несъёмных дисков."""
    mask = _k32.GetLogicalDrives()
    return [chr(65 + i) for i in range(26) if mask >> i & 1
            and _k32.GetDriveTypeW(C.c_wchar_p(f"{chr(65 + i)}:\\")) == 3]


def _source(letter):
    """Буква диска, папку которого команда SUBST показывает под этой, иначе None."""
    name = C.create_unicode_buffer(1024)
    _k32.QueryDosDeviceW(C.c_wchar_p(letter + ":"), name, len(name))
    found = re.match(r"\\\?\?\\([A-Za-z]):", name.value)
    return found and found[1].upper()


def disks():
    """[(буква, свободно, всего)] для несъёмных дисков без повторов от SUBST."""
    found = {}
    for letter in _fixed():
        try:
            u = shutil.disk_usage(f"{letter}:\\")
        except OSError:
            continue
        if u.total:
            found[letter] = u.free, u.total
    # в папку может быть подключён другой том: тогда ёмкость не совпадёт и это не повтор
    return [(x, free, total) for x, (free, total) in found.items()
            if found.get(_source(x), (0, 0))[1] != total]


def drives():
    """Буквы несъёмных дисков без повторов от SUBST. К самим дискам не обращается."""
    letters = _fixed()
    return [x for x in letters if _source(x) not in letters]


class _DiskPerformance(C.Structure):
    _fields_ = [(n, C.c_longlong) for n in ("read", "written", "read_time", "write_time", "idle")
                ] + [(n, W.DWORD) for n in ("reads", "writes", "queue", "splits")] + [
        ("at", C.c_longlong), ("number", W.DWORD), ("manager", W.WCHAR * 8)]


_k32.CreateFileW.restype = W.HANDLE
_k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
_k32.DeviceIoControl.argtypes = [W.HANDLE, W.DWORD, C.c_void_p, W.DWORD, C.c_void_p, W.DWORD,
                                 C.c_void_p, C.c_void_p]
_k32.CloseHandle.argtypes = [W.HANDLE]


class DiskLoad:
    """Какую часть времени диск был занят, в % между двумя опросами, для каждой буквы.

    Windows сама ведёт этот счёт, а открываем мы том без доступа к данным: спящий диск не будим."""

    def __init__(self, letters):
        self.letters, self.prev, self.last = letters, {}, None

    @staticmethod
    def _counters(letter):
        h = _k32.CreateFileW(f"\\\\.\\{letter}:", 0, 3, None, 3, 0, None)
        if h in (None, W.HANDLE(-1).value):
            return None
        p, n = _DiskPerformance(), W.DWORD()
        try:  # IOCTL_DISK_PERFORMANCE
            done = _k32.DeviceIoControl(h, 0x70020, None, 0, C.byref(p), C.sizeof(p),
                                        C.byref(n), None)
        finally:
            _k32.CloseHandle(h)
        return (p.idle, p.at) if done else None

    def read(self):
        """Значения в порядке букв; None, пока сравнивать не с чем."""
        now = {x: self._counters(x) for x in self.letters()}
        if now and now.keys() == self.prev.keys():
            spans = [(a, b) for a, b in zip(self.prev.values(), now.values())]
            if any(a and b and b[1] - a[1] < 10**6 for a, b in spans):
                return self.last  # прошло меньше 0,1 с
            self.last = tuple(
                min(100.0, max(0.0, 100 - 100 * (b[0] - a[0]) / (b[1] - a[1]))) if a and b else 0.0
                for a, b in spans)
        else:
            self.last = None
        self.prev = now
        return self.last

    def forget(self):
        self.prev, self.last = {}, None


class _Core(C.Structure):
    _fields_ = [(n, C.c_longlong) for n in ("idle", "kernel", "user", "dpc", "interrupt")] + [
        ("count", W.ULONG)]


class Cores:
    """Загрузка каждого логического ядра в % между двумя опросами."""

    def __init__(self):
        self.buf, self.prev, self.at, self.last = (_Core * 64)(), None, 0, None
        self.count = len(self._times())

    def _times(self):
        need = W.ULONG()
        if _nt(8, self.buf, C.sizeof(self.buf), C.byref(need)):
            return []
        return [(c.idle, c.kernel + c.user) for c in self.buf[:need.value // C.sizeof(_Core)]]

    def read(self):
        """[%, ...] или None, если сравнивать ещё не с чем."""
        now = time.monotonic()
        if self.prev and now - self.at < .25:
            return self.last
        times, old = self._times(), self.prev
        self.prev, self.at = times, now
        self.last = None if not old or len(old) != len(times) else [
            min(100.0, max(0.0, 100 * (1 - (i - i0) / max(t - t0, 1))))
            for (i, t), (i0, t0) in zip(times, old)]
        return self.last

    def forget(self):
        self.prev = self.last = None


_ip = C.WinDLL("iphlpapi")


class _Adapter(C.Structure):  # MIB_IF_ROW2
    _fields_ = [
        ("luid", C.c_ulonglong), ("index", W.ULONG), ("guid", C.c_byte * 16),
        ("alias", W.WCHAR * 257), ("description", W.WCHAR * 257), ("address_size", W.ULONG),
        ("address", C.c_byte * 32), ("permanent", C.c_byte * 32), ("mtu", W.ULONG),
        ("type", W.ULONG), ("tunnel", C.c_int), ("media", C.c_int), ("medium", C.c_int),
        ("access", C.c_int), ("direction", C.c_int), ("flags", C.c_ubyte), ("status", C.c_int),
        ("admin", C.c_int), ("connected", C.c_int), ("network", C.c_byte * 16),
        ("connection", C.c_int), ("link_out", C.c_ulonglong), ("link_in", C.c_ulonglong),
        ("received", C.c_ulonglong), ("in_other", C.c_ulonglong * 8),
        ("sent", C.c_ulonglong), ("out_other", C.c_ulonglong * 8)]


def adapters():
    """{адаптер: (принято, отправлено)} в байтах, только настоящие и подключённые.

    Фильтры и VPN повторяют тот же трафик, поэтому их берём, только если настоящих нет."""
    table = C.c_void_p()
    if _ip.GetIfTable2(C.byref(table)):
        return {}
    try:
        count = W.ULONG.from_address(table.value).value
        rows = [r for r in (_Adapter * count).from_address(table.value + 8) if r.status == 1]
        real = [r for r in rows if r.flags & 1]
        if not real:
            best = W.DWORD()
            _ip.GetBestInterface(0x01010101, C.byref(best))
            real = [r for r in rows if r.index == best.value]
        return {r.luid: (r.received, r.sent) for r in real}
    finally:
        _ip.FreeMibTable(table)


class Traffic:
    """Скорость приёма и отдачи через все сетевые адаптеры."""

    def __init__(self):
        self.prev, self.at, self.last = None, 0, None

    def read(self):
        """(приём, отдача) в байтах в секунду или None, если сравнивать ещё не с чем."""
        now = time.monotonic()
        if self.prev is not None and now - self.at < .25:
            return self.last
        seen, old, dt = adapters(), self.prev, now - self.at
        self.prev, self.at = seen, now
        # только что подключённый адаптер и обнулённый счётчик скачка не дают
        self.last = None if old is None else tuple(
            sum(max(0, seen[k][i] - old[k][i]) for k in seen.keys() & old.keys()) / dt
            for i in (0, 1))
        return self.last

    def forget(self):
        self.prev = self.last = None


_ip.IcmpCreateFile.restype = W.HANDLE
_ip.IcmpCloseHandle.argtypes = [W.HANDLE]
_ip.IcmpSendEcho.argtypes = [W.HANDLE, W.DWORD, C.c_void_p, W.WORD, C.c_void_p,
                             C.c_void_p, W.DWORD, W.DWORD]


def ping(hosts=("1.1.1.1", "8.8.8.8"), timeout=1500):
    """Время ответа в мс от первого ответившего адреса или None.

    В рабочих сетях пинг часто запрещён, поэтому без ответа пробуем обычное соединение."""
    h = _ip.IcmpCreateFile()
    try:
        for host in hosts:
            reply = C.create_string_buffer(256)
            addr = int.from_bytes(socket.inet_aton(host), "little")
            if _ip.IcmpSendEcho(h, addr, b"widget", 6, None, reply, len(reply), timeout):
                status, rtt = (W.ULONG * 2).from_buffer(reply, 4)
                if status == 0:
                    return rtt
    finally:
        _ip.IcmpCloseHandle(h)
    for host in hosts:
        start = time.perf_counter()
        try:
            with socket.create_connection((host, 443), timeout / 1000):
                return round(1000 * (time.perf_counter() - start))
        except OSError:
            continue
    return None


def local_ip():
    """Адрес этого ПК в сети. Сам запрос ничего в сеть не отправляет."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("1.1.1.1", 53))
            return s.getsockname()[0]
        except OSError:
            return None
