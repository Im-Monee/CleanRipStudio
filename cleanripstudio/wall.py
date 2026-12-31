"""The games of the library as a wall of covers."""

from __future__ import annotations

import threading

from PySide6.QtCore import QModelIndex, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QPixmap, QTextOption
from PySide6.QtWidgets import (QAbstractItemView, QListView, QListWidget, QListWidgetItem,
                               QStyle, QStyledItemDelegate, QWidget)

from .art import case_image
from .library import Game
from .online import COVER_KINDS, find_art
from .steps import STATES

COVER = QSize(142, 200)
CELL = QSize(162, 252)


############
# One game #
############

class Painter(QStyledItemDelegate):
    """The case, the title on up to two lines, and a dot with the color of the result."""

    def __init__(self, wall: Wall):
        super().__init__(wall)
        self.wall = wall

    def sizeHint(self, _option, _index) -> QSize:
        return CELL

    def paint(self, p: QPainter, option, index: QModelIndex) -> None:
        game = self.wall.games[index.row()]
        palette, area = option.palette, QRectF(option.rect).adjusted(3, 3, -3, -3)
        text = palette.color(QPalette.ColorRole.Text)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        selected = option.state & QStyle.StateFlag.State_Selected
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            color = QColor(palette.color(QPalette.ColorRole.Highlight))
            color.setAlphaF(0.30 if selected else 0.12)
            p.setBrush(color)
            p.drawRoundedRect(area, 8, 8)
        place = QRectF(area.center().x() - COVER.width() / 2, area.top() + 4,
                       COVER.width(), COVER.height())
        picture = self.wall.pictures.get(game.header.game_id)
        if picture:
            size = picture.deviceIndependentSize()
            p.drawPixmap(QRectF(place.center().x() - size.width() / 2,
                                place.center().y() - size.height() / 2,
                                size.width(), size.height()), picture, QRectF(picture.rect()))
        else:
            color = QColor(text)
            color.setAlphaF(0.08)
            p.setBrush(color)
            p.drawRoundedRect(place.adjusted(8, 5, -8, -9), 8, 8)
            if game.header.game_id in self.wall.pictures:
                p.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
                p.drawText(place, Qt.AlignmentFlag.AlignCenter, "No cover")
        state = game.status[1]
        if state != "todo":
            p.setPen(palette.color(QPalette.ColorRole.Base))
            p.setBrush(QColor(STATES[state][0]))
            p.drawEllipse(QRectF(place.right() - 15, place.top() + 2, 13, 13))
        p.setPen(text)
        lines = QRectF(area.left() + 5, place.bottom() + 2, area.width() - 10,
                       area.bottom() - place.bottom() - 4)
        title, metrics = game.title, option.fontMetrics
        wrap = Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere
        while len(title) > 1 and metrics.boundingRect(
                lines.toRect(), int(wrap), title).height() > lines.height():
            title = title.rstrip("…")[:-1].rstrip() + "…"
        how = QTextOption(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        how.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        p.drawText(lines, title, how)
        p.restore()


############
# The wall #
############

class Wall(QListWidget):
    """Row n is games[n], as in the list. Pictures are read and drawn in a thread."""

    drawn = Signal(str, QImage)  # game ID; an empty picture if there is no saved cover

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.games: list[Game] = []
        self.pictures: dict[str, QPixmap | None] = {}  # None: there is no cover
        self.turn = 0  # a newer one stops the thread
        self.setItemDelegate(Painter(self))
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setGridSize(CELL)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(40)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAccessibleName("Covers")
        self.drawn.connect(self.on_drawn)

    def show_games(self, games: list[Game]) -> None:
        self.blockSignals(True)
        self.clear()
        self.games = games
        for game in games:
            item = QListWidgetItem(game.title)
            item.setToolTip(f"{game.title}\n{game.kind}  ·  {game.header.region}  ·  "
                            f"{game.status[0]}\nDouble-click for the details")
            self.addItem(item)
        self.blockSignals(False)

    def missing(self, rows: list[int]) -> list[Game]:
        """One game for each cover that is not saved, among those that were looked for."""
        found = {self.games[row].header.game_id: self.games[row] for row in rows}
        return [game for game_id, game in found.items()
                if game_id in self.pictures and self.pictures[game_id] is None]

    def load(self) -> None:
        """Draw the saved covers that are not here yet."""
        self.turn += 1
        turn, ratio = self.turn, self.devicePixelRatioF()
        headers = {game.header.game_id: game.header for game in self.games
                   if not self.pictures.get(game.header.game_id)}

        def work() -> None:
            for game_id, header in headers.items():
                if turn != self.turn:
                    return
                image = QImage.fromData(find_art(header, COVER_KINDS, False))
                if not image.isNull():
                    image = case_image(image, header.system == "gc").scaled(
                        COVER * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)
                    image.setDevicePixelRatio(ratio)
                try:
                    self.drawn.emit(game_id, image)
                except RuntimeError:
                    return  # the window was closed
        threading.Thread(target=work, daemon=True).start()

    def on_drawn(self, game_id: str, image: QImage) -> None:
        self.pictures[game_id] = None if image.isNull() else QPixmap.fromImage(image)
        self.viewport().update()
