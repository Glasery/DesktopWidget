"""Окно напоминания: когда и что."""
from datetime import date

from PySide6.QtCore import QDate, QLocale, Qt
from PySide6.QtWidgets import (QCheckBox, QDateEdit, QDialog, QFormLayout, QHBoxLayout, QLineEdit,
                               QPushButton, QVBoxLayout)

import lang
import reminders
from lang import tr


class ReminderWindow(QDialog):
    """Одно на весь запуск. change(старое, новое) сохраняет: нет старого - добавить,
    нет нового - удалить."""

    def __init__(self, change):
        # без родителя: иначе окно вытащило бы виджет поверх программ
        super().__init__(None, Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint |
                         Qt.WindowStaysOnTopHint)
        self.change, self.plan, self.before = change, None, None
        self.day = QDateEdit(calendarPopup=True, displayFormat="dd.MM.yyyy")
        self.day.setDateRange(QDate(1900, 1, 1), QDate(2100, 12, 31))
        self.text = QLineEdit(maxLength=reminders.LIMIT, minimumWidth=300)
        self.yearly = QCheckBox()
        self.drop, self.keep, self.shut = QPushButton(), QPushButton(), QPushButton()
        self.keep.setDefault(True)
        for button in self.drop, self.shut:
            button.setAutoDefault(False)
        self.form, row, box = QFormLayout(), QHBoxLayout(), QVBoxLayout(self)
        self.form.addRow(" ", self.day)
        self.form.addRow(" ", self.text)
        self.form.addRow("", self.yearly)
        row.addWidget(self.drop)
        row.addStretch()
        row.addWidget(self.keep)
        row.addWidget(self.shut)
        box.addLayout(self.form)
        box.addLayout(row)
        box.setSizeConstraint(QVBoxLayout.SetFixedSize)
        self.text.textChanged.connect(lambda text: self.keep.setEnabled(bool(text.strip())))
        self.keep.clicked.connect(self.save)
        self.drop.clicked.connect(self.remove)
        self.shut.clicked.connect(self.close)

    def filled(self):
        return self.day.date(), self.text.text(), self.yearly.isChecked()

    def begin(self, day, plan=None):
        """Новое на этот день или правка plan. Недописанное не затирает, только поднимает окно."""
        if not self.isVisible() or self.filled() == self.before:
            self.plan, self.sure = plan, False
            self.setWindowTitle(tr("Напоминание"))
            self.form.labelForField(self.day).setText(tr("Когда:"))
            self.form.labelForField(self.text).setText(tr("Что:"))
            self.text.setPlaceholderText(tr("Например, день рождения Анны"))
            self.yearly.setText(tr("Повторять каждый год"))
            self.keep.setText(tr("Сохранить"))
            self.shut.setText(tr("Отмена"))
            self.drop.setText(tr("Удалить"))
            self.drop.setVisible(bool(plan))
            self.day.setLocale(QLocale(lang.code))
            self.day.calendarWidget().setLocale(QLocale(lang.code))
            self.day.calendarWidget().setFirstDayOfWeek(Qt.Monday)
            if plan:
                day = date.fromisoformat(plan["date"])
            self.day.setDate(QDate(day.year, day.month, day.day))
            self.text.setText(plan["text"] if plan else "")
            self.yearly.setChecked(plan["yearly"] if plan else True)
            self.keep.setEnabled(bool(plan))
            self.before = self.filled()
        self.show()
        self.raise_()
        self.activateWindow()
        self.text.setFocus()

    def save(self):
        day, text, yearly = self.filled()
        self.close()
        self.change(self.plan, reminders.make(date(day.year(), day.month(), day.day()), text,
                                              yearly))

    def remove(self):
        if not self.sure:  # первый щелчок мог быть случайным
            self.sure = True
            self.drop.setText(tr("Точно удалить?"))
            return
        self.close()
        self.change(self.plan, None)
