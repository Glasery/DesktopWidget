"""Обновление с GitHub: узнать новую версию, скачать, проверить и поставить вместо старой.

В сеть ходит только по щелчку в меню. Запросы идут через WinHTTP: он берёт прокси и сертификаты
Windows и не тянет в сборку OpenSSL.
"""
import ctypes as C
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from ctypes import wintypes as W
from pathlib import Path
from typing import NamedTuple

from lang import tr

VERSION = 1, 0, 8  # отсюда же её берёт exe.spec
REPO = "Glasery/DesktopWidget"
PAGE = f"https://github.com/{REPO}/releases/latest"
NAME = "DesktopWidget"
FOLDER = NAME + ".update"  # рядом с exe: сюда качаем и сюда же убираем старую версию
_LIMIT = 300 * 2**20  # файл больше этого - точно не виджет

_lock = threading.Lock()  # папкой обновления занят кто-то один
_used = False  # в этом запуске уже обновлялись: папку не убирать


class Failed(Exception):
    """Обновить не вышло; текст показываем человеку."""


class Stopped(Exception):
    """Человек передумал."""


class Release(NamedTuple):
    version: tuple
    notes: str
    files: dict  # имя: (адрес, размер, SHA-256)


def text(version):
    return ".".join(map(str, version))


# --- сеть ---------------------------------------------------------------------
def _winhttp():
    h = C.WinDLL("winhttp", use_last_error=True)
    for name, result, args in (
            ("Open", W.HANDLE, [W.LPCWSTR, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD]),
            ("Connect", W.HANDLE, [W.HANDLE, W.LPCWSTR, W.WORD, W.DWORD]),
            ("OpenRequest", W.HANDLE, [W.HANDLE] + [W.LPCWSTR] * 4 + [C.c_void_p, W.DWORD]),
            ("SetTimeouts", W.BOOL, [W.HANDLE] + [C.c_int] * 4),
            ("SendRequest", W.BOOL, [W.HANDLE, W.LPCWSTR, W.DWORD, C.c_void_p, W.DWORD, W.DWORD,
                                     C.c_size_t]),
            ("ReceiveResponse", W.BOOL, [W.HANDLE, C.c_void_p]),
            ("QueryHeaders", W.BOOL, [W.HANDLE, W.DWORD, W.LPCWSTR, C.c_void_p,
                                      C.POINTER(W.DWORD), C.c_void_p]),
            ("ReadData", W.BOOL, [W.HANDLE, C.c_void_p, W.DWORD, C.POINTER(W.DWORD)]),
            ("CloseHandle", W.BOOL, [W.HANDLE])):
        fn = getattr(h, "WinHttp" + name)
        fn.restype, fn.argtypes = result, args
    return h


def fetch(url, write, limit, stopped=lambda: False):
    """Скачивает по https и отдаёт куски в write. Перенаправления проходит сам WinHTTP."""
    host, path = re.fullmatch(r"https://([^/]+)(/.*)", url).groups()
    h, opened = _winhttp(), []

    def ok(result):
        if not result:
            raise Failed(tr("Нет связи с GitHub. Проверьте интернет и попробуйте ещё раз.\n\n"
                            "Код ошибки: {}").format(C.get_last_error()))
        return result

    def keep(handle):
        opened.append(ok(handle))
        return handle

    try:
        session = keep(h.WinHttpOpen(f"{NAME}/{text(VERSION)}", 4, None, None, 0))  # 4: прокси Windows
        h.WinHttpSetTimeouts(session, 10000, 10000, 15000, 30000)
        server = keep(h.WinHttpConnect(session, host, 443, 0))
        request = keep(h.WinHttpOpenRequest(server, "GET", path, None, None, None, 0x800000))  # https
        ok(h.WinHttpSendRequest(request, None, 0, None, 0, 0, 0))
        ok(h.WinHttpReceiveResponse(request, None))
        status, size = W.DWORD(), W.DWORD(4)
        ok(h.WinHttpQueryHeaders(request, 19 | 0x20000000, None, C.byref(status), C.byref(size),
                                 None))  # код ответа числом
        if status.value in (403, 429):
            raise Failed(tr("GitHub просит подождать: с вашего адреса было слишком много запросов. "
                            "Попробуйте через час."))
        if status.value != 200:
            raise Failed(tr("GitHub ответил ошибкой {}. Попробуйте позже.").format(status.value))
        buffer, got, total = C.create_string_buffer(2**16), W.DWORD(), 0
        while True:
            if stopped():
                raise Stopped
            ok(h.WinHttpReadData(request, buffer, len(buffer), C.byref(got)))
            if not got.value:
                return
            total += got.value
            if total > limit:
                raise Failed(tr("Файл скачался с ошибкой. Попробуйте ещё раз."))
            write(buffer.raw[:got.value])
    finally:
        for handle in reversed(opened):
            h.WinHttpCloseHandle(handle)


def latest(stopped=lambda: False):
    """Последний выпуск на GitHub."""
    parts = []
    fetch(f"https://api.github.com/repos/{REPO}/releases/latest", parts.append, 2**21, stopped)
    try:
        data = json.loads(b"".join(parts))
        version = tuple(map(int, re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", data["tag_name"]).groups()))
        files = {}
        for x in data["assets"]:
            digest = re.fullmatch(r"sha256:([0-9a-f]{64})", x.get("digest") or "")
            if digest and x["state"] == "uploaded" and 0 < x["size"] < _LIMIT and \
                    x["browser_download_url"].startswith(f"https://github.com/{REPO}/releases/"):
                files[x["name"]] = x["browser_download_url"], x["size"], digest[1]
        # после черты в описании выпуска - установка и контрольные суммы, здесь они не нужны
        notes = re.split(r"\n-{3,}\s*\n", (data["body"] or "").replace("\r", ""))[0].strip()
        return Release(version, notes, files)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Failed(tr("GitHub прислал непонятный ответ. Попробуйте позже.")) from None


def stuck(home):
    """Что делать, если Windows не пускает нас в свою же папку (Program Files); иначе ''."""
    probe = home / f"{NAME}.{os.getpid()}.tmp"
    try:
        probe.write_bytes(b"")
        probe.unlink()
    except PermissionError:
        return tr("Windows не разрешает виджету записывать файлы в его папку:\n{}\n\n"
                  "Поэтому он не может обновиться и не запоминает настройки. Закройте виджет, "
                  "скопируйте его целиком в обычную папку, например в «Документы», старую копию "
                  "удалите и запустите виджет с нового места.").format(home)
    except OSError:  # диск полон или отключён: перенос не поможет
        pass
    return ""


# --- подготовка ---------------------------------------------------------------
def single():
    """Виджет собран одним файлом, а не папкой с _internal."""
    return Path(sys._MEIPASS).resolve().parent != Path(sys.executable).resolve().parent


def _start(exe, *args):
    """Запускает другой exe виджета так, чтобы он не принял себя за часть нынешнего."""
    C.windll.kernel32.SetDllDirectoryW(None)
    return subprocess.Popen([str(exe), *args], cwd=str(exe.parent),
                            env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def _check(exe, stopped):
    """Новая версия должна сама сказать, что работает на этом компьютере."""
    run, until = _start(exe, "--check-portable"), time.monotonic() + 120
    while run.poll() is None and time.monotonic() < until and not stopped():
        time.sleep(.1)
    if run.poll() is None:
        run.kill()
        run.wait()
    if stopped():
        raise Stopped
    if run.returncode:
        raise Failed(tr("Новая версия не прошла проверку на этом компьютере, поэтому осталась "
                        "прежняя."))


def prepare(release, home, one, progress=lambda done: None, stopped=lambda: False):
    """Качает, сверяет и проверяет новую версию. Возвращает папку с ней; старая не тронута."""
    global _used
    name = NAME + (".exe" if one else ".zip")
    if name not in release.files:
        raise Failed(tr("Выпуск {} ещё собирается. Попробуйте через несколько минут.")
                     .format(text(release.version)))
    url, size, digest = release.files[name]
    base = home / FOLDER
    with _lock:
        _used = True
        try:
            shutil.rmtree(base, ignore_errors=True)
            new = base / "new" / NAME
            new.mkdir(parents=True)
            sha, done, file = hashlib.sha256(), 0, (new if one else base) / name
            with open(file, "wb") as f:
                def write(part):
                    nonlocal done
                    f.write(part)
                    sha.update(part)
                    done += len(part)
                    progress(done / size)

                fetch(url, write, size, stopped)
            if done != size or sha.hexdigest() != digest:
                raise Failed(tr("Файл скачался с ошибкой. Попробуйте ещё раз."))
            progress(1)
            if not one:
                with zipfile.ZipFile(file) as z:
                    z.extractall(new.parent)
                file.unlink()
            _check(new / (NAME + ".exe"), stopped)
            return new
        except (OSError, zipfile.BadZipFile) as e:
            shutil.rmtree(base, ignore_errors=True)
            raise Failed(stuck(home) or
                         tr("Не получилось записать новую версию в папку виджета:\n{}\n\n{}")
                         .format(home, getattr(e, "strerror", None) or e)) from None
        except (Failed, Stopped):
            shutil.rmtree(base, ignore_errors=True)
            raise


# --- замена -------------------------------------------------------------------
def _rename(src, dst):
    for left in range(20, -1, -1):  # антивирус может на секунду придержать новый файл
        try:
            return os.rename(src, dst)
        except PermissionError:
            if not left:
                raise
            time.sleep(.15)


def _swap(new, exe, moves):
    """Старое в сторону, новое на его место. Windows позволяет переименовать и запущенный exe.

    Каждый шаг попадает в moves, чтобы его можно было отменить.
    """
    old = new.parent.parent / "old"
    old.mkdir()
    for item in sorted(new.iterdir(), key=lambda x: x.name == NAME + ".exe"):  # exe последним
        # exe могли переименовать: ярлыки и автозапуск помнят его под этим именем
        target = exe if item.name == NAME + ".exe" else exe.parent / item.name
        for src, dst in ((target, old / item.name), (item, target)):
            if src.exists():
                _rename(src, dst)
                moves.append((src, dst))


def install(new, exe, ready):
    """Ставит новую версию и запускает её. Вызывать, когда окна уже закрыты.

    ready - файл, который виджет создаёт, показав окно. Если новая версия закрылась, не создав
    его, возвращаем старую и запускаем её. True, если обновились.
    После замены ничего нового не импортировать: наши модули лежали в прежнем exe.
    """
    moves = []
    try:
        ready.unlink(missing_ok=True)
        _swap(new, exe, moves)
        run = _start(exe)
        for _ in range(12000):  # 10 минут: при сбое на экране висит окно с ошибкой
            if ready.exists():
                return True
            if run.poll() is not None:
                break
            time.sleep(.05)
        else:
            return True
    except OSError:
        pass
    try:
        for src, dst in reversed(moves):
            _rename(dst, src)
        _start(exe)
    except OSError:
        pass
    return False


def clean(home):
    """Убирает за прошлым обновлением: старая версия к этому времени уже закрылась."""
    base = home / FOLDER
    for _ in range(5):
        time.sleep(5)
        with _lock:
            if _used or not base.exists():
                return
            shutil.rmtree(base, ignore_errors=True)
