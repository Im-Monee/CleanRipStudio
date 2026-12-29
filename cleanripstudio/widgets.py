"""Parts that every window uses, so that all of them look and behave the same."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFrame, QLabel, QLayout, QLineEdit, QScrollArea,
                               QTableWidget, QHeaderView, QVBoxLayout, QWidget)

#########
# Texts #
#########

GAP = "\u200b"  # invisible: a line may break here


def breakable(text: str) -> str:
    """Let long paths and file names continue on the next line."""
    text = re.sub(r"(?<=[/\\_.\-])(?=\w)", GAP, text)
    return re.sub(r"(\w{30})(?=\w)", rf"\1{GAP}", text)


class Text(QLabel):
    """A label that shows all of its text, on as many lines as it needs."""

    def __init__(self, text: str = "", style: str = ""):
        super().__init__()
        self.setObjectName(style)  # "title", "muted" or nothing
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(text)

    def setText(self, text: str) -> None:
        super().setText(breakable(text))

    def text(self) -> str:
        return super().text().replace(GAP, "")


class PathField(QLineEdit):
    """Shows a path. If it is too long, the middle is left out and a tooltip has all of it."""

    def __init__(self, path: str = "", hint: str = ""):
        super().__init__()
        self.path = ""
        self.setReadOnly(True)
        self.setPlaceholderText(hint)
        self.setText(path)

    def setText(self, path: str) -> None:
        self.path = path
        self.setToolTip(path)
        self.show_path()

    def text(self) -> str:
        return self.path

    def clear(self) -> None:
        self.setText("")

    def show_path(self) -> None:
        super().setText(self.fontMetrics().elidedText(
            self.path, Qt.TextElideMode.ElideMiddle, self.width() - 24))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.show_path()


###################
# Lists and panel #
###################

def fit_rows(table: QTableWidget) -> None:
    """Rows grow when a name needs two lines."""
    table.setWordWrap(True)
    table.verticalHeader().setMinimumSectionSize(34)
    table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)


def side_panel(layout: QLayout, width: int) -> QScrollArea:
    """The column beside a list. It scrolls if there is too much text."""
    content = QWidget()
    content.setLayout(layout)
    panel = QScrollArea()
    panel.setWidget(content)
    panel.setWidgetResizable(True)
    panel.setFrameShape(QFrame.Shape.NoFrame)
    panel.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    panel.setFixedWidth(width)
    # Without this the panel would use the lighter background of lists.
    panel.viewport().setAutoFillBackground(False)
    content.setAutoFillBackground(False)
    return panel


################
# Window sizes #
################

def fix_size(window: QWidget, width: int, height: int) -> None:
    """Give a window its only size, or a smaller one if the screen is small."""
    screen = window.screen().availableGeometry()
    window.setFixedSize(min(width, screen.width()), min(height, screen.height() - 40))


class Dialog(QDialog):
    """A window with a title, a description and a fixed size that always fits its text."""

    WIDTH = 660

    def __init__(self, parent: QWidget | None, name: str, description: str):
        super().__init__(parent)
        self.setWindowTitle(name)
        self.heading, self.description = Text(name, "title"), Text(description, "muted")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(20, 20, 20, 20)
        self.column.setSpacing(14)
        self.column.addWidget(self.heading)
        self.column.addWidget(self.description)

    def fit(self) -> None:
        """Call this when a text changes or a widget is shown or hidden."""
        self.column.activate()
        fix_size(self, self.WIDTH, self.column.totalHeightForWidth(self.WIDTH))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.fit()
