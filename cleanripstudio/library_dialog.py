"""The window with all the games in a folder."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QHBoxLayout, QLabel,
                               QPushButton, QTableWidget, QVBoxLayout, QWidget)

from . import export, library
from .art import GameArt
from .dump import DumpError, gigabytes
from .job_dialog import JobDialog, tool_allowed
from .merge import Cancelled, Result
from .online import RedumpResult
from .steps import STATES
from .widgets import Columns, Text, cell, fit_rows, fix_size, side_panel

COVER, DISC = (150, 210), (134, 134)


class LibraryDialog(JobDialog):
    scanned = Signal(object, list, str)  # folder, games, error text
    checked = Signal(int)

    WIDTH, HEIGHT = 1040, 720  # not from its text: the list scrolls

    def __init__(self, parent: QWidget | None, folder: str, online: bool):
        super().__init__(parent, "Library",
                         "All the games in a folder and in those inside it. Check the ones you "
                         "want to compare with Redump to see whether they are exact copies of "
                         "the original discs. The result is remembered.", "Check with Redump")
        self.folder, self.online = folder, online
        self.games: list[library.Game] = []
        self.export_result: Result | None = None  # set when the user wants to export a game
        self.scanned.connect(self.on_scanned)
        self.checked.connect(self.on_checked)

        self.folder_button = QPushButton("Choose Folder…")
        self.folder_button.clicked.connect(lambda: self.choose_folder())
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(lambda: self.load())
        self.summary = QLabel()
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(self.folder_button)
        top.addWidget(self.refresh_button)
        self.select_all = QCheckBox("Select All")
        self.select_all.clicked.connect(self.check_all)
        top.addSpacing(8)
        top.addWidget(self.select_all)
        top.addStretch()
        top.addWidget(self.summary)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Game", "ID", "Region", "Format", "Size", "Redump"])
        self.table.verticalHeader().hide()
        fit_rows(self.table)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        self.columns = Columns(self.table)
        self.table.itemSelectionChanged.connect(self.show_game)
        self.table.itemChanged.connect(lambda: self.refresh())

        self.art = GameArt(COVER, DISC)
        self.title, self.details = Text(style="title"), Text(style="muted")
        self.show_button = QPushButton("Show in Folder")
        self.show_button.clicked.connect(lambda: self.show_in_folder())
        self.export_button = QPushButton("Export…")
        self.export_button.clicked.connect(lambda: self.export())
        side = QVBoxLayout()
        side.setSpacing(10)
        side.addWidget(self.art)
        for label in (self.title, self.details):
            side.addWidget(label)
        side.addWidget(self.show_button)
        side.addWidget(self.export_button)
        side.addStretch()
        middle = QHBoxLayout()
        middle.setSpacing(16)
        middle.addWidget(self.table, 1)
        middle.addWidget(side_panel(side, 304))
        self.column.addLayout(top)
        self.column.addLayout(middle, 1)
        self.column.addLayout(self.bottom)
        self.load()

    def fit(self) -> None:
        fix_size(self, self.WIDTH, self.HEIGHT)

    ############
    # The list #
    ############

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose the Folder with Your Games",
                                                  self.folder)
        if folder:
            self.folder = folder
            self.load()

    def load(self) -> None:
        self.show_games([])
        if not self.folder:
            self.summary.setText("Choose the folder with your games.")
            return
        self.summary.setText("Looking for games…")
        folder = self.folder

        def work() -> None:
            try:
                self.scanned.emit(folder, library.scan(Path(folder)), "")
            except (DumpError, OSError) as error:
                self.scanned.emit(folder, [], str(error))
        threading.Thread(target=work, daemon=True).start()

    def on_scanned(self, folder: str, games: list[library.Game], error: str) -> None:
        if folder == self.folder:
            self.show_games(games)
            if not games:
                self.summary.setText(error or "There are no games in this folder.")

    def show_games(self, games: list[library.Game]) -> None:
        self.games = games
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(games))
        for row, game in enumerate(games):
            values = (game.title, game.header.game_id, game.header.region, game.kind,
                      gigabytes(game.size), "")
            for column, value in enumerate(values):
                self.table.setItem(row, column, cell(value))
            self.set_checked(row, False)
            self.show_status(row)
        self.table.blockSignals(False)
        self.columns.fit()
        if games:
            self.table.selectRow(0)
        self.show_game()

    def show_status(self, row: int) -> None:
        text, state = self.games[row].status
        self.table.item(row, 5).setText(text)
        self.table.item(row, 5).setToolTip(text)
        self.table.item(row, 5).setForeground(QColor(STATES[state][0]))
        self.summary.setText(library.summary(self.games))
        if row == self.table.currentRow():
            self.show_details()

    def on_checked(self, row: int) -> None:
        """After a game was looked up. One that could not be checked keeps its mark."""
        self.show_status(row)
        self.columns.fit()
        if self.games[row].status[1] != "todo":
            self.set_checked(row, False)

    def set_checked(self, row: int, on: bool) -> None:
        self.table.item(row, 0).setCheckState(
            Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def check_all(self, on: bool) -> None:
        self.table.blockSignals(True)
        for row in range(len(self.games)):
            self.set_checked(row, on)
        self.table.blockSignals(False)
        self.refresh()

    ############
    # One game #
    ############

    def current(self) -> library.Game | None:
        row = self.table.currentRow()
        return self.games[row] if 0 <= row < len(self.games) else None

    def selected(self) -> list[int]:
        """The rows with a check mark."""
        return [row for row in range(len(self.games))
                if self.table.item(row, 0).checkState() == Qt.CheckState.Checked]

    def show_game(self) -> None:
        self.show_details()
        self.refresh()
        if game := self.current():
            self.art.show_game(game.header, self.online)

    def show_details(self) -> None:
        game = self.current()
        for widget in (self.art, self.show_button, self.export_button):
            widget.setVisible(game is not None)
        self.title.setText(game.title if game else "")
        text = f"{game.path.name}\n{game.header.system_name}" if game else ""
        if game and game.record and game.record.name:
            text += f"\n\nRedump: {game.record.name}"
        elif game and game.kind != "ISO" and game.record and game.record.status == "no_match":
            text += ("\n\nMany programs leave out unused data when they compress files. The game can "
                     "be fine, but Redump cannot confirm it.")
        self.details.setText(text)

    def show_in_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.current().path.parent)))

    def export(self) -> None:
        """Only an ISO that was checked can be exported: its checksums prove the copy."""
        game = self.current()
        record = game.record
        self.export_result = Result(game.path, record.hashes, None,
                                    RedumpResult(record.status, record.name), (), game.stamp)
        self.close()

    ############
    # Checking #
    ############

    def refresh(self) -> None:
        super().refresh()
        busy, game, count = self.cancel is not None, self.current(), len(self.selected())
        for widget in (self.folder_button, self.refresh_button, self.table, self.select_all):
            widget.setEnabled(not busy)
        self.select_all.setVisible(bool(self.games))
        self.select_all.setChecked(0 < count == len(self.games))
        self.start_button.setVisible(busy or count > 0)
        if not busy and count > 1:
            self.start_button.setText(f"Check {count} with Redump")
        possible = bool(game and game.kind == "ISO" and game.record and "md5" in
                        game.record.hashes)
        self.export_button.setEnabled(possible and not busy)
        self.export_button.setToolTip("" if possible else "Only for an ISO that was checked.")

    def start(self) -> None:
        rows, games = self.selected(), self.games
        if any(games[row].needs_tool for row in rows) and not tool_allowed(self, self.online):
            return

        def work(cancel: threading.Event) -> list[str]:
            if any(games[row].needs_tool for row in rows) and not export.tool_ready():
                self.progressed.emit("download", 0)
                export.download_tool()
            failed = []
            for number, row in enumerate(rows, 1):
                self.prefix = f"{number} of {len(rows)}  ·  " if len(rows) > 1 else ""
                try:
                    library.check(games[row], self.progressed.emit, cancel, self.online)
                except DumpError as error:
                    failed.append(f"{games[row].title}: {error}")
                self.checked.emit(row)
                if cancel.is_set():
                    raise Cancelled
            return failed
        self.launch(work)

    def on_done(self, outcome: object) -> None:
        self.prefix = ""
        errors = outcome if isinstance(outcome, list) else [str(outcome)]
        if errors and not isinstance(outcome, Cancelled):
            self.progress.setFormat("Failed")
            self.details.setText("\n\n".join(errors))
