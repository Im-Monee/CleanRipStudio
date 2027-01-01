"""The window that writes copies of several ISOs."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QGridLayout,
                               QHBoxLayout, QLabel, QPushButton, QTableWidget, QWidget)

from . import copies, export, themes
from .dump import gigabytes
from .job_dialog import JobDialog, tool_allowed
from .library import Game
from .widgets import Columns, PathField, cell, fit_rows, fix_size


class CopiesDialog(JobDialog):
    """Lists the ISOs of the library. Those in chosen have a check mark at the start."""

    labels = {"verify": "Reading the ISO", "recheck": "Verifying the copy"}
    moved = Signal(int)  # the row whose status changed

    WIDTH, HEIGHT = 900, 640  # not from its text: the list scrolls

    def __init__(self, parent: QWidget | None, games: list[Game], chosen: list[Path],
                 online: bool):
        super().__init__(parent, "Export Several Games",
                         "Writes a smaller copy of each ISO you check. Every copy is read back and "
                         "compared with its ISO, which stays as it is. Files that are already "
                         "there are not replaced.", "Export")
        self.games = [game for game in games if game.kind == "ISO"]
        self.online, self.copies = online, []
        self.moved.connect(self.show_row)

        self.format = QComboBox()
        for kind, name in export.FORMATS.items():
            self.format.addItem(name, kind)
        self.format.currentIndexChanged.connect(lambda: self.make_plan())
        self.target = PathField(hint="Beside each ISO")
        self.beside_button, self.target_button = QPushButton("Beside Each ISO"), QPushButton(
            "Browse…")
        self.beside_button.clicked.connect(lambda: self.set_folder(""))
        self.target_button.clicked.connect(lambda: self.choose_target())
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        grid.addWidget(QLabel("Format"), 0, 0)
        grid.addWidget(self.format, 0, 1)
        grid.addWidget(QLabel("Save Copies In"), 1, 0)
        grid.addWidget(self.target, 1, 1)
        grid.addWidget(self.beside_button, 1, 2)
        grid.addWidget(self.target_button, 1, 3)
        grid.setColumnStretch(1, 1)

        self.table = QTableWidget(len(self.games), 4)
        self.table.setHorizontalHeaderLabels(["Game", "ID", "Size", "Status"])
        self.table.verticalHeader().hide()
        fit_rows(self.table)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.columns = Columns(self.table)
        for row, game in enumerate(self.games):
            for column, value in enumerate((game.title, game.header.game_id,
                                            gigabytes(game.size), "")):
                self.table.setItem(row, column, cell(value))
            self.set_checked(row, game.path in chosen)
        self.select_all = QCheckBox("Select All")
        self.select_all.clicked.connect(self.check_all)
        self.note = QLabel()
        self.note.setObjectName("muted")
        over = QHBoxLayout()
        over.addWidget(self.select_all)
        over.addStretch()
        over.addWidget(self.note)
        self.column.addLayout(grid)
        self.column.addLayout(over)
        self.column.addWidget(self.table, 1)
        self.column.addLayout(self.bottom)
        self.table.itemChanged.connect(lambda: self.show_count())
        self.make_plan()

    def fit(self) -> None:
        fix_size(self, self.WIDTH, self.HEIGHT)

    ############
    # Choosing #
    ############

    def set_folder(self, folder: str) -> None:
        self.target.setText(folder)
        self.make_plan()

    def choose_target(self) -> None:
        if folder := QFileDialog.getExistingDirectory(self, "Save the Copies In",
                                                      self.target.text()):
            self.set_folder(folder)

    def make_plan(self) -> None:
        """What would happen with each game if it had a check mark."""
        folder = Path(self.target.text()) if self.target.text() else None
        self.copies = copies.plan(self.games, self.format.currentData(), folder)
        for row in range(len(self.games)):
            self.show_row(row)
        self.columns.fit()
        self.show_count()

    def set_checked(self, row: int, on: bool) -> None:
        self.table.item(row, 0).setCheckState(
            Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def check_all(self, on: bool) -> None:
        self.table.blockSignals(True)
        for row, copy in enumerate(self.copies):
            self.set_checked(row, on and copy.outcome is None)
        self.table.blockSignals(False)
        self.table.viewport().update()
        self.show_count()

    def chosen(self) -> list[copies.Copy]:
        """The checked games that can be exported."""
        return [copy for row, copy in enumerate(self.copies) if copy.outcome is None
                and self.table.item(row, 0).checkState() == Qt.CheckState.Checked]

    ###########
    # Showing #
    ###########

    def show_row(self, row: int) -> None:
        text, state = copies.status(self.copies[row])
        item = self.table.item(row, 3)
        self.table.blockSignals(True)
        item.setText(text)
        item.setToolTip(text)
        item.setForeground(themes.color(state))
        self.table.blockSignals(False)
        self.table.viewport().update()

    def show_count(self) -> None:
        if self.cancel is None:
            chosen = self.chosen()
            text, enough = copies.space(chosen)
            self.note.setText(text or "Check the games you want to export.")
            self.note.setStyleSheet("" if enough else f"color: {themes.color('warn').name()}")
        self.refresh()

    def refresh(self) -> None:
        super().refresh()
        busy = self.cancel is not None
        for widget in (self.format, self.beside_button, self.target_button, self.table,
                       self.select_all):
            widget.setEnabled(not busy)
        self.beside_button.setVisible(bool(self.target.text()))
        if not busy:
            count, possible = len(self.chosen()), sum(
                copy.outcome is None for copy in self.copies)
            self.select_all.setEnabled(possible > 0)
            self.select_all.setChecked(0 < count == possible)
            self.start_button.setEnabled(count > 0)
            if count > 1:
                self.start_button.setText(f"Export {count} Games")

    ###########
    # Working #
    ###########

    def start(self) -> None:
        chosen = self.chosen()
        if not chosen or not tool_allowed(self, self.online):
            return
        rows = {id(copy): row for row, copy in enumerate(self.copies)}

        def work(cancel) -> list[copies.Copy]:
            if not export.tool_ready():
                self.progressed.emit("download", 0)
                export.download_tool()

            def started(copy: copies.Copy) -> None:
                number = chosen.index(copy) + 1
                self.prefix = f"{number} of {len(chosen)}  ·  " if len(chosen) > 1 else ""
            copies.run_all(chosen, self.progressed.emit, cancel, self.online, started,
                           lambda copy: self.moved.emit(rows[id(copy)]))
            if cancel.is_set():
                raise copies.Cancelled
            return chosen
        self.launch(work)

    def on_done(self, outcome: object) -> None:
        self.prefix = ""
        self.columns.fit()
        if isinstance(outcome, list):
            self.note.setText(copies.summary(outcome))
            if any(copies.status(copy)[1] == "bad" for copy in outcome):
                self.progress.setFormat("Some games were not exported")
        elif not isinstance(outcome, copies.Cancelled):
            self.note.setText(str(outcome))
        else:
            self.make_plan()  # the ones that were not written can be started again
