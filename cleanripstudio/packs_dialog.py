"""The window that downloads every cover and disc of GameTDB for one console."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from . import packs
from .job_dialog import JobDialog
from .merge import Cancelled
from .widgets import Text


class PacksDialog(JobDialog):
    def __init__(self, parent: QWidget | None, system: str):
        name = packs.CONSOLES[system]
        super().__init__(parent, f"All {name} Covers and Discs",
                         f"Downloads the {name} covers and discs that GameTDB offers in its packs. "
                         "Pictures that are already here are kept. You can stop at any time and go "
                         "on later. The packs have the front of each cover. For the whole cover "
                         "of a game, click the small arrow on it.", "Download")
        self.system = system
        self.plan: packs.Plan | None = None
        self.text = Text()
        self.column.addWidget(self.text)
        self.column.addLayout(self.bottom)
        self.look()

    def refresh(self) -> None:
        super().refresh()
        if self.cancel is None:
            self.start_button.setText("Download" if self.plan else "Try Again")
            self.start_button.setEnabled(self.plan is None or bool(self.plan.pictures))

    def show_text(self, text: str) -> None:
        self.text.setText(text)
        self.fit()

    def look(self) -> None:
        self.plan = None
        self.show_text("Looking at what is missing here…")
        self.launch(lambda cancel: packs.look(self.system, self.progressed.emit, cancel))

    def start(self) -> None:
        if (plan := self.plan) is None:
            self.look()
        else:
            self.launch(lambda cancel: packs.download(plan, self.progressed.emit, cancel))

    def on_done(self, outcome: object) -> None:
        if isinstance(outcome, packs.Plan):
            self.plan = outcome
            self.progress.setValue(0)
            self.progress.setFormat("")
            self.show_text(outcome.describe())
        elif isinstance(outcome, int):
            self.show_text(packs.result(outcome, self.plan))
            self.plan = None if outcome < len(self.plan.pictures) else packs.Plan(self.system, [])
        else:
            self.show_text("Stopped. The pictures that arrived stay here."
                           if isinstance(outcome, Cancelled) else str(outcome))
            self.plan = None  # what is missing now is another number
        self.refresh()
