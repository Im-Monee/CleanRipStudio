"""Parts that every window uses, so that all of them look and behave the same."""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QLabel, QLayout, QLineEdit,
                               QProgressBar, QPushButton, QScrollArea,
                               QTableWidget, QTableWidgetItem, QHeaderView, QVBoxLayout, QWidget)

from . import themes

#########
# Texts #
#########

GAP = "\u200b"  # invisible: a line may break here


def breakable(text: str) -> str:
    """Let long paths and file names continue on the next line."""
    text = re.sub(r"(?<=[/\\_.\-])(?=\w)", GAP, text)
    return re.sub(r"(\w{20})(?=\w)", rf"\1{GAP}", text)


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


def shorten(metrics: QFontMetrics, area: QRect, text: str) -> str:
    """Leave out the end of a text that needs more lines than there is room for."""
    wrap = Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere
    while len(text) > 1 and metrics.boundingRect(area, int(wrap), text).height() > area.height():
        text = text.rstrip("…")[:-1].rstrip() + "…"
    return text


class PathTitle(QLabel):
    """A path on one line. If it is too long, the middle is left out and a tooltip has all of it."""

    def __init__(self):
        super().__init__()
        self.setObjectName("title")
        self.setMinimumWidth(60)
        self.path = ""

    def show_path(self, path: str) -> None:
        self.path = path
        self.setToolTip(path)
        self.fit()

    def fit(self) -> None:
        self.setText(self.fontMetrics().elidedText(
            self.path, Qt.TextElideMode.ElideMiddle, self.width()))

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        size.setWidth(60)
        return size

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.fit()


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


##########################
# Progress and on or off #
##########################

class ProgressBar(QProgressBar):
    """Its text has another color on the full part, so that it can be read everywhere."""

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area, shape = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), QPainterPath()
        radius = min(6, area.height() / 2)
        shape.addRoundedRect(area, radius, radius)
        p.fillPath(shape, themes.color("base"))
        length = max(0, self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        full = QRectF(0, 0, self.width() * length, self.height())
        for part, back, front in ((full, "fill", "on"),
                                  (QRectF(self.rect()).adjusted(full.width(), 0, 0, 0), "base",
                                   "text")):
            p.save()
            p.setClipRect(part)
            p.fillPath(shape, themes.color(back))
            p.setPen(themes.color(front))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())
            p.restore()
        p.setPen(QPen(themes.color("border"), 1))
        p.drawPath(shape)


class Switch(QCheckBox):
    """A check box that looks like a switch. The text for it is beside it."""

    def __init__(self, on: bool):
        super().__init__()
        self.setChecked(on)
        self.setFixedSize(44, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def hitButton(self, point) -> bool:
        return self.rect().contains(point)

    def paintEvent(self, _event) -> None:
        p, on = QPainter(self), self.isChecked()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        ring = "text" if self.hasFocus() else "fill" if on else "muted"
        p.setPen(QPen(themes.color(ring), 1.5))
        p.setBrush(themes.color("fill" if on else "window"))
        p.drawRoundedRect(area, 11, 11)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(themes.color("on" if on else "muted"))
        p.drawEllipse(QPointF(area.right() - 11 if on else area.left() + 11,
                              area.center().y()), 7, 7)


###################
# Lists and panel #
###################

def fit_rows(table: QTableWidget) -> None:
    """Rows grow when a name needs two lines."""
    table.setWordWrap(True)
    table.verticalHeader().setMinimumSectionSize(34)
    table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)


class Columns(QObject):
    """Lets the user set the width of each column. Together they always fill the list.

    A column that grows takes the space from the ones after it, down to their smallest width.
    A longer text ends with "…". The first column follows the size of the window. The titles stay
    in the middle of their columns, and a line divides each column from the next.
    """

    FIRST, OTHERS = 100, 56  # the smallest widths

    def __init__(self, table: QTableWidget):
        super().__init__(table)
        self.table, self.header = table, table.horizontalHeader()
        self.chosen = False  # the user set a width, so the texts no longer decide
        self.busy = False
        table.setWordWrap(False)
        table.setTextElideMode(Qt.TextElideMode.ElideRight)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.header.setMinimumSectionSize(20)
        self.header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        self.header.setHighlightSections(False)
        # On the table and not inside it, so that they do not move when the list scrolls.
        self.dividers = [QWidget(table) for _ in range(self.header.count() - 1)]
        for divider in self.dividers:
            divider.setObjectName("divider")
            divider.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            divider.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.header.sectionResized.connect(self.on_resized)
        table.viewport().installEventFilter(self)

    def smallest(self, column: int) -> int:
        return max(self.OTHERS if column else self.FIRST, self.header.sectionSizeHint(column))

    def widths(self) -> list[int]:
        return [self.header.sectionSize(n) for n in range(self.header.count())]

    def fit(self) -> None:
        """Make room for the texts, unless the user chose the widths."""
        widths = self.widths()
        if not self.chosen:
            widths[1:] = [max(self.smallest(n), self.table.sizeHintForColumn(n))
                          for n in range(1, len(widths))]
        self.fill(widths)

    def fill(self, widths: list[int]) -> None:
        """Give the first column what is left. If that is too little, the others shrink."""
        widths[0] = self.table.viewport().width() - sum(widths[1:])
        missing = self.smallest(0) - widths[0]
        for n in range(1, len(widths)):
            if missing <= 0:
                break
            less = min(missing, widths[n] - self.smallest(n))
            widths[n] -= less
            widths[0] += less
            missing -= less
        self.apply(widths)

    def apply(self, widths: list[int]) -> None:
        self.busy = True
        for n, width in enumerate(widths):
            self.header.resizeSection(n, width)
        self.busy = False
        area = self.table.viewport().geometry()
        for n, divider in enumerate(self.dividers, 1):
            top = self.table.frameWidth()
            divider.setGeometry(area.x() + self.header.sectionViewportPosition(n) - 1, top,
                                1, area.bottom() + 1 - top)

    def on_resized(self, column: int, old: int, new: int) -> None:
        if self.busy:
            return
        widths = self.widths()
        widths[column] = old
        if column < len(widths) - 1:  # the end of the last one is the end of the list
            self.chosen = True
            wanted = max(new, self.smallest(column)) - old
            if wanted < 0:
                widths[column + 1] -= wanted
                widths[column] += wanted
            for n in range(column + 1, len(widths)):
                if wanted <= 0:
                    break
                less = min(wanted, widths[n] - self.smallest(n))
                widths[n] -= less
                widths[column] += less
                wanted -= less
        self.apply(widths)

    def eventFilter(self, _object: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize:
            self.fit()
        return False


def cell(text: str) -> QTableWidgetItem:
    """One text in a list. The tooltip has all of it, for a narrow column."""
    item = QTableWidgetItem(text)
    item.setToolTip(text)
    return item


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


def divider() -> QWidget:
    line = QWidget()
    line.setObjectName("divider")
    line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    line.setFixedHeight(1)
    return line


################
# Window sizes #
################

def fix_size(window: QWidget, width: int, height: int) -> None:
    """Give a window its only size, or a smaller one if the screen is small."""
    screen = window.screen().availableGeometry()
    window.setFixedSize(min(width, screen.width()), min(height, screen.height() - 40))


def smallest_size(window: QWidget, width: int, height: int) -> None:
    """Start a window at its smallest size. The user can make it larger."""
    screen = window.screen().availableGeometry()
    window.setMinimumSize(min(width, screen.width()), min(height, screen.height() - 40))
    window.resize(window.minimumSize())


class Dialog(QDialog):
    """A window with a title, a description and a fixed size that always fits its text."""

    WIDTH = 660
    enter = False  # True if Enter starts the main button from every field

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

    def keyPressEvent(self, event) -> None:
        """Without this, Enter in a field presses the first button of the window."""
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not self.enter
                and not isinstance(self.focusWidget(), QPushButton)):
            return
        super().keyPressEvent(event)
