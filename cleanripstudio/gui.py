"""The window."""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QColor, QDesktopServices, QFont, QFontDatabase, QIcon,
                           QKeySequence, QPalette)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox,
                               QDialogButtonBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QProgressBar, QPushButton, QStackedWidget, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import __version__, card, config, diagnose, records
from .art import GameArt, LogoView, downloads
from .background import Background
from .batch import AlreadyThere, Job, copy_status, plan, run_all, status, summary
from .diagnose_dialog import DiagnoseDialog
from .dump import (Dump, DumpError, file_size, from_iso, from_parts, gigabytes, part_number,
                   plural, scan)
from .export_dialog import ExportDialog
from .home import ROW, SMALL_COVER, Badge, SmallCovers, StartButton, icon
from .import_dialog import ImportDialog
from .job_dialog import JobDialog, tool_allowed
from .library import Game, open_game
from .library_dialog import LibraryDialog
from .merge import (Cancelled, HashMismatch, OutputError, Result, deletable_parts, delete_parts,
                    is_in_place)
from .packs_dialog import PacksDialog
from .online import (GUIDE_PAGE, HOME_PAGE, ISSUES_PAGE, RELEASE_PAGE, SEARCH_URL, delete_art,
                     newer_version, saved_art)
from .region_dialog import RegionDialog
from .repair_dialog import RepairDialog
from .restore_dialog import RestoreDialog
from .steps import STAGES, STATES, Steps, progress_states
from .widgets import (Columns, Dialog, Text, breakable, cell, fit_rows, side_panel,
                      smallest_size)

########
# Look #
########

COVER, DISC = (190, 266), (170, 170)
LOGO_WIDTH = 380
IMAGES = Path(__file__).parent / "images"
THEMES = {
    "light": dict(window="#f4f5f7", base="#ffffff", text="#1d2129", muted="#69707d",
                  border="#d5d9e0", button="#ffffff", accent="#1976c9"),
    "dark": dict(window="#1e2126", base="#272b32", text="#e8eaed", muted="#9aa1ad",
                 border="#3b414b", button="#30353e", accent="#3d9be9"),
}


def apply_theme(app: QApplication, choice: str) -> dict[str, str]:
    """Use these colors in every window, and return them."""
    if choice not in THEMES:
        dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
        choice = "dark" if dark else "light"
    c = THEMES[choice]
    palette = QPalette()
    roles = QPalette.ColorRole
    for role, key in ((roles.Window, "window"), (roles.Base, "base"), (roles.Text, "text"),
                      (roles.WindowText, "text"), (roles.Button, "button"),
                      (roles.ButtonText, "text"), (roles.AlternateBase, "window"),
                      (roles.Highlight, "accent"), (roles.PlaceholderText, "muted"),
                      (roles.ToolTipBase, "base"), (roles.ToolTipText, "text")):
        palette.setColor(role, QColor(c[key]))
    palette.setColor(roles.HighlightedText, QColor("#ffffff"))
    for role in (roles.Text, roles.WindowText, roles.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(c["muted"]))
    app.setPalette(palette)
    check = (IMAGES / "check.svg").as_posix()
    accent = QColor(c["accent"])
    chosen = f"rgba({accent.red()}, {accent.green()}, {accent.blue()}, 40)"
    app.setStyleSheet(f"""
        QPushButton {{ background: {c['button']}; border: 1px solid {c['border']};
            border-radius: 6px; padding: 7px 14px; }}
        QPushButton:hover, QPushButton:focus {{ border-color: {c['accent']}; }}
        QPushButton#primary {{ background: {c['accent']}; color: white; font-weight: 600;
            border-color: {c['accent']}; }}
        QPushButton:disabled, QPushButton#primary:disabled {{ background: {c['window']}; color: {c['muted']};
            border-color: {c['border']}; }}
        QPushButton#left {{ border-top-right-radius: 0; border-bottom-right-radius: 0; }}
        QPushButton#right {{ border-top-left-radius: 0; border-bottom-left-radius: 0; }}
        QPushButton#left:checked, QPushButton#right:checked {{ background: {c['accent']};
            border-color: {c['accent']}; color: white; }}
        QMenuBar {{ background: {c['window']}; border-bottom: 1px solid {c['border']};
            padding: 3px 12px; }}
        QMenuBar::item {{ background: transparent; border-radius: 4px; padding: 5px 10px; }}
        QMenuBar::item:selected {{ background: {c['border']}; }}
        QMenuBar QPushButton {{ padding: 3px 12px; }}
        QMenu {{ background: {c['base']}; border: 1px solid {c['border']}; padding: 5px; }}
        QMenu::item {{ border-radius: 4px; padding: 6px 28px 6px 14px; }}
        QMenu::item:selected {{ background: {c['accent']}; color: white; }}
        QMenu::item:disabled {{ background: transparent; color: {c['muted']}; }}
        QMenu::separator {{ background: {c['border']}; height: 1px; margin: 5px 8px; }}
        QLineEdit {{ background: {c['base']}; border: 1px solid {c['border']};
            border-radius: 6px; padding: 6px 8px; }}
        QCheckBox::indicator, QTableWidget::indicator {{ background: {c['base']}; border: 1px solid {c['muted']};
            border-radius: 3px; width: 14px; height: 14px; }}
        QCheckBox::indicator:checked, QTableWidget::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']};
            image: url("{check}"); }}
        QCheckBox::indicator:focus {{ border: 2px solid {c['accent']}; width: 12px;
            height: 12px; }}
        QCheckBox::indicator:checked:focus {{ border-color: {c['text']}; }}
        QTableWidget {{ border: 1px solid {c['border']}; border-radius: 6px; }}
        QWidget#divider {{ background: {c['border']}; }}
        QTableWidget::item {{ padding: 4px 8px; }}
        QTableWidget#games {{ outline: 0; selection-background-color: transparent; }}
        QTableWidget#games::item:selected {{ background: {chosen}; color: {c['text']}; }}
        QPushButton#tool {{ background: transparent; border-color: transparent; padding: 7px 12px; }}
        QPushButton#tool:hover:enabled {{ background: {c['button']}; border-color: {c['border']}; }}
        QPushButton#tool:focus {{ border-color: {c['accent']}; }}
        QPushButton#start, QPushButton#found {{ background: {c['base']}; border-radius: 10px; }}
        QPushButton#found {{ border: 2px solid {c['accent']}; }}
        QHeaderView::section {{ background: {c['window']}; color: {c['muted']}; border: none;
            border-bottom: 1px solid {c['border']}; padding: 7px 8px; }}
        QProgressBar {{ background: {c['base']}; border: 1px solid {c['border']};
            border-radius: 6px; text-align: center; min-height: 20px; }}
        QProgressBar::chunk {{ background: {c['accent']}; border-radius: 5px; }}
        QListWidget, QTreeWidget {{ border: 1px solid {c['border']}; border-radius: 6px; }}
        QTreeWidget {{ outline: 0; }}
        QTreeWidget::item {{ padding: 5px 4px; }}
        QTreeWidget::item:selected {{ background: {c['accent']}; color: white; }}
        QTreeWidget::indicator {{ background: {c['base']}; border: 1px solid {c['muted']};
            border-radius: 3px; width: 14px; height: 14px; }}
        QTreeWidget::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']};
            image: url("{check}"); }}
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 4px;
            min-height: 30px; margin: 1px; }}
        QScrollBar::handle:vertical:hover {{ background: {c['muted']}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
        QLabel#title {{ font-size: 17px; font-weight: 600; }}
        QLabel#muted {{ color: {c['muted']}; }}
        QLabel#maker {{ background: {c['accent']}; color: white; font-weight: 600;
            border-radius: 12px; padding: 5px 16px; }}
        QFrame#card {{ background: {c['base']}; border: 1px solid {c['border']};
            border-radius: 8px; }}
    """)
    if app.font().family() == "Inter":
        # A new style sheet brings back the Windows font for lists, menus and messages.
        app.setFont(app.font())
    return c


#########################################################
# Signals                                               #
# Threads never touch widgets. They send these instead. #
#########################################################

class Signals(QObject):
    scanned = Signal(object, object)  # dumps, error text
    progress = Signal(str, float)
    started = Signal(object)  # Job
    finished = Signal(object)  # Job
    all_done = Signal(list)  # every Job
    new_version = Signal(str)
    cards = Signal(list)  # folders of connected SD cards


#################
# Small windows #
#################

class SummaryDialog(Dialog):
    """What happened to each game of a queue."""

    def __init__(self, parent: QWidget, jobs: list[Job]):
        super().__init__(parent, "Summary", "Shows what happened to each game. To learn "
                         "more about one of "
                         "them, close this window and select it in the list.")
        self.heading.setText(summary(jobs))
        table = QTableWidget(len(jobs), 2)
        table.setHorizontalHeaderLabels(["Game", "Result"])
        table.verticalHeader().hide()
        table.setShowGrid(False)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft)
        for column in (0, 1):
            table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        for row, job in enumerate(jobs):
            text, state = status(job.outcome)
            if state == "bad":
                # The rest is beside the list, when the game is selected.
                text = str(job.outcome).split(". ")[0].rstrip(".") + "."
            copy, copy_state = copy_status(job)
            if copy:
                text, state = f"{text}. {copy}", state if copy_state == "ok" else copy_state
            table.setItem(row, 0, QTableWidgetItem(breakable(job.dump.title)))
            item = QTableWidgetItem(breakable(text))
            item.setForeground(QColor(STATES[state][0]))
            table.setItem(row, 1, item)
        fit_rows(table)
        table.setMinimumHeight(min(380, 60 + 52 * len(jobs)))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self.column.addWidget(table)
        self.column.addWidget(buttons)


class SettingsDialog(Dialog):
    def __init__(self, parent: Window, settings: dict):
        super().__init__(parent, "Settings", "How the program looks and what it may do by "
                         "itself. Every change is saved at once.")
        self.main, self.settings = parent, settings

        def reset() -> None:
            self.change("delete_parts", "ask")
            self.reset_button.setEnabled(False)
        self.reset_button = QPushButton("Reset Saved Choices")
        self.reset_button.setEnabled(settings["delete_parts"] != "ask")
        self.reset_button.clicked.connect(lambda: reset())
        self.pictures_button = QPushButton("Delete Covers and Discs")
        self.pictures_button.clicked.connect(lambda: self.delete_pictures())
        self.pictures_note = Text(style="muted")
        self.count_pictures()
        every = QWidget()
        both = QHBoxLayout(every)
        both.setContentsMargins(0, 0, 0, 0)
        both.setSpacing(10)
        self.pack_buttons = []
        for name, system in (("All for Wii…", "wii"), ("All for GameCube…", "gc")):
            button = QPushButton(name)
            button.setEnabled(settings["online"])
            button.clicked.connect(lambda _=False, system=system: self.get_all(system))
            both.addWidget(button)
            self.pack_buttons.append(button)
        self.theme = QComboBox()
        for label, value in (("Same as System", "system"), ("Light", "light"), ("Dark", "dark")):
            self.theme.addItem(label, value)
        self.theme.setCurrentIndex(max(0, self.theme.findData(settings["theme"])))
        self.online = QCheckBox("Allow internet access")
        self.online.setChecked(settings["online"])
        self.parallel = QComboBox()
        choices = [(f"{n} at a Time", n) for n in (2, 4, 8, 16)]
        for label, value in (("One at a Time", 1), *choices, ("All at Once", 0)):
            self.parallel.addItem(label, value)
        self.parallel.setCurrentIndex(max(0, self.parallel.findData(settings["parallel_covers"])))
        self.keep = QCheckBox("Keep the Redump results")
        self.keep.setChecked(settings["keep_results"])
        self.results_size = QLabel()
        self.results_size.setObjectName("muted")
        self.results_note = Text(style="muted")
        self.count_results()
        results = QWidget()
        beside = QHBoxLayout(results)
        beside.setContentsMargins(0, 0, 0, 0)
        beside.setSpacing(12)
        beside.addWidget(self.keep)
        beside.addWidget(self.results_size)
        self.theme.currentIndexChanged.connect(lambda: self.change_theme())
        self.online.toggled.connect(self.change_online)
        self.parallel.currentIndexChanged.connect(
            lambda: self.change("parallel_covers", self.parallel.currentData()))
        self.keep.toggled.connect(self.change_keep)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        for row, (name, widget, note) in enumerate((
                ("Theme", self.theme, "The colors of every window."),
                ("Internet", self.online, "For the covers, the Redump list, nodtool, and the "
                 "notice of new versions. Without it, the program uses what it saved before."),
                ("Covers", self.parallel, "How many covers the library downloads together. If many "
                 "are asked for at once, GameTDB may refuse some; they can be tried again."),
                ("Results", results, self.results_note),
                ("Questions", self.reset_button, "Ask again before the parts of a finished game "
                 "are deleted or kept."),
                ("Pictures", self.pictures_button, self.pictures_note),
                ("", every, "Download every cover and disc that GameTDB has for a console. The "
                 "size is shown before the download starts."))):
            grid.addWidget(QLabel(name), row * 3, 0)
            grid.addWidget(widget, row * 3, 1, Qt.AlignmentFlag.AlignLeft)
            grid.addWidget(Text(note, "muted") if isinstance(note, str) else note, row * 3 + 1, 1)
            grid.setRowMinimumHeight(row * 3 + 2, 10)
        self.column.addLayout(grid)
        self.column.addWidget(buttons)

    def change(self, name: str, value: object) -> None:
        self.settings[name] = value
        self.main.save_settings()

    def change_online(self, on: bool) -> None:
        self.change("online", on)
        for button in self.pack_buttons:
            button.setEnabled(on)

    def get_all(self, system: str) -> None:
        self.main.open_window(PacksDialog, lambda: PacksDialog(self.main, system))
        self.count_pictures()
        self.fit()

    def change_theme(self) -> None:
        self.change("theme", self.theme.currentData())
        self.main.use_theme()
        self.fit()

    def change_keep(self, on: bool) -> None:
        records.keep_results(on)
        self.change("keep_results", on)
        self.count_results()
        self.fit()

    def count_results(self) -> None:
        """The same file has the checksums, which are always kept."""
        self.results_size.setText(f"{file_size(records.size())} on this computer")
        self.results_note.setText(
            "The results stay when the program closes." if self.keep.isChecked() else
            "The results are deleted when the program closes. Only the checksums stay, because "
            "Verify Files needs them.")

    def count_pictures(self) -> None:
        sizes = [path.stat().st_size for path in saved_art()]
        self.pictures_button.setEnabled(bool(sizes))
        self.pictures_note.setText(
            f"{plural(len(sizes), 'picture')} from GameTDB, {file_size(sum(sizes))}. You can "
            "download them again." if sizes else "No covers or discs from GameTDB are saved.")

    def delete_pictures(self) -> None:
        delete_art()  # at once, like the choices above
        self.count_pictures()
        self.fit()


class AboutDialog(Dialog):
    """Who made the program, how, and with whose help."""

    WIDTH = 560

    def __init__(self, parent: QWidget):
        super().__init__(parent, "About CleanRip Studio",
                         "From the disc to a verified collection.")
        self.heading.setText(f"CleanRip Studio {__version__}")
        maker = QLabel("Made by Mone")
        maker.setObjectName("maker")
        logo = LogoView(str(IMAGES / "logo.png"), 300)
        for place, widget in enumerate((logo, self.heading, self.description, maker)):
            self.column.removeWidget(widget)
            self.column.insertWidget(place, widget, 0, Qt.AlignmentFlag.AlignHCenter)
        for text in (self.heading, self.description):
            text.setWordWrap(False)
        card = QFrame()
        card.setObjectName("card")
        grid = QGridLayout(card)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        for row, (name, text) in enumerate((
                ("Development", "The code was written with the help of AI (Claude by Anthropic), "
                 "based on the ideas and decisions of Mone."),
                ("Thanks to", "emu_kidid for CleanRip, Redump for the list of discs, GameTDB for "
                 "the covers and discs, and Luke Street for nodtool."),
                ("License", "Free software under the GNU GPL, version 3 or later."),
                ("Unofficial", "Not made or endorsed by the author of CleanRip, and not "
                 "affiliated with Nintendo."))):
            grid.addWidget(Text(name, "muted"), row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(Text(text), row, 1)
        self.column.addWidget(card)
        row = QHBoxLayout()
        for text, page in (("Project Page", HOME_PAGE), ("User Guide", GUIDE_PAGE)):
            link = QPushButton(text)
            link.setAutoDefault(False)
            link.clicked.connect(lambda _=False, page=page: Window.open_page(page))
            row.addWidget(link)
        row.addStretch()
        close = QPushButton("Close")
        close.setObjectName("primary")
        close.setDefault(True)
        close.clicked.connect(lambda: self.close())
        row.addWidget(close)
        self.column.addLayout(row)


###############
# Main window #
###############

class Window(QMainWindow):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.settings = config.load()
        self.dumps: list[Dump] = []
        self.from_library: set[tuple] = set()  # the keys of the games that the library added
        self.results: dict[tuple, Result | Exception] = {}
        self.stages: dict[tuple, str] = {}  # the last stage each merge reached
        self.not_deleted: dict[tuple, list[str]] = {}
        self.running: Job | None = None
        self.jobs: list[Job] = []  # the queue of the last start
        self.cancel: threading.Event | None = None
        self.scanning = False
        self.closing = False
        self.signals = Signals()
        self.signals.scanned.connect(self.on_scanned)
        self.signals.progress.connect(self.on_progress)
        self.signals.started.connect(self.on_started)
        self.signals.finished.connect(self.on_finished)
        self.signals.all_done.connect(self.on_all_done)
        self.signals.new_version.connect(self.on_new_version)
        self.signals.cards.connect(self.on_cards)
        self.cards: list[Path] = []  # connected SD cards with dumps
        self.looking = False  # for SD cards
        self.setWindowTitle("CleanRip Studio")
        smallest_size(self, 1180, 780)
        self.message = ""  # how the last start ended, until another game is selected
        self.build()
        self.setFocus()  # no button looks chosen at the start
        self.use_theme()
        app.styleHints().colorSchemeChanged.connect(lambda: self.use_theme())
        self.show_dump()
        self.card_timer = QTimer(self)
        self.card_timer.setInterval(3000)
        self.card_timer.timeout.connect(self.look_for_cards)
        self.card_timer.start()
        self.look_for_cards()
        if self.settings["online"]:
            threading.Thread(target=lambda: self.signals.new_version.emit(newer_version()),
                             daemon=True).start()

    #######################
    # Building the window #
    #######################

    def build_menus(self) -> None:
        """The menu bar. self.start_actions holds what must wait while a job runs."""
        def add(menu: QMenu, text: str, action, tip: str, keys: str = "") -> QAction:
            menu.setToolTipsVisible(True)
            entry = menu.addAction(text)
            entry.setToolTip(tip)
            entry.triggered.connect(lambda: action())
            if keys:
                entry.setShortcut(QKeySequence(keys))
            return entry

        file = self.menuBar().addMenu("&File")
        self.start_actions = [
            add(file, "&Import SD Card…", self.open_import,
                "Merge, verify, and save every game on the card at once", "Ctrl+I"),
            add(file, "&Open CleanRip Folder…", self.open_folder,
                "Show the dumps in a folder and choose which ones to merge", "Ctrl+O"),
            add(file, "Select &Parts…", self.open_parts,
                "Choose the .part files of one game yourself"),
            add(file, "&Check ISOs…", self.open_isos,
                "Look up finished ISOs in Redump without changing them")]
        file.addSeparator()
        self.start_actions.append(add(file, "&Settings…", self.open_settings,
                "Theme, internet access, and saved choices", "Ctrl+,"))
        file.addSeparator()
        add(file, "E&xit", self.close,
                "Close the program", "Ctrl+Q")

        tools = self.menuBar().addMenu("&Tools")
        self.start_actions.append(add(tools, "&Library…", self.open_library,
                "All the games in a folder, with cover, details, duplicates, and Redump result", "Ctrl+L"))
        tools.addSeparator()
        self.export_action = add(tools, "&Export…", self.open_export,
                "Write a WBFS or RVZ copy of the selected game after it was checked", "Ctrl+E")
        self.start_actions.append(add(tools, "Restore I&SO…", self.open_restore,
                "Turn an RVZ, WBFS, WIA, or CISO file back into an ISO"))
        tools.addSeparator()
        self.damage_action = add(tools, "Find the &Damage…", self.open_diagnose,
                "Show where the selected Wii dump is damaged")
        self.start_actions.append(add(tools, "Re&pair Dump…", self.open_repair,
                "Make one good ISO from two or more damaged dumps of the same disc"))
        tools.addSeparator()
        self.start_actions.append(add(tools, "Convert &Region…", self.open_region,
                "Write a copy of an ISO with a different region lock"))

        help_menu = self.menuBar().addMenu("&Help")
        add(help_menu, "&User Guide", lambda: self.open_page(GUIDE_PAGE),
                "Open the guide on GitHub", "F1")
        add(help_menu, "&Report a Problem", lambda: self.open_page(ISSUES_PAGE),
                "Open the list of problems on GitHub")
        help_menu.addSeparator()
        add(help_menu, "&About CleanRip Studio", self.open_about,
                "Version, credits, and license")

    def build(self) -> None:
        def button(text: str, action, primary: bool = False) -> QPushButton:
            widget = QPushButton(text)
            widget.clicked.connect(lambda: action())
            if primary:
                widget.setObjectName("primary")
            return widget

        self.build_menus()
        # Beside the menus, only when there is something to say.
        self.card_button = button("SD Card Found", self.open_import, primary=True)
        self.version_button = button("", lambda: self.open_page(RELEASE_PAGE), primary=True)
        self.corner = QWidget()  # PySide deletes it without this reference
        notices = QHBoxLayout(self.corner)
        notices.setContentsMargins(0, 4, 18, 0)
        notices.setSpacing(8)
        for widget in (self.card_button, self.version_button):
            notices.addWidget(widget)
            widget.hide()
        self.menuBar().setCornerWidget(self.corner)

        self.table = QTableWidget(0, 5)
        self.table.setObjectName("games")
        self.table.setHorizontalHeaderLabels(["Game", "ID", "Region", "Size", "Status"])
        self.table.verticalHeader().hide()
        fit_rows(self.table)
        self.table.verticalHeader().setMinimumSectionSize(ROW)
        self.table.setIconSize(SMALL_COVER)
        self.table.setItemDelegateForColumn(4, Badge(self.table))
        self.covers = SmallCovers(self)
        self.covers.drawn.connect(lambda: self.show_covers())
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.columns = Columns(self.table)
        self.table.itemSelectionChanged.connect(self.on_selected)
        self.table.itemChanged.connect(lambda: self.update_buttons())
        self.select_all = QCheckBox("Select All")
        self.select_all.clicked.connect(self.check_all)

        self.logo = LogoView(str(IMAGES / "logo.png"), LOGO_WIDTH)
        self.art = GameArt(COVER, DISC)
        # Covers can arrive one after another, so the list waits a little for more of them.
        self.covers_timer = QTimer(self)
        self.covers_timer.setSingleShot(True)
        self.covers_timer.setInterval(300)
        self.covers_timer.timeout.connect(self.load_covers)
        downloads.finished.connect(self.covers_timer.start)
        self.title, self.details = Text(style="title"), Text(style="muted")
        self.notes = Text()
        self.steps = Steps()
        self.redump_button = button("Open on Redump", self.open_redump)
        self.redump_button.setToolTip("The page of this disc on redump.info")
        self.folder_button = button("Show ISO Folder", self.open_output)
        self.folder_button.setToolTip("Open the folder with the ISO")
        self.export_button = button("Export…", self.open_export)
        self.export_button.setToolTip("Write a smaller copy: WBFS or RVZ")
        self.restore_button = button("Restore ISO…", self.restore_current)
        self.restore_button.setToolTip("Write the ISO of this compressed game")
        self.damage_button = button("Find the Damage…", self.open_diagnose)
        self.damage_button.setToolTip("Show where this dump is damaged")
        self.repair_button = button("Repair Dump…", self.open_repair)
        self.repair_button.setToolTip("Combine this dump with another one of the same disc")

        def divider() -> QWidget:
            line = QWidget()
            line.setObjectName("divider")
            line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            line.setFixedHeight(1)
            return line

        # The first page, shown until a dump is open.
        self.import_button = StartButton("Import SD Card", "Merge, verify, and save every game "
                                         "on the card at once.", self.open_import)
        self.open_button = StartButton("Open Folder", "Open a CleanRip folder and choose the "
                                       "games yourself.", self.open_folder)
        self.library_button = StartButton("Library", "See the games you already have, with "
                                          "covers and results.", self.open_library)
        self.start_title = QLabel("Choose Where to Begin")
        self.start_title.setObjectName("title")
        first = QHBoxLayout()
        first.setSpacing(16)
        first.addStretch()
        for widget in (self.import_button, self.open_button, self.library_button):
            first.addWidget(widget)
        first.addStretch()
        start = QWidget()
        page = QVBoxLayout(start)
        page.setSpacing(18)
        page.addStretch(2)
        page.addWidget(self.logo, 0, Qt.AlignmentFlag.AlignHCenter)
        page.addWidget(self.start_title, 0, Qt.AlignmentFlag.AlignHCenter)
        page.addLayout(first)
        page.addStretch(3)

        # The bar with the most used actions and the search.
        self.tools: list[tuple[QPushButton, str]] = []
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        for name, text, action, tip in (
                ("card", "Import SD Card", self.open_import,
                 "Merge, verify, and save every game on the card at once"),
                ("folder", "Open Folder", self.open_folder,
                 "Show the dumps in a folder and choose which ones to merge"),
                ("library", "Library", self.open_library, "All the games in a folder"),
                ("check", "Check ISOs", self.open_isos,
                 "Look up finished ISOs in Redump without changing them"),
                ("repair", "Repair Dump", self.open_repair,
                 "Make one good ISO from two or more damaged dumps of the same disc")):
            tool = button(f" {text}", action)  # some space after the icon
            tool.setObjectName("tool")
            tool.setIconSize(QSize(18, 18))
            tool.setToolTip(tip)
            self.tools.append((tool, name))
            bar.addWidget(tool)
        bar.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name or ID")
        self.search.setAccessibleName("Search by name or ID")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(110)  # narrower on a small screen
        self.search.setMaximumWidth(250)
        self.search_icon = self.search.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(lambda: self.filter())
        bar.addWidget(self.search, 100)
        self.bar = QWidget()
        above = QVBoxLayout(self.bar)
        above.setContentsMargins(0, 0, 0, 0)
        above.setSpacing(14)
        above.addLayout(bar)
        above.addWidget(divider())

        # The list, and the selected game beside it.
        self.count = QLabel()
        self.count.setObjectName("muted")
        over = QHBoxLayout()
        over.addWidget(self.select_all)
        over.addStretch()
        over.addWidget(self.count)
        games = QVBoxLayout()
        games.setSpacing(8)
        games.addLayout(over)
        games.addWidget(self.table, 1)
        side = QVBoxLayout()
        side.setContentsMargins(0, 0, 8, 0)
        side.setSpacing(11)
        side.addWidget(self.art, 0, Qt.AlignmentFlag.AlignHCenter)
        for widget in (self.title, self.details, divider(), self.steps, self.notes):
            side.addWidget(widget)
        side.addStretch()
        self.actions = QWidget()
        rows = QVBoxLayout(self.actions)
        rows.setContentsMargins(0, 0, 8, 0)
        rows.setSpacing(8)
        rows.addWidget(divider())
        rows.addSpacing(3)
        self.links = (self.export_button, self.restore_button, self.folder_button,
                      self.redump_button)
        for widgets in (self.links, (self.damage_button, self.repair_button)):
            row = QHBoxLayout()
            row.setSpacing(8)
            for widget in widgets:
                row.addWidget(widget)
            row.addStretch()
            rows.addLayout(row)
        self.panel = QFrame()
        self.panel.setObjectName("card")
        column = QVBoxLayout(self.panel)
        column.setContentsMargins(20, 18, 12, 18)
        column.setSpacing(11)
        column.addWidget(side_panel(side, 404), 1)
        column.addWidget(self.actions)
        body = QWidget()
        middle = QHBoxLayout(body)
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(16)
        middle.addLayout(games, 1)
        middle.addWidget(self.panel)
        self.pages = QStackedWidget()
        self.pages.addWidget(start)
        self.pages.addWidget(body)

        # The progress is only there while something runs.
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setFormat("")
        self.idle = QLabel()
        self.idle.setObjectName("muted")
        self.merge_button = button("Merge and Verify", self.toggle_merge, primary=True)
        self.merge_button.setMinimumSize(190, 38)
        self.foot = QWidget()
        below = QVBoxLayout(self.foot)
        below.setContentsMargins(0, 0, 0, 0)
        below.setSpacing(14)
        below.addWidget(divider())
        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        bottom.addWidget(self.progress, 1)
        bottom.addWidget(self.idle, 1)
        bottom.addWidget(self.merge_button)
        below.addLayout(bottom)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 14, 18, 16)
        layout.setSpacing(14)
        self.background = Background()
        self.background.opened.connect(self.reopen)
        self.background.ended.connect(self.on_background_ended)
        layout.addWidget(self.background)
        layout.addWidget(self.bar)
        layout.addWidget(self.pages, 1)
        layout.addWidget(self.foot)
        self.setCentralWidget(root)

    def use_theme(self) -> None:
        """The colors of the settings. The icons are drawn again with them."""
        colors = apply_theme(self.app, self.settings["theme"])
        for tool, name in self.tools:
            tool.setIcon(icon(name, colors["accent"]))
        for widget, name in ((self.import_button, "card"), (self.open_button, "folder"),
                             (self.library_button, "library")):
            widget.picture.setPixmap(icon(name, colors["accent"], 34).pixmap(34, 34))
        self.search_icon.setIcon(icon("search", colors["muted"]))

    #################
    # Opening dumps #
    #################

    def open_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Choose the CleanRip Folder or the SD Card", self.settings["last_folder"])
        if folder:
            self.load_folder(folder)

    def load_folder(self, folder: str) -> None:
        self.settings["last_folder"] = folder
        self.save_settings()
        self.scanning = True
        self.progress.setFormat("Looking for dumps…")
        self.update_buttons()

        def work() -> None:
            try:
                self.signals.scanned.emit(scan(Path(folder)), "")
            except (DumpError, OSError) as error:
                self.signals.scanned.emit([], str(error))
        threading.Thread(target=work, daemon=True).start()

    def on_scanned(self, dumps: list[Dump], error: str) -> None:
        self.scanning = False
        self.progress.setFormat("")
        if error or not dumps:
            self.update_buttons()
            QMessageBox.warning(self, "No Dumps Found",
                                error or "There are no CleanRip dumps in this folder.")
            return
        self.set_dumps(dumps)

    def open_parts(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Every Part of One Game", self.settings["last_folder"],
            "CleanRip Parts (*.iso);;All Files (*)")
        if not files:
            return
        # File dialogs do not keep the click order, so the part number decides.
        paths = sorted(map(Path, files), key=lambda p: (
            part_number(p) is None, part_number(p) or 0, p.name))
        order = "\n".join(f"{n}. {p.name}" for n, p in enumerate(paths, 1))
        if len(paths) > 1 and QMessageBox.question(
                self, "Check the Order", f"The parts will be joined in this order:\n\n{order}"
                "\n\nIs this correct?") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.set_dumps([from_parts(paths)])
        except (DumpError, OSError) as error:
            QMessageBox.warning(self, "Cannot Open the Parts", str(error))

    def open_isos(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select the ISOs to Check", self.settings["last_folder"],
            "Disc Images (*.iso);;All Files (*)")
        if not files:
            return
        try:
            self.set_dumps([from_iso(Path(name)) for name in files])
        except DumpError as error:
            QMessageBox.warning(self, "Cannot Open the ISO", str(error))

    def show_library(self, games: list[Game]) -> None:
        """Show the games of the library after the dumps that are open."""
        if self.cancel:  # the list must stay as it is while its games are merged
            self.show_results(games)
            return
        selected = self.current()
        dumps = [dump for dump in self.dumps if self.key(dump) not in self.from_library]
        if not games and len(dumps) == len(self.dumps):
            return
        there, added = {self.key(dump) for dump in dumps}, set()
        for game in games:
            dump = game.as_dump()
            key = self.key(dump)
            if key in there:
                continue
            dumps.append(dump)
            added.add(key)
            self.stages[key] = "verify"  # the step that failed, if the file is damaged
            self.results.pop(key, None)
            if game.outcome:
                self.results[key] = game.outcome
        self.set_dumps(dumps)
        self.from_library = added
        for row, dump in enumerate(dumps):
            if selected and self.key(dump) == self.key(selected):
                self.table.selectRow(row)

    def show_results(self, games: list[Game]) -> None:
        """New results for games of the library that are in the list."""
        rows = {self.key(dump): row for row, dump in enumerate(self.dumps)}
        for game in games:
            key = self.key(game.as_dump())
            if key in rows and key in self.from_library and game.outcome:
                self.stages[key] = "verify"
                self.results[key] = game.outcome
                self.update_status(rows[key])
        self.show_dump()

    def set_dumps(self, dumps: list[Dump]) -> None:
        self.dumps, self.from_library = dumps, set()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.table.blockSignals(True)
        self.table.clearSelection()
        self.table.setRowCount(len(dumps))
        for row, dump in enumerate(dumps):
            self.table.setRowHidden(row, False)
            values = (dump.title, dump.header.game_id, dump.header.region,
                      gigabytes(dump.size), "")
            for column, value in enumerate(values):
                self.table.setItem(row, column, cell(value))
            self.update_status(row, fit=False)
        self.table.blockSignals(False)
        self.show_covers()
        self.load_covers()
        self.columns.fit()
        self.table.selectRow(0)
        self.show_dump()

    def load_covers(self) -> None:
        """Read the saved covers that are not in the list yet."""
        self.covers.load([dump.header for dump in self.dumps])

    def show_covers(self) -> None:
        self.table.blockSignals(True)
        for row, dump in enumerate(self.dumps):
            self.table.item(row, 0).setIcon(self.covers.icon(dump.header.game_id))
        self.table.blockSignals(False)
        self.table.viewport().update()

    def refresh_pictures(self) -> None:
        """Pictures may be new or deleted."""
        self.art.refresh()
        self.covers.forget_deleted([dump.header for dump in self.dumps])
        self.show_covers()
        self.load_covers()

    def filter(self) -> None:
        """Show only the games with these words in the name or ID."""
        words = self.search.text().casefold().split()
        for row, dump in enumerate(self.dumps):
            names = f"{dump.title} {dump.header.game_id}".casefold()
            self.table.setRowHidden(row, not all(word in names for word in words))
        rows = self.visible_rows()
        if rows and self.table.currentRow() not in rows:
            self.table.selectRow(rows[0])
        elif not rows:
            self.table.setCurrentCell(-1, -1)
        self.show_dump()

    def visible_rows(self) -> list[int]:
        """The rows that the search did not hide."""
        return [row for row in range(len(self.dumps)) if not self.table.isRowHidden(row)]

    ####################
    # Showing one dump #
    ####################

    def current(self) -> Dump | None:
        row = self.table.currentRow()
        return self.dumps[row] if 0 <= row < len(self.dumps) else None

    @staticmethod
    def key(dump: Dump) -> tuple:
        return tuple(dump.parts)

    def can_start(self, dump: Dump) -> bool:
        return not dump.parts_deleted and not dump.problems()[0]

    def checked(self) -> list[Dump]:
        return [dump for row, dump in enumerate(self.dumps)
                if self.table.item(row, 0).checkState() == Qt.CheckState.Checked]

    def check_all(self, on: bool) -> None:
        self.table.blockSignals(True)
        for row in self.visible_rows():
            if self.can_start(self.dumps[row]):
                self.set_checked(row, on)
        self.table.blockSignals(False)
        self.update_buttons()

    def set_checked(self, row: int, on: bool) -> None:
        self.table.item(row, 0).setCheckState(
            Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def update_status(self, row: int, fit: bool = True) -> None:
        dump = self.dumps[row]
        outcome = self.results.get(self.key(dump))
        text, state = status(outcome)
        if self.running and dump is self.running.dump:
            text, state = "Checking" if dump.check_only else "Merging", "todo"
        elif outcome is None:
            text, state = ("Error", "bad") if dump.problems()[0] else ("Ready", "todo")
        item = self.table.item(row, 4)
        item.setText(text)
        item.setToolTip(text)
        item.setForeground(QColor(STATES[state][0]))
        if fit:
            self.columns.fit()
        game = self.table.item(row, 0)
        if len(self.dumps) > 1 and self.can_start(dump):
            if game.data(Qt.ItemDataRole.CheckStateRole) is None:
                self.set_checked(row, False)
        else:
            game.setData(Qt.ItemDataRole.CheckStateRole, None)  # no box

    def on_selected(self) -> None:
        self.message = ""
        self.progress.setValue(0)
        self.progress.setFormat("")
        self.show_dump()

    def show_dump(self) -> None:
        dump = self.current()
        self.update_buttons()
        for widget in (self.art, self.steps):
            widget.setVisible(dump is not None)
        self.show_notices()
        self.logo.setVisible(not self.logo.picture.isNull())
        if dump is None:
            self.title.setText("No Games Found")
            self.details.setText("No game in the list has this name or ID.")
            self.notes.clear()
            return
        header, info = dump.header, dump.info
        files = [f"Finished {dump.kind}"] if dump.check_only else [
            "Parts deleted" if dump.parts_deleted else plural(len(dump.parts), "part"),
            "BCA" if dump.bca else "no BCA", "dumpinfo" if info else "no dumpinfo"]
        self.title.setText(dump.title)
        self.details.setText(f"{header.game_id}  ·  {header.system_name}  ·  {header.region}\n"
                             + ", ".join(files))
        self.show_steps(dump)
        self.art.show_game(header, self.settings["online"])

    def show_steps(self, dump: Dump) -> None:
        errors, warnings = dump.problems()
        key = self.key(dump)
        result = self.results.get(key)
        stage = self.stages.get(key, "merge")
        done = isinstance(result, Result)
        failed = isinstance(result, Exception) and not isinstance(
            result, (Cancelled, AlreadyThere))
        if isinstance(result, AlreadyThere):
            warnings = [str(result), *warnings]
        hashes = dump.info.hashes if dump.info else {}
        names = ", ".join({"crc32": "CRC32", "md5": "MD5", "sha1": "SHA-1"}[k] for k in hashes)

        states = ["bad" if errors else "todo", "todo", "todo"]
        if (self.running and dump is self.running.dump) or failed:
            states = progress_states(stage, failed)
        elif done:
            found = {"match": "ok", "no_match": "bad", "unavailable": "warn"}
            states = ["ok", "ok", found[result.redump.status]]
        if states[1] == "ok" and not hashes and not dump.check_only:
            states[1] = "warn"

        whole = is_in_place(dump, dump.folder)
        texts = [f"Use the {dump.kind} as it is" if whole else "Merge the parts",
                 f"Compare with dumpinfo ({names or 'no checksums'})", "Look it up in Redump"]
        if done:
            texts[0] = (f"{result.iso.name} is already whole" if result.iso in dump.parts
                        else f"Merged into {result.iso.name}")
        elif states[0] == "ok":
            texts[0] = f"The {dump.kind} is already whole" if whole else "Parts merged"
        if dump.check_only:
            texts[1] = "Checksums calculated" if states[1] == "ok" else "Calculate the checksums"
        elif states[1] == "ok":
            texts[1] = f"Identical to dumpinfo ({names})"
        elif states[1] == "warn":
            texts[1] = "No dumpinfo checksums to compare with"
        elif isinstance(result, HashMismatch):
            texts[1] = f"Different from dumpinfo ({names})"
        if done and result.redump.status == "match":
            texts[2] = f"Redump: {result.redump.name} ({result.redump.source})"
        elif done and result.redump.status == "no_match":
            texts[2] = f"Not found in Redump ({result.redump.source})"
        elif done:
            texts[2] = "Redump could not be checked. Try again when you are online."
        self.steps.set(states, texts)

        # Matching checksums settle any doubt about the size.
        notes = [] if done and result.dumpinfo_match else errors + warnings
        if failed:
            notes.insert(0, str(result))
        for job in self.jobs:
            if job.dump is dump and copy_status(job)[0]:
                notes.append(copy_status(job)[0])
        if dump.parts_deleted:
            notes.append("The .part files were deleted. The ISO is now the only copy.")
        if key in self.not_deleted:
            notes.append("Could not delete:\n" + "\n".join(self.not_deleted[key]))
        self.notes.setText("\n\n".join(notes))
        # Not useful for a region copy or a modified ISO, but this cannot tell them apart.
        # A compressed game often has less data than the disc.
        damaged = dump.kind == "ISO" and isinstance(result, HashMismatch) or (
            done and dump.kind == "ISO" and not result.dumpinfo_match and result.redump.status == "no_match")
        self.damage_button.setVisible(damaged and not diagnose.why_not(dump))
        self.repair_button.setVisible(damaged)
        self.redump_button.setVisible(done)
        self.folder_button.setVisible(done)
        self.export_button.setVisible(done and dump.kind == "ISO" and result.iso.is_file())
        self.restore_button.setVisible(dump.kind != "ISO")
        self.actions.setVisible(done or damaged or dump.kind != "ISO")

    ###########
    # Merging #
    ###########

    def targets(self) -> list[Dump]:
        """The games with a check mark, or else the one that is selected."""
        dump = self.current()
        return self.checked() or ([dump] if dump and self.can_start(dump) else [])

    def update_buttons(self) -> None:
        busy = self.cancel is not None
        dump, targets = self.current(), self.targets()
        for widget in (*self.start_actions, *(tool for tool, _ in self.tools), self.card_button,
                       self.import_button, self.open_button, self.library_button, self.table,
                       self.select_all, self.search):
            widget.setEnabled(not busy and not self.scanning)
        possible = [row for row in self.visible_rows() if self.can_start(self.dumps[row])]
        self.select_all.setVisible(len(self.dumps) > 1 and bool(possible))
        self.select_all.setChecked(bool(possible) and all(
            self.table.item(row, 0).checkState() == Qt.CheckState.Checked for row in possible))
        checking = bool(targets) and all(dump.check_only for dump in targets)
        text = "Check with Redump" if checking else "Merge and Verify"
        if len(targets) > 1:
            isos = all(dump.kind == "ISO" for dump in targets)
            text = (f"Check {len(targets)} {'ISOs' if isos else 'Games'}" if checking
                    else f"Merge and Verify {len(targets)} Games")
        self.merge_button.setText("Cancel" if busy else text)
        self.merge_button.setEnabled(busy or bool(targets and not self.scanning))
        result = self.results.get(self.key(dump)) if dump else None
        self.export_action.setEnabled(not busy and isinstance(result, Result)
                                      and dump.kind == "ISO")
        self.restore_button.setEnabled(not busy)
        self.damage_action.setEnabled(not busy and dump is not None
                                      and not diagnose.why_not(dump))
        if dump is None:
            self.actions.hide()
        self.show_texts()

    def show_texts(self) -> None:
        """The page, the line above the list, and the one beside the main button."""
        busy, checked = self.cancel is not None or self.scanning, self.checked()
        if self.dumps and self.pages.currentIndex() == 0:
            self.pages.setCurrentIndex(1)
            self.table.setFocus()
        self.bar.setVisible(bool(self.dumps))
        self.foot.setVisible(bool(self.dumps) or busy)
        self.progress.setVisible(busy)
        self.idle.setVisible(not busy)
        rows = self.visible_rows()
        good = sum(isinstance(result, Result) and result.redump.status == "match"
                   for result in (self.results.get(self.key(self.dumps[row])) for row in rows))
        number = plural(len(self.dumps), "game")
        if len(rows) < len(self.dumps):
            number = f"{len(rows)} of {number}"
        self.count.setText(f"{number}  ·  {gigabytes(sum(self.dumps[row].size for row in rows))}"
                           f"  ·  {good} in Redump")
        if self.message:
            self.idle.setText(self.message)
        elif checked:
            self.idle.setText(f"{plural(len(checked), 'game')} selected  ·  "
                              f"{gigabytes(sum(dump.size for dump in checked))}")
        else:
            self.idle.setText("Check the games you want, or start with the selected one."
                              if len(self.dumps) > 1 else "")

    def toggle_merge(self) -> None:
        if self.cancel:
            self.cancel.set()
            self.merge_button.setEnabled(False)
            return
        if any(dump.kind != "ISO" for dump in self.targets()) and not tool_allowed(
                self, self.settings["online"]):
            return
        try:
            jobs = plan(self.targets(), self.ask_folder)
        except Cancelled:
            return
        replaced = [job for job in jobs if job.replaces]
        if replaced:
            names = "\n".join(job.target.name for job in replaced)
            question = (f"{names} already exists. Replace it?" if len(replaced) == 1
                        else f"These files already exist. Replace them?\n\n{names}")
            if QMessageBox.question(self, "Replace the ISO?", question
                                    ) != QMessageBox.StandardButton.Yes:
                return
            for job in replaced:
                job.overwrite = True
        self.start(jobs)

    def start(self, jobs: list[Job]) -> None:
        for job in jobs:
            for saved in (self.results, self.not_deleted, self.stages):
                saved.pop(self.key(job.dump), None)
            if job.outcome is not None:
                self.results[self.key(job.dump)] = job.outcome
            self.update_status(self.dumps.index(job.dump))
        self.jobs = jobs
        cancel = self.cancel = threading.Event()
        self.show_dump()
        online = self.settings["online"]
        last = [("", -1)]

        def progress(stage: str, value: float) -> None:
            step = (stage, int(value * 1000))
            if step != last[0]:
                last[0] = step
                self.signals.progress.emit(stage, value)

        def work() -> None:
            run_all(jobs, progress, cancel, online, self.signals.started.emit,
                    self.signals.finished.emit)
            self.signals.all_done.emit(jobs)
        threading.Thread(target=work).start()

    def ask_folder(self, dump: Dump, folder: Path, error: OutputError) -> Path:
        """Another folder for an ISO that cannot be saved in this one."""
        box = QMessageBox(QMessageBox.Icon.Warning, "Choose Another Folder",
                          breakable(f"{dump.title}.iso cannot be saved here:\n{folder}\n\n{error}"),
                          parent=self)
        choose = box.addButton("Choose Folder…", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(choose)
        box.exec()
        if box.clickedButton() is not choose:
            raise Cancelled
        chosen = QFileDialog.getExistingDirectory(self, "Save the ISO In", str(Path.home()))
        if not chosen:
            raise Cancelled
        return Path(chosen)

    def offer_to_delete(self, jobs: list[Job]) -> None:
        """After perfect merges, delete the parts if the user wants that."""
        done = [(job.dump, job.outcome) for job in jobs if isinstance(job.outcome, Result)]
        ready = [(dump, result) for dump, result in done if deletable_parts(dump, result)]
        choice = self.settings["delete_parts"]
        if not ready or choice == "keep":
            return
        if choice == "ask":
            size = sum(dump.size for dump, _ in ready)
            if len(ready) == 1:
                dump, result = ready[0]
                names = "\n".join(p.name for p in dump.parts)
                text = (f"{result.iso.name} is complete: it matches dumpinfo and Redump.\n\n"
                        f"Delete these files and free {gigabytes(size)}?\n\n{names}\n\n")
            else:
                names = "\n".join(f"{dump.title}: {plural(len(dump.parts), 'file')}"
                                  for dump, _ in ready)
                text = (f"{len(ready)} ISOs are complete: they match dumpinfo and Redump.\n\n"
                        f"Delete the .part files of these games and free {gigabytes(size)}?\n\n"
                        f"{names}\n\n")
            box = QMessageBox(QMessageBox.Icon.Question, "Delete the Parts?",
                              text + "They cannot be recovered.", parent=self)
            box.setTextFormat(Qt.TextFormat.PlainText)
            delete = box.addButton("Delete Parts", QMessageBox.ButtonRole.DestructiveRole)
            keep = box.addButton("Keep Parts", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(keep)
            box.setEscapeButton(keep)
            remember = QCheckBox("Remember my choice")
            box.setCheckBox(remember)
            box.exec()
            choice = "delete" if box.clickedButton() is delete else "keep"
            if remember.isChecked():
                self.settings["delete_parts"] = choice
                self.save_settings()
        if choice == "delete":
            for dump, result in ready:
                try:
                    failed = delete_parts(dump, result)
                except DumpError as error:
                    failed = [str(error)]
                if failed:
                    self.not_deleted[self.key(dump)] = failed
                self.update_status(self.dumps.index(dump))

    def on_started(self, job: Job) -> None:
        self.running = job
        self.stages[self.key(job.dump)] = "merge"
        row = self.dumps.index(job.dump)
        self.update_status(row)
        self.table.selectRow(row)
        self.show_dump()

    def on_progress(self, stage: str, value: float) -> None:
        dump = self.running.dump
        if stage in STAGES and self.stages[self.key(dump)] != stage:
            self.stages[self.key(dump)] = stage
            self.show_steps(dump)
        label = {"merge": "Merging", "verify": "Verifying", "redump": "Checking Redump",
                 "export": "Exporting", "recheck": "Verifying the copy"}[stage]
        if stage != "redump":
            label += f"  {value:.0%}"
        if len(self.jobs) > 1:
            label = f"{self.jobs.index(self.running) + 1} of {len(self.jobs)}  ·  {label}"
        self.progress.setValue(int(value * 1000))
        self.progress.setFormat(label)

    def on_finished(self, job: Job) -> None:
        self.running = None
        self.results[self.key(job.dump)] = job.outcome
        row = self.dumps.index(job.dump)
        self.update_status(row)
        if isinstance(job.outcome, Result) and self.table.item(row, 0).checkState(
                ) == Qt.CheckState.Checked:
            self.set_checked(row, False)
        self.show_dump()

    def on_all_done(self, jobs: list[Job]) -> None:
        cancelled, self.cancel = self.cancel.is_set(), None
        if self.closing:
            self.close()
            return
        good = all(status(job.outcome)[1] != "bad" and copy_status(job)[1] in ("", "ok")
                   for job in jobs) and not cancelled
        self.progress.setValue(0)
        self.progress.setFormat("")
        self.message = ("Done" if good else "Canceled" if cancelled
                        else summary(jobs) if len(jobs) > 1 else "Failed")
        self.show_dump()
        if len(jobs) > 1 or jobs[0].kind:
            SummaryDialog(self, jobs).exec()
        self.offer_to_delete(jobs)
        self.show_dump()

    ###########
    # Notices #
    ###########

    def show_notices(self) -> None:
        """The buttons beside the menus. The menu bar does not follow their size by itself."""
        self.card_button.setVisible(bool(self.cards) and bool(self.dumps))
        self.version_button.setVisible(bool(self.version_button.text()))
        self.corner.adjustSize()
        self.menuBar().setCornerWidget(self.corner)
        self.corner.show()

    def on_new_version(self, version: str) -> None:
        if version:
            self.version_button.setText(f"Get Version {version}")
            self.show_notices()

    ###############
    # The SD card #
    ###############

    def look_for_cards(self) -> None:
        # A drive that is waking up can take seconds to answer.
        if self.looking or self.cancel:
            return
        self.looking = True
        threading.Thread(target=lambda: self.signals.cards.emit(card.find()),
                         daemon=True).start()

    def on_cards(self, cards: list[Path]) -> None:
        self.looking = False
        if cards == self.cards:
            return
        self.cards = cards
        self.show_notices()
        for widget in (self.card_button, self.import_button):
            widget.setToolTip(f"Found: {cards[0]}" if cards else "")
        self.import_button.setObjectName("found" if cards else "start")
        self.import_button.style().unpolish(self.import_button)
        self.import_button.style().polish(self.import_button)

    def open_import(self) -> None:
        found = str(self.cards[0]) if self.cards else ""
        dialog = ImportDialog(self, self.settings, found)
        if dialog.exec():
            self.save_settings()
            self.jobs = []
            self.set_dumps([job.dump for job in dialog.jobs])
            self.start(dialog.jobs)

    ###########################
    # Other windows and links #
    ###########################

    def open_window(self, kind: type[JobDialog], make: Callable[[], JobDialog]) -> None:
        """Only one window of each kind works at a time. If one does, it comes back."""
        old = self.background.find(kind)
        if old is not None and old.busy():
            self.reopen(old)
        else:
            make().exec()

    def reopen(self, dialog: JobDialog) -> None:
        """Show the window of a job that went on in the background."""
        if isinstance(dialog, LibraryDialog):
            self.open_library()
            return
        self.background.remove(dialog)
        dialog.setParent(self, dialog.windowFlags())  # the window it was opened from may be gone
        dialog.refresh()
        dialog.exec()
        self.refresh_pictures()

    def on_background_ended(self) -> None:
        self.refresh_pictures()
        if self.closing:
            self.close()

    def open_library(self) -> None:
        dialog = self.background.find(LibraryDialog)
        if dialog is None:
            dialog = LibraryDialog(self, self.settings["library"], self.settings["online"],
                                   self.settings["library_view"],
                                   self.settings["parallel_covers"])
            dialog.listed.connect(self.show_library)
            dialog.checked.connect(lambda row: self.show_results([dialog.games[row]]))
        self.background.remove(dialog)
        dialog.online = dialog.wall.online = self.settings["online"]
        dialog.wall.parallel = self.settings["parallel_covers"]
        dialog.export_result = dialog.restore_game = None
        dialog.exec()
        if dialog.games:
            self.show_library(dialog.games)  # with the new results
        if (dialog.folder, dialog.view) != (self.settings["library"],
                                            self.settings["library_view"]):
            self.settings.update(library=dialog.folder, library_view=dialog.view)
            self.save_settings()
        self.refresh_pictures()
        self.show_dump()
        if result := dialog.export_result:
            self.open_window(ExportDialog, lambda: ExportDialog(self, result,
                                                                self.settings["online"]))
        if dialog.restore_game:
            self.open_restore(dialog.restore_game)

    def open_restore(self, game: Game | None = None) -> None:
        self.open_window(RestoreDialog, lambda: RestoreDialog(
            self, self.settings["library"], self.settings["online"], game))

    def restore_current(self) -> None:
        try:
            self.open_restore(open_game(self.current().parts[0]))
        except DumpError as error:
            QMessageBox.warning(self, "Cannot Restore the ISO", str(error))

    def open_repair(self) -> None:
        """Starts with the selected dump and the others of the same disc in the list."""
        dump = self.current()
        if dump and dump.kind != "ISO":
            dump = None
        same = [d for d in self.dumps if dump and d is not dump and not d.parts_deleted
                and d.kind == "ISO"
                and (d.header.game_id, d.header.disc_number)
                == (dump.header.game_id, dump.header.disc_number)]
        first = [dump] if dump and not dump.parts_deleted else []
        self.open_window(RepairDialog, lambda: RepairDialog(
            self, first + same, self.settings["last_folder"], self.settings["online"]))

    def open_diagnose(self) -> None:
        self.open_window(DiagnoseDialog, lambda: DiagnoseDialog(
            self, self.current(), self.settings["online"]))

    def save_settings(self) -> None:
        try:
            config.save(self.settings)
        except OSError:
            pass  # the settings still apply until the window closes

    def open_region(self) -> None:
        dump = self.current()
        result = self.results.get(self.key(dump)) if dump else None
        merged = result if (isinstance(result, Result) and dump.kind == "ISO"
                            and result.iso.is_file()) else None
        self.open_window(RegionDialog, lambda: RegionDialog(
            self, self.settings["last_folder"], self.settings["online"], merged))

    def open_export(self) -> None:
        result = self.results.get(self.key(self.current()))
        if not isinstance(result, Result):
            return
        if not result.iso.is_file():
            QMessageBox.warning(self, "Cannot Export", f"{result.iso.name} no longer exists.")
            return
        self.open_window(ExportDialog, lambda: ExportDialog(self, result,
                                                            self.settings["online"]))

    def open_settings(self) -> None:
        SettingsDialog(self, self.settings).exec()
        self.refresh_pictures()
        self.show_dump()

    @staticmethod
    def open_page(address: str) -> None:
        QDesktopServices.openUrl(QUrl(address))

    def open_about(self) -> None:
        AboutDialog(self).exec()

    def open_redump(self) -> None:
        result = self.results.get(self.key(self.current()))
        if isinstance(result, Result):
            QDesktopServices.openUrl(QUrl(SEARCH_URL.format(sha1=result.hashes["sha1"])))

    def open_output(self) -> None:
        result = self.results.get(self.key(self.current()))
        if isinstance(result, Result):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(result.iso.parent)))

    ###########
    # Closing #
    ###########

    def closeEvent(self, event) -> None:
        working = self.background.running()
        if (self.cancel or working) and not self.closing:
            if not self.may_stop(working):
                event.ignore()
                return
            self.closing = True
        for dialog in working:
            dialog.stop()
        if self.cancel:
            self.cancel.set()
        if self.cancel or any(dialog.cancel for dialog in working):
            # Let them stop and delete their unfinished files first.
            event.ignore()
        else:
            event.accept()

    def may_stop(self, working: list[JobDialog]) -> bool:
        names = [dialog.windowTitle() for dialog in working]
        if self.cancel:
            names.insert(0, self.running.dump.title if self.running else "The games in the list")
        box = QMessageBox(QMessageBox.Icon.Question, "Stop and Close?",
                          "This is not finished yet:\n\n" + "\n".join(names) + "\n\nStop it and "
                          "close the program? Unfinished files are deleted.", parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        stop = box.addButton("Stop and Close", QMessageBox.ButtonRole.DestructiveRole)
        stay = box.addButton("Keep Working", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(stay)
        box.setEscapeButton(stay)
        box.exec()
        return box.clickedButton() is stop


############
# Starting #
############

def use_inter(app: QApplication) -> None:
    """Same font on every system. Without the files, the system font stays."""
    for path in sorted((Path(__file__).parent / "fonts").glob("*.otf")):
        QFontDatabase.addApplicationFont(str(path))
    if "Inter" in QFontDatabase.families():
        font = QFont("Inter", 9)
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        font.setStyleStrategy(QFont.StyleStrategy.NoSubpixelAntialias)
        app.setFont(font)


def use_icon(app: QApplication) -> None:
    """For the title bars and the taskbar. Without the file, the standard icon stays."""
    windows = sys.platform == "win32"
    if windows:
        # Otherwise the taskbar shows the icon of Python when pythonw runs the program.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CleanRipStudio")
    path = IMAGES / ("icon.ico" if windows else "icon.png")
    if path.is_file():
        app.setWindowIcon(QIcon(str(path)))


def main() -> int:
    args = sys.argv[:1]
    if sys.platform == "win32" and "QT_QPA_PLATFORM" not in os.environ:
        # The default Windows engine draws Inter thinner than on other systems.
        args += ["-platform", "windows:fontengine=freetype"]
    app = QApplication(args)
    app.setApplicationName("CleanRip Studio")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("cleanripstudio")  # the dock on Linux finds the icon with it
    app.setStyle("Fusion")
    use_inter(app)
    use_icon(app)
    records.start()
    window = Window(app)
    window.show()
    return app.exec()
