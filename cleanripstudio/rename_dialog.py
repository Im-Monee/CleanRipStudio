"""The window that gives files the names of Redump."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QLabel,
                               QPushButton, QTableWidget, QWidget)

from . import rename, themes
from .dump import DumpError, plural
from .library import Game
from .widgets import Columns, Dialog, Text, cell, fit_rows, fix_size


class RenameDialog(Dialog):
    renamed = Signal(object)  # the old and new path of each game

    WIDTH, HEIGHT = 940, 620  # not from its text: the list scrolls

    def __init__(self, parent: QWidget | None, games: list[Game]):
        super().__init__(parent, "Rename Files",
                         "Gives your files the names that Redump has for them. Only games that "
                         "match Redump are here. Files with a name that loaders need, such as the "
                         "game ID, keep it. You can undo the last renaming.")
        self.games = games
        self.names = QComboBox()
        self.names.addItem("Simple Names", False)
        self.names.addItem("Full Redump Names", True)
        self.names.setAccessibleName("Names")
        self.names.setToolTip("The simple name has no region and languages. Two versions of a "
                              "game in one folder always get their full names.")
        self.names.currentIndexChanged.connect(lambda: self.show_plan())
        self.select_all = QCheckBox("Select All")
        self.select_all.clicked.connect(self.check_all)
        over = QHBoxLayout()
        over.setSpacing(14)
        over.addWidget(QLabel("New Names"))
        over.addWidget(self.names)
        over.addWidget(self.select_all)
        over.addStretch()
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Name Now", "New Name"])
        self.table.verticalHeader().hide()
        fit_rows(self.table)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.columns = Columns(self.table)
        self.table.itemChanged.connect(lambda: self.refresh())
        self.note = Text()
        self.undo_button = QPushButton("Undo Last Renaming")
        self.undo_button.clicked.connect(lambda: self.undo())
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(lambda: self.close())
        self.start_button = QPushButton("Rename Files")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(lambda: self.start())
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addWidget(self.undo_button)
        bottom.addStretch()
        bottom.addWidget(self.close_button)
        bottom.addWidget(self.start_button)
        self.column.addLayout(over)
        self.column.addWidget(self.table, 1)
        self.column.addWidget(self.note)
        self.column.addLayout(bottom)
        self.show_plan()

    def fit(self) -> None:
        fix_size(self, self.WIDTH, self.HEIGHT)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.columns.chosen = True  # both names are long, so they share the list
        self.columns.fill([0, self.table.viewport().width() // 2])

    ###########
    # Showing #
    ###########

    def show_plan(self, note: str = "") -> None:
        self.changes = rename.plan(self.games, self.names.currentData())
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.changes))
        for row, change in enumerate(self.changes):
            old, new = cell(change.game.path.name), cell(change.new.name)
            old.setToolTip(str(change.game.path))
            if change.problem:
                new = cell(f"{change.problem}: {change.new.name}")
                new.setForeground(themes.color("warn"))
            else:
                old.setCheckState(Qt.CheckState.Checked)
            self.table.setItem(row, 0, old)
            self.table.setItem(row, 1, new)
        self.table.blockSignals(False)
        unknown = rename.unknown(self.games)
        text = note or ("" if self.changes else "Every file that matches Redump already has "
                        "its name.")
        if unknown:
            text += (f" {plural(unknown, 'game')} not checked yet: use Check with Redump in the "
                     "library first.")
        self.note.setText(text.strip())
        self.note.setVisible(bool(text))
        self.refresh()

    def chosen(self) -> list[rename.Change]:
        return [change for row, change in enumerate(self.changes)
                if not change.problem
                and self.table.item(row, 0).checkState() == Qt.CheckState.Checked]

    def check_all(self, on: bool) -> None:
        for row, change in enumerate(self.changes):
            if not change.problem:
                self.table.item(row, 0).setCheckState(
                    Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def refresh(self) -> None:
        count, possible = len(self.chosen()), sum(not c.problem for c in self.changes)
        self.select_all.setEnabled(possible > 0)
        self.select_all.setChecked(0 < count == possible)
        self.start_button.setEnabled(count > 0)
        self.start_button.setText(f"Rename {plural(count, 'Game')}" if count else "Rename Files")
        self.undo_button.setEnabled(rename.can_undo() > 0)

    ############
    # Renaming #
    ############

    def start(self) -> None:
        try:
            done, failed = rename.apply(self.chosen())
        except DumpError as error:
            self.show_plan(str(error))
            return
        self.show_result(f"{plural(len(done), 'game')} renamed.", done, failed)

    def undo(self) -> None:
        done, failed = rename.undo()
        self.show_result(f"{plural(len(done), 'game')} with the old name again.", done, failed)

    def show_result(self, text: str, done: dict[Path, Path], failed: list[str]) -> None:
        for game in self.games:
            game.path = done.get(game.path, game.path)
        self.renamed.emit(done)
        self.show_plan(" ".join([text, *(f"Not renamed: {line}." for line in failed)]))
