"""The window with all the games in a folder."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QTableWidget,
                               QVBoxLayout, QWidget)

from . import export, library, themes
from .art import GameArt, downloads
from .dump import DumpError, gigabytes, plural
from .duplicates_dialog import DuplicatesDialog
from .facts import Facts, open_page
from .job_dialog import JobDialog, tool_allowed
from .merge import Cancelled, Result
from .online import RedumpResult
from .rename_dialog import RenameDialog
from .wall import Wall
from .widgets import Columns, Text, cell, fit_rows, fix_size, side_panel

COVER, DISC = (150, 210), (134, 134)


class LibraryDialog(JobDialog):
    scanned = Signal(object, list, str)  # folder, games, error text
    checked = Signal(int)
    renamed = Signal(object)  # the old and new path of each game

    WIDTH, HEIGHT = 1200, 780  # not from its text: the list scrolls

    def __init__(self, parent: QWidget | None, folder: str, online: bool,
                 view: str = "list", parallel: int = 4):
        super().__init__(parent, "Library",
                         "All the games in a folder and in those inside it. Check with Redump shows "
                         "whether the games you select are exact copies of the original discs. "
                         "Verify Files reads them again to find files that went bad on the drive "
                         "since then.", "Check with Redump")
        self.folder, self.online, self.view = folder, online, view
        self.games: list[library.Game] = []
        self.export_result: Result | None = None  # set when the user wants to export a game
        self.restore_game: library.Game | None = None  # the same for restoring its ISO
        self.export_games: list[Path] = []  # the same for the games with a check mark
        self.scanned.connect(self.on_scanned)
        self.checked.connect(self.on_checked)

        self.folder_button = QPushButton("Choose Folder…")
        self.folder_button.clicked.connect(lambda: self.choose_folder())
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(lambda: self.load())
        self.duplicates_button = QPushButton("Find Duplicates…")
        self.duplicates_button.setToolTip("Show the games that are in this folder more than once")
        self.duplicates_button.clicked.connect(lambda: self.open_duplicates())
        self.rename_button = QPushButton("Rename Files…")
        self.rename_button.setToolTip("Give the files the names that Redump has for them")
        self.rename_button.clicked.connect(lambda: self.open_rename())
        self.list_button, self.wall_button = QPushButton("List"), QPushButton("Covers")
        self.list_button.setObjectName("left")
        self.list_button.setToolTip("A list with the details of the selected game beside it")
        self.wall_button.setObjectName("right")
        self.wall_button.setToolTip("A wall with the covers of all the games")
        views = QHBoxLayout()
        views.setSpacing(0)
        for button, name in ((self.list_button, "list"), (self.wall_button, "covers")):
            button.setCheckable(True)
            button.clicked.connect(lambda _on, name=name: self.show_view(name))
            views.addWidget(button)
        self.covers_button = QPushButton("Get Missing Covers")
        self.covers_button.setToolTip("Download the covers of the games shown here from GameTDB")
        self.covers_button.clicked.connect(lambda: self.get_covers())
        self.stop_button = QPushButton("Stop Downloads")
        self.stop_button.clicked.connect(lambda: self.wall.stop())
        self.summary = QLabel()
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(self.folder_button)
        top.addWidget(self.refresh_button)
        top.addWidget(self.duplicates_button)
        top.addWidget(self.rename_button)
        top.addWidget(self.covers_button)
        top.addWidget(self.stop_button)
        self.select_all = QCheckBox("Select All")
        self.select_all.clicked.connect(self.check_all)
        top.addSpacing(8)
        top.addWidget(self.select_all)
        top.addStretch()
        title = QHBoxLayout()
        self.column.removeWidget(self.heading)
        title.addWidget(self.heading, 1)
        title.addWidget(self.summary)
        self.column.insertLayout(0, title)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name or ID")
        self.search.setClearButtonEnabled(True)
        self.system, self.region, self.status = QComboBox(), QComboBox(), QComboBox()
        for box, name, choices in (
                (self.system, "All Consoles", (("Wii", "wii"), ("GameCube", "gc"))),
                (self.region, "All Regions", ()),
                (self.status, "All Results", [(text, key) for key, (text, _)
                                              in library.STATUS.items()]
                 + [("Missing Discs", "missing")])):
            box.addItem(name, "")
            for text, value in choices:
                box.addItem(text, value)
            box.setAccessibleName(name)
            box.setMinimumHeight(self.search.sizeHint().height())
            box.currentIndexChanged.connect(lambda: self.apply_filter())
        self.search.textChanged.connect(lambda: self.apply_filter())
        filters = QHBoxLayout()
        filters.setSpacing(10)
        filters.addWidget(self.search, 1)
        for box in (self.system, self.region, self.status):
            filters.addWidget(box)
        filters.addLayout(views)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Game", "ID", "Region", "Format", "Size", "Redump"])
        self.table.verticalHeader().hide()
        fit_rows(self.table)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.columns = Columns(self.table)
        self.table.itemSelectionChanged.connect(self.show_game)
        self.table.itemChanged.connect(lambda: self.refresh())
        self.wall = Wall()
        self.wall.parallel = parallel
        self.wall.set_online(online)
        downloads.allowed.connect(self.on_allowed)
        self.wall.currentRowChanged.connect(self.on_wall_row)
        self.wall.changed.connect(self.on_cover)
        self.wall.counted.connect(self.show_downloads)

        self.art = GameArt(COVER, DISC)
        # The wall downloads the covers, so that both show the same.
        self.art.cover.clicked.disconnect()
        self.art.cover.clicked.connect(lambda: self.wall.download([self.current()], True))
        self.title, self.details, self.facts = Text(style="title"), Text(), Facts()
        self.page_button = QPushButton("Open on GameTDB")
        self.page_button.setToolTip("The page of this game, where you can also improve it")
        self.page_button.clicked.connect(
            lambda: open_page(self.current().header.game_id))
        self.show_button = QPushButton("Show in Folder")
        self.show_button.clicked.connect(lambda: self.show_in_folder())
        self.export_button = QPushButton("Export…")
        self.export_button.clicked.connect(lambda: self.export())
        self.restore_button = QPushButton("Restore ISO…")
        self.restore_button.setToolTip("Write the ISO of this compressed game")
        self.restore_button.clicked.connect(lambda: self.restore())
        self.verify_button = QPushButton("Verify Files")
        self.verify_button.setToolTip("Read the files again and compare them with the checksums "
                                      "from the last time")
        self.verify_button.clicked.connect(lambda: self.start(verify=True))
        self.bottom.insertWidget(self.bottom.count() - 1, self.verify_button)
        self.copies_button = QPushButton()
        self.copies_button.setToolTip("Write a WBFS or RVZ copy of each ISO with a check mark")
        self.copies_button.clicked.connect(lambda: self.export_chosen())
        self.bottom.insertWidget(self.bottom.count() - 1, self.copies_button)
        side = QVBoxLayout()
        side.setContentsMargins(0, 0, 4, 0)
        side.setSpacing(10)
        side.addWidget(self.art)
        for widget in (self.title, self.details, self.facts):
            side.addWidget(widget)
        side.addStretch()
        buttons = QGridLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.export_button, 0, 0)
        buttons.addWidget(self.restore_button, 0, 0)  # only one of these two is shown
        buttons.addWidget(self.show_button, 0, 1)
        buttons.addWidget(self.page_button, 1, 0, 1, 2)
        beside = QVBoxLayout()
        beside.setSpacing(10)
        self.panel = side_panel(side, 304)
        beside.addWidget(self.panel, 1)
        beside.addLayout(buttons)
        middle = QHBoxLayout()
        middle.setSpacing(16)
        middle.addWidget(self.table, 1)
        middle.addWidget(self.wall, 1)
        middle.addLayout(beside)
        self.column.addLayout(top)
        self.column.addLayout(filters)
        self.column.addLayout(middle, 1)
        self.column.addLayout(self.bottom)
        self.show_view(self.view)
        self.load()

    def busy(self) -> bool:
        return super().busy() or self.wall.downloading

    def stop(self) -> None:
        super().stop()
        self.wall.stop()

    def fit(self) -> None:
        fix_size(self, self.WIDTH, self.HEIGHT)

    #######################
    # The list and covers #
    #######################

    def show_view(self, view: str) -> None:
        """The list or the covers. The selected game is beside them."""
        self.view, covers = view, view == "covers"
        self.wall.setVisible(covers)
        self.table.setVisible(not covers)
        self.list_button.setChecked(not covers)
        self.wall_button.setChecked(covers)
        if covers:
            self.wall.load()
            self.wall.setFocus()
        self.refresh()

    def on_wall_row(self, row: int) -> None:
        if row >= 0:
            self.table.setCurrentCell(row, 0)

    def set_online(self, on: bool) -> None:
        self.online = on
        self.wall.set_online(on)
        self.show_game()

    def on_allowed(self) -> None:
        self.online = True
        self.refresh()

    def get_covers(self) -> None:
        self.wall.download(self.wall.missing(self.shown()))

    def on_cover(self, game_id: str) -> None:
        game = self.current()
        if game and game.header.game_id == game_id:
            self.show_cover()
        self.refresh()

    def show_cover(self) -> None:
        """Beside the list, the cover is in the same state as on the wall."""
        state = self.wall.states.get(self.current().header.game_id)
        if state == "loading":
            if self.art.cover.state != "loading":
                self.art.cover.load()
        elif state == "missing" and self.art.cover.state != "missing":
            self.art.cover.show_missing()
        elif self.art.cover.state != "ready":
            self.art.show_saved("cover")

    def show_downloads(self) -> None:
        wall = self.wall
        if self.cancel is None and wall.total:
            self.progress.setValue(int(1000 * wall.done / wall.total))
            if wall.downloading:
                text = f"Downloading covers  ·  {wall.done} of {wall.total}"
            elif wall.failed:
                text = f"{plural(wall.failed, 'cover')} could not be downloaded. Try again."
            else:
                text = "Done"
            self.progress.setFormat(text)
            self.changed.emit()
        self.refresh()

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose the Folder with Your Games",
                                                  self.folder)
        if folder:
            self.folder = folder
            self.load()

    def load(self) -> None:
        self.show_games([])
        if not self.folder:
            self.summary.setText("Choose the folder with your games.")
            return
        self.summary.setText("Looking for games…")
        folder = self.folder

        def work() -> None:
            try:
                self.scanned.emit(folder, library.scan(Path(folder)), "")
            except (DumpError, OSError) as error:
                self.scanned.emit(folder, [], str(error))
        threading.Thread(target=work, daemon=True).start()

    def on_scanned(self, folder: str, games: list[library.Game], error: str) -> None:
        if folder == self.folder:
            self.show_games(games)
            if not games:
                self.summary.setText(error or "There are no games in this folder.")

    def show_games(self, games: list[library.Game]) -> None:
        self.games = games
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(games))
        for row, game in enumerate(games):
            values = (game.title, game.header.game_id, game.header.region, game.kind,
                      gigabytes(game.size), "")
            for column, value in enumerate(values):
                self.table.setItem(row, column, cell(value))
            self.set_checked(row, False)
            self.show_status(row)
        self.table.blockSignals(False)
        chosen = self.region.currentData()
        self.region.blockSignals(True)
        while self.region.count() > 1:
            self.region.removeItem(1)
        for name in sorted({game.header.region for game in games}):
            self.region.addItem(name, name)
        self.region.setCurrentIndex(max(0, self.region.findData(chosen)))
        self.region.blockSignals(False)
        self.columns.fit()
        self.wall.show_games(games)
        if self.view == "covers":
            self.wall.load()
        self.apply_filter()

    def apply_filter(self) -> None:
        """Hide the games that do not match. A check mark stays only on a game that is shown."""
        wanted = library.Filter(self.search.text(), self.system.currentData(),
                                self.region.currentData(), self.status.currentData())
        self.table.blockSignals(True)
        for row, game in enumerate(self.games):
            hidden = not wanted.shows(game)
            self.table.setRowHidden(row, hidden)
            self.wall.setRowHidden(row, hidden)
            if hidden:
                self.set_checked(row, False)
        shown = self.shown()
        if self.table.currentRow() not in shown:
            self.table.clearSelection()
            self.table.setCurrentCell(shown[0] if shown else -1, 0)
        self.table.blockSignals(False)
        self.show_summary()
        self.show_game()

    def shown(self) -> list[int]:
        return [row for row in range(len(self.games)) if not self.table.isRowHidden(row)]

    def show_summary(self) -> None:
        if self.games:
            self.summary.setText(library.summary([self.games[row] for row in self.shown()],
                                                 len(self.games)))

    def show_status(self, row: int) -> None:
        text, state = self.games[row].status
        self.table.item(row, 5).setText(text)
        self.table.item(row, 5).setToolTip(text)
        self.table.item(row, 5).setForeground(themes.color(state))
        self.show_summary()
        if row == self.table.currentRow():
            self.show_details()

    def show_colors(self) -> None:
        """Another theme: the results have other colors."""
        for row in range(len(self.games)):
            self.show_status(row)

    def on_checked(self, row: int) -> None:
        """After a game was looked up. One that could not be checked keeps its mark."""
        self.show_status(row)
        self.columns.fit()
        if self.games[row].status[1] != "todo":
            self.set_checked(row, False)

    def set_checked(self, row: int, on: bool) -> None:
        self.table.item(row, 0).setCheckState(
            Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def check_all(self, on: bool) -> None:
        self.table.blockSignals(True)
        for row in self.shown():
            self.set_checked(row, on)
        self.table.blockSignals(False)
        self.refresh()

    ############
    # One game #
    ############

    def current(self) -> library.Game | None:
        row = self.table.currentRow()
        return self.games[row] if 0 <= row < len(self.games) else None

    def selected(self) -> list[int]:
        """The rows with a check mark."""
        return [row for row in range(len(self.games))
                if self.table.item(row, 0).checkState() == Qt.CheckState.Checked]

    def show_game(self) -> None:
        self.show_details()
        self.panel.verticalScrollBar().setValue(0)
        self.refresh()
        self.wall.blockSignals(True)
        self.wall.setCurrentRow(self.table.currentRow())
        self.wall.blockSignals(False)
        if game := self.current():
            self.art.show_game(game.header, self.online)
            self.show_cover()

    def show_details(self) -> None:
        game = self.current()
        for widget in (self.art, self.facts, self.show_button):
            widget.setVisible(game is not None)
        self.page_button.setVisible(game is not None and bool(game.header.game_id))
        self.export_button.setVisible(game is not None and game.kind == "ISO")
        self.restore_button.setVisible(game is not None and game.kind != "ISO")
        self.title.setText(game.title if game else "")
        notes = []
        if game and game.damaged:
            notes.append("The data is not the same as the last time it was read, so the file went "
                         "bad on the drive. Replace it with a good copy.")
        elif game and game.kind != "ISO" and game.record and game.record.status == "no_match":
            notes.append("Many programs leave out unused data when they compress files. The game "
                         "can be fine, but Redump cannot confirm it.")
        if game and game.missing:
            notes.append(f"{library.missing_text(game)}: it is not in this folder.")
        self.show_notes(notes)
        if not game:
            return
        header, record = game.header, game.record
        self.facts.show_game(header.game_id, [
            ("File", game.path.name), ("Console", header.system_name), ("Region", header.region),
            ("Size", gigabytes(game.size)),
            *([("Redump", record.name)] if record and record.name else [])],
            record.hashes if record else {}, self.online)

    def show_notes(self, notes: list[str]) -> None:
        self.details.setText("\n\n".join(notes))
        self.details.setVisible(bool(notes))

    def open_duplicates(self) -> None:
        dialog = DuplicatesDialog(self, self.games)
        dialog.exec()
        if dialog.removed:
            self.load()

    def open_rename(self) -> None:
        dialog = RenameDialog(self, self.games)
        dialog.renamed.connect(self.renamed)
        changed: list[dict] = []
        dialog.renamed.connect(changed.append)
        dialog.exec()
        if any(changed):
            self.load()

    def show_in_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.current().path.parent)))

    def export(self) -> None:
        """Only an ISO that was checked can be exported: its checksums prove the copy."""
        game = self.current()
        record = game.record
        self.export_result = Result(game.path, record.hashes, None,
                                    RedumpResult(record.status, record.name), (), game.stamp)
        self.close()

    def isos(self) -> list[Path]:
        return [self.games[row].path for row in self.selected() if self.games[row].kind == "ISO"]

    def export_chosen(self) -> None:
        self.export_games = self.isos()
        self.close()

    def restore(self) -> None:
        self.restore_game = self.current()
        self.close()

    ############
    # Checking #
    ############

    def refresh(self) -> None:
        super().refresh()
        busy, game, count = self.cancel is not None, self.current(), len(self.selected())
        for widget in (self.folder_button, self.refresh_button, self.table, self.select_all,
                       self.search, self.system, self.region, self.status, self.restore_button,
                       self.wall, self.duplicates_button, self.list_button,
                       self.wall_button, self.rename_button):
            widget.setEnabled(not busy)
        self.duplicates_button.setVisible(bool(self.games))
        self.rename_button.setVisible(bool(self.games))
        isos = len(self.isos())
        self.copies_button.setVisible(not busy and isos > 0)
        self.copies_button.setText(f"Export {plural(isos, 'Game')}…")
        shown = len(self.shown())
        covers = self.view == "covers"
        self.stop_button.setVisible(bool(self.wall.queue))
        self.covers_button.setVisible(covers and not self.wall.queue
                                      and bool(self.wall.missing(self.shown())))
        self.select_all.setVisible(shown > 0 and not covers)
        self.select_all.setChecked(0 < count == shown)
        self.verify_button.setVisible(not busy and shown > 0)
        self.verify_button.setText(f"Verify {count} {'File' if count == 1 else 'Files'}" if count
                                   else "Verify All Files" if shown == len(self.games)
                                   else "Verify Shown Files")
        self.start_button.setVisible(busy or count > 0)
        if not busy and count > 1:
            self.start_button.setText(f"Check {count} with Redump")
        possible = bool(game and game.kind == "ISO" and game.record and "md5" in
                        game.record.hashes and not game.damaged)
        self.export_button.setEnabled(possible and not busy)
        self.export_button.setToolTip("" if possible else "Only for an ISO that was checked.")

    def start(self, verify: bool = False) -> None:
        """Look up the games with a check mark, or read them again. Without marks, verify all."""
        rows, games = self.selected() or self.shown(), self.games
        job = library.verify if verify else library.check
        tool = any(games[row].kind != "ISO" if verify else games[row].needs_tool for row in rows)
        if tool and not tool_allowed(self, self.online):
            return

        def work(cancel: threading.Event) -> list[str]:
            if tool and not export.tool_ready():
                self.progressed.emit("download", 0)
                export.download_tool()
            failed = []
            for number, row in enumerate(rows, 1):
                self.prefix = f"{number} of {len(rows)}  ·  " if len(rows) > 1 else ""
                try:
                    job(games[row], self.progressed.emit, cancel, self.online)
                except DumpError as error:
                    failed.append(f"{games[row].title}: {error}")
                self.checked.emit(row)
                if cancel.is_set():
                    raise Cancelled
            return failed
        self.launch(work)

    def on_done(self, outcome: object) -> None:
        self.prefix = ""
        library.find_missing(self.games)  # the checksums say more than before
        errors = outcome if isinstance(outcome, list) else [str(outcome)]
        if errors and not isinstance(outcome, Cancelled):
            self.progress.setFormat("Failed")
            self.show_notes(errors)
            self.panel.verticalScrollBar().setValue(0)
        self.show_summary()
