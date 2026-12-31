"""The jobs that go on after their window was closed, at the top of the main window."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSizePolicy, QWidget

from .home import Badge
from .job_dialog import JobDialog
from .steps import OK, WARN


class JobButton(QPushButton):
    """The name of a job and how far it is. A click opens its window again."""

    def __init__(self, dialog: JobDialog):
        super().__init__()
        self.dialog = dialog
        self.setMinimumWidth(130)
        self.setMaximumWidth(290)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_progress()

    def sizeHint(self) -> QSize:
        return QSize(290, 46)

    def show_progress(self) -> None:
        name, text = self.dialog.windowTitle(), self.dialog.progress.format()
        self.setAccessibleName(f"{name}: {text}")
        self.setToolTip(f"{name}\n{text}\nClick to open its window")
        self.update()

    def paintEvent(self, _event) -> None:
        p, palette = QPainter(self), self.palette()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = palette.color(QPalette.ColorRole.Highlight)
        muted = palette.color(QPalette.ColorRole.PlaceholderText)
        busy, bar = self.dialog.busy(), self.dialog.progress
        color = accent if busy else QColor(OK if bar.format() == "Done" else WARN)
        area = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = QPainterPath()
        shape.addRoundedRect(area, 7, 7)
        p.fillPath(shape, palette.color(QPalette.ColorRole.Base))
        p.save()
        p.setClipPath(shape)
        part = bar.value() / max(1, bar.maximum()) if busy else 1
        p.fillRect(QRectF(0, self.height() - 4, self.width() * part, 4), color)
        p.restore()
        line = QColor(muted)
        line.setAlphaF(0.4)
        active = self.underMouse() or self.hasFocus()
        p.setPen(QPen(accent if active else line, 1))
        p.drawPath(shape)
        inside = self.rect().adjusted(12, 5, -12, -7)
        for font, pen, flag, text in (
                (Badge.font(self.font()), palette.color(QPalette.ColorRole.WindowText),
                 Qt.AlignmentFlag.AlignTop, self.dialog.windowTitle()),
                (self.font(), muted, Qt.AlignmentFlag.AlignBottom, bar.format())):
            p.setFont(font)
            p.setPen(pen)
            p.drawText(inside, flag | Qt.AlignmentFlag.AlignLeft, p.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, inside.width()))


class Background(QWidget):
    """Holds the windows of these jobs. One that ended stays until the user opens it."""

    opened = Signal(object)  # the window that the user wants to see again
    ended = Signal(object)

    def __init__(self):
        super().__init__()
        self.buttons: list[JobButton] = []
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(8)
        self.row.addStretch(1)
        self.hide()

    def add(self, dialog: JobDialog) -> None:
        if any(button.dialog is dialog for button in self.buttons):
            return
        button = JobButton(dialog)
        button.clicked.connect(lambda: self.opened.emit(dialog))
        self.buttons.append(button)
        self.row.insertWidget(len(self.buttons) - 1, button, 100)
        dialog.changed.connect(self.on_changed)
        self.show()

    def remove(self, dialog: JobDialog) -> None:
        for button in [button for button in self.buttons if button.dialog is dialog]:
            dialog.changed.disconnect(self.on_changed)
            self.buttons.remove(button)
            self.row.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.setVisible(bool(self.buttons))

    def on_changed(self) -> None:
        dialog = self.sender()
        for button in self.buttons:
            if button.dialog is dialog:
                button.show_progress()
        if not dialog.busy():
            self.ended.emit(dialog)

    def running(self) -> list[JobDialog]:
        return [button.dialog for button in self.buttons if button.dialog.busy()]

    def find(self, kind: type[JobDialog]) -> JobDialog | None:
        """The window of this kind, if there is one here."""
        return next((button.dialog for button in self.buttons
                     if isinstance(button.dialog, kind)), None)
