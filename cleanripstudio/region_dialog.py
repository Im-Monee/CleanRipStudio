"""The window that writes a copy of an ISO with another region."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                               QMessageBox, QProgressBar, QPushButton, QWidget)

from . import region
from .dump import DumpError
from .merge import Cancelled, Result
from .steps import Steps, progress_states
from .widgets import Dialog, PathField, Text

LABELS = {"merge": "Copying", "verify": "Verifying", "redump": "Checking Redump"}


class RegionDialog(Dialog):
    progressed = Signal(str, float)
    finished_job = Signal(object)  # Conversion or exception

    def __init__(self, parent: QWidget | None, folder: str, online: bool,
                 merged: Result | None = None):
        super().__init__(parent, "Convert Region",
                         "Writes a copy of a complete ISO with the region lock of another region. "
                         "The original ISO stays as it is.")
        self.folder, self.online, self.merged = folder, online, merged
        self.disc: region.Disc | None = None
        self.outcome: region.Conversion | Exception | None = None
        self.stage = "merge"
        self.names = ("", "")  # old and new region of the last job
        self.cancel: threading.Event | None = None
        self.closing = False
        self.progressed.connect(self.on_progress)
        self.finished_job.connect(self.on_finished)

        self.source = PathField(hint="Choose a complete Wii or GameCube ISO")
        self.target = PathField()
        self.source_button = QPushButton("Choose ISO…")
        self.source_button.clicked.connect(lambda: self.choose_source())
        self.target_button = QPushButton("Browse…")
        self.target_button.clicked.connect(lambda: self.choose_target())
        self.current = QLabel("-")
        self.region = QComboBox()
        self.region.currentIndexChanged.connect(lambda: self.on_region())
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        for row, (text, widget, button) in enumerate((
                ("ISO", self.source, self.source_button), ("Current Region", self.current, None),
                ("New Region", self.region, None),
                ("Save Copy As", self.target, self.target_button))):
            grid.addWidget(QLabel(text), row, 0)
            grid.addWidget(widget, row, 1)
            if button:
                grid.addWidget(button, row, 2)

        self.notice, self.message = Text(style="muted"), Text()
        self.steps = Steps()
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFormat("")
        self.convert_button = QPushButton("Convert")
        self.convert_button.setObjectName("primary")
        self.convert_button.clicked.connect(lambda: self.toggle())
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(lambda: self.close())
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addWidget(self.progress, 1)
        bottom.addWidget(self.close_button)
        bottom.addWidget(self.convert_button)
        self.column.addLayout(grid)
        for widget in (self.notice, self.steps, self.message):
            self.column.addWidget(widget)
        self.column.addLayout(bottom)
        if merged:
            self.open_source(merged.iso)
        self.refresh()

    ############
    # Choosing #
    ############

    def choose_source(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Choose the ISO to Convert", self.folder,
                                              "Disc Images (*.iso);;All Files (*)")
        if name:
            self.open_source(Path(name))

    def open_source(self, path: Path) -> None:
        self.folder, self.outcome, self.disc = str(path.parent), None, None
        self.source.setText(str(path))
        self.region.clear()
        self.target.clear()
        try:
            self.disc = region.read_disc(path)
        except DumpError as error:
            self.outcome = error
        else:
            for code, name in self.disc.targets.items():
                self.region.addItem(name, code)
        self.refresh()

    def on_region(self) -> None:
        if self.disc and self.region.currentData() is not None:
            # Another folder chosen before is kept.
            folder = Path(self.target.text() or self.disc.path).parent
            suggested = self.disc.suggested_path(self.region.currentData())
            self.target.setText(str(folder / suggested.name))
            self.outcome = None
            self.refresh()

    def choose_target(self) -> None:
        # Replacing a file is asked in toggle(), also for the suggested name.
        name, _ = QFileDialog.getSaveFileName(self, "Save the Copy As", self.target.text(),
                                              "Disc Images (*.iso)",
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if name:
            self.target.setText(name if name.lower().endswith(".iso") else name + ".iso")
            self.outcome = None
            self.refresh()

    ###########
    # Working #
    ###########

    def toggle(self) -> None:
        if self.cancel:
            self.cancel.set()
            self.convert_button.setEnabled(False)
            return
        source, target, code = self.disc.path, Path(self.target.text()), self.region.currentData()
        overwrite = target.exists()
        if overwrite and QMessageBox.question(
                self, "Replace the File?", f"{target.name} already exists. Replace it?"
                ) != QMessageBox.StandardButton.Yes:
            return
        cancel = self.cancel = threading.Event()
        self.outcome, self.stage = None, "merge"
        self.names = (self.disc.region, self.region.currentText())
        self.refresh()

        def work() -> None:
            try:
                outcome = region.convert(source, code, target, self.progressed.emit, cancel,
                                         overwrite, self.online, self.merged)
            except Exception as error:  # shown to the user in refresh
                outcome = error
            self.finished_job.emit(outcome)
        threading.Thread(target=work).start()

    def on_progress(self, stage: str, value: float) -> None:
        if stage != self.stage:
            self.stage = stage
            self.refresh()
        self.progress.setValue(int(value * 1000))
        self.progress.setFormat(LABELS[stage] if stage == "redump"
                                else f"{LABELS[stage]}  {value:.0%}")

    def on_finished(self, outcome: region.Conversion | Exception) -> None:
        self.cancel, self.outcome = None, outcome
        done = isinstance(outcome, region.Conversion)
        self.progress.setValue(1000 if done else 0)
        self.progress.setFormat("Done" if done else "Cancelled" if isinstance(outcome, Cancelled)
                                else "Failed")
        self.refresh()
        if self.closing:
            self.close()

    ###########
    # Showing #
    ###########

    def refresh(self) -> None:
        busy, disc, outcome = self.cancel is not None, self.disc, self.outcome
        for widget in (self.source_button, self.close_button):
            widget.setEnabled(not busy)
        for widget in (self.region, self.target_button):
            widget.setEnabled(not busy and disc is not None)
        self.convert_button.setText("Cancel" if busy else "Convert")
        self.convert_button.setEnabled(busy or disc is not None)
        self.current.setText(f"{disc.region} ({disc.header.system_name})" if disc else "-")
        self.notice.setText(disc.notice if disc else "")
        self.notice.setVisible(disc is not None)

        texts = ["Copy the game with the new region", "Check that only the region changes",
                 "Look up the original in Redump"]
        states, message = ["todo"] * 3, ""
        if busy:
            states = progress_states(self.stage, failed=False)
        elif isinstance(outcome, region.Conversion):
            states = ["ok", "ok", "ok"]
            texts[0] = f"Saved as {outcome.iso.name}"
            original, copy = outcome.original_redump, outcome.copy_redump
            message = "The modified copy itself is not in Redump, which is expected."
            if original.status == "match":
                texts[2] = f"Original is in Redump: {original.name}"
            elif copy.status == "match":
                # The source was converted before, and this puts it back.
                texts[2] = f"This copy is an original Redump disc: {copy.name}"
                message = ""
            elif original.status == "no_match":
                states[2], texts[2] = "bad", "Original is not in Redump"
            else:
                states[2] = "warn"
                texts[2] = "Redump could not be checked. Try again when you are online."
                message = ""
        elif isinstance(outcome, Exception) and not isinstance(outcome, Cancelled):
            message = str(outcome)
            if disc:
                states = progress_states(self.stage, failed=True)
        if states[1] == "ok":
            texts[1] = "Only the region changed ({} to {})".format(*self.names)
        self.steps.set(states, texts)
        self.steps.setVisible(disc is not None)
        self.message.setText(message)
        self.message.setVisible(bool(message))
        self.fit()

    ###########
    # Closing #
    ###########

    def reject(self) -> None:  # Esc
        self.close()

    def closeEvent(self, event) -> None:
        if self.cancel:
            # Let the copy stop and delete its unfinished file first.
            self.closing = True
            self.cancel.set()
            self.convert_button.setEnabled(False)
            event.ignore()
        else:
            event.accept()
            self.done(0)
