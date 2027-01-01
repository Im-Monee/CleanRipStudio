"""The window."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QDesktopServices, QFont, QFontDatabase, QIcon,
                           QKeySequence, QPainter, QPen)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDialogButtonBox,
                               QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QMainWindow, QMenu, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget, QWidgetAction)

from . import __version__, awake, card, config, details, diagnose, dropped, library, records, themes
from .art import LogoView, downloads
from .background import Background
from .batch import AlreadyThere, Job, copy_status, merged, plan, run_all, status, summary
from .copies_dialog import CopiesDialog
from .details_dialog import DetailsDialog
from .diagnose_dialog import DiagnoseDialog
from .dump import (DiscHeader, Dump, DumpError, from_iso, from_parts, gigabytes, part_number,
                   plural, scan)
from .export_dialog import ExportDialog
from .home import (RECENT, RECENT_COVER, Activity, AttentionCard, Finished, GameButton, GameCard,
                   SmallCovers, icon)
from .import_dialog import ImportDialog
from .job_dialog import JobDialog, tool_allowed
from .library import Game, open_game
from .library_dialog import LibraryDialog
from .merge import (Cancelled, HashMismatch, OutputError, Result, deletable_parts, delete_parts,
                    is_in_place)
from .notify import Notifier
from .online import (GUIDE_PAGE, HOME_PAGE, ISSUES_PAGE, RELEASE_PAGE, SEARCH_URL, RedumpResult,
                     newer_version)
from .pick_dialog import PickDialog
from .region_dialog import RegionDialog
from .repair_dialog import RepairDialog
from .restore_dialog import RestoreDialog
from .settings_dialog import SettingsDialog
from .steps import STAGES, progress_states
from .widgets import Dialog, PathTitle, Text, breakable, fit_rows, smallest_size

########
# Look #
########

IMAGES = Path(__file__).parent / "images"

#########################################################
# Signals                                               #
# Threads never touch widgets. They send these instead. #
#########################################################

class Signals(QObject):
    scanned = Signal(object, object)  # dumps, error text
    dropped = Signal(object, str)  # dropped.Found, error text
    listed = Signal(int, object, object)  # the turn, the games of the library, its new dumps
    progress = Signal(str, float)
    started = Signal(object)  # Job
    finished = Signal(object)  # Job
    all_done = Signal(list)  # every Job
    new_version = Signal(str)
    cards = Signal(list)  # folders of connected SD cards
    details = Signal(str, object)  # game ID, details.Details or None


#################
# Small windows #
#################

class SummaryDialog(Dialog):
    """What happened to each game of a queue."""

    def __init__(self, parent: QWidget, jobs: list[Job]):
        super().__init__(parent, "Summary", "Shows what happened to each game. The last "
                         "ones are also at the bottom of the main window.")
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
                text = str(job.outcome)
            copy, copy_state = copy_status(job)
            if copy:
                text, state = f"{text}. {copy}", state if copy_state == "ok" else copy_state
            table.setItem(row, 0, QTableWidgetItem(breakable(job.dump.title)))
            item = QTableWidgetItem(breakable(text))
            item.setForeground(themes.color(state))
            table.setItem(row, 1, item)
        fit_rows(table)
        table.setMinimumHeight(min(380, 60 + 52 * len(jobs)))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self.column.addWidget(table)
        self.column.addWidget(buttons)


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


class DropArea(QWidget):
    """Covers the page while files are held over it."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def show_on(self, place: QRect) -> None:
        self.setGeometry(place)
        self.show()
        self.raise_()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        back = themes.color("window")
        back.setAlphaF(0.94)
        p.fillRect(self.rect(), back)
        area = QRectF(self.rect()).adjusted(24, 24, -24, -24)
        p.setPen(QPen(themes.color("accent"), 2, Qt.PenStyle.DashLine))
        p.setBrush(themes.color("base"))
        p.drawRoundedRect(area, 14, 14)
        middle = area.center()
        name = themes.color("accent").name()
        icon("import", name, 56).paint(p, QRectF(middle.x() - 28, middle.y() - 74, 56, 56
                                                 ).toRect())
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * 1.7)
        font.setWeight(QFont.Weight.DemiBold)
        for text, top, style, color in (
                ("Drop Your Files Here", 0, font, "text"),
                ("Dumps are merged, ISOs are checked with Redump, and a compressed game is "
                 "restored to an ISO.", 40, self.font(), "muted")):
            p.setFont(style)
            p.setPen(themes.color(color))
            p.drawText(QRectF(area.x(), middle.y() + top, area.width(), 36),
                       Qt.AlignmentFlag.AlignCenter, text)


###############
# Main window #
###############

class Window(QMainWindow):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.settings = config.load()
        self.games: list[Game] = []  # in the folder of the library
        self.new_dumps: list[Dump] = []  # in the same folder, not merged yet
        self.listing = False  # the folder is being read
        self.turn = 0  # only the last reading counts
        self.shown: Dump | None = None  # the game that was chosen or runs
        self.on_card: Dump | None = None  # also the only game that is ready
        self.finished: dict[tuple, Finished] = {}  # since the program started, the newest last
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
        self.signals.dropped.connect(self.on_dropped)
        self.signals.listed.connect(self.on_listed)
        self.signals.progress.connect(self.on_progress)
        self.signals.started.connect(self.on_started)
        self.signals.finished.connect(self.on_finished)
        self.signals.all_done.connect(self.on_all_done)
        self.signals.new_version.connect(self.on_new_version)
        self.signals.cards.connect(self.on_cards)
        self.signals.details.connect(self.on_details)
        self.details: dict[str, details.Details | None] = {}  # by game ID
        self.cards: list[Path] = []  # connected SD cards with dumps
        self.looking = False  # for SD cards
        self.setWindowTitle("CleanRip Studio")
        smallest_size(self, 1180, 780)
        self.build()
        self.notifier = Notifier(self, str(IMAGES / "icon.png"))
        self.setAcceptDrops(True)
        self.setFocus()  # no button looks chosen at the start
        self.use_theme()
        app.styleHints().colorSchemeChanged.connect(lambda: self.use_theme())
        self.load_games()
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
        """The menu bar. self.start_actions holds what must wait while games are merged or checked."""
        def add(menu: QMenu, text: str, action, tip: str, keys: str = "") -> QAction:
            menu.setToolTipsVisible(True)
            entry = menu.addAction(text)
            entry.setToolTip(tip)
            entry.triggered.connect(lambda: action())
            if keys:
                entry.setShortcut(QKeySequence(keys))
            return entry

        def group(menu: QMenu, name: str) -> None:
            """A line and the name of the entries below it."""
            menu.addSeparator()
            title = QLabel(name)
            title.setObjectName("group")
            entry = QWidgetAction(menu)
            entry.setDefaultWidget(title)
            entry.setEnabled(False)  # the arrow keys skip it
            menu.addAction(entry)

        file = self.menuBar().addMenu("&File")
        self.start_actions = [
            add(file, "&Import SD Card…", self.open_import,
                "Merge, verify, and save every game on the card at once", "Ctrl+I"),
            add(file, "&Merge a Dump…", self.open_folder,
                "Find the dumps in a folder and choose which ones to merge", "Ctrl+O"),
            add(file, "Select &Parts…", self.open_parts,
                "Choose the .part files of one game yourself"),
            add(file, "&Check ISOs…", self.open_isos,
                "Look up finished ISOs in Redump without changing them")]
        file.addSeparator()
        add(file, "&Settings…", self.open_settings,
                "Theme, internet access, and saved choices", "Ctrl+,")
        file.addSeparator()
        add(file, "E&xit", self.close,
                "Close the program", "Ctrl+Q")

        tools = self.menuBar().addMenu("&Tools")
        add(tools, "&Library…", self.open_library,
                "All the games in a folder, with cover, details, duplicates, and Redump result",
                "Ctrl+L")
        group(tools, "Compressed Games")
        add(tools, "&Export a Game…", self.open_export,
                "Write a WBFS or RVZ copy of an ISO that was checked", "Ctrl+E")
        add(tools, "Export Se&veral Games…", self.open_copies_window,
                "Write a WBFS or RVZ copy of many ISOs in the library at once")
        add(tools, "Restore I&SO…", self.open_restore,
                "Turn an RVZ, WBFS, WIA, or CISO file back into an ISO")
        group(tools, "Damaged Dumps")
        add(tools, "Find the &Damage…", self.open_diagnose,
                "Show where a Wii dump is damaged")
        add(tools, "Re&pair Dump…", self.open_repair,
                "Make one good ISO from two or more damaged dumps of the same disc")
        group(tools, "Modified Copies")
        add(tools, "Convert &Region…", self.open_region,
                "Write a copy of an ISO with a different region lock")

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
        self.version_button = button("", lambda: self.open_page(RELEASE_PAGE), primary=True)
        self.corner = QWidget()  # PySide deletes it without this reference
        notices = QHBoxLayout(self.corner)
        notices.setContentsMargins(0, 4, 18, 0)
        notices.setSpacing(8)
        notices.addWidget(self.version_button)
        self.version_button.hide()
        self.menuBar().setCornerWidget(self.corner)

        # The folder with the games.
        self.folder_icon = QLabel()
        self.folder_title = PathTitle()
        self.folder_text = QLabel()
        self.folder_text.setObjectName("muted")
        self.change_button = button("Change Folder…", self.choose_folder)
        self.library_button = button(" Open Library", self.open_library)
        self.library_button.setToolTip("All the games in the folder")
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addWidget(self.folder_title)
        names.addWidget(self.folder_text)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(self.folder_icon)
        top.addLayout(names, 1)
        top.addWidget(self.change_button)
        top.addWidget(self.library_button)

        # The game that is worked on, and the ones with a problem.
        self.covers = SmallCovers(self, RECENT_COVER)
        downloads.allowed.connect(self.on_allowed)
        self.game = GameCard(self.covers, str(IMAGES / "logo.png"))
        self.game.chosen.connect(lambda game: self.show_new(game.dump))
        self.game.start_button.clicked.connect(lambda: self.start_ready())
        self.game.cancel_button.clicked.connect(lambda: self.stop())
        self.game.close_button.clicked.connect(lambda: self.show_game(None))
        self.merge_button = button("", self.merge_shown, primary=True)
        self.redump_button = button("Open on Redump", self.open_redump)
        self.redump_button.setToolTip("The page of this disc on redump.info")
        self.folder_button = button("Show ISO Folder", self.open_output)
        self.folder_button.setToolTip("Open the folder with the ISO")
        self.export_button = button("Export…", self.open_export)
        self.export_button.setToolTip("Write a smaller copy: WBFS or RVZ")
        self.restore_button = button("Restore ISO…", self.restore_shown)
        self.restore_button.setToolTip("Write the ISO of this compressed game")
        self.damage_button = button("Find the Damage…", self.open_diagnose)
        self.damage_button.setToolTip("Show where this dump is damaged")
        self.repair_button = button("Repair Dump…", self.open_repair)
        self.repair_button.setToolTip("Combine this dump with another one of the same disc")
        for widget in (self.merge_button, self.repair_button, self.damage_button,
                       self.restore_button, self.export_button, self.folder_button,
                       self.redump_button):
            self.game.add_action(widget)
        self.attention = AttentionCard(self.covers)
        self.attention.chosen.connect(self.show_finished)
        self.attention.act.connect(self.solve)
        self.attention.more.clicked.connect(lambda: self.open_library())
        cards = QHBoxLayout()
        cards.setSpacing(16)
        cards.addWidget(self.game, 64)
        cards.addWidget(self.attention, 47)

        question = QLabel("What do you want to do?")
        question.setObjectName("heading")
        self.activities: list[Activity] = []
        grid = QGridLayout()
        grid.setSpacing(12)
        for n, (name, title, note, action) in enumerate((
                ("card", "Import SD Card", "Merge, verify, and save every game on the card.",
                 self.open_import),
                ("merge", "Merge a Dump", "Join the .part files of a game into one ISO.",
                 self.open_folder),
                ("check", "Check ISOs", "Compare finished ISOs with Redump.", self.open_isos),
                ("repair", "Repair Dump", "Make one good dump from two damaged ones.",
                 self.open_repair),
                ("restore", "Restore ISO", "Turn an RVZ back into the original ISO.",
                 self.open_restore),
                ("export", "Export or Convert", "Save as WBFS or RVZ, or change the region.",
                 self.open_copies))):
            activity = Activity(name, title, note, action)
            self.activities.append(activity)
            grid.addWidget(activity, n // 3, n % 3)
            grid.setColumnStretch(n % 3, 1)
        self.import_button = self.activities[0]

        # The last games.
        recent = QHBoxLayout()
        recent.setSpacing(6)
        last = QLabel("Recently\nFinished")
        last.setObjectName("heading")
        self.clear_button = button("Clear All", self.clear_recent)
        self.clear_button.setObjectName("link")
        self.clear_button.setToolTip("Remove every game from this row. No file is deleted.")
        names = QWidget()
        names.setFixedWidth(110)
        column = QVBoxLayout(names)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addStretch()
        column.addWidget(last)
        column.addWidget(self.clear_button, 0, Qt.AlignmentFlag.AlignLeft)
        column.addStretch()
        recent.addWidget(names)
        self.no_recent = QLabel("The last games that you merged or checked will be here.")
        self.no_recent.setObjectName("muted")
        self.no_recent.setFixedHeight(RECENT_COVER.height() + 12)
        recent.addWidget(self.no_recent, 1)
        self.recent_games = QWidget()
        games = QHBoxLayout(self.recent_games)
        games.setContentsMargins(0, 0, 0, 0)
        games.setSpacing(6)
        recent.addWidget(self.recent_games, 1)
        self.recent: list[GameButton] = []
        for _ in range(RECENT):
            game = GameButton(self.covers, RECENT_COVER, False, can_remove=True)
            policy = game.sizePolicy()
            policy.setRetainSizeWhenHidden(True)  # the others keep their width
            game.setSizePolicy(policy)
            game.clicked.connect(lambda _=False, game=game: self.show_finished(game.game))
            game.removed.connect(lambda game: self.hide_recent([game]))
            self.recent.append(game)
            games.addWidget(game, 1)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 14, 24, 12)
        layout.setSpacing(12)
        self.background = Background()
        self.background.opened.connect(self.reopen)
        self.background.ended.connect(self.on_background_ended)
        layout.addWidget(self.background)
        layout.addLayout(top)
        layout.addLayout(cards, 1)
        layout.addWidget(question)
        layout.addLayout(grid)
        layout.addLayout(recent)
        self.setCentralWidget(root)
        self.drop_area = DropArea(self)

    def use_theme(self) -> None:
        """The colors of the settings. The icons are drawn again with them."""
        themes.apply(self.app, self.settings["color"], self.settings["theme"])
        accent = themes.color("accent").name()
        for dialog in self.findChildren(LibraryDialog):
            dialog.show_colors()
        self.folder_icon.setPixmap(icon("folder", accent, 30).pixmap(30, 30))
        self.library_button.setIcon(icon("library", accent))
        for activity in self.activities:
            activity.show_icon(accent)

    #############################
    # The folder with the games #
    #############################

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose the Folder with Your Games",
                                                  self.settings["library"])
        if folder:
            self.use_folder(folder)

    def use_folder(self, folder: str) -> None:
        self.settings["library"] = folder
        self.save_settings()
        self.games, self.new_dumps, self.shown = [], [], None
        self.load_games()

    def load_games(self) -> None:
        """Read the folder again. The old list stays until the new one is here."""
        self.turn += 1
        turn, folder = self.turn, self.settings["library"]
        self.listing = bool(folder)
        if not folder:
            self.games, self.new_dumps = [], []
        self.show_home()
        if not folder:
            return

        def work() -> None:
            try:
                games, dumps = library.scan(Path(folder)), scan(Path(folder))
            except (DumpError, OSError):
                games, dumps = [], []  # the window says that there are no games
            there = {game.path for game in games}
            new = []
            for dump in dumps:
                try:
                    if not (there.intersection(dump.parts) or dump.problems()[0]
                            or merged(dump, games)):
                        new.append(dump)
                except OSError:
                    continue
            try:
                self.signals.listed.emit(turn, games, new)
            except RuntimeError:
                pass  # the window was closed
        threading.Thread(target=work, daemon=True).start()

    def on_listed(self, turn: int, games: list[Game], dumps: list[Dump]) -> None:
        if turn == self.turn:
            self.games, self.new_dumps, self.listing = games, dumps, False
            self.show_home()

    #################
    # Opening dumps #
    #################

    def open_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Choose the Folder with the Dump", self.settings["last_folder"])
        if folder:
            self.load_folder(folder)

    def load_folder(self, folder: str) -> None:
        self.settings["last_folder"] = folder
        self.save_settings()
        self.scanning = True
        self.show_home()

        def work() -> None:
            try:
                self.signals.scanned.emit(scan(Path(folder)), "")
            except (DumpError, OSError) as error:
                self.signals.scanned.emit([], str(error))
        threading.Thread(target=work, daemon=True).start()

    def on_scanned(self, dumps: list[Dump], error: str) -> None:
        """One dump is shown in the card. With more of them, the user chooses."""
        self.scanning = False
        self.show_home()
        if error or not dumps:
            QMessageBox.warning(self, "No Dumps Found",
                                error or "There are no CleanRip dumps in this folder.")
        elif len(dumps) == 1:
            self.show_new(dumps[0])
        else:
            dialog = PickDialog(self, dumps)
            if dialog.exec():
                self.merge(dialog.chosen())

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
            self.show_new(from_parts(paths))
        except (DumpError, OSError) as error:
            QMessageBox.warning(self, "Cannot Open the Parts", str(error))

    def open_isos(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select the ISOs to Check", self.settings["last_folder"],
            "Disc Images (*.iso);;All Files (*)")
        if not files:
            return
        try:
            dumps = [from_iso(Path(name)) for name in files]
        except DumpError as error:
            QMessageBox.warning(self, "Cannot Open the ISO", str(error))
            return
        self.merge(dumps)

    #########################
    # Files dropped on here #
    #########################

    def dragEnterEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if urls and all(url.isLocalFile() for url in urls) and not (self.cancel or self.scanning):
            event.setDropAction(Qt.DropAction.CopyAction)  # never moved
            event.accept()
            self.drop_area.show_on(self.centralWidget().geometry())

    def dragLeaveEvent(self, _event) -> None:
        self.drop_area.hide()

    def dropEvent(self, event) -> None:
        self.drop_area.hide()
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls()]
        # Later: the other program waits until this returns.
        QTimer.singleShot(0, lambda: self.take(paths))

    def take(self, paths: list[Path]) -> None:
        if self.cancel or self.scanning:
            return
        self.scanning = True
        self.show_home()

        def work() -> None:
            try:
                found, error = dropped.look(paths), ""
            except (DumpError, OSError) as problem:
                found, error = None, str(problem)
            try:
                self.signals.dropped.emit(found, error)
            except RuntimeError:
                pass  # the window was closed
        threading.Thread(target=work, daemon=True).start()

    def on_dropped(self, found: dropped.Found | None, error: str) -> None:
        """Merge the dumps, check the finished games, or restore one compressed game."""
        self.scanning = False
        self.show_home()
        self.activateWindow()
        if found is None:
            QMessageBox.warning(self, "Cannot Use These Files", error)
        elif found.to_restore:
            self.open_restore(found.to_restore)
        elif found.folder:
            self.ask_about_folder(found)
        elif found.games:
            self.merge(found.dumps + [game.as_dump() for game in found.games])
        else:
            self.on_scanned(found.dumps, "")

    def ask_about_folder(self, found: dropped.Found) -> None:
        box = QMessageBox(QMessageBox.Icon.Question, "What Do You Want to Do?",
                          breakable(f"{found.folder}\n\nThis folder has "
                                    f"{plural(len(found.games), 'finished game')}."), parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        check = box.addButton("Check with Redump", QMessageBox.ButtonRole.AcceptRole)
        use = box.addButton("Use as My Library", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(check)
        box.exec()
        if box.clickedButton() is check:
            self.merge([game.as_dump() for game in found.games])
        elif box.clickedButton() is use:
            self.use_folder(str(found.folder))

    def load_covers(self) -> None:
        """Read the saved covers that are not here yet."""
        self.covers.load(self.headers(), self.settings["online"])

    def headers(self) -> list[DiscHeader]:
        """The games whose small covers are on the page."""
        games = self.problems()[:AttentionCard.ROWS] + self.last_games()
        merge, check = self.ready()
        return [game.dump.header for game in games] + [
            dump.header for dump in (merge + check)[:GameCard.READY]]

    def refresh_pictures(self) -> None:
        """Pictures may be new or deleted, and the details of the games too."""
        self.details.clear()
        self.game.art.refresh()
        self.covers.forget_deleted(self.headers())
        row = self.game.ready_covers
        row.covers.forget_deleted(row.games)
        row.show_games(row.games, self.settings["online"])
        self.centralWidget().update()
        self.load_covers()

    #######################
    # What is on the page #
    #######################

    @staticmethod
    def key(dump: Dump) -> tuple:
        return tuple(dump.parts)

    def remember(self, dump: Dump, outcome: Result | Exception) -> None:
        """Keep the last result of each game, the newest at the end."""
        key = self.key(dump)
        self.results[key] = outcome
        if not isinstance(outcome, (Cancelled, AlreadyThere)):
            self.finished.pop(key, None)
            self.finished[key] = game = Finished(dump, outcome)
            if str(game.place) in self.settings["hidden_recent"]:  # it is a recent one again
                self.settings["hidden_recent"] = [
                    name for name in self.settings["hidden_recent"] if name != str(game.place)]
                self.save_settings()

    def last_games(self) -> list[Finished]:
        """The games of this session. If they are few, also the newest ones of the folder."""
        return self.recent_ones()[:RECENT]

    def recent_ones(self) -> list[Finished]:
        """All of them, without those that the user removed."""
        hidden = set(self.settings["hidden_recent"])
        found = list(self.finished.values())[::-1]
        there = {game.place for game in found}
        found += [Finished(game.as_dump(), game.outcome)
                  for game in sorted(self.games, key=lambda game: -game.stamp[1])
                  if game.outcome and game.path not in there]
        return [game for game in found if str(game.place) not in hidden]

    def hide_recent(self, games: list[Finished]) -> None:
        """Only from the row at the bottom. The files and their results stay."""
        self.settings["hidden_recent"] = list(dict.fromkeys(
            [*self.settings["hidden_recent"], *(str(game.place) for game in games)]))
        self.save_settings()
        self.show_home()

    def clear_recent(self) -> None:
        self.hide_recent(self.recent_ones())

    def problems(self) -> list[Finished]:
        """The games that are damaged, not in Redump, or without one of their discs."""
        found, there = [], set()
        for game in list(self.finished.values())[::-1]:
            if game.place not in there:
                there.add(game.place)
                if game.problem and game.place.exists():
                    found.append(game)
        for game in self.games:
            if game.outcome and game.path not in there:
                if (one := Finished(game.as_dump(), game.outcome)).problem:
                    found.append(one)
        found.sort(key=lambda game: game.words[1] != "bad")  # the worst first
        listed, games = {game.place for game in found}, set()
        for game in self.games:
            disc = game.header.system, game.header.game_id
            if game.missing and game.path not in listed and disc not in games:
                games.add(disc)  # once, also if two of three discs are there
                found.append(Finished(game.as_dump(), game.outcome, library.missing_text(game)))
        return found

    def ready(self) -> tuple[list[Dump], list[Dump]]:
        """What the folder has to merge, and to check."""
        return self.new_dumps, [game.as_dump() for game in self.games
                                if game.status[1] == "todo"]

    def show_home(self) -> None:
        busy = self.cancel is not None
        self.show_folder()
        ready = sum(self.ready(), [])
        # The only game that is ready gets the whole card, if it was not tried already.
        alone = (self.shown is None and not self.scanning and len(ready) == 1
                 and self.key(ready[0]) not in self.results)
        self.game.pages.setCurrentIndex(0 if self.shown is None and not alone else 1)
        if alone:
            self.show_dump(ready[0])
            self.game.close_button.hide()
        elif self.shown is None:
            self.show_ready()
        else:
            self.show_dump(self.shown)
        nothing = ("No game is damaged, without a disc, or missing from Redump."
                   if self.games or self.finished else
                   "Games that are damaged, without a disc, or not in Redump will be here.")
        self.attention.show_games(self.problems(), nothing)
        last = self.last_games()
        self.no_recent.setVisible(not last)
        self.recent_games.setVisible(bool(last))
        self.clear_button.setVisible(bool(last))
        for n, button in enumerate(self.recent):
            button.show_game(last[n] if n < len(last) else None)
            button.lock(busy)
        for _, button, _ in self.attention.rows:
            button.lock(busy)
        for widget in (*self.start_actions, *self.activities[:3]):
            widget.setEnabled(not busy and not self.scanning)
        self.show_notices()
        self.load_covers()

    def show_folder(self) -> None:
        folder = self.settings["library"]
        self.folder_title.show_path(folder.replace("/", os.sep) or "No Folder Yet")
        self.folder_text.setText(
            "Choose the folder where you keep your games." if not folder
            else library.summary(self.games) if self.games
            else "Looking for games…" if self.listing else "There are no games in this folder.")
        self.change_button.setVisible(bool(folder))  # without one, the card has the button
        old = self.background.find(LibraryDialog)
        self.change_button.setEnabled(not (old and old.busy()))

    def show_ready(self) -> None:
        """Nothing runs and no game is shown: what can be started in the folder."""
        self.on_card = None
        card, folder = self.game, self.settings["library"]
        merge, check = self.ready()
        dumps = merge + check
        card.heading.setText("Ready to Start" if folder else "Welcome")
        card.logo.setVisible(not folder and not card.logo.picture.isNull())
        listed = [] if self.scanning or not folder else dumps
        card.show_ready([Finished(dump, None) for dump in listed])
        newest = sorted(self.games, key=lambda game: -game.stamp[1])
        card.ready_covers.show_games([] if listed or self.scanning else
                                     [game.header for game in newest], self.settings["online"])
        if self.scanning:
            title, note = "Looking for Dumps…", ""
        elif not folder:
            title = "Choose the Folder with Your Games"
            note = ("This page then shows what is ready to merge or check. You can also start "
                    "with one of the activities below.")
        elif dumps:
            title = " and ".join([f"{plural(len(merge), 'Game')} to Merge"] * bool(merge)
                                 + [f"{plural(len(check), 'Game')} to Check"] * bool(check))
            more = len(dumps) - card.READY
            note = "Start them all or click on one to see it." if len(dumps) > 1 else ""
            if more > 0:
                note += f" {more} more {'is' if more == 1 else 'are'} not shown here."
        elif self.games:
            title = "Everything Is Checked"
            card.heading.setText("Your Games")
            note = "Every game in the folder has a result. Choose what to do next below."
        elif self.listing:
            title, note = "Looking for Games…", ""
        else:
            title = "No Games Here Yet"
            note = "Import an SD card, merge a dump, or choose another folder."
        card.ready_title.setText(title)
        card.ready_note.setText(note)
        card.start_button.setVisible(not self.scanning and bool(dumps or not folder))
        card.start_button.setText("Choose Folder…" if not folder else "Merge and Check All"
                                  if merge and check else "Merge and Verify" if merge
                                  else "Check with Redump")

    def start_ready(self) -> None:
        if not self.settings["library"]:
            self.choose_folder()
        else:
            merge, check = self.ready()
            self.merge(merge + check)

    def show_game(self, dump: Dump | None) -> None:
        if not self.cancel:
            self.shown = dump
            self.show_home()

    def show_new(self, dump: Dump) -> None:
        """A dump that was just opened, without the result of the last time."""
        self.results.pop(self.key(dump), None)
        self.show_game(dump)

    def show_finished(self, game: Finished) -> None:
        key = self.key(game.dump)
        if game.outcome is None:  # not checked: only a disc is missing
            self.show_new(game.dump)
            return
        self.results[key] = game.outcome
        self.stages.setdefault(key, "verify")  # the step that failed, if the file is damaged
        self.show_game(game.dump)

    def solve(self, game: Finished) -> None:
        """The button of a game with a problem."""
        action = self.attention.action(game)
        if action == "Repair Dump…":
            self.open_repair(game.dump)
        elif action == "Game Details…":
            try:
                DetailsDialog(self, open_game(game.place), self.settings["online"]).exec()
            except DumpError as error:
                QMessageBox.warning(self, "Cannot Open the Game", str(error))
            self.refresh_pictures()
        else:
            self.show_finished(game)

    def show_dump(self, dump: Dump) -> None:
        """The card with one game: it runs, it is ready, or it has a result."""
        self.on_card = dump
        card, header, info = self.game, dump.header, dump.info
        busy, outcome = self.cancel is not None, self.results.get(self.key(dump))
        card.heading.setText("In Progress" if busy else "Result" if outcome else "Ready to Start")
        card.title.setText(dump.title)
        facts = [header.game_id, header.system_name, header.region]
        if not busy:
            facts += [f"finished {dump.kind}"] if dump.check_only else [
                "parts deleted" if dump.parts_deleted else plural(len(dump.parts), "part"),
                *(["BCA"] if dump.bca else []), *(["dumpinfo"] if info else [])]
        card.details.setText("  ·  ".join(fact for fact in facts if fact))
        card.art.show_game(header, self.settings["online"])
        for widget in (card.bar, card.state, card.cancel_button):
            widget.setVisible(busy)
        card.close_button.setVisible(not busy)
        self.show_steps(dump)
        self.show_facts(dump)

    def show_facts(self, dump: Dump) -> None:
        """The file, what GameTDB knows about the game if that is saved, and the checksums."""
        result, game_id = self.results.get(self.key(dump)), dump.header.game_id
        done = isinstance(result, Result)
        file = result.iso if done else dump.parts[0] if len(dump.parts) == 1 else None
        facts = [("File", file.name)] if file else []
        facts += [("Folder", str(file.parent if file else dump.folder)),
                  ("Size", gigabytes(dump.size))]
        found = self.details.get(game_id)
        if game_id and game_id not in self.details:
            self.details[game_id] = None
            threading.Thread(target=self.read_details, args=(game_id,), daemon=True).start()
        facts += found.lines if found else []
        hashes = result.hashes if done else dump.info.hashes if dump.info else {}
        facts += [(name, hashes[key]) for key, name in (
            ("crc32", "CRC32"), ("md5", "MD5"), ("sha1", "SHA-1")) if hashes.get(key)]
        self.game.facts.set(facts, found.story if found else "")
        self.game.fit()

    def read_details(self, game_id: str) -> None:
        """In a thread: the database takes a moment."""
        try:
            self.signals.details.emit(game_id, details.find(game_id))
        except RuntimeError:
            pass  # the window was closed

    def on_details(self, game_id: str, found: details.Details | None) -> None:
        self.details[game_id] = found
        if found and self.on_card and self.on_card.header.game_id == game_id:
            self.show_facts(self.on_card)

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
        if "running" in states:
            now = states.index("running")
            texts[now] = (("Checking the file" if whole else "Merging the parts"),
                          ("Calculating the checksums" if dump.check_only
                           else f"Comparing with dumpinfo ({names or 'no checksums'})"),
                          "Looking it up in Redump")[now]
        self.game.steps.set(states, texts)

        # Matching checksums settle any doubt about the size.
        notes = [] if done and result.dumpinfo_match else errors + warnings
        if failed:
            notes.insert(0, str(result))
        for job in self.jobs:
            if job.dump is dump and copy_status(job)[0]:
                notes.append(copy_status(job)[0])
        if dump.parts_deleted:
            notes.append("The .part files were deleted. The ISO is now the only copy.")
        for game in self.games:
            if game.missing and game.path in (*dump.parts, result.iso if done else None):
                notes.append(f"{library.missing_text(game)}: it is not in the folder of the "
                             "library.")
        if key in self.not_deleted:
            notes.append("Could not delete:\n" + "\n".join(self.not_deleted[key]))
        self.game.notes.setText("\n\n".join(notes))
        # Not useful for a region copy or a modified ISO, but this cannot tell them apart.
        # A compressed game often has less data than the disc.
        damaged = dump.kind == "ISO" and (isinstance(result, HashMismatch) or (
            done and not result.dumpinfo_match and result.redump.status == "no_match"))
        iso = done and dump.kind == "ISO" and result.iso.is_file()
        self.merge_button.setText("Check with Redump" if dump.check_only else "Merge and Verify")
        ready = not done and not errors and not dump.parts_deleted
        if failed and not damaged:
            self.merge_button.setText("Try Again")
        wanted = [(self.merge_button, ready and not damaged),
                  (self.repair_button, damaged),
                  (self.damage_button, damaged and not diagnose.why_not(dump)),
                  (self.restore_button, dump.kind != "ISO"), (self.export_button, iso),
                  (self.folder_button, done), (self.redump_button, done)]
        busy = self.cancel is not None
        self.game.show_actions([button for button, on in wanted if on and not busy])

    ###########
    # Merging #
    ###########

    def merge_shown(self) -> None:
        self.merge([self.on_card])

    def merge(self, dumps: list[Dump]) -> None:
        """Ask what is needed, then merge or check these games one after another."""
        if self.cancel or not dumps or not self.may_read(dumps):
            return
        try:
            jobs = plan(dumps, self.ask_folder)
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

    def may_read(self, dumps: list[Dump]) -> bool:
        """Compressed games need nodtool, if their checksums are not known yet."""
        for dump in dumps:
            try:
                if dump.kind != "ISO" and open_game(dump.parts[0]).needs_tool:
                    return tool_allowed(self, self.settings["online"])
            except DumpError:
                continue  # the result will say why
        return True

    def start(self, jobs: list[Job]) -> None:
        for job in jobs:
            for saved in (self.results, self.not_deleted, self.stages):
                saved.pop(self.key(job.dump), None)
            if job.outcome is not None:
                self.remember(job.dump, job.outcome)
        self.jobs = jobs
        cancel = self.cancel = threading.Event()
        self.shown = next((job.dump for job in jobs if job.outcome is None), jobs[0].dump)
        self.game.bar.setValue(0)
        self.game.state.setText("")
        self.game.cancel_button.setEnabled(True)
        self.show_home()
        online = self.settings["online"]
        last, since = [("", -1)], time.monotonic()
        self.since = since

        def progress(stage: str, value: float) -> None:
            step = (stage, int(value * 1000))
            if step != last[0]:
                last[0] = step
                self.signals.progress.emit(stage, value)

        def work() -> None:
            with awake.keep():
                run_all(jobs, progress, cancel, online, self.signals.started.emit,
                        self.signals.finished.emit)
            self.signals.all_done.emit(jobs)
        threading.Thread(target=work).start()

    def stop(self) -> None:
        if self.cancel:
            self.cancel.set()
            self.game.cancel_button.setEnabled(False)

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

    def on_started(self, job: Job) -> None:
        self.running = job
        self.stages[self.key(job.dump)] = "merge"
        self.shown = job.dump
        self.game.bar.setValue(0)
        self.show_home()

    def on_progress(self, stage: str, value: float) -> None:
        dump = self.running.dump
        if stage in STAGES and self.stages[self.key(dump)] != stage:
            self.stages[self.key(dump)] = stage
            self.show_steps(dump)
        done = f"{gigabytes(value * dump.size).removesuffix(' GB')} of {gigabytes(dump.size)}"
        text = {"merge": done, "verify": done, "redump": "Checking Redump",
                "export": f"Exporting  {value:.0%}",
                "recheck": f"Verifying the copy  {value:.0%}"}[stage]
        waiting = sum(job.outcome is None and job is not self.running for job in self.jobs)
        if waiting:
            text += f"  ·  {waiting} more {'game' if waiting == 1 else 'games'} waiting"
        self.game.bar.setValue(int(value * 1000))
        self.game.state.setText(text)

    def on_finished(self, job: Job) -> None:
        self.running = None
        self.remember(job.dump, job.outcome)
        self.show_home()

    def on_all_done(self, jobs: list[Job]) -> None:
        self.cancel = None
        if self.closing:
            self.close()
            return
        self.show_home()
        if not any(isinstance(job.outcome, Cancelled) for job in jobs):
            only = Finished(jobs[0].dump, jobs[0].outcome)
            self.job_ended(*(("The Games Are Done", summary(jobs)) if len(jobs) > 1
                             else (only.dump.title, only.words[0])), self.since)
        if len(jobs) > 1 or jobs[0].kind:
            SummaryDialog(self, jobs).exec()
        self.offer_to_delete(jobs)
        self.load_games()

    ###########
    # Notices #
    ###########

    def job_ended(self, title: str, text: str, since: float) -> None:
        if self.settings["notify"] and not self.closing:
            self.notifier.job_ended(title, text, time.monotonic() - since)

    def show_notices(self) -> None:
        """The buttons beside the menus. The menu bar does not follow their size by itself."""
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
        self.import_button.show_note(f"Found: {cards[0]}" if cards else "")
        self.import_button.setObjectName("found" if cards else "start")
        self.import_button.style().unpolish(self.import_button)
        self.import_button.style().polish(self.import_button)

    def open_import(self) -> None:
        found = str(self.cards[0]) if self.cards else ""
        dialog = ImportDialog(self, self.settings, found)
        if dialog.exec():
            self.save_settings()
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
            self.load_games()  # there may be a new file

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
        self.load_games()

    def on_background_ended(self) -> None:
        self.refresh_pictures()
        self.load_games()
        if self.closing:
            self.close()

    def open_library(self) -> None:
        dialog = self.background.find(LibraryDialog)
        if dialog and not dialog.busy() and dialog.folder != self.settings["library"]:
            self.background.remove(dialog)
            dialog = None
        if dialog is None:
            dialog = LibraryDialog(self, self.settings["library"], self.settings["online"],
                                   self.settings["library_view"],
                                   self.settings["parallel_covers"])
            dialog.checked.connect(lambda row: self.on_checked(dialog.games[row]))
            dialog.renamed.connect(self.on_renamed)
        self.background.remove(dialog)
        dialog.set_online(self.settings["online"])
        dialog.wall.parallel = self.settings["parallel_covers"]
        dialog.export_result = dialog.restore_game = None
        dialog.export_games = []
        dialog.exec()
        if (dialog.folder, dialog.view) != (self.settings["library"],
                                            self.settings["library_view"]):
            self.settings.update(library=dialog.folder, library_view=dialog.view)
            self.save_settings()
        self.refresh_pictures()
        self.load_games()
        if result := dialog.export_result:
            self.open_window(ExportDialog, lambda: ExportDialog(self, result,
                                                                self.settings["online"]))
        if dialog.export_games:
            self.open_copies_window(dialog.games, dialog.export_games)
        if dialog.restore_game:
            self.open_restore(dialog.restore_game)

    def on_checked(self, game: Game) -> None:
        """The library checked this game."""
        if game.outcome:
            self.remember(game.as_dump(), game.outcome)
            self.show_home()

    def on_renamed(self, moved: dict[Path, Path]) -> None:
        """The results with the old names are gone. The folder is read again after this."""
        for key in [key for key, game in self.finished.items() if game.place in moved]:
            del self.finished[key]
        names = {str(old): str(new) for old, new in moved.items()}
        if names.keys() & set(self.settings["hidden_recent"]):
            self.settings["hidden_recent"] = [
                names.get(name, name) for name in self.settings["hidden_recent"]]
            self.save_settings()
        if self.shown and not self.cancel and moved.keys() & set(self.shown.parts):
            self.shown = None

    def open_restore(self, game: Game | None = None) -> None:
        self.open_window(RestoreDialog, lambda: RestoreDialog(
            self, self.settings["library"], self.settings["online"], game))

    def restore_shown(self) -> None:
        try:
            self.open_restore(open_game(self.on_card.parts[0]))
        except DumpError as error:
            QMessageBox.warning(self, "Cannot Restore the ISO", str(error))

    def idle_dump(self) -> Dump | None:
        """The ISO or dump in the card, if nothing is being written to it."""
        dump = self.on_card
        return dump if dump and not self.cancel and dump.kind == "ISO" else None

    def open_repair(self, dump: Dump | None = None) -> None:
        """Starts with this damaged dump, or the one in the card, and others of the same disc."""
        if dump is None and (shown := self.idle_dump()) and (
                outcome := self.results.get(self.key(shown))) and Finished(shown, outcome).problem:
            dump = shown
        known = [game.dump for game in self.finished.values()] + [
            game.as_dump() for game in self.games] + self.new_dumps
        dumps = {self.key(dump): dump} if dump else {}
        for other in known if dump else ():
            if (other.kind == "ISO" and not other.parts_deleted
                    and (other.header.game_id, other.header.disc_number)
                    == (dump.header.game_id, dump.header.disc_number)):
                dumps.setdefault(self.key(other), other)
        self.open_window(RepairDialog, lambda: RepairDialog(
            self, [d for d in dumps.values() if not d.parts_deleted],
            self.settings["last_folder"], self.settings["online"]))

    def open_diagnose(self) -> None:
        dump = self.idle_dump()
        if dump is None or diagnose.why_not(dump):
            path = self.choose_iso("Choose the ISO to Examine")
            if path is None:
                return
            try:
                dump = from_iso(path)
            except DumpError as error:
                QMessageBox.warning(self, "Cannot Open the ISO", str(error))
                return
            if reason := diagnose.why_not(dump):
                QMessageBox.warning(self, "Cannot Examine This ISO", reason)
                return
        self.open_window(DiagnoseDialog, lambda: DiagnoseDialog(
            self, dump, self.settings["online"]))

    def choose_iso(self, title: str) -> Path | None:
        name, _ = QFileDialog.getOpenFileName(
            self, title, self.settings["library"], "Disc Images (*.iso *.gcm);;All Files (*)")
        return Path(name) if name else None

    def on_allowed(self) -> None:
        """The user turned internet access on from a cover."""
        self.settings["online"] = True
        self.save_settings()

    def save_settings(self) -> None:
        try:
            config.save(self.settings)
        except OSError:
            pass  # the settings still apply until the window closes

    def open_region(self) -> None:
        dump = self.idle_dump()
        result = self.results.get(self.key(dump)) if dump else None
        merged = result if isinstance(result, Result) and result.iso.is_file() else None
        self.open_window(RegionDialog, lambda: RegionDialog(
            self, self.settings["last_folder"], self.settings["online"], merged))

    def open_copies(self) -> None:
        """Two activities in one: a small menu under the button."""
        menu = QMenu(self)
        menu.addAction("Export as WBFS or RVZ…").triggered.connect(lambda: self.open_export())
        menu.addAction("Export Several Games…").triggered.connect(
            lambda: self.open_copies_window())
        menu.addAction("Convert Region…").triggered.connect(lambda: self.open_region())
        button = self.activities[5]
        menu.popup(button.mapToGlobal(QPoint(0, button.height())))

    def open_copies_window(self, games: list[Game] | None = None,
                           chosen: list[Path] | None = None) -> None:
        games = self.games if games is None else games
        old = self.background.find(CopiesDialog)
        if not (old and old.busy()) and not any(game.kind == "ISO" for game in games):
            QMessageBox.information(self, "No ISOs in the Library", "This exports the ISOs in the "
                                    "folder with your games. There are none now.")
            return
        self.open_window(CopiesDialog, lambda: CopiesDialog(
            self, games, chosen or [], self.settings["online"]))

    def open_export(self) -> None:
        """Export the ISO in the card, or one that the user chooses."""
        dump = self.idle_dump()
        result = self.results.get(self.key(dump)) if dump else None
        if not isinstance(result, Result):
            path = self.choose_iso("Choose the ISO to Export")
            if path is None:
                return
            result = self.known_result(path)
        if result is None:
            return
        if not result.iso.is_file():
            QMessageBox.warning(self, "Cannot Export", f"{result.iso.name} no longer exists.")
            return
        self.open_window(ExportDialog, lambda: ExportDialog(self, result,
                                                            self.settings["online"]))

    def known_result(self, path: Path) -> Result | None:
        """The checksums of this ISO prove the copy, so without them it is checked first."""
        try:
            game = open_game(path)
        except DumpError as error:
            QMessageBox.warning(self, "Cannot Export", str(error))
            return None
        if game.kind != "ISO" or game.damaged:
            QMessageBox.warning(self, "Cannot Export", "Only an ISO without damage can be "
                                "exported.")
        elif game.record and "md5" in game.record.hashes:
            return Result(path, game.record.hashes, None,
                          RedumpResult(game.record.status, game.record.name), (), game.stamp)
        elif self.cancel:
            QMessageBox.information(self, "Check It First", "This ISO has not been checked yet. Wait "
                                    "until the other games are done, then check it.")
        elif QMessageBox.question(
                self, "Check It First?", f"{path.name} has not been checked yet. An ISO must be "
                "checked before it is exported. Check it now?"
                ) == QMessageBox.StandardButton.Yes:
            self.merge([game.as_dump()])  # its result has the button to export it
        return None

    def open_settings(self) -> None:
        SettingsDialog(self, self.settings).exec()
        self.refresh_pictures()
        self.load_games()

    @staticmethod
    def open_page(address: str) -> None:
        QDesktopServices.openUrl(QUrl(address))

    def open_about(self) -> None:
        AboutDialog(self).exec()

    def open_redump(self) -> None:
        result = self.results.get(self.key(self.on_card))
        if isinstance(result, Result):
            QDesktopServices.openUrl(QUrl(SEARCH_URL.format(sha1=result.hashes["sha1"])))

    def open_output(self) -> None:
        result = self.results.get(self.key(self.on_card))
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
            names.insert(0, self.running.dump.title if self.running else "The games in the queue")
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
