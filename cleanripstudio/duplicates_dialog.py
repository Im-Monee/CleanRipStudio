"""The window with the games that are in the library more than once."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFile, Qt
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QMessageBox,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QWidget)

from . import duplicates
from .dump import DumpError, gigabytes, plural
from .library import Game
from .widgets import Dialog, Text, breakable


def to_trash(path: Path) -> None:
    """Where there is no recycle bin, this fails and the file stays."""
    if not QFile.moveToTrash(str(path)):
        raise OSError(0, "it could not be moved to the Recycle Bin")


class DuplicatesDialog(Dialog):
    WIDTH = 860

    def __init__(self, parent: QWidget | None, games: list[Game]):
        super().__init__(parent, "Find Duplicates",
                         "Games that are in this folder more than once, for example, as ISO and as "
                         "RVZ. Check the files you do not need. They go to the Recycle Bin, and "
                         "one copy of each game always stays.")
        self.games = list(games)
        self.removed = False  # the library must be read again
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Game", "Format", "Size", "Redump"])
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setItemsExpandable(False)
        self.tree.setRootIsDecorated(False)
        self.tree.setFixedHeight(330)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.itemChanged.connect(lambda: self.refresh())
        self.tree.currentItemChanged.connect(lambda: self.show_note())
        self.title, self.note = Text(style="title"), Text()
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(lambda: self.close())
        self.remove_button = QPushButton()
        self.remove_button.setObjectName("primary")
        self.remove_button.clicked.connect(lambda: self.remove())
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addStretch()
        bottom.addWidget(self.close_button)
        bottom.addWidget(self.remove_button)
        self.column.addWidget(self.title)
        self.column.addWidget(self.tree)
        self.column.addWidget(self.note)
        self.column.addLayout(bottom)
        self.show_groups()

    ###########
    # Showing #
    ###########

    def show_groups(self) -> None:
        self.groups = duplicates.find(self.games)
        self.tree.blockSignals(True)
        self.tree.clear()
        self.files: list[tuple[QTreeWidgetItem, Game]] = []
        for group in self.groups:
            head = QTreeWidgetItem([group.title, "", "", ""])
            font = head.font(0)
            font.setBold(True)
            head.setFont(0, font)
            head.setToolTip(0, group.title)
            self.tree.addTopLevelItem(head)
            for game in group.games:
                item = QTreeWidgetItem([game.path.name, game.kind, gigabytes(game.size),
                                        game.status[0]])
                item.setToolTip(0, str(game.path))
                item.setCheckState(0, Qt.CheckState.Unchecked)
                head.addChild(item)
                self.files.append((item, game))
            head.setExpanded(True)
        self.tree.blockSignals(False)
        self.tree.setVisible(bool(self.groups))
        self.title.setText(duplicates.summary(self.groups))
        if self.groups:
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self.show_note()
        self.refresh()

    def show_note(self) -> None:
        item = self.tree.currentItem()
        if item is None:
            self.note.setText("Every game in this folder is there only once.")
        else:
            group = self.groups[self.tree.indexOfTopLevelItem(item.parent() or item)]
            self.note.setText(f"{group.title}: {duplicates.MEANING[group.data]}")
        self.fit()

    def chosen(self) -> list[Game]:
        return [game for item, game in self.files
                if item.checkState(0) == Qt.CheckState.Checked]

    def refresh(self) -> None:
        chosen = self.chosen()
        self.remove_button.setVisible(bool(self.groups))
        self.remove_button.setEnabled(bool(chosen))
        size = gigabytes(sum(game.size for game in chosen))
        self.remove_button.setText(f"Remove {plural(len(chosen), 'File')} ({size})" if chosen
                                   else "Remove Files")

    ############
    # Removing #
    ############

    def remove(self) -> None:
        chosen = self.chosen()
        try:
            duplicates.check(self.groups, chosen)
        except DumpError as error:
            QMessageBox.warning(self, "Cannot Remove the Files", str(error))
            return
        paths = {game.path for game in chosen}
        unsure = [group.title for group in self.groups if group.data != duplicates.SAME
                  and any(game.path in paths for game in group.games)]
        text = ("Move these files to the Recycle Bin?\n\n"
                + "\n".join(breakable(game.path.name) for game in chosen))
        if unsure:
            text += ("\n\nIt is not proven that the copy you keep holds the same data for: "
                     + ", ".join(dict.fromkeys(unsure)) + ".")
        box = QMessageBox(QMessageBox.Icon.Question, "Remove the Files?", text, parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        move = box.addButton("Move to Recycle Bin", QMessageBox.ButtonRole.DestructiveRole)
        keep = box.addButton("Keep Files", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(keep)
        box.exec()
        if box.clickedButton() is move:
            self.move_files(chosen)

    def move_files(self, chosen: list[Game]) -> None:
        try:
            failed = duplicates.remove(self.groups, chosen, to_trash)
        except DumpError as error:
            failed = [str(error)]
        self.removed = True
        self.games = [game for game in self.games if game.path.is_file()]
        self.show_groups()
        if failed:
            QMessageBox.warning(self, "Some Files Are Still There", "\n".join(failed))
