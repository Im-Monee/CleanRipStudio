"""The games of the library as a wall of covers."""

from __future__ import annotations

import math
import threading
from collections import deque

from PySide6.QtCore import QElapsedTimer, QModelIndex, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QPixmap, QTextOption
from PySide6.QtWidgets import (QAbstractItemView, QListView, QListWidget, QListWidgetItem,
                               QStyle, QStyledItemDelegate, QWidget)

from .art import arrow_place, case_image, downloads, draw_empty
from .dump import DiscHeader
from .library import Game
from .online import COVER_KINDS, find_art
from .steps import STATES

COVER = QSize(142, 200)
CELL = QSize(162, 252)
_drawing = threading.Semaphore(4)  # each case needs some MB while it is drawn


def cover_place(cell: QRectF) -> QRectF:
    """Where the cover is in the cell of a game."""
    return QRectF(cell.center().x() - COVER.width() / 2, cell.top() + 7,
                  COVER.width(), COVER.height())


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
        place = cover_place(QRectF(option.rect))
        picture = self.wall.pictures.get(game.header.game_id)
        if picture:
            size = picture.deviceIndependentSize()
            p.drawPixmap(QRectF(place.center().x() - size.width() / 2,
                                place.center().y() - size.height() / 2,
                                size.width(), size.height()), picture, QRectF(picture.rect()))
        elif state := self.wall.states.get(game.header.game_id):
            draw_empty(p, place, palette, state, self.wall.hovered == index.row(),
                       self.wall.clock.elapsed() / 1000)
        state = game.status[1]
        if state != "todo":
            p.setOpacity(1)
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
    """Row n is games[n], as in the list. Pictures are read, downloaded and drawn in threads."""

    drawn = Signal(str, QImage)  # game ID; an empty picture if there is no saved cover
    arrived = Signal(str, QImage, str)  # a download, and the state if there is no picture
    changed = Signal(str)  # game ID: its cover is loading, is here, or was not found
    counted = Signal()  # done or total is another number

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.games: list[Game] = []
        self.online = False
        self.parallel = 1  # downloads at the same time; 0 is all of them
        self.pictures: dict[str, QPixmap] = {}
        self.states: dict[str, str] = {}  # without a picture: "offer", "loading" or "missing"
        self.turn = 0  # a newer one stops the thread that reads the saved covers
        self.queue: deque[DiscHeader] = deque()
        self.asked: set[str] = set()  # the downloads that this wall started
        self.workers, self.lock = 0, threading.Lock()
        self.done = self.total = self.failed = 0  # of the downloads since the last pause
        self.hovered = -1  # the row with the mouse on its arrow
        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self.viewport().update)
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
        self.arrived.connect(self.on_arrived)
        downloads.finished.connect(self.on_finished)

    def show_games(self, games: list[Game]) -> None:
        self.blockSignals(True)
        self.clear()
        self.games, self.hovered = games, -1
        for game in games:
            item = QListWidgetItem(game.title)
            item.setToolTip(f"{game.title}\n{game.kind}  ·  {game.header.region}  ·  "
                            f"{game.status[0]}\nDouble-click for the details")
            self.addItem(item)
        self.blockSignals(False)

    def set_state(self, game_id: str, state: str) -> None:
        self.states[game_id] = state
        if "loading" in self.states.values():
            self.timer.start()
        else:
            self.timer.stop()
        self.viewport().update()

    ################
    # Saved covers #
    ################

    def load(self) -> None:
        """Draw the saved covers that are not here yet."""
        self.turn += 1
        turn, ratio = self.turn, self.devicePixelRatioF()
        headers = {game.header.game_id: game.header for game in self.games
                   if game.header.game_id not in self.pictures
                   and self.states.get(game.header.game_id) in (None, "offer")}

        def work() -> None:
            for header in headers.values():
                if turn != self.turn:
                    return
                image = self.case(header, find_art(header, COVER_KINDS, False), ratio)
                try:
                    self.drawn.emit(header.game_id, image)
                except RuntimeError:
                    return  # the window was closed
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def case(header: DiscHeader, data: bytes, ratio: float, size: QSize = COVER) -> QImage:
        with _drawing:
            image = QImage.fromData(data)
            if not image.isNull():
                image = case_image(image, header.system == "gc").scaled(
                    size * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation)
                image.setDevicePixelRatio(ratio)
        return image

    def show_picture(self, game_id: str, image: QImage) -> None:
        self.pictures[game_id] = QPixmap.fromImage(image)
        self.set_state(game_id, "")

    def on_drawn(self, game_id: str, image: QImage) -> None:
        if not image.isNull():
            self.show_picture(game_id, image)
        elif self.states.get(game_id) != "loading":
            self.set_state(game_id, "loading" if (game_id, "cover") in downloads.active
                           else "offer" if self.online else "missing")
        self.changed.emit(game_id)

    #############
    # Downloads #
    #############

    def missing(self, rows: list[int]) -> list[Game]:
        """One game for each cover that can be downloaded."""
        found = {self.games[row].header.game_id: self.games[row] for row in rows}
        return [game for game_id, game in found.items() if self.states.get(game_id) == "offer"]

    @property
    def downloading(self) -> bool:
        return self.done < self.total

    def download(self, games: list[Game], better: bool = False) -> None:
        """Get these covers. Each one appears as soon as it is here.

        With better, also if the front of the cover is here, but not all of it.
        """
        if not self.downloading:
            self.done = self.total = self.failed = 0
        for game in games:
            game_id = game.header.game_id
            if (game_id in self.pictures and not better
                    or self.states.get(game_id) in ("loading", "missing")
                    or (game_id, "cover") in downloads.active):
                continue
            downloads.active.add((game_id, "cover"))
            self.asked.add(game_id)
            self.set_state(game_id, "loading")
            self.total += 1
            with self.lock:
                self.queue.append(game.header)
            self.changed.emit(game_id)
        ratio = self.devicePixelRatioF()
        with self.lock:
            waiting = len(self.queue)
            more = max(0, min(waiting, self.parallel - self.workers)) if self.parallel else waiting
            self.workers += more
        for _ in range(more):
            threading.Thread(target=self.work, args=(ratio,), daemon=True).start()
        self.counted.emit()

    def work(self, ratio: float) -> None:
        """One thread takes covers until none is left."""
        while True:
            with self.lock:
                if not self.queue:
                    self.workers -= 1
                    return
                header = self.queue.popleft()
            data, state = b"", "missing"
            try:
                data = find_art(header, COVER_KINDS, strict=True)
            except OSError:
                state = "offer"  # the internet failed, so it can be tried again
            image = self.case(header, data, ratio)
            try:
                downloads.arrived.emit(header.game_id, "cover", "ready" if data else state)
                self.arrived.emit(header.game_id, image, state)
            except RuntimeError:
                return  # the window was closed

    def on_arrived(self, game_id: str, image: QImage, state: str) -> None:
        self.done += 1
        self.asked.discard(game_id)
        if image.isNull():
            self.failed += state == "offer"
            self.set_state(game_id, "" if game_id in self.pictures else state)
        else:
            self.show_picture(game_id, image)
        self.counted.emit()
        self.changed.emit(game_id)

    def on_finished(self, game_id: str, slot: str) -> None:
        """Another window downloaded this cover."""
        if slot == "cover" and game_id in self.states and game_id not in self.asked:
            self.pictures.pop(game_id, None)
            self.states.pop(game_id)
            self.load()

    def stop(self) -> None:
        """Forget the covers that wait. Those that already started still arrive."""
        with self.lock:
            waiting = [header.game_id for header in self.queue]
            self.queue.clear()
        self.total -= len(waiting)
        for game_id in waiting:
            self.asked.discard(game_id)
            downloads.active.discard((game_id, "cover"))
            self.set_state(game_id, "" if game_id in self.pictures else "offer")
            self.changed.emit(game_id)
        self.counted.emit()

    #############
    # The arrow #
    #############

    def arrow_at(self, point: QPointF) -> int:
        """The row with an arrow at this point, or -1."""
        index = self.indexAt(point.toPoint())
        if index.isValid() and self.states.get(
                self.games[index.row()].header.game_id) == "offer":
            center, radius = arrow_place(cover_place(QRectF(self.visualRect(index))))
            away = point - center
            if math.hypot(away.x(), away.y()) <= radius * 1.4:
                return index.row()
        return -1

    def hover(self, row: int) -> None:
        if row != self.hovered:
            self.hovered = row
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if row >= 0
                                      else Qt.CursorShape.ArrowCursor)
            self.viewport().update()

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        self.hover(self.arrow_at(event.position()))

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.hover(-1)

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        row = self.arrow_at(event.position())
        if row >= 0 and event.button() == Qt.MouseButton.LeftButton:
            self.download([self.games[row]])
            self.hover(-1)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space and self.currentRow() >= 0:
            self.download(self.missing([self.currentRow()]))
        else:
            super().keyPressEvent(event)
