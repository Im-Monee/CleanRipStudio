"""What the windows with one long job have in common."""

from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QProgressBar, QPushButton, QWidget

from . import export
from .merge import Cancelled
from .widgets import Dialog

LABELS = {"download": "Downloading nodtool", "decrypt": "Decrypting", "diagnose": "Examining",
          "verify": "Reading", "redump": "Checking Redump", "compare": "Comparing the dumps",
          "merge": "Writing", "restore": "Restoring", "covers": "Downloading covers",
          "details": "Downloading the details"}


##########################
# Permission for nodtool #
##########################

def tool_allowed(parent: QWidget, online: bool) -> bool:
    """True if nodtool is there, or the user agrees to download it."""
    if export.tool_ready():
        return True
    if not online:
        QMessageBox.warning(parent, "nodtool Is Missing",
                            "This needs nodtool, but internet access is off in Settings.")
        return False
    return QMessageBox.question(parent, "Download nodtool?", export.TOOL_QUESTION
                                ) == QMessageBox.StandardButton.Yes


##############
# The window #
##############

class JobDialog(Dialog):
    progressed = Signal(str, float)
    ended = Signal(object)  # what the work returned, or an exception

    def __init__(self, parent: QWidget | None, name: str, description: str, action: str):
        super().__init__(parent, name, description)
        self.action = action
        self.cancel: threading.Event | None = None
        self.closing = False
        self.prefix = ""
        self.progressed.connect(self.on_progress)
        self.ended.connect(self._on_ended)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFormat("")
        self.start_button = QPushButton(action)
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(lambda: self.toggle())
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(lambda: self.close())
        self.bottom = QHBoxLayout()
        self.bottom.setSpacing(10)
        self.bottom.addWidget(self.progress, 1)
        self.bottom.addWidget(self.close_button)
        self.bottom.addWidget(self.start_button)

    #############################
    # For each window to define #
    #############################

    def start(self) -> None:
        """Ask what is needed, then call launch()."""
        raise NotImplementedError

    def on_done(self, outcome: object) -> None:
        """Show what the work returned, or its exception."""
        raise NotImplementedError

    ###########
    # Working #
    ###########

    def refresh(self) -> None:
        busy = self.cancel is not None
        self.close_button.setEnabled(not busy)
        self.start_button.setText("Cancel" if busy else self.action)
        self.start_button.setEnabled(True)

    def toggle(self) -> None:
        if self.cancel:
            self.cancel.set()
            self.start_button.setEnabled(False)
        else:
            self.start()

    def launch(self, work: Callable[[threading.Event], object]) -> None:
        cancel = self.cancel = threading.Event()
        self.refresh()

        def run() -> None:
            try:
                outcome = work(cancel)
            except Exception as error:  # shown to the user in on_done
                outcome = error
            self.ended.emit(outcome)
        threading.Thread(target=run).start()

    def on_progress(self, stage: str, value: float) -> None:
        self.progress.setValue(int(value * 1000))
        label = self.prefix + LABELS[stage]
        self.progress.setFormat(label if stage in ("download", "redump", "details")
                                else f"{label}  {value:.0%}")

    def _on_ended(self, outcome: object) -> None:
        self.cancel = None
        failed = isinstance(outcome, Exception)
        self.progress.setValue(0 if failed else 1000)
        self.progress.setFormat("Canceled" if isinstance(outcome, Cancelled)
                                else "Failed" if failed else "Done")
        self.refresh()
        self.on_done(outcome)
        if self.closing:
            self.close()

    ###########
    # Closing #
    ###########

    def reject(self) -> None:  # Esc
        self.close()

    def closeEvent(self, event) -> None:
        if self.cancel:
            # Let the job stop and delete its unfinished file first.
            self.closing = True
            self.cancel.set()
            self.start_button.setEnabled(False)
            event.ignore()
        else:
            event.accept()
            self.done(0)
