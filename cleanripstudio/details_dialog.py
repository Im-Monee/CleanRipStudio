"""The window about one game: year, developer, genre, players and story."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from . import details
from .art import GameArt, downloads
from .dump import gigabytes
from .job_dialog import JobDialog
from .library import Game
from .widgets import Text, side_panel

COVER, DISC = (170, 238), (150, 150)


class DetailsDialog(JobDialog):
    WIDTH = 780

    def __init__(self, parent: QWidget | None, game: Game, online: bool):
        super().__init__(parent, "Game Details",
                         "What GameTDB knows about this game. GameTDB is a free database that "
                         "anyone can improve on its site.", "Get Details")
        self.game, self.online = game, online
        self.art = GameArt(COVER, DISC)
        self.art.show_game(replace(game.header, title=game.title), online)
        downloads.allowed.connect(self.on_allowed)
        self.title = Text(game.title, "title")
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(7)
        self.grid.setColumnStretch(1, 1)
        facts = QVBoxLayout()
        facts.setSpacing(12)
        facts.addWidget(self.title)
        facts.addLayout(self.grid)
        facts.addStretch()
        top = QHBoxLayout()
        top.setSpacing(20)
        top.addWidget(self.art, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(facts, 1)
        self.story = Text()
        inside = QVBoxLayout()
        inside.setContentsMargins(0, 0, 12, 0)
        inside.addWidget(self.story)
        inside.addStretch()
        self.panel = side_panel(inside, self.WIDTH - 40)
        self.panel.setFixedHeight(190)  # a long story scrolls
        self.page_button = QPushButton("Open on GameTDB")
        self.page_button.setToolTip("The page of this game, where you can also improve it")
        self.page_button.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl(details.PAGE.format(game_id=game.header.game_id))))
        self.bottom.insertWidget(1, self.page_button)
        policy = self.progress.sizePolicy()
        policy.setRetainSizeWhenHidden(True)  # the buttons keep their place
        self.progress.setSizePolicy(policy)
        self.column.addLayout(top)
        self.column.addWidget(self.panel)
        self.column.addLayout(self.bottom)
        self.show_details()

    def on_allowed(self) -> None:
        self.online = True
        if self.cancel is None:
            self.show_details()

    def show_details(self) -> None:
        found = details.find(self.game.header.game_id)
        while self.grid.count():
            self.grid.takeAt(0).widget().deleteLater()
        header = self.game.header
        lines = [("Console", header.system_name), ("Region", header.region)]
        lines += found.lines if found else []
        lines.append(("File", f"{self.game.kind}, {gigabytes(self.game.size)}"))
        for row, (name, value) in enumerate(lines):
            self.grid.addWidget(Text(name, "muted"), row, 0, Qt.AlignmentFlag.AlignTop)
            self.grid.addWidget(Text(value), row, 1)
        if found:
            self.story.setText(found.story or "GameTDB has no description of this game.")
        elif details.saved():
            self.story.setText("GameTDB does not know this game.")
        elif self.online:
            self.story.setText("Choose Get Details to download the GameTDB database. It is "
                               "about 2.5 MB, and it has the details of every game, so you need it "
                               "only once.")
        else:
            self.story.setText("The details are not downloaded yet, and internet access is off in "
                               "Settings.")
        self.action = "Update Details" if details.saved() else "Get Details"
        self.refresh()
        self.fit()

    def refresh(self) -> None:
        super().refresh()
        busy = self.cancel is not None
        self.start_button.setVisible(busy or self.online and (
            not details.saved() or details.old()))
        self.progress.setVisible(self.start_button.isVisibleTo(self))

    def start(self) -> None:
        def work(_cancel) -> None:
            self.progressed.emit("details", 0)
            details.download()
            details.find("")  # read here, so the window does not stop for a moment
        self.launch(work)

    def on_done(self, outcome: object) -> None:
        self.show_details()
        if isinstance(outcome, Exception):
            self.story.setText(str(outcome))
