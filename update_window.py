"""Окно обновления: проверка, описание новой версии, загрузка."""
import os
import sys
import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QTextEdit,
                               QVBoxLayout)

import updates
from lang import tr


class UpdateWindow(QDialog):
    """Одно на весь запуск. Работа идёт в стороне, окно только показывает, что происходит."""
    told = Signal(object, str, object)  # чья это новость, какая, подробности

    def __init__(self, home, install):
        # без родителя: иначе окно вытащило бы виджет поверх программ
        super().__init__(None, Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint |
                         Qt.WindowStaysOnTopHint)
        self.home, self.install = home, install
        self.frozen = getattr(sys, "frozen", False)
        self.stop, self.thread, self.release = threading.Event(), None, None
        self.label = QLabel(wordWrap=True, textFormat=Qt.PlainText, minimumWidth=380)
        self.notes = QTextEdit(readOnly=True, minimumHeight=190)
        self.bar = QProgressBar(textVisible=False)
        self.go, self.shut = QPushButton(), QPushButton()
        self.go.clicked.connect(self.act)
        self.shut.clicked.connect(self.close)
        box, row = QVBoxLayout(self), QHBoxLayout()
        box.setSizeConstraint(QVBoxLayout.SetFixedSize)
        for x in (self.label, self.notes, self.bar):
            box.addWidget(x)
        row.addStretch()
        row.addWidget(self.go)
        row.addWidget(self.shut)
        box.addLayout(row)
        self.told.connect(self.hear, Qt.QueuedConnection)

    def view(self, label, bar=None, go=None, shut="Закрыть", notes=None):
        """bar: None - нет полоски, 0 - занят, дальше проценты."""
        self.label.setText(label)
        self.notes.setVisible(bool(notes))
        if notes:
            self.notes.document().setMarkdown(
                notes, QTextDocument.MarkdownDialectGitHub | QTextDocument.MarkdownNoHTML)
        self.bar.setVisible(bar is not None)
        self.bar.setRange(0, 100 if bar else 0)
        self.bar.setValue(bar or 0)
        self.go.setVisible(bool(go))
        self.go.setText(go and tr(go))
        self.shut.setText(tr(shut))
        (self.go if go else self.shut).setDefault(True)

    def begin(self):
        """Показывает окно и спрашивает GitHub; если уже открыто - просто поднимает."""
        if not self.isVisible():
            self.setWindowTitle(tr("Обновление виджета"))
            self.release = None
            self.view(tr("Проверяю, есть ли новая версия…"), bar=0, shut="Отмена")
            self.work(lambda stop, tell: tell("found", updates.latest(stop.is_set)))
            self.show()
        self.raise_()
        self.activateWindow()

    def work(self, job):
        """Запускает job в стороне. Прежняя работа, если её отменили, сначала закончится."""
        self.stop.set()
        stop, before = threading.Event(), self.thread
        self.stop = stop

        def tell(what, data=None):
            self.told.emit(stop, what, data)

        def body():
            if before:
                before.join()
            try:
                job(stop, tell)
            except updates.Stopped:
                pass
            except updates.Failed as e:
                tell("failed", str(e))
            except Exception as e:  # иначе окно осталось бы ждать вечно
                tell("failed", f"{type(e).__name__}: {e}")

        self.thread = threading.Thread(target=body, daemon=True)
        self.thread.start()

    def hear(self, stop, what, data):
        if stop is not self.stop or stop.is_set():
            return  # новость от отменённой работы
        if what == "failed":
            self.release = None
            self.view(data, go="Открыть страницу")
        elif what == "found":
            self.found(data)
        elif what == "progress":
            self.view(tr("Скачиваю версию {}: {}%").format(
                updates.text(self.release.version), data), bar=data, shut="Отмена")
        elif what == "check":
            self.view(tr("Проверяю, что новая версия работает на этом компьютере…"), bar=0,
                      shut="Отмена")
        elif what == "ready":
            why = self.install(data)
            if why:
                self.release = None
                self.view(why)

    def found(self, release):
        now, new = updates.text(updates.VERSION), updates.text(release.version)
        if release.version <= updates.VERSION:
            self.view(tr("Новых версий нет. У вас {}.").format(now))
            return
        about = tr("Вышла версия {}, у вас {}.").format(new, now)
        why = self.frozen and updates.stuck(self.home)
        if why:  # говорим сразу, а не после загрузки
            self.view(about + "\n\n" + why, go="Открыть страницу")
        elif self.frozen:
            self.release = release
            about += "\n" + tr("Виджет скачает её, проверит и перезапустится. Настройки сохранятся.")
            self.view(about, go="Обновить", shut="Не сейчас", notes=release.notes)
        else:  # код на Python человек мог менять, его не трогаем
            about += "\n" + tr("Виджет запущен через Python, его обновляют вручную.")
            self.view(about, go="Открыть страницу", notes=release.notes)

    def act(self):
        release = self.release
        if not release:
            os.startfile(updates.PAGE)
            self.close()
            return

        def job(stop, tell):
            last = -1

            def progress(done):
                nonlocal last
                if int(done * 100) != last:
                    last = int(done * 100)
                    tell("check" if done >= 1 else "progress", last)

            tell("ready", updates.prepare(release, self.home, updates.single(), progress,
                                          stop.is_set))

        self.view(tr("Скачиваю версию {}: {}%").format(updates.text(release.version), 0), bar=0,
                  shut="Отмена")
        self.work(job)

    def hideEvent(self, e):
        self.stop.set()
        super().hideEvent(e)
