"""The window that imports a whole SD card: merge, verify and export in one go."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QLabel, QMessageBox, QPushButton, QWidget)

from . import export
from .batch import plan_import
from .dump import DumpError, scan
from .job_dialog import tool_allowed
from .widgets import Dialog, PathField, Text


class ImportDialog(Dialog):
    """After it is accepted, jobs holds the games to import."""

    enter = True

    def __init__(self, parent: QWidget | None, settings: dict, card: str):
        super().__init__(parent, "Import SD Card",
                         "Merges, verifies, and saves every game on the card. Games that are "
                         "already in the folder are skipped. Nothing on the card changes unless "
                         "you agree to delete the parts at the end.")
        self.settings, self.jobs = settings, []
        self.source = PathField(card, "Connect the SD card or choose its folder")
        self.target = PathField(settings["library"], "Choose where to keep your games")
        self.format = QComboBox()
        self.format.addItem("ISO", "iso")
        for kind, text in export.FORMATS.items():
            self.format.addItem(text, kind)
        self.format.setCurrentIndex(self.format.findData(settings["import_format"]))
        self.format.currentIndexChanged.connect(lambda: self.refresh())
        self.keep = QCheckBox("Keep the ISO too")
        self.keep.setChecked(settings["keep_iso"])
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        for row, (text, field) in enumerate((("SD Card", self.source),
                                             ("Save In", self.target))):
            button = QPushButton("Browse…")
            button.clicked.connect(lambda _=False, f=field, t=text: self.choose(f, t))
            grid.addWidget(QLabel(text), row, 0)
            grid.addWidget(field, row, 1)
            grid.addWidget(button, row, 2)
        grid.addWidget(QLabel("Format"), 2, 0)
        grid.addWidget(self.format, 2, 1)
        self.note = Text(style="muted")  # about the format
        grid.addWidget(self.note, 3, 1)
        grid.addWidget(self.keep, 4, 1)
        self.keep_note = Text("Without it, the ISO is deleted once its copy is verified.", "muted")
        grid.addWidget(self.keep_note, 5, 1)
        self.message = Text()
        self.message.hide()
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        self.import_button = QPushButton("Import")
        self.import_button.setObjectName("primary")
        self.import_button.setDefault(True)
        self.import_button.clicked.connect(lambda: self.start())
        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addStretch()
        bottom.addWidget(close)
        bottom.addWidget(self.import_button)
        self.column.addLayout(grid)
        self.column.addWidget(self.message)
        self.column.addLayout(bottom)
        self.refresh()

    ############
    # Choosing #
    ############

    def refresh(self) -> None:
        kind = self.format.currentData()
        self.note.setText(export.NOTES[kind])
        for widget in (self.keep, self.keep_note):
            widget.setVisible(kind != "iso")
        self.import_button.setEnabled(bool(self.source.text() and self.target.text()))
        self.fit()

    def choose(self, field: PathField, text: str) -> None:
        if folder := QFileDialog.getExistingDirectory(self, text, field.text()):
            field.setText(folder)
            self.refresh()

    ############
    # Planning #
    ############

    def start(self) -> None:
        kind, folder = self.format.currentData(), Path(self.target.text())
        try:
            dumps = scan(Path(self.source.text()))
            if not dumps:
                raise DumpError("There are no CleanRip dumps on this card.")
            jobs = plan_import(dumps, folder, kind, self.keep.isChecked())
        except (DumpError, OSError) as error:
            QMessageBox.warning(self, "Cannot Import", str(error))
            return
        waiting = [job for job in jobs if job.outcome is None]
        if not waiting:
            self.message.setText("There is nothing to import:\n" + "\n".join(
                f"{job.dump.title}: {job.outcome}" for job in jobs))
            self.message.show()
            self.fit()
            return
        if any(job.kind for job in waiting) and not tool_allowed(self, self.settings["online"]):
            return
        self.settings.update(library=str(folder), import_format=kind,
                             keep_iso=self.keep.isChecked())
        self.jobs = jobs
        self.accept()
