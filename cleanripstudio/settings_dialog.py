"""The settings: some pages, each with a few choices. Every change is saved at once."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialogButtonBox, QFrame, QGridLayout,
                               QHBoxLayout, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from . import records, themes
from .dump import file_size, plural
from .home import icon
from .online import delete_art, saved_art
from .packs_dialog import PacksDialog
from .widgets import Dialog, Switch, Text


OFFLINE = "Internet access is off."


class ThemeButton(QPushButton):
    """A small window in the colors of a theme, with its name."""

    def __init__(self, key: str):
        super().__init__(themes.NAMES[key])
        self.key, self.dark = key, False
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        return QSize(94, 92)

    def paintEvent(self, _event) -> None:
        c = themes.colors(self.key, self.dark)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        place = QRectF(3, 3, self.width() - 6, 60)
        shape = QPainterPath()
        shape.addRoundedRect(place, 7, 7)
        p.fillPath(shape, QColor(c["window"]))
        p.setPen(Qt.PenStyle.NoPen)

        def bar(x: float, y: float, width: float, height: float, color: str) -> None:
            p.setBrush(QColor(c[color]))
            p.drawRoundedRect(QRectF(x, y, width, height), 2, 2)
        bar(12, 12, 40, 42, "base")
        bar(12, 21, 40, 10, "chosen")
        for y, width in ((14, 24), (24, 30), (34, 20), (43, 27)):
            bar(16, y, width, 4, "text" if y == 24 else "muted")
        bar(58, 14, 22, 4, "text")
        bar(58, 23, 16, 4, "accent")
        bar(58, 42, 24, 12, "fill")
        bar(63, 46.5, 14, 3, "on")
        active = self.isChecked() or self.underMouse() or self.hasFocus()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(themes.color("accent" if active else "border"),
                      2.5 if self.isChecked() else 1.2))
        p.drawPath(shape)
        if self.isChecked():
            middle = QPointF(place.right() - 9, place.top() + 9)
            p.setPen(QPen(themes.color("base"), 1.5))
            p.setBrush(themes.color("fill"))
            p.drawEllipse(middle, 8, 8)
            p.setPen(QPen(themes.color("on"), 1.8, c=Qt.PenCapStyle.RoundCap,
                          j=Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline([middle + QPointF(*point) for point in ((-3.4, 0.2), (-1, 2.7),
                                                                 (3.4, -2.4))])
        p.setFont(self.font())
        p.setPen(themes.color("text"))
        p.drawText(QRectF(0, 66, self.width(), 24), Qt.AlignmentFlag.AlignCenter, self.text())


class Card(QFrame):
    """Rows with a name and a note on the left, and the choice on the right."""

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(18, 16, 18, 16)
        self.column.setSpacing(14)

    def add(self, name: str, note: str | Text, control: QWidget) -> None:
        if self.column.count():
            line = QWidget()
            line.setObjectName("divider")
            line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            line.setFixedHeight(1)
            self.column.addWidget(line)
        texts, row = QVBoxLayout(), QHBoxLayout()
        texts.setSpacing(4)
        texts.addWidget(Text(name, "name"))
        texts.addWidget(Text(note, "muted") if isinstance(note, str) else note)
        row.setSpacing(24)
        row.addLayout(texts, 1)
        row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        if not isinstance(control, QComboBox):
            control.setAccessibleName(name)
        control.setAccessibleDescription(note if isinstance(note, str) else note.text())
        self.column.addLayout(row)


class SettingsDialog(Dialog):
    WIDTH = 780

    def __init__(self, parent: QWidget, settings: dict):
        super().__init__(parent, "Settings", "How the program looks and what it may do by "
                         "itself. Every change is saved at once.")
        self.main, self.settings = parent, settings
        self.menu, self.pages = QVBoxLayout(), QStackedWidget()
        self.menu.setSpacing(4)
        self.tabs: list[tuple[QPushButton, str]] = []
        group = QButtonGroup(self)
        for number, (name, drawing, page) in enumerate((
                ("Appearance", "palette", self.appearance()),
                ("Covers and Discs", "picture", self.covers()),
                ("Internet and Results", "globe", self.page(self.internet(), self.jobs(),
                                                                self.results())))):
            button = QPushButton("  " + name)
            button.setObjectName("page")
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setFixedWidth(184)
            button.clicked.connect(lambda _=False, n=number: self.pages.setCurrentIndex(n))
            group.addButton(button)
            self.menu.addWidget(button)
            self.tabs.append((button, drawing))
            self.pages.addWidget(page)
        self.menu.addStretch()
        self.tabs[0][0].setChecked(True)
        body = QHBoxLayout()
        body.setSpacing(20)
        body.addLayout(self.menu)
        body.addWidget(self.pages, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self.column.addLayout(body)
        self.column.addWidget(buttons)
        self.show_colors()

    #############
    # The pages #
    #############

    @staticmethod
    def page(*cards: QWidget) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        for card in cards:
            column.addWidget(card)
        column.addStretch()
        return page

    def appearance(self) -> QWidget:
        modes = QWidget()
        row = QHBoxLayout(modes)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.modes: dict[str, QPushButton] = {}
        group = QButtonGroup(self)
        for name, value, place in (("System", "system", "left"), ("Light", "light", "middle"),
                                   ("Dark", "dark", "right")):
            button = QPushButton(name)
            button.setObjectName(place)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, value=value: self.change_look("theme", value))
            group.addButton(button)
            row.addWidget(button)
            self.modes[value] = button
        self.modes.get(self.settings["theme"], self.modes["system"]).setChecked(True)
        first = Card()
        first.add("Light or Dark", "System follows the choice of your computer.", modes)

        second = Card()
        second.column.addWidget(Text("Color Theme", "name"))
        second.column.addWidget(Text("The colors of every window. Each theme has a light and a "
                                     "dark form.", "muted"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(10)
        self.looks: dict[str, ThemeButton] = {}
        group = QButtonGroup(self)
        for number, key in enumerate(themes.NAMES):
            look = self.looks[key] = ThemeButton(key)
            look.setAutoDefault(False)
            look.clicked.connect(lambda _=False, key=key: self.change_look("color", key))
            group.addButton(look)
            grid.addWidget(look, number // 5, number % 5)
        self.looks.get(self.settings["color"], self.looks[themes.DEFAULT]).setChecked(True)
        second.column.addLayout(grid)
        return self.page(first, second)

    def covers(self) -> QWidget:
        self.parallel = QComboBox()
        self.parallel.setAccessibleName("Downloads at the same time")
        choices = [(f"{n} at a Time", n) for n in (2, 4, 8, 16)]
        for label, value in (("One at a Time", 1), *choices, ("All at Once", 0)):
            self.parallel.addItem(label, value)
        self.parallel.setCurrentIndex(max(0, self.parallel.findData(
            self.settings["parallel_covers"])))
        self.parallel.currentIndexChanged.connect(
            lambda: self.change("parallel_covers", self.parallel.currentData()))
        # Above the buttons that do not work without the internet.
        self.offline = QFrame()
        self.offline.setObjectName("card")
        row = QHBoxLayout(self.offline)
        row.setContentsMargins(18, 12, 18, 12)
        row.setSpacing(24)
        self.offline_note = Text("Internet access is off, so nothing can be downloaded.", "name")
        allow = QPushButton("Turn It On")
        allow.setAutoDefault(False)
        allow.clicked.connect(lambda: self.online.setChecked(True))
        row.addWidget(self.offline_note, 1)
        row.addWidget(allow)
        self.offline.setVisible(not self.settings["online"])
        first = Card()
        first.add("Downloads at the Same Time", "How many covers the library downloads together. If "
                  "many are asked for at once, GameTDB may refuse some; they can be tried again.",
                  self.parallel)
        self.pack_buttons = []
        for name, system, size in (("Wii", "wii", 500), ("GameCube", "gc", 250)):
            button = QPushButton("Download…")
            button.setAutoDefault(False)
            button.setEnabled(self.settings["online"])
            button.setToolTip("" if self.settings["online"] else OFFLINE)
            button.clicked.connect(lambda _=False, system=system: self.get_all(system))
            self.pack_buttons.append(button)
            first.add(f"Everything for {name}", f"Every {name} cover and disc that GameTDB has, "
                      f"about {size}\u00a0MB. The exact size is shown before the download starts.",
                      button)
        self.pictures_button = QPushButton("Delete All")
        self.pictures_button.setAutoDefault(False)
        self.pictures_button.clicked.connect(lambda: self.delete_pictures())
        self.pictures_note = Text(style="muted")
        self.count_pictures()
        first.add("Saved Covers and Discs", self.pictures_note, self.pictures_button)
        return self.page(self.offline, first)

    def results(self) -> QWidget:
        self.keep = Switch(self.settings["keep_results"])
        self.keep.toggled.connect(self.change_keep)
        self.results_note, self.results_size = Text(style="muted"), Text(style="muted")
        self.count_results()
        self.reset_button = QPushButton("Ask Again")
        self.reset_button.setAutoDefault(False)
        self.reset_button.clicked.connect(lambda: self.reset())
        self.parts_note = Text(style="muted")
        self.show_parts()
        card = Card()
        card.add("Keep the Redump Results", self.results_note, self.keep)
        card.column.addWidget(self.results_size)
        card.add("Parts of a Finished Game", self.parts_note, self.reset_button)
        return card

    def internet(self) -> QWidget:
        self.online = Switch(self.settings["online"])
        self.online.toggled.connect(self.change_online)
        card = Card()
        card.add("Allow Internet Access", "For the covers, the Redump list, nodtool, and the "
                 "notice of new versions. Without it, the program uses what it saved before.",
                 self.online)
        return card

    def jobs(self) -> QWidget:
        self.notify = Switch(self.settings["notify"])
        self.notify.toggled.connect(lambda on: self.change("notify", on))
        card = Card()
        card.add("Tell Me When a Long Job Ends", "Shows a message if you are using another "
                 "program. During a job, the computer does not go to sleep by itself.", self.notify)
        return card

    ###########
    # Changes #
    ###########

    def change(self, name: str, value: object) -> None:
        self.settings[name] = value
        self.main.save_settings()

    def change_look(self, name: str, value: str) -> None:
        self.change(name, value)
        self.main.use_theme()
        self.show_colors()
        self.fit()

    def show_colors(self) -> None:
        """What the style sheet does not color."""
        for button, drawing in self.tabs:
            button.setIcon(icon(drawing, themes.color("accent").name()))
        self.offline_note.setStyleSheet(f"color: {themes.color('warn').name()}")
        dark = themes.is_dark(self.main.app, self.settings["theme"])
        for look in self.looks.values():
            look.dark = dark
            look.update()

    def change_online(self, on: bool) -> None:
        self.change("online", on)
        for button in self.pack_buttons:
            button.setEnabled(on)
            button.setToolTip("" if on else OFFLINE)
        self.offline.setVisible(not on)
        self.fit()

    def get_all(self, system: str) -> None:
        self.main.open_window(PacksDialog, lambda: PacksDialog(self.main, system))
        self.count_pictures()
        self.fit()

    def reset(self) -> None:
        self.change("delete_parts", "ask")
        self.show_parts()
        self.fit()

    def show_parts(self) -> None:
        saved = self.settings["delete_parts"]
        self.reset_button.setEnabled(saved != "ask")
        self.parts_note.setText({
            "ask": "The program asks before it deletes the parts of a perfect copy.",
            "delete": "They are deleted without a question if the game is a perfect copy.",
            "keep": "They are always kept without a question."}[saved])

    def change_keep(self, on: bool) -> None:
        records.keep_results(on)
        self.change("keep_results", on)
        self.count_results()
        self.fit()

    def count_results(self) -> None:
        """The same file has the checksums, which are always kept."""
        self.results_size.setText(f"Space used now: {file_size(records.size())}")
        self.results_note.setText(
            "The results stay when the program closes." if self.keep.isChecked() else
            "The results are deleted when the program closes. Only the checksums stay because "
            "Verify Files needs them.")

    def count_pictures(self) -> None:
        sizes = [path.stat().st_size for path in saved_art()]
        self.pictures_button.setEnabled(bool(sizes))
        self.pictures_note.setText(
            f"{plural(len(sizes), 'picture')} from GameTDB, {file_size(sum(sizes))}. You can "
            "download them again." if sizes else "No covers or discs from GameTDB are saved.")

    def delete_pictures(self) -> None:
        delete_art()  # at once, like the other choices
        self.count_pictures()
        self.fit()
