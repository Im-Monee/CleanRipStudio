"""The window that writes a WBFS or RVZ copy of a checked ISO."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QLabel, QMessageBox,
                               QPushButton, QWidget)

from . import export
from .dump import gigabytes
from .job_dialog import JobDialog, tool_allowed
from .merge import Cancelled, Result
from .widgets import PathField, Text


class ExportDialog(JobDialog):
    labels = {"verify": "Verifying"}

    def __init__(self, parent: QWidget | None, result: Result, online: bool):
        super().__init__(parent, "Export",
                         "Writes a smaller copy of an ISO that was checked. After writing, the "
                         "whole game is read back from the copy and compared with the ISO, which "
                         "stays as it is."
                         + ("" if result.redump.status == "match"
                            else " Redump has not confirmed this ISO."), "Export")
        self.result, self.online = result, online

        source, self.target = PathField(str(result.iso)), PathField()
        self.format = QComboBox()
        for kind in export.formats_for(result.iso):
            self.format.addItem(export.FORMATS[kind], kind)
        self.format.currentIndexChanged.connect(lambda: self.on_format())
        self.target_button = QPushButton("Browse…")
        self.target_button.clicked.connect(lambda: self.choose_target())
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        self.note = Text(style="muted")  # about the format
        for row, (text, widget) in enumerate((("ISO", source), ("Format", self.format),
                                              ("", self.note), ("Save Copy As", self.target))):
            grid.addWidget(QLabel(text), row, 0)
            grid.addWidget(widget, row, 1)
        grid.addWidget(self.target_button, 3, 2)

        self.message = Text()
        self.column.addLayout(grid)
        self.column.addWidget(self.message)
        self.column.addLayout(self.bottom)
        self.on_format()

    ############
    # Choosing #
    ############

    def on_format(self) -> None:
        # Another folder chosen before is kept.
        old = Path(self.target.text()) if self.target.text() else self.result.iso
        self.target.setText(str(old.with_name(
            f"{old.stem}.{self.format.currentData()}")))
        self.note.setText(export.NOTES[self.format.currentData()])
        self.show_message("")

    def choose_target(self) -> None:
        # Replacing a file is asked in start(), also for the suggested name.
        kind = self.format.currentData()
        name, _ = QFileDialog.getSaveFileName(self, "Save the Copy As", self.target.text(),
                                              f"{kind.upper()} Files (*.{kind})",
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if name:
            self.target.setText(name if name.lower().endswith(f".{kind}") else f"{name}.{kind}")
            self.show_message("")

    ###########
    # Working #
    ###########

    def start(self) -> None:
        target = Path(self.target.text())
        overwrite = target.exists()
        if overwrite and QMessageBox.question(
                self, "Replace the File?", f"{target.name} already exists. Replace it?"
                ) != QMessageBox.StandardButton.Yes:
            return
        if not tool_allowed(self, self.online):
            return
        self.show_message("")

        def work(cancel) -> export.Export:
            if not export.tool_ready():
                self.progressed.emit("download", 0)
                export.download_tool()
            return export.export(self.result, target, self.progressed.emit, cancel, overwrite)
        self.launch(work)

    def on_done(self, outcome: object) -> None:
        if isinstance(outcome, export.Export):
            self.show_message(f"Saved as {outcome.path.name}. It holds the same game in "
                              f"{gigabytes(outcome.size)} instead of "
                              f"{gigabytes(outcome.iso_size)}.")
        elif not isinstance(outcome, Cancelled):
            self.show_message(str(outcome))

    ###########
    # Showing #
    ###########

    def refresh(self) -> None:
        super().refresh()
        for widget in (self.format, self.target_button):
            widget.setEnabled(self.cancel is None)

    def show_message(self, text: str) -> None:
        self.message.setText(text)
        self.message.setVisible(bool(text))
        self.fit()
