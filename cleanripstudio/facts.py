"""What is known about one game: its file, its checksums, and what GameTDB says about it."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QPushButton, QVBoxLayout, QWidget

from . import details
from .art import downloads
from .dump import DumpError
from .widgets import Text, divider

###############
# The details #
###############

class Database(QObject):
    """The details of GameTDB, read and downloaded in threads for every window."""

    found = Signal(int, str, object)  # the turn, game ID, details.Details or None
    ended = Signal(str)  # a download, with the text of its error
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.known: dict[str, details.Details | None] = {}  # by game ID
        self.reading: set[str] = set()
        self.turn = 0  # what an older one still reads does not count
        self.busy, self.error = False, ""
        self.found.connect(self.on_found)
        self.ended.connect(self.on_ended)

    def get(self, game_id: str) -> details.Details | None:
        """None if nothing is known, or not yet: then changed tells when it is."""
        if game_id and game_id not in self.known and game_id not in self.reading:
            self.reading.add(game_id)
            turn = self.turn

            def work() -> None:
                result = details.find(game_id)  # the first time takes a moment
                try:
                    self.found.emit(turn, game_id, result)
                except RuntimeError:
                    pass  # the program was closed
            threading.Thread(target=work, daemon=True).start()
        return self.known.get(game_id)

    def forget(self) -> None:
        """Read everything again when it is needed."""
        self.turn += 1
        self.known.clear()
        self.reading.clear()

    def on_found(self, turn: int, game_id: str, result: details.Details | None) -> None:
        if turn != self.turn:
            return
        self.reading.discard(game_id)
        self.known[game_id] = result
        self.changed.emit()

    def download(self) -> None:
        if self.busy:
            return
        self.busy, self.error = True, ""
        self.changed.emit()

        def work() -> None:
            error = ""
            try:
                details.download()
                details.find("")  # read here, so that no window stops for a moment
            except DumpError as problem:
                error = str(problem)
            try:
                self.ended.emit(error)
            except RuntimeError:
                pass  # the program was closed
        threading.Thread(target=work, daemon=True).start()

    def on_ended(self, error: str) -> None:
        self.busy, self.error = False, error
        if not error:
            self.forget()
        self.changed.emit()


database = Database()


def open_page(game_id: str) -> None:
    """The page of a game on GameTDB, where everyone can also improve it."""
    QDesktopServices.openUrl(QUrl(details.PAGE.format(game_id=game_id)))


##################
# On the screen  #
##################

class Facts(QWidget):
    """Names and values, and the story of the game below them."""

    NAMES = 72  # the width of the names

    def __init__(self):
        super().__init__()
        self.game_id, self.online = "", False
        self.file: list[tuple[str, str]] = []
        self.sums: list[tuple[str, str]] = []
        self.rows: list[tuple[Text, Text]] = []
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(6)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnMinimumWidth(0, self.NAMES)
        self.story = Text(style="muted")
        self.get_button = QPushButton()
        self.get_button.setObjectName("link")
        self.get_button.setAutoDefault(False)
        self.get_button.setToolTip("Year, developer, genre, players, and story, from GameTDB")
        self.get_button.clicked.connect(lambda: self.download())
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(divider())
        column.addLayout(self.grid)
        column.addWidget(self.story)
        column.addWidget(self.get_button, 0, Qt.AlignmentFlag.AlignLeft)
        database.changed.connect(self.refresh)
        downloads.allowed.connect(self.on_allowed)

    def on_allowed(self) -> None:
        self.online = True

    def show_game(self, game_id: str, file: list[tuple[str, str]], hashes: dict[str, str],
                  online: bool) -> None:
        if game_id != self.game_id:
            database.error = ""  # the next game shows its story again
        self.game_id, self.file, self.online = game_id, file, online
        self.sums = [(name, hashes[key]) for key, name in (
            ("crc32", "CRC32"), ("md5", "MD5"), ("sha1", "SHA-1")) if hashes.get(key)]
        self.refresh()

    def refresh(self) -> None:
        found = database.get(self.game_id)
        facts = self.file + (found.lines if found else []) + self.sums
        for n in range(len(self.rows), len(facts)):
            self.rows.append((Text(style="muted"), Text()))
            self.grid.addWidget(self.rows[n][0], n, 0, Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(self.rows[n][1], n, 1)
        for n, labels in enumerate(self.rows):
            for label, text in zip(labels, facts[n] if n < len(facts) else ("", "")):
                label.setText(text)
                label.setVisible(n < len(facts))
        saved = details.saved()
        if database.busy:
            story = "Downloading the details…"
        elif database.error:
            story = database.error
        elif found:
            story = found.story or "GameTDB has no description of this game."
        elif saved:
            story = ("GameTDB does not know this game." if self.game_id in database.known
                     or not self.game_id else "")
        else:
            story = ("GameTDB also knows the year, the genre, and the story. Its database has "
                     "every game, so you need to download it only once. It is about 2.5 MB.")
        self.story.setText(story)
        self.story.setVisible(bool(story))
        self.get_button.setText("Update Details" if saved else "Get Details")
        self.get_button.setVisible(not database.busy and (not saved or details.old()))

    def download(self) -> None:
        if self.online or downloads.allow(self.window(), "the game details"):
            database.download()
