"""Обновление готовых сборок. Сеть и подготовка файлов выполняются вне потока Qt."""
import os
import shutil
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from lang import tr
from release_feed import VERSION, fetch
from update_install import launch

DAY = 86400
PREFIX = ".dw-update-"
CURRENT = ".".join(map(str, VERSION))
reserved = os.path.isreserved if hasattr(os.path, "isreserved") else lambda p: Path(p).is_reserved()


def unpack(archive, dest, cancel):
    """В архиве релиза единственная папка DesktopWidget. Данные пользователя не принимаем."""
    with zipfile.ZipFile(archive) as z:
        if len(z.filelist) > 5000 or sum(i.file_size for i in z.filelist) > 512 * 1024**2:
            raise ValueError("archive size")
        for item in z.filelist:
            if cancel.is_set():
                raise InterruptedError
            parts = item.filename.rstrip("/").split("/")
            if (parts[0] != "DesktopWidget" or any(
                    not p or p.endswith((" ", ".")) or "\\" in p or ":" in p or reserved(p)
                    for p in parts)):
                raise ValueError("archive path")
            if item.is_dir():
                continue
            if len(parts) < 2 or not (parts[1] in ("_internal", "licenses") and len(parts) > 2
                                      or parts[1:] in (["DesktopWidget.exe"], ["LICENSE.txt"])):
                raise ValueError("unexpected file")
            target = dest.joinpath(*parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as src, target.open("xb") as out:
                shutil.copyfileobj(src, out)
    for name in ("DesktopWidget.exe", "LICENSE.txt", "_internal/PySide6/plugins/platforms/qwindows.dll"):
        if not (dest / name).is_file():
            raise ValueError(name)
    if not (dest / "licenses").is_dir():
        raise ValueError("licenses")


def signal_ready(exe):
    """Сигнал помощнику только после запуска нового экземпляра в цикле событий Qt."""
    name = os.environ.pop("DESKTOPWIDGET_READY_DIR", "")
    if name:
        stage = Path(name)
        if stage.parent == exe.parent and stage.name.startswith(PREFIX) and (stage / "proceed").is_file():
            try:
                if (stage / "tag").read_text("ascii") == "v" + CURRENT:
                    (stage / "ready").touch(exist_ok=False)
                    return
            except OSError:
                pass
            QApplication.quit()  # помощник вернёт старую версию


class Updates:
    def __init__(self, widget):
        self.widget = widget
        self.exe = Path(sys.executable).resolve()
        self.single = Path(sys._MEIPASS).resolve() != self.exe.parent / "_internal"
        self.worker = self.stage = None
        self.cancel = threading.Event()
        self.status = ""
        self.schedule = QTimer(widget, singleShot=True)
        self.schedule.timeout.connect(self.start)
        self.poll = QTimer(widget, interval=300)
        self.poll.timeout.connect(self.finish)
        QApplication.instance().aboutToQuit.connect(self.stop)
        if self.enabled:
            self.schedule.start(60000)

    @property
    def enabled(self):
        return self.widget.cfg.get("auto_update", True) is True

    def menu(self, parent):
        menu = parent.addMenu(tr("Обновления") + " · " + CURRENT)
        toggle = menu.addAction(tr("Автообновление с GitHub"))
        toggle.setCheckable(True)
        toggle.setChecked(self.enabled)
        toggle.triggered.connect(self.toggle)
        action = menu.addAction(tr("Проверить и установить"))
        action.setEnabled(self.worker is None)
        action.triggered.connect(lambda: self.start(manual=True))
        if self.status:
            menu.addAction(tr(self.status)).setEnabled(False)

    def toggle(self, on):
        self.widget.cfg["auto_update"] = on
        self.widget.save()
        if on:
            self.schedule.start(1000)
        else:
            self.stop()

    def stop(self):
        self.schedule.stop()
        self.cancel.set()

    def start(self, manual=False):
        if self.enabled:
            self.schedule.start(DAY * 1000)
        if self.worker or not (manual or self.enabled):
            return
        if self.widget.curtain.isVisible():
            self.status = "Обновление отложено"
            if self.enabled:
                self.schedule.start(5 * 60000)
            return
        self.status = "Проверка обновлений…"
        self.cancel = threading.Event()
        self.worker = threading.Thread(target=self.prepare, args=(manual,), daemon=True)
        self.worker.start()
        self.poll.start()

    def prepare(self, manual):
        self.result = "Не удалось обновить виджет"
        try:
            # При откате не устраиваем цикл повторных установок на каждом запуске.
            if not manual and any(time.time() - f.stat().st_mtime < DAY
                                  for f in self.exe.parent.glob(PREFIX + "*/failed")):
                return
            self.stage = Path(tempfile.mkdtemp(prefix=PREFIX, dir=self.exe.parent))
            release = fetch(VERSION, self.single, self.stage, self.cancel)
            if release is None:
                self.result = "Установлена последняя версия"
                return
            tag, file = release
            dest = self.stage / "new"
            dest.mkdir()
            if self.single:
                file.rename(dest / self.exe.name)
            else:
                unpack(file, dest, self.cancel)
                file.unlink()
            if not self.cancel.is_set():
                launch(self.exe, self.stage, self.single)
                (self.stage / "tag").write_text(tag, "ascii")
                self.deadline = time.monotonic() + 24
                self.result = None
        except Exception:
            # Любая ошибка загрузки, распаковки или запуска помощника оставляет виджет на месте.
            return

    def finish(self):
        if self.worker.is_alive():
            return
        self.poll.stop()
        self.worker = None
        if self.cancel.is_set():
            self.status = ""
        elif self.result is not None:
            self.status = self.result
        elif time.monotonic() >= self.deadline:
            self.status = "Не удалось обновить виджет"
        elif (self.widget.curtain.isVisible() or self.widget.pressed or self.widget.armed
              or QApplication.activeModalWidget() or QApplication.activePopupWidget()):
            self.status = "Обновление отложено"
            if self.enabled:
                self.schedule.start(5 * 60000)
        else:
            try:
                (self.stage / "proceed").touch(exist_ok=False)
            except OSError:
                self.status = "Не удалось обновить виджет"
            else:
                self.widget.leave()
                return
        if self.stage:
            shutil.rmtree(self.stage, ignore_errors=True)
            self.stage = None
