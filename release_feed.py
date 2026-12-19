"""Проверка стабильного выпуска и загрузка файла. Ничего не распаковывает и не запускает."""
import hashlib
import json
import re
import time
from pathlib import Path
from threading import Event
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

VERSION = (1, 0, 0)  # также используется в exe.spec
LATEST = "https://api.github.com/repos/Glasery/DesktopWidget/releases/latest"
DOWNLOAD = "https://github.com/Glasery/DesktopWidget/releases/download"
HOSTS = {"release-assets.githubusercontent.com", "objects.githubusercontent.com",
         "github-releases.githubusercontent.com"}
MAX_JSON = 1024 * 1024
MAX_FILE = 256 * 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    # Проверяем Location сами до следующего запроса, не читая тело перенаправления.
    def http_error_302(self, req, fp, code, msg, headers):
        return fp

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _check(cancelled, deadline):
    if cancelled.is_set():
        raise InterruptedError("Загрузка отменена")
    if time.monotonic() >= deadline:
        raise TimeoutError("Истекло время загрузки")


def _read(url, limit, cancelled):
    opener = build_opener(_NoRedirect)
    deadline = time.monotonic() + (30 if url == LATEST else 180)
    for _ in range(4):
        _check(cancelled, deadline)
        req = Request(url, headers={"User-Agent": "DesktopWidget"})
        with opener.open(req, timeout=15) as response:
            if response.status in (301, 302, 303, 307, 308) and url != LATEST:
                url = response.headers.get("Location", "")
                target = urlsplit(url)
                if target.scheme != "https" or target.netloc not in HOSTS:
                    raise ValueError("Недопустимый адрес загрузки")
                continue
            if response.status != 200:
                raise OSError(f"GitHub: HTTP {response.status}")
            length = response.headers.get("Content-Length")
            if length is not None and int(length) > limit:
                raise ValueError("Превышен допустимый размер ответа")
            while True:
                _check(cancelled, deadline)
                block = response.read1(min(limit + 1, 128 * 1024))
                _check(cancelled, deadline)
                if not block:
                    return
                limit -= len(block)
                if limit < 0:
                    raise ValueError("Превышен допустимый размер ответа")
                yield block
    raise ValueError("Слишком много перенаправлений")


def fetch(current: tuple[int, int, int], single: bool, folder: Path,
          cancelled: Event) -> tuple[str, Path] | None:
    """Возвращает тег и проверенный файл в новой временной папке вызывающего кода."""
    release = json.loads(b"".join(_read(LATEST, MAX_JSON, cancelled)))
    tag = release["tag_name"]
    if (release["draft"] is not False or release["prerelease"] is not False
            or not re.fullmatch(r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", tag)):
        raise ValueError("Некорректный стабильный выпуск")
    if tuple(map(int, tag[1:].split("."))) <= current:
        return None

    name = "DesktopWidget.exe" if single else "DesktopWidget.zip"
    assets = [a for a in release["assets"] if a["name"] == name]
    if len(assets) != 1:
        raise ValueError(f"{tag}: нужен один файл {name}")
    asset = assets[0]
    url = f"{DOWNLOAD}/{tag}/{name}"
    size, digest = asset["size"], asset.get("digest") or ""
    if (asset["browser_download_url"] != url or type(size) is not int or not 0 < size <= MAX_FILE
            or not re.fullmatch("sha256:[0-9a-f]{64}", digest)):
        raise ValueError(f"{name}: неверный адрес, размер или SHA-256")

    path = folder / name
    sha = hashlib.sha256()
    out = path.open("xb")
    try:
        with out:
            for block in _read(url, size, cancelled):
                out.write(block)
                sha.update(block)
            if out.tell() != size or digest != "sha256:" + sha.hexdigest():
                raise ValueError(f"{name}: размер или SHA-256 не совпадает")
        if cancelled.is_set():
            raise InterruptedError("Загрузка отменена")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return tag, path
