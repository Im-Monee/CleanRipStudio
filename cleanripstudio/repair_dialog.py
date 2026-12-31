"""The window that makes one good ISO from several damaged dumps."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTableWidget, QWidget)

from . import export
from .dump import Dump, DumpError, from_iso, gigabytes, plural, scan
from .job_dialog import JobDialog, tool_allowed
from .merge import Cancelled
from .repair import Repair, describe, label, repair, suggested_path, why_not
from .widgets import PathField, Text, cell


class RepairDialog(JobDialog):
    def __init__(self, parent: QWidget | None, dumps: list[Dump], folder: str, online: bool):
        super().__init__(parent, "Repair Dump",
                         "Makes one good ISO from two or more damaged dumps of the same disc, if "
                         "they are damaged in different places. The good data is taken from each "
                         "of them, and the result is looked up in Redump. The dumps are only read.",
                         "Repair")
        self.dumps, self.folder, self.online = list(dumps), folder, online
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Dump", "Game", "Size"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFixedHeight(180)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        for column in (0, 1):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(lambda: self.refresh())

        self.folder_button = QPushButton("Add Dump Folder…")
        self.folder_button.clicked.connect(lambda: self.add_folder())
        self.iso_button = QPushButton("Add ISO…")
        self.iso_button.clicked.connect(lambda: self.add_isos())
        self.remove_button = QPushButton("Remove")
        self.remove_button.clicked.connect(lambda: self.remove())
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        for button in (self.folder_button, self.iso_button, self.remove_button):
            buttons.addWidget(button)
        buttons.addStretch()
        self.target = PathField(hint="Add at least two dumps first")
        self.target_button = QPushButton("Browse…")
        self.target_button.clicked.connect(lambda: self.choose_target())
        save = QHBoxLayout()
        save.setSpacing(12)
        save.addWidget(QLabel("Save ISO As"))
        save.addWidget(self.target, 1)
        save.addWidget(self.target_button)
        self.title, self.text = Text(style="title"), Text()
        self.column.addWidget(self.table)
        self.column.addLayout(buttons)
        self.column.addLayout(save)
        self.column.addWidget(self.title)
        self.column.addWidget(self.text)
        self.column.addLayout(self.bottom)
        self.show_dumps()

    #############
    # The dumps #
    #############

    def add(self, dumps: list[Dump]) -> None:
        """Those that are in the list already are left out."""
        have = {tuple(dump.parts) for dump in self.dumps}
        self.dumps += [dump for dump in dumps if tuple(dump.parts) not in have]
        self.show_dumps()

    def add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose the Folder of Another Dump",
                                                  self.folder)
        if not folder:
            return
        self.folder = folder
        try:
            found = scan(Path(folder))
        except (DumpError, OSError) as error:
            self.show_text("Cannot Open the Folder", str(error))
            return
        # A whole card can be chosen: only the dumps of this game are added.
        game = next((d.header.game_id for d in self.dumps if d.header.system), "")
        same = [d for d in found if not game or d.header.game_id in (game, "")]
        if not same or (not game and len({d.header.game_id for d in same}) > 1):
            self.show_text("No Dump Was Added", "There is no dump of this game in the folder."
                           if game else "Choose the folder of one dump.")
            return
        self.add(same)

    def add_isos(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "Choose Damaged ISOs of the Game",
                                                self.folder, "Disc Images (*.iso)")
        if names:
            try:
                self.add([from_iso(Path(name)) for name in names])
            except DumpError as error:
                self.show_text("Cannot Open the ISO", str(error))

    def remove(self) -> None:
        del self.dumps[self.table.currentRow()]
        self.show_dumps()

    def choose_target(self) -> None:
        # Replacing a file is asked in start(), also for the suggested name.
        name, _ = QFileDialog.getSaveFileName(self, "Save the ISO As", self.target.text(),
                                              "Disc Images (*.iso)",
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if name:
            self.target.setText(name if name.lower().endswith(".iso") else f"{name}.iso")

    ###########
    # Showing #
    ###########

    def show_dumps(self) -> None:
        self.table.setRowCount(len(self.dumps))
        for row, dump in enumerate(self.dumps):
            for column, value in enumerate((label(dump), dump.title, gigabytes(dump.size))):
                self.table.setItem(row, column, cell(value))
            self.table.item(row, 0).setToolTip(str(dump.folder))
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        reason = why_not(self.dumps)
        self.target.setText("" if reason else str(suggested_path(self.dumps)))
        self.show_text("" if not reason else "Add Another Dump" if len(self.dumps) < 2
                       else "These Dumps Cannot Be Combined", reason)
        self.refresh()

    def show_text(self, title: str, text: str) -> None:
        for widget, value in ((self.title, title), (self.text, text)):
            widget.setText(value)
            widget.setVisible(bool(value))
        self.fit()

    def refresh(self) -> None:
        super().refresh()
        busy = self.cancel is not None
        for widget in (self.table, self.folder_button, self.iso_button):
            widget.setEnabled(not busy)
        self.remove_button.setEnabled(not busy and self.table.currentRow() >= 0)
        self.target_button.setEnabled(not busy and bool(self.target.text()))
        self.start_button.setEnabled(busy or bool(self.target.text()))

    ###########
    # Working #
    ###########

    def start(self) -> None:
        target, dumps = Path(self.target.text()), list(self.dumps)
        overwrite = target.exists()
        if overwrite and QMessageBox.question(
                self, "Replace the File?", f"{target.name} already exists. Replace it?"
                ) != QMessageBox.StandardButton.Yes:
            return
        wii = any(dump.header.system == "wii" for dump in dumps)
        if wii and not tool_allowed(self, self.online):
            return
        self.show_text(f"Combining {plural(len(dumps), 'Dump')}",
                       "This can take several minutes. Every dump is read twice.")

        def work(cancel) -> Repair:
            if wii and not export.tool_ready():
                self.progressed.emit("download", 0)
                export.download_tool()
            return repair(dumps, target, self.progressed.emit, cancel, overwrite, self.online)
        self.launch(work)

    def on_done(self, outcome: object) -> None:
        if isinstance(outcome, Repair):
            title, lines, text = describe(outcome)
            self.show_text(title, "\n".join(lines) + "\n\n" + text)
        elif isinstance(outcome, Cancelled):
            self.show_text("", "")
        else:
            self.show_text("The Dump Was Not Repaired", str(outcome))
