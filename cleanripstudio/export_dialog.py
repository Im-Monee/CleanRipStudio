"""The window that writes a WBFS or RVZ copy of a checked ISO."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                               QMessageBox, QProgressBar, QPushButton, QWidget)

from . import export
from .dump import gigabytes
from .merge import Cancelled, Result
from .widgets import Dialog, PathField, Text

LABELS = {"download": "Downloading nodtool", "export": "Exporting", "verify": "Verifying"}


class ExportDialog(Dialog):
    progressed = Signal(str, float)
    finished_job = Signal(object)  # Export or exception

    def __init__(self, parent: QWidget | None, result: Result, online: bool):
        super().__init__(parent, "Export",
                         "Writes a smaller copy of an ISO that was checked. After writing, the "
                         "whole game is read back from the copy and compared with the ISO, which "
                         "stays as it is."
                         + ("" if result.redump.status == "match"
                            else " Redump has not confirmed this ISO."))
        self.result, self.online = result, online
        self.cancel: threading.Event | None = None
        self.closing = False
        self.progressed.connect(self.on_progress)
        self.finished_job.connect(self.on_finished)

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
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFormat("")
        self.export_button = QPushButton("Export")
        self.export_button.setObjectName("primary")
        self.export_button.clicked.connect(lambda: self.toggle())
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(lambda: self.close())
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addWidget(self.progress, 1)
        bottom.addWidget(self.close_button)
        bottom.addWidget(self.export_button)
        self.column.addLayout(grid)
        self.column.addWidget(self.message)
        self.column.addLayout(bottom)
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
        # Replacing a file is asked in toggle(), also for the suggested name.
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

    def toggle(self) -> None:
        if self.cancel:
            self.cancel.set()
            self.export_button.setEnabled(False)
            return
        target = Path(self.target.text())
        yes = QMessageBox.StandardButton.Yes
        overwrite = target.exists()
        if overwrite and QMessageBox.question(
                self, "Replace the File?",
                f"{target.name} already exists. Replace it?") != yes:
            return
        download = not export.tool_ready()
        if download:
            if not self.online:
                self.show_message("Exporting needs nodtool, but internet access is off in "
                                  "Settings.")
                return
            if QMessageBox.question(self, "Download nodtool?", export.TOOL_QUESTION) != yes:
                return
        cancel = self.cancel = threading.Event()
        self.show_message("")
        self.refresh()

        def work() -> None:
            try:
                if download:
                    self.progressed.emit("download", 0)
                    export.download_tool()
                outcome = export.export(self.result, target, self.progressed.emit, cancel,
                                        overwrite)
            except Exception as error:  # shown to the user in on_finished
                outcome = error
            self.finished_job.emit(outcome)
        threading.Thread(target=work).start()

    def on_progress(self, stage: str, value: float) -> None:
        self.progress.setValue(int(value * 1000))
        self.progress.setFormat(LABELS[stage] if stage == "download"
                                else f"{LABELS[stage]}  {value:.0%}")

    def on_finished(self, outcome: export.Export | Exception) -> None:
        self.cancel = None
        done = isinstance(outcome, export.Export)
        self.progress.setValue(1000 if done else 0)
        self.progress.setFormat("Done" if done else "Cancelled" if isinstance(outcome, Cancelled)
                                else "Failed")
        if done:
            self.show_message(f"Saved as {outcome.path.name}. It holds the same game in "
                              f"{gigabytes(outcome.size)} instead of "
                              f"{gigabytes(outcome.iso_size)}.")
        elif not isinstance(outcome, Cancelled):
            self.show_message(str(outcome))
        self.refresh()
        if self.closing:
            self.close()

    ###########
    # Showing #
    ###########

    def refresh(self) -> None:
        busy = self.cancel is not None
        for widget in (self.format, self.target_button, self.close_button):
            widget.setEnabled(not busy)
        self.export_button.setText("Cancel" if busy else "Export")
        self.export_button.setEnabled(True)

    def show_message(self, text: str) -> None:
        self.message.setText(text)
        self.message.setVisible(bool(text))
        self.fit()

    ###########
    # Closing #
    ###########

    def reject(self) -> None:  # Esc
        self.close()

    def closeEvent(self, event) -> None:
        if self.cancel:
            # Let the export stop and delete its unfinished file first.
            self.closing = True
            self.cancel.set()
            self.export_button.setEnabled(False)
            event.ignore()
        else:
            event.accept()
            self.done(0)
