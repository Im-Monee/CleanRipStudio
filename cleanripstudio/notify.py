"""Tell the user that a long job ended while they look at something else."""

from __future__ import annotations

import shutil
import subprocess
import sys

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QFrame, QMainWindow, QSystemTrayIcon, QVBoxLayout

from .awake import system_env
from .widgets import Text

LONG = 30  # seconds. The user is probably still there after a shorter job


class Message(QFrame):
    """A small window in the corner of the screen, for a system that shows no messages."""

    clicked = Signal()

    def __init__(self, title: str, text: str):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName("card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        column = QVBoxLayout(self)
        column.setContentsMargins(18, 14, 18, 14)
        column.setSpacing(4)
        for line, style in (("CleanRip Studio", "muted"), (title, "name"), (text, "")):
            column.addWidget(Text(line, style))
        self.setFixedSize(340, column.totalHeightForWidth(340))
        place = QApplication.primaryScreen().availableGeometry()
        self.move(place.right() - 340 - 16, place.bottom() - self.height() - 16)
        QTimer.singleShot(12_000, self, self.hide)

    def mousePressEvent(self, _event) -> None:
        self.hide()
        self.clicked.emit()


class Notifier(QObject):
    def __init__(self, window: QMainWindow, picture: str):
        super().__init__(window)
        self.window, self.picture = window, picture
        self.tray: QSystemTrayIcon | None = None
        self.message: Message | None = None
        QApplication.instance().applicationStateChanged.connect(self.on_state)

    @staticmethod
    def away() -> bool:
        return QApplication.applicationState() != Qt.ApplicationState.ApplicationActive

    def job_ended(self, title: str, text: str, seconds: float) -> None:
        if seconds >= LONG and self.away():
            QApplication.alert(self.window)
            self.show(title, text)

    def show(self, title: str, text: str) -> None:
        if sys.platform != "win32" and shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "-a", "CleanRip Studio", "-i", self.picture, "--",
                              title, text], env=system_env())
            return
        # In Windows, the user or another program can turn these messages off.
        if not (QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages()):
            self.close_message()
            self.message = Message(title, text)
            self.message.clicked.connect(self.open_window)
            self.message.show()
            return
        if self.tray is None:
            self.tray = QSystemTrayIcon(self.window.windowIcon(), self)
            self.tray.setToolTip("CleanRip Studio")
            self.tray.messageClicked.connect(self.open_window)
            self.tray.activated.connect(lambda _reason: self.open_window())
        # Windows takes the message away with the icon, so it stays until the user is back.
        self.tray.show()
        self.tray.showMessage(title, text, self.window.windowIcon())

    def open_window(self) -> None:
        self.window.setWindowState(self.window.windowState() & ~Qt.WindowState.WindowMinimized)
        self.window.raise_()
        self.window.activateWindow()

    def on_state(self, state: Qt.ApplicationState) -> None:
        if state == Qt.ApplicationState.ApplicationActive:
            self.close_message()
            if self.tray:
                self.tray.hide()

    def close_message(self) -> None:
        if self.message:
            self.message.hide()
            self.message.deleteLater()
            self.message = None
