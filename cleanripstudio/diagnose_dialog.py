"""The window that finds where a dump is damaged."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QWidget

from . import export
from .diagnose import Diagnosis, describe, diagnose
from .dump import Dump, gigabytes
from .job_dialog import JobDialog, tool_allowed
from .merge import Cancelled, OutputError, check_folder
from .widgets import Text


class DiagnoseDialog(JobDialog):
    def __init__(self, parent: QWidget | None, dump: Dump, online: bool):
        super().__init__(parent, "Find the Damage",
                         "Wii discs carry checksums for almost all of their data. This reads the "
                         "whole dump and shows which places fail, and in which file. It needs "
                         f"{gigabytes(dump.size)} of free space for a while. Your files are "
                         "only read.", "Start")
        self.dump, self.online = dump, online
        self.title, self.text = Text(dump.title, "title"), Text()
        self.column.addWidget(self.title)
        self.column.addWidget(self.text)
        self.column.addLayout(self.bottom)
        self.text.hide()

    ###########
    # Showing #
    ###########

    def show_text(self, title: str, text: str) -> None:
        self.title.setText(title)
        self.text.setText(text)
        self.text.show()
        self.fit()

    ###########
    # Working #
    ###########

    def start(self) -> None:
        folder = self.dump.folder
        while True:
            try:
                check_folder(folder, self.dump.size)
                break
            except OutputError as error:
                self.show_text("Choose a Folder for the Temporary File", str(error))
                chosen = QFileDialog.getExistingDirectory(self, "Folder for the Temporary File",
                                                          str(Path.home()))
                if not chosen:
                    return
                folder = Path(chosen)
        if not tool_allowed(self, self.online):
            return

        def work(cancel) -> Diagnosis:
            if not export.tool_ready():
                self.progressed.emit("download", 0)
                export.download_tool()
            return diagnose(self.dump, folder, self.progressed.emit, cancel)
        self.launch(work)

    def on_done(self, outcome: object) -> None:
        if isinstance(outcome, Diagnosis):
            title, lines, advice = describe(outcome)
            self.show_text(title, "\n".join(lines) + ("\n\n" if lines else "") + advice)
        elif not isinstance(outcome, Cancelled):
            self.show_text("The Dump Could Not Be Examined", str(outcome))
