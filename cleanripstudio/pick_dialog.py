"""The window to choose which dumps of a folder to merge."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QLabel, QPushButton,
                               QTableWidget, QWidget)

from . import themes
from .dump import Dump, gigabytes, plural
from .home import ROW, SMALL_COVER, Badge, SmallCovers
from .widgets import Columns, Dialog, cell, fit_rows, fix_size


class PickDialog(Dialog):
    """Every dump that can be merged has a check mark at the start."""

    WIDTH, HEIGHT = 860, 560  # not from its text: the list scrolls
    enter = True

    def __init__(self, parent: QWidget | None, dumps: list[Dump]):
        super().__init__(parent, "Merge Dumps", "These dumps are in the folder. Check the ones "
                         "you want to merge. Each ISO is saved beside its parts.")
        self.dumps = dumps
        self.table = QTableWidget(len(dumps), 5)
        self.table.setHorizontalHeaderLabels(["Game", "ID", "Region", "Size", "Status"])
        self.table.verticalHeader().hide()
        fit_rows(self.table)
        self.table.verticalHeader().setMinimumSectionSize(ROW)
        self.table.setIconSize(SMALL_COVER)
        self.table.setItemDelegateForColumn(4, Badge(self.table))
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.columns = Columns(self.table)
        self.covers = SmallCovers(self)
        for row, dump in enumerate(dumps):
            errors = dump.problems()[0]
            text, state = ("Error", "bad") if errors else ("Ready", "todo")
            for column, value in enumerate((dump.title, dump.header.game_id, dump.header.region,
                                            gigabytes(dump.size), text)):
                self.table.setItem(row, column, cell(value))
            status = self.table.item(row, 4)
            status.setForeground(themes.color(state))
            status.setToolTip(" ".join(errors) or text)
            if not errors:
                self.table.item(row, 0).setCheckState(Qt.CheckState.Checked)
        self.columns.fit()
        self.show_covers()
        self.covers.drawn.connect(lambda: self.show_covers())
        self.covers.load([dump.header for dump in dumps])
        self.select_all = QCheckBox("Select All")
        self.select_all.clicked.connect(self.check_all)
        self.count = QLabel()
        self.count.setObjectName("muted")
        over = QHBoxLayout()
        over.addWidget(self.select_all)
        over.addStretch()
        over.addWidget(self.count)
        self.start_button = QPushButton()
        self.start_button.setObjectName("primary")
        self.start_button.setDefault(True)
        self.start_button.clicked.connect(self.accept)
        cancel = QPushButton("Cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addStretch()
        bottom.addWidget(cancel)
        bottom.addWidget(self.start_button)
        self.column.addLayout(over)
        self.column.addWidget(self.table, 1)
        self.column.addLayout(bottom)
        self.table.itemChanged.connect(lambda: self.show_count())
        self.show_count()

    def fit(self) -> None:
        fix_size(self, self.WIDTH, self.HEIGHT)

    def possible(self) -> list[int]:
        return [row for row, dump in enumerate(self.dumps) if not dump.problems()[0]]

    def chosen(self) -> list[Dump]:
        return [self.dumps[row] for row in self.possible()
                if self.table.item(row, 0).checkState() == Qt.CheckState.Checked]

    def check_all(self, on: bool) -> None:
        for row in self.possible():
            self.table.item(row, 0).setCheckState(
                Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def show_count(self) -> None:
        chosen = self.chosen()
        self.select_all.setChecked(0 < len(chosen) == len(self.possible()))
        self.select_all.setEnabled(bool(self.possible()))
        self.count.setText(f"{plural(len(chosen), 'game')} selected  ·  "
                           f"{gigabytes(sum(dump.size for dump in chosen))}")
        self.start_button.setEnabled(bool(chosen))
        self.start_button.setText(f"Merge and Verify {len(chosen)} Games" if len(chosen) > 1
                                  else "Merge and Verify")

    def show_covers(self) -> None:
        self.table.blockSignals(True)
        for row, dump in enumerate(self.dumps):
            self.table.item(row, 0).setIcon(self.covers.icon(dump.header.game_id))
        self.table.blockSignals(False)
        self.table.viewport().update()
