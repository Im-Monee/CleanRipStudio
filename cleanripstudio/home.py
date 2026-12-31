"""Parts of the main window: icons, colored results, small covers, and the first buttons."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QImage, QPainter, QPen,
                           QPixmap)
from PySide6.QtWidgets import (QApplication, QLabel, QPushButton, QStyle, QStyledItemDelegate,
                               QStyleOptionViewItem, QVBoxLayout, QWidget)

from . import themes
from .dump import DiscHeader
from .online import COVER_KINDS, find_art, saved_kind
from .wall import Wall
from .widgets import Text

SMALL_COVER = QSize(26, 36)
ROW = 46  # the height of a row with a small cover


#########
# Icons #
#########

def icon(name: str, color: str, size: int = 18) -> QIcon:
    """A line drawing on a grid of 24 x 24, sharp on every screen."""
    scale = 3
    picture = QPixmap(size * scale, size * scale)
    picture.fill(Qt.GlobalColor.transparent)
    p = QPainter(picture)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size * scale / 24, size * scale / 24)
    pen = QPen(QColor(color), 1.9)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    def line(*points: tuple[float, float]) -> None:
        p.drawPolyline([QPointF(*point) for point in points])
    if name == "card":
        line((6, 21), (6, 6), (10, 2.5), (18, 2.5), (18, 21), (6, 21))
        line((10.5, 6), (10.5, 9))
        line((14, 6), (14, 9))
    elif name == "folder":
        line((3, 19.5), (3, 5), (9, 5), (11.5, 8), (21, 8), (21, 19.5), (3, 19.5))
    elif name == "library":
        for x in (3.5, 13.5):
            for y in (3.5, 13.5):
                p.drawRoundedRect(QRectF(x, y, 7, 7), 1.5, 1.5)
    elif name == "check":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        line((8, 12.4), (11, 15.2), (16.2, 9))
    elif name == "repair":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        line((12, 8), (12, 16))
        line((8, 12), (16, 12))
    elif name == "palette":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        for x, y in ((8, 9.5), (12, 7.2), (16, 9.5), (8.5, 14.5)):
            p.drawEllipse(QPointF(x, y), 0.7, 0.7)
    elif name == "picture":
        p.drawRoundedRect(QRectF(4.5, 2.5, 15, 19), 2, 2)
        p.drawEllipse(QPointF(12, 12), 4.2, 4.2)
        p.drawEllipse(QPointF(12, 12), 0.6, 0.6)
    elif name == "globe":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawEllipse(QRectF(8, 3, 8, 18))
        line((3.5, 12), (20.5, 12))
    elif name == "search":
        p.drawEllipse(QRectF(4, 4, 12, 12))
        line((14.6, 14.6), (20, 20))
    p.end()
    picture.setDevicePixelRatio(scale)
    return QIcon(picture)


###################
# Colored results #
###################

class Badge(QStyledItemDelegate):
    """The text of a cell on a rounded background, both in the color of the text."""

    @staticmethod
    def font(base: QFont) -> QFont:
        font = QFont(base)
        font.setWeight(QFont.Weight.DemiBold)
        return font

    def sizeHint(self, option, index) -> QSize:
        width = QFontMetrics(self.font(option.font)).horizontalAdvance(index.data() or "")
        return QSize(width + 40, ROW)

    def paint(self, p: QPainter, option, index) -> None:
        empty = QStyleOptionViewItem(option)
        self.initStyleOption(empty, index)
        text, empty.text = empty.text, ""
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, empty, p, option.widget)
        brush = index.data(Qt.ItemDataRole.ForegroundRole)
        if not text or brush is None:
            return
        front = brush.color()
        back = themes.mix(front, themes.color("base"), themes.BADGE)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(self.font(option.font))
        area, metrics = QRectF(option.rect), p.fontMetrics()
        width = min(metrics.horizontalAdvance(text) + 22, area.width() - 10)
        place = QRectF(area.center().x() - width / 2, area.center().y() - 11.5, width, 23)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(back)
        p.drawRoundedRect(place, 11.5, 11.5)
        p.setPen(front)
        p.drawText(place, Qt.AlignmentFlag.AlignCenter,
                   metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(width - 12)))
        p.restore()


################
# Small covers #
################

class SmallCovers(QObject):
    """The saved covers for the list, drawn in a thread. Nothing is downloaded."""

    drawn = Signal(str, QImage)  # game ID

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.icons: dict[str, QIcon] = {}
        self.turn = 0  # a newer one stops the thread
        self.drawn.connect(self.on_drawn)
        blank = QPixmap(SMALL_COVER * 3)
        blank.fill(Qt.GlobalColor.transparent)
        p = QPainter(blank)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(128, 134, 145, 60))
        p.drawRoundedRect(QRectF(blank.rect()).adjusted(4, 4, -4, -4), 6, 6)
        p.end()
        blank.setDevicePixelRatio(3)
        self.blank = QIcon(blank)

    def icon(self, game_id: str) -> QIcon:
        return self.icons.get(game_id, self.blank)

    def load(self, headers: list[DiscHeader]) -> None:
        self.turn += 1
        turn = self.turn
        wanted = {header.game_id: header for header in headers
                  if header.game_id and header.game_id not in self.icons}
        if not wanted:
            return

        def work() -> None:
            for header in wanted.values():
                if turn != self.turn:
                    return
                data = find_art(header, COVER_KINDS, False)
                if not data:
                    continue
                image = Wall.case(header, data, 3, SMALL_COVER)
                try:
                    self.drawn.emit(header.game_id, image)
                except RuntimeError:
                    return  # the window was closed
        threading.Thread(target=work, daemon=True).start()

    def on_drawn(self, game_id: str, image: QImage) -> None:
        if not image.isNull():
            self.icons[game_id] = QIcon(QPixmap.fromImage(image))

    def forget_deleted(self, headers: list[DiscHeader]) -> None:
        for header in headers:
            if header.game_id in self.icons and not saved_kind(header, COVER_KINDS):
                del self.icons[header.game_id]


#####################
# The first buttons #
#####################

class StartButton(QPushButton):
    """A large button with an icon, a title, and what it does."""

    def __init__(self, title: str, note: str, action):
        super().__init__()
        self.setObjectName("start")
        self.setAccessibleName(title)
        self.setAccessibleDescription(note)
        self.setFixedSize(250, 170)
        self.clicked.connect(lambda: action())
        self.picture, self.note = QLabel(), Text(note, "muted")
        column = QVBoxLayout(self)
        column.setContentsMargins(20, 20, 20, 18)
        column.setSpacing(8)
        for widget in (self.picture, Text(title, "title"), self.note):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            column.addWidget(widget)
        column.addStretch()
