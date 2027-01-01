"""Parts of the main window: icons, colored results, small covers, the cards, and the activities."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from PySide6.QtCore import (QElapsedTimer, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt,
                            QTimer, Signal)
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QImage, QPainter, QPen,
                           QPixmap)
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu,
                               QPushButton, QSizePolicy, QStackedWidget, QStyle, QStyledItemDelegate,
                               QStyleOptionViewItem, QVBoxLayout, QWidget)

from . import batch, themes
from .art import OFF, GameArt, LogoView, downloads, draw_small_empty
from .dump import DiscHeader, Dump, plural
from .merge import HashMismatch, Result
from .online import COVER_KINDS, find_art, saved_kind
from .steps import Steps
from .wall import Wall
from .widgets import ProgressBar, Text, shorten, side_panel

SMALL_COVER = QSize(26, 36)  # in a list
ROW = 46  # the height of a row with such a cover
ATTENTION_COVER, RECENT_COVER = QSize(37, 52), QSize(52, 72)
ROW_COVER = QSize(110, 153)  # when every game is checked
GET_COVER = "Download the cover from GameTDB"
REMOVE = "Remove from this row. No file is deleted."
COVER = (160, 224)  # of the game in the card, at least
RECENT = 5  # games at the bottom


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
    elif name == "merge":
        line((3, 5), (8, 5), (13, 12), (21, 12))
        line((3, 19), (8, 19), (13, 12))
        line((17.5, 8.5), (21, 12), (17.5, 15.5))
    elif name == "restore":
        p.drawArc(QRectF(4, 4.5, 16, 16), 150 * 16, -310 * 16)
        line((4, 3.5), (4, 9), (9.5, 9))
    elif name == "export":
        line((3.5, 14), (3.5, 20.5), (20.5, 20.5), (20.5, 14))
        line((12, 15.5), (12, 3.5))
        line((8, 7.5), (12, 3.5), (16, 7.5))
    elif name == "import":
        line((3.5, 14), (3.5, 20.5), (20.5, 20.5), (20.5, 14))
        line((12, 3.5), (12, 15.5))
        line((8, 11.5), (12, 15.5), (16, 11.5))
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
        area = QRectF(option.rect)
        width = min(QFontMetrics(self.font(option.font)).horizontalAdvance(text) + 22,
                    area.width() - 10)
        self.draw(p, QPointF(area.center().x() - width / 2, area.center().y() - 11.5), text,
                  brush.color(), width)

    @staticmethod
    def draw(p: QPainter, place: QPointF, text: str, front: QColor, width: float = 0) -> None:
        back = themes.mix(front, themes.color("base"), themes.BADGE)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(Badge.font(p.font()))
        metrics = p.fontMetrics()
        width = width or metrics.horizontalAdvance(text) + 22
        place = QRectF(place.x(), place.y(), width, 23)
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
    """The saved covers of some games, drawn in a thread. The others can be downloaded."""

    drawn = Signal(str, QImage)  # game ID; an empty picture if there is no saved cover
    changed = Signal(str)  # game ID: it has to be painted again

    def __init__(self, parent: QWidget, size: QSize = SMALL_COVER):
        super().__init__(parent)
        self.size = size
        self.icons: dict[str, QIcon] = {}
        self.headers: dict[str, DiscHeader] = {}
        self.states: dict[str, str] = {}  # without a picture: "offer", "off", "loading", "missing"
        self.online = False
        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self.tick)
        downloads.started.connect(self.on_started)
        downloads.finished.connect(self.on_finished)
        downloads.allowed.connect(self.on_allowed)
        self.turn = 0  # a newer one stops the thread
        self.drawn.connect(self.on_drawn)
        blank = QPixmap(size * 3)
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

    def draw(self, p: QPainter, place: QRect, game_id: str, active: bool) -> None:
        """active lights up the arrow."""
        if game_id in self.icons:
            self.icons[game_id].paint(p, place)
        else:
            draw_small_empty(p, QRectF(place), QApplication.palette(),
                             self.states.get(game_id, "") if game_id else "missing", active,
                             self.clock.elapsed() / 1000)

    def load(self, headers: list[DiscHeader], online: bool = False) -> None:
        self.online = online
        self.headers = {header.game_id: header for header in headers if header.game_id}
        self.states = {game_id: state for game_id, state in self.states.items()
                       if game_id in self.headers}
        if "loading" not in self.states.values():
            self.timer.stop()
        self.turn += 1
        turn = self.turn
        wanted = {game_id: header for game_id, header in self.headers.items()
                  if game_id not in self.icons}
        if not wanted:
            return

        def work() -> None:
            for header in wanted.values():
                if turn != self.turn:
                    return
                image = Wall.case(header, find_art(header, COVER_KINDS, False), 3, self.size)
                try:
                    self.drawn.emit(header.game_id, image)
                except RuntimeError:
                    return  # the window was closed
        threading.Thread(target=work, daemon=True).start()

    def on_drawn(self, game_id: str, image: QImage) -> None:
        if not image.isNull():
            self.icons[game_id] = QIcon(QPixmap.fromImage(image))
            self.set_state(game_id, "")
            return
        self.set_state(game_id, downloads.state(game_id, "cover", self.online))

    def set_state(self, game_id: str, state: str) -> None:
        self.states[game_id] = state
        if "loading" in self.states.values():
            self.timer.start()
        else:
            self.timer.stop()
        self.changed.emit(game_id)

    def tick(self) -> None:
        for game_id, state in self.states.items():
            if state == "loading":
                self.changed.emit(game_id)

    def offers(self, game_id: str) -> bool:
        return game_id not in self.icons and self.states.get(game_id) in ("offer", "off")

    def tip(self, game_id: str) -> str:
        """What a click on the arrow does."""
        return OFF if self.states.get(game_id) == "off" else GET_COVER

    def on_allowed(self) -> None:
        self.online = True
        for game_id, state in self.states.items():
            if state == "off":
                self.set_state(game_id, "offer")

    def download(self, game_id: str) -> None:
        if self.offers(game_id) and (self.states[game_id] == "offer" or downloads.allow(
                self.parent().window(), "this cover")):
            downloads.start(self.headers[game_id], "cover", COVER_KINDS)

    def on_started(self, game_id: str, slot: str) -> None:
        if slot == "cover" and game_id in self.headers and game_id not in self.icons:
            self.set_state(game_id, "loading")

    def on_finished(self, game_id: str, slot: str) -> None:
        if slot == "cover" and game_id in self.headers:
            self.icons.pop(game_id, None)  # it can be the front of one that is whole now
            self.load(list(self.headers.values()), self.online)

    def forget_deleted(self, headers: list[DiscHeader]) -> None:
        for header in headers:
            if header.game_id in self.icons and not saved_kind(header, COVER_KINDS):
                del self.icons[header.game_id]


#########################
# A game and its result #
#########################

@dataclass
class Finished:
    dump: Dump
    outcome: Result | Exception | None
    missing: str = ""  # which discs are not there, if that is the problem

    @property
    def words(self) -> tuple[str, str]:
        """A few words, and a state from steps.STATES."""
        if self.missing:
            return self.missing, "warn"
        if self.outcome is None:
            return ("Not checked yet" if self.dump.check_only else
                    f"{plural(len(self.dump.parts), 'part')} to merge"), "todo"
        if isinstance(self.outcome, HashMismatch):
            return "Damaged", "bad"
        if isinstance(self.outcome, Result) and self.outcome.redump.status == "match":
            return "In Redump", "ok"
        return batch.status(self.outcome)

    @property
    def problem(self) -> bool:
        """Something for the user to look at. Without internet, nobody knows yet."""
        if isinstance(self.outcome, Result):
            return self.outcome.redump.status == "no_match"
        return not isinstance(self.outcome, (batch.Cancelled, batch.AlreadyThere))

    @property
    def place(self):
        """The finished file, or the first part if there is none."""
        return self.outcome.iso if isinstance(self.outcome, Result) else self.dump.parts[0]


class GameButton(QPushButton):
    """A cover, the name of the game, and its result. A click shows more about it."""

    removed = Signal(object)  # Finished: a click on its X

    def __init__(self, covers: SmallCovers, cover: QSize, badge: bool, can_remove: bool = False):
        super().__init__()
        self.can_remove = can_remove
        self.pressed_x = self.on_x = False
        self.covers, self.cover, self.badge = covers, cover, badge
        self.locked = False  # a click does nothing, but the cover can be downloaded
        self.pressed_arrow = self.on_arrow = False
        self.setMouseTracking(True)
        covers.changed.connect(self.on_cover)
        self.game: Finished | None = None
        self.setMinimumSize(cover.width() + 90, cover.height() + 12)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        return QSize(self.cover.width() + 140, self.cover.height() + 12)

    def lock(self, on: bool) -> None:
        self.locked = on
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus if on else Qt.FocusPolicy.StrongFocus)
        self.point(False)

    #############
    # The arrow #
    #############

    def cover_place(self) -> QRect:
        return QRect(QPoint(4, (self.height() - self.cover.height()) // 2), self.cover)

    def x_place(self) -> QRect:
        """In the corner, above the name. Empty if the game cannot be removed."""
        return QRect(self.width() - 20, 0, 20, 18) if self.can_remove and self.game else QRect()

    def arrow_at(self, point: QPoint) -> bool:
        return (self.game is not None and self.cover_place().contains(point)
                and self.covers.offers(self.game.dump.header.game_id))

    def point(self, on_arrow: bool, on_x: bool = False) -> None:
        """The mouse is on the arrow, on the X, or on none of them."""
        self.on_arrow, self.on_x = on_arrow, on_x
        self.setCursor(Qt.CursorShape.ArrowCursor if self.locked and not (on_arrow or on_x)
                       else Qt.CursorShape.PointingHandCursor)
        self.setToolTip("" if not self.game else
                        self.covers.tip(self.game.dump.header.game_id) if on_arrow else
                        REMOVE if on_x else self.game.dump.title)
        self.update()

    def on_cover(self, game_id: str) -> None:
        if self.game and self.game.dump.header.game_id == game_id:
            if self.on_arrow and not self.covers.offers(game_id):
                self.point(False)
            self.update()

    def hitButton(self, point: QPoint) -> bool:
        return not (self.locked or self.arrow_at(point) or self.x_place().contains(point)
                    ) and super().hitButton(point)

    def mousePressEvent(self, event) -> None:
        self.pressed_arrow = (event.button() == Qt.MouseButton.LeftButton
                              and self.arrow_at(event.position().toPoint()))
        self.pressed_x = (event.button() == Qt.MouseButton.LeftButton
                          and self.x_place().contains(event.position().toPoint()))
        if not (self.pressed_arrow or self.pressed_x):
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        point = event.position().toPoint()
        if self.pressed_x:
            if self.x_place().contains(point):
                self.removed.emit(self.game)
        elif not self.pressed_arrow:
            super().mouseReleaseEvent(event)
        elif self.arrow_at(point):
            self.covers.download(self.game.dump.header.game_id)
        self.pressed_arrow = self.pressed_x = False

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Delete and self.can_remove and self.game:
            self.removed.emit(self.game)
        else:
            super().keyPressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        super().mouseMoveEvent(event)
        point = event.position().toPoint()
        now = self.arrow_at(point), self.x_place().contains(point)
        if now != (self.on_arrow, self.on_x):
            self.point(*now)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.point(False)

    ############
    # The game #
    ############

    def show_game(self, game: Finished | None) -> None:
        self.game = game
        self.setVisible(game is not None)
        if game:
            self.setAccessibleName(f"{game.dump.title}: {game.words[0]}")
            self.setToolTip(game.dump.title)
        self.update()

    def paintEvent(self, _event) -> None:
        if not self.game:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.locked and (self.underMouse() and not self.on_arrow or self.hasFocus()):
            p.setPen(QPen(themes.color("accent"), 1) if self.hasFocus() else Qt.PenStyle.NoPen)
            p.setBrush(themes.color("chosen"))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
        self.covers.draw(p, self.cover_place(), self.game.dump.header.game_id, self.on_arrow)
        if self.can_remove:
            p.setPen(QPen(themes.color("text" if self.on_x else "muted"), 1.5))
            middle = QPointF(self.x_place().center()) + QPointF(0.5, 0.5)
            for side in (-1, 1):
                p.drawLine(middle + QPointF(-3.3, -3.3 * side), middle + QPointF(3.3, 3.3 * side))
        text, state = self.game.words
        left = self.cover.width() + 15
        name = QFont(self.font())
        name.setWeight(QFont.Weight.DemiBold)
        metrics = QFontMetrics(name)
        below = 27 if self.badge else metrics.height() + 3
        lines = 1 if self.badge else 2
        room = QRect(left, 0, self.width() - left - 5, metrics.lineSpacing() * lines)
        title = shorten(metrics, room, self.game.dump.title)
        height = metrics.boundingRect(room, int(Qt.TextFlag.TextWordWrap), title).height()
        room.moveTop((self.height() - height - below) // 2)
        p.setFont(name)
        p.setPen(themes.color("text"))
        p.drawText(room, int(Qt.TextFlag.TextWordWrap), title)
        p.setFont(self.font())
        under = room.top() + height
        if self.badge:
            Badge.draw(p, QPointF(left, under + 4), text, themes.color(state))
        else:
            p.setPen(themes.color(state))
            p.drawText(QRect(left, under + 3, room.width(), metrics.height()),
                       Qt.AlignmentFlag.AlignLeft, text)


class Covers(QWidget):
    """A row of covers, as many as fit."""

    MOST = 20  # for a very wide window

    def __init__(self):
        super().__init__()
        self.covers, self.games = SmallCovers(self, ROW_COVER), []
        self.covers.changed.connect(lambda _: self.update())
        self.hovered = -1  # the cover with the mouse on its arrow
        self.setMouseTracking(True)
        self.setFixedHeight(ROW_COVER.height())

    def show_games(self, games: list[DiscHeader], online: bool) -> None:
        self.games = games[:self.MOST]
        self.setVisible(bool(games))
        self.covers.load(self.games, online)
        self.hover(-1)

    def places(self) -> list[QRect]:
        step = ROW_COVER.width() + 12
        return [QRect(QPoint(n * step, 0), ROW_COVER)
                for n in range(min(len(self.games), (self.width() + 12) // step))]

    def arrow_at(self, point: QPoint) -> int:
        """The cover with an arrow at this point, or -1."""
        for n, place in enumerate(self.places()):
            if place.contains(point) and self.covers.offers(self.games[n].game_id):
                return n
        return -1

    def hover(self, n: int) -> None:
        self.hovered = n
        self.setCursor(Qt.CursorShape.ArrowCursor if n < 0 else Qt.CursorShape.PointingHandCursor)
        self.setToolTip("" if n < 0 else self.covers.tip(self.games[n].game_id))
        self.update()

    def mouseMoveEvent(self, event) -> None:
        if (now := self.arrow_at(event.position().toPoint())) != self.hovered:
            self.hover(now)

    def leaveEvent(self, _event) -> None:
        self.hover(-1)

    def mousePressEvent(self, event) -> None:
        event.accept()  # or the release goes to another widget

    def mouseReleaseEvent(self, event) -> None:
        n = self.arrow_at(event.position().toPoint())
        if n >= 0 and event.button() == Qt.MouseButton.LeftButton:
            self.covers.download(self.games[n].game_id)
            self.hover(-1)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for n, place in enumerate(self.places()):
            self.covers.draw(p, place, self.games[n].game_id, n == self.hovered)


def divider() -> QWidget:
    line = QWidget()
    line.setObjectName("divider")
    line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    line.setFixedHeight(1)
    return line


#############
# The cards #
#############

class Card(QFrame):
    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("card")
        self.setMinimumHeight(270)
        # Only the layout gives it a width, whatever is inside.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.heading = QLabel(title)
        self.heading.setObjectName("heading")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(20, 16, 20, 16)
        self.column.setSpacing(12)
        self.top = QHBoxLayout()
        self.top.addWidget(self.heading, 1)
        self.column.addLayout(self.top)


class Facts(QWidget):
    """What is known about a game: names and values, and its story. Only what fits is shown."""

    def __init__(self):
        super().__init__()
        self.rows: list[tuple[Text, Text]] = []
        self.count, self.story = 0, ""
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(6)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnMinimumWidth(0, self.NAMES)
        self.text = Text(style="muted")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(divider())
        column.addLayout(self.grid)
        column.addWidget(self.text)

    NAMES = 72  # the width of the names

    def set(self, facts: list[tuple[str, str]], story: str) -> None:
        self.count, self.story = len(facts), story
        for n in range(len(self.rows), len(facts)):
            self.rows.append((Text(style="muted"), Text()))
            for column, label in enumerate(self.rows[n]):
                self.grid.addWidget(label, n, column, Qt.AlignmentFlag.AlignTop if column == 0
                                    else Qt.AlignmentFlag(0))
        for labels, values in zip(self.rows, facts):
            for label, value in zip(labels, values):
                label.setText(value)

    def fit(self, width: int, height: int) -> None:
        """Show as much as there is room for, in this order."""
        left, full = height - 13, True
        for n, (name, value) in enumerate(self.rows):
            needed = value.heightForWidth(width - self.NAMES - 14) + 6 if n < self.count else 0
            full = full and needed <= left
            for label in (name, value):
                label.setVisible(full and n < self.count)
            left -= needed if full else 0
        left -= 12
        lines = self.text.fontMetrics().lineSpacing() * 3
        story = self.story if full and left >= lines else ""
        self.text.setText(story)
        if story and self.text.heightForWidth(width) > left:
            short, long = 0, len(story)
            while long - short > 1:
                middle = (short + long) // 2
                self.text.setText(story[:middle].rstrip(" .,;") + "…")
                if self.text.heightForWidth(width) <= left:
                    short = middle
                else:
                    long = middle
            self.text.setText(story[:short].rsplit(" ", 1)[0].rstrip(" .,;") + "…")
        self.text.setVisible(bool(story))
        self.setVisible(self.count > 0 and height > 13 + 6 + lines // 3)


class GamePage(QWidget):
    """Places its content by itself, so that a large cover does not stop a window from shrinking."""

    resized = Signal()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resized.emit()


class GameCard(Card):
    """The game that is worked on or was chosen. Without one, what can be started."""

    READY = 4  # games in the list, in two columns

    chosen = Signal(object)  # Finished

    def __init__(self, covers: SmallCovers, logo: str):
        super().__init__("")
        # Nothing runs.
        self.logo = LogoView(logo, 250)
        self.ready_covers = Covers()
        self.ready_games: list[GameButton] = []
        grid = QGridLayout()
        grid.setSpacing(6)
        for n in range(self.READY):
            game = GameButton(covers, ATTENTION_COVER, False)
            game.clicked.connect(lambda _=False, game=game: self.chosen.emit(game.game))
            grid.addWidget(game, n // 2, n % 2)
            grid.setColumnStretch(n % 2, 1)
            self.ready_games.append(game)
        self.ready_title, self.ready_note = Text(style="title"), Text(style="muted")
        self.start_button = QPushButton()
        self.start_button.setObjectName("primary")
        self.start_button.setMinimumHeight(36)
        row = QHBoxLayout()
        row.addWidget(self.start_button)
        row.addStretch()
        ready = QWidget()
        column = QVBoxLayout(ready)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        for widget in (self.logo, self.ready_title, self.ready_note, self.ready_covers):
            column.addWidget(widget)
        column.addLayout(grid)
        column.addStretch()
        column.addLayout(row)

        # One game.
        self.page = GamePage()
        self.page.setMinimumHeight(COVER[1])
        self.page.resized.connect(self.fit)
        self.art = GameArt(COVER, (1, 1))
        self.art.setParent(self.page)
        self.title, self.details = Text(style="title"), Text(style="muted")
        self.steps, self.notes, self.facts = Steps(), Text(), Facts()
        self.steps.layout().setSpacing(9)
        texts = self.texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 10, 0)
        texts.setSpacing(3)
        for widget in (self.title, self.details, self.steps, self.notes, self.facts):
            texts.addWidget(widget)
            if widget not in (self.title, self.facts):
                texts.addSpacing(9)
        texts.addStretch()
        self.panel = side_panel(texts, 100)
        self.panel.setParent(self.page)
        self.bar = ProgressBar()
        self.bar.setObjectName("slim")
        self.bar.setRange(0, 1000)
        self.bar.setFormat("")
        self.bar.setFixedHeight(10)
        self.state = QLabel()
        self.state.setObjectName("muted")
        self.actions: list[QPushButton] = []
        self.wanted: list[QPushButton] = []  # those that the game in the card needs
        self.more = QPushButton("More")
        self.more.setMenu(QMenu(self.more))
        self.cancel_button = QPushButton("Cancel")
        self.close_button = QPushButton("Close")
        self.close_button.setToolTip("Go back to the games that are ready")
        self.row = QHBoxLayout()
        self.row.setSpacing(8)
        for widget in (self.more, self.close_button, self.cancel_button):
            self.row.addWidget(widget)
        self.row.addWidget(self.bar, 1)
        self.row.addWidget(self.state)
        self.row.addStretch()
        game = QWidget()
        column = QVBoxLayout(game)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(self.page, 1)
        column.addLayout(self.row)

        self.pages = QStackedWidget()
        self.pages.addWidget(ready)
        self.pages.addWidget(game)
        self.column.addWidget(self.pages, 1)

    def show_ready(self, games: list[Finished]) -> None:
        for n, button in enumerate(self.ready_games):
            button.show_game(games[n] if n < len(games) else None)

    def fit(self) -> None:
        """The cover is as high as the card. The disc is beside it if the text keeps its room."""
        width, height, space = self.page.width(), self.page.height(), 22
        tall = max(COVER[1], min(height, 560, int((width - space - 340) * 1.4),
                                 int(width * 0.37 * 1.4)))
        cover = round(tall / 1.4)
        disc = min(round(cover * 0.72), width - cover - 2 * space - 390)
        self.art.set_sizes((cover, tall), disc if disc >= 110 else 0, space)
        left = self.art.width() + space
        self.panel.setFixedWidth(max(1, width - left))
        self.panel.setGeometry(left, 0, width - left, height)
        self.notes.setVisible(bool(self.notes.text()))
        room = width - left - self.texts.contentsMargins().right()
        used = sum(widget.heightForWidth(room) + self.texts.spacing()
                   for widget in (self.title, self.details, self.steps, self.notes)
                   if widget is not self.notes or self.notes.text())
        # The spaces below the details, the steps and the notes.
        self.facts.fit(room, height - used - 3 * (9 + self.texts.spacing()) - 4)

    def add_action(self, button: QPushButton) -> None:
        self.row.insertWidget(len(self.actions), button)
        self.actions.append(button)

    def show_actions(self, wanted: list[QPushButton]) -> None:
        """The first ones as buttons, and the rest in a menu if there is no room for them."""
        self.wanted = wanted
        for button in (*self.actions, self.more, self.close_button):
            button.ensurePolished()
        inside = self.column.contentsMargins()
        room = (self.width() - inside.left() - inside.right()
                - self.close_button.sizeHint().width())

        def fits(buttons: list[QPushButton]) -> bool:
            return sum(one.sizeHint().width() + self.row.spacing() for one in buttons) <= room
        few = wanted
        while few and not fits(few if few is wanted else [*few, self.more]):
            few = few[:-1]
        for button in self.actions:
            button.setVisible(button in few)
        menu = self.more.menu()
        menu.clear()
        for button in wanted[len(few):]:
            entry = menu.addAction(button.text())
            entry.setEnabled(button.isEnabled())
            entry.triggered.connect(lambda _=False, button=button: button.click())
        self.more.setVisible(len(few) < len(wanted))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.show_actions(self.wanted)


class AttentionCard(Card):
    """The games that are damaged, not in Redump, or without a disc: the first three."""

    ROWS = 3

    chosen = Signal(object)  # Finished
    act = Signal(object)  # its button

    def __init__(self, covers: SmallCovers):
        super().__init__("Needs Your Attention")
        self.column.setSpacing(3)
        self.nothing = Text(style="muted")
        self.column.addSpacing(5)
        self.column.addWidget(self.nothing)
        self.rows: list[tuple[QWidget, GameButton, QPushButton]] = []
        for _ in range(self.ROWS):
            line, game = divider(), GameButton(covers, ATTENTION_COVER, True)
            button = QPushButton()
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(game, 1)
            row.addWidget(button)
            self.column.addWidget(line)
            self.column.addLayout(row)
            game.clicked.connect(lambda _=False, game=game: self.chosen.emit(game.game))
            button.clicked.connect(lambda _=False, game=game: self.act.emit(game.game))
            self.rows.append((line, game, button))
        self.more = QPushButton()
        self.more.setObjectName("link")
        self.top.addWidget(self.more)
        self.column.addStretch()

    @staticmethod
    def action(game: Finished) -> str:
        """What its button does. Only an ISO can be repaired."""
        text = "Not in Redump" if game.missing else game.words[0]
        if text == "Damaged" and game.dump.kind == "ISO":
            return "Repair Dump…"
        return "Game Details…" if text in ("Damaged", "Not in Redump") else "Show the Error"

    def show_games(self, games: list[Finished], nothing: str) -> None:
        self.nothing.setText(nothing)
        self.nothing.setVisible(not games)
        for n, (line, button, action) in enumerate(self.rows):
            game = games[n] if n < len(games) else None
            button.show_game(game)
            line.setVisible(game is not None)
            action.setVisible(game is not None)
            if game:
                action.setText(self.action(game))
        self.more.setVisible(len(games) > len(self.rows))
        self.more.setText(f"{len(games) - len(self.rows)} More in the Library")


##################
# The activities #
##################

class Activity(QPushButton):
    """A large button with an icon, a title, and what it does."""

    def __init__(self, name: str, title: str, note: str, action):
        super().__init__()
        self.name, self.text_note = name, note
        self.setObjectName("start")
        self.setAccessibleName(title)
        self.setMinimumHeight(74)
        self.setMaximumHeight(92)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.clicked.connect(lambda: action())
        self.picture, self.note = QLabel(), Text(style="muted")  # two lines on a small screen
        heading = QLabel(title)
        heading.setObjectName("heading")
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addStretch()
        texts.addWidget(heading)
        texts.addWidget(self.note)
        texts.addStretch()
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 8, 12, 8)
        row.setSpacing(15)
        row.addWidget(self.picture)
        row.addLayout(texts, 1)
        for widget in (self.picture, heading, self.note):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.show_note()

    def sizeHint(self) -> QSize:
        return QSize(300, 84)

    def show_note(self, text: str = "") -> None:
        """Another text for now, or the usual one."""
        self.note.setText(text or self.text_note)
        self.setAccessibleDescription(self.note.text())

    def show_icon(self, color: str) -> None:
        self.picture.setPixmap(icon(self.name, color, 30).pixmap(30, 30))
