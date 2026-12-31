"""The window that turns a compressed game back into an ISO."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QFileDialog, QGridLayout, QLabel, QMessageBox, QPushButton,
                               QWidget)

from . import export
from .dump import DumpError
from .job_dialog import JobDialog, tool_allowed
from .library import Game, open_game
from .merge import Cancelled, Result
from .restore import SOURCES, describe, restore, suggested_path
from .widgets import PathField, Text


class RestoreDialog(JobDialog):
    def __init__(self, parent: QWidget | None, folder: str, online: bool,
                 game: Game | None = None):
        super().__init__(parent, "Restore ISO",
                         "Writes the ISO of a compressed game. The ISO is read back, compared with "
                         "the compressed file, and looked up in Redump. The compressed file stays "
                         "as it is.", "Restore")
        self.folder, self.online = folder, online
        self.game: Game | None = None
        self.source, self.target = PathField(hint="An RVZ, WBFS, WIA, or CISO file"), PathField()
        self.source_button, self.target_button = QPushButton("Browse…"), QPushButton("Browse…")
        self.source_button.clicked.connect(lambda: self.choose_source())
        self.target_button.clicked.connect(lambda: self.choose_target())
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        for row, (text, field, button) in enumerate((
                ("Game", self.source, self.source_button),
                ("Save ISO As", self.target, self.target_button))):
            grid.addWidget(QLabel(text), row, 0)
            grid.addWidget(field, row, 1)
            grid.addWidget(button, row, 2)
        self.title, self.text = Text(style="title"), Text()
        self.column.addLayout(grid)
        self.column.addWidget(self.title)
        self.column.addWidget(self.text)
        self.column.addLayout(self.bottom)
        self.show_text("", "")
        if game:
            self.set_game(game)
        self.refresh()

    ############
    # Choosing #
    ############

    def set_game(self, game: Game) -> None:
        self.game = game
        self.source.setText(str(game.path))
        self.target.setText(str(suggested_path(game)))
        self.show_text("", "")
        self.refresh()

    def choose_source(self) -> None:
        kinds = " ".join(f"*.{kind}" for kind in SOURCES)
        name, _ = QFileDialog.getOpenFileName(self, "Choose the Compressed Game", self.folder,
                                              f"Compressed Games ({kinds})")
        if name:
            try:
                self.set_game(open_game(Path(name)))
            except DumpError as error:
                self.show_text("Cannot Open the Game", str(error))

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

    def show_text(self, title: str, text: str) -> None:
        for label, value in ((self.title, title), (self.text, text)):
            label.setText(value)
            label.setVisible(bool(value))
        self.fit()

    def refresh(self) -> None:
        super().refresh()
        busy = self.cancel is not None
        self.source_button.setEnabled(not busy)
        self.target_button.setEnabled(not busy and self.game is not None)
        self.start_button.setEnabled(self.game is not None)

    ###########
    # Working #
    ###########

    def start(self) -> None:
        target, game = Path(self.target.text()), self.game
        overwrite = target.exists()
        if overwrite and QMessageBox.question(
                self, "Replace the File?", f"{target.name} already exists. Replace it?"
                ) != QMessageBox.StandardButton.Yes:
            return
        if not tool_allowed(self, self.online):
            return
        self.show_text("", "")

        def work(cancel) -> Result:
            if not export.tool_ready():
                self.progressed.emit("download", 0)
                export.download_tool()
            return restore(game, target, self.progressed.emit, cancel, overwrite, self.online)
        self.launch(work)

    def on_done(self, outcome: object) -> None:
        if isinstance(outcome, Result):
            self.show_text(*describe(outcome))
        elif not isinstance(outcome, Cancelled):
            self.show_text("The ISO Was Not Restored", str(outcome))
