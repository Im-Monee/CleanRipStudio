"""The colors of every window: some color themes, each with a light and a dark form."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

IMAGES = Path(__file__).parent / "images"
DEFAULT = "blue"
CHOSEN = {False: 0.15, True: 0.11}  # how strong the accent is behind a selected row
BADGE = 0.14  # how strong the color of a result is behind its text

##############
# The themes #
##############

# name: (hue of the grays, how much of it in light and in dark windows,
#        light: buttons, lines and icons; dark: buttons, lines and icons; the glow of a download)
_THEMES = {
    "Blue": (215, 16, 12, "#1976c9", "#1569b5", "#1f75c4", "#62b3f5", "#8b6cf6"),
    "Ocean": (188, 34, 28, "#0b7285", "#0b6b7c", "#0e7a8d", "#4cc3d9", "#3d7de9"),
    "Forest": (135, 26, 20, "#2b7a43", "#27703d", "#2f7d47", "#74cc8b", "#c2b63b"),
    "Honey": (42, 62, 24, "#f2b632", "#855800", "#eeb02c", "#f3c052", "#ef7f3a"),
    "Sunset": (20, 56, 22, "#c2490f", "#ad400c", "#c04d16", "#ff9d66", "#d9508a"),
    "Cherry": (342, 48, 22, "#c81e54", "#b81a4c", "#c9285b", "#ff86a8", "#a45cf0"),
    "Dark Red": (2, 30, 30, "#8f1d1d", "#8f1d1d", "#a32424", "#f48a80", "#e08a2e"),
    "Lavender": (262, 46, 22, "#7048c6", "#6841ba", "#7a55cc", "#b79df5", "#e06cc0"),
    "Mocha": (28, 32, 20, "#7a5236", "#724c31", "#8a6043", "#d9ae8b", "#d98b3a"),
    "Graphite": (220, 4, 3, "#4a5160", "#454c5a", "#5b6374", "#b6bdca", "#7f8aa0"),
}
NAMES = {name.lower().replace(" ", "-"): name for name in _THEMES}  # saved name: shown name

# The results have the same colors in every theme, so a red theme does not look like an error.
_STATES = {False: dict(ok="#17653a", warn="#7d4f00", bad="#b01f1f", todo="#535a66"),
           True: dict(ok="#6ddb9b", warn="#f3bd55", bad="#ffa39d", todo="#b3bac6")}


def _gray(hue: int, saturation: float, light: float) -> str:
    return QColor.fromHslF(hue / 360, saturation / 100, light / 100).name()


def contrast(one: str | QColor, two: str | QColor) -> float:
    """How easy one color is to read on the other, from 1 to 21. Texts need 4.5 (WCAG)."""
    def light(color: QColor) -> float:
        parts = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
                 for value in (color.redF(), color.greenF(), color.blueF())]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    low, high = sorted((light(QColor(one)), light(QColor(two))))
    return (high + 0.05) / (low + 0.05)


def mix(front: str | QColor, back: str | QColor, part: float) -> QColor:
    """The color of front with this opacity on back."""
    a, b = QColor(front), QColor(back)
    return QColor.fromRgbF(*(x * part + y * (1 - part) for x, y in (
        (a.redF(), b.redF()), (a.greenF(), b.greenF()), (a.blueF(), b.blueF()))))


def colors(name: str, dark: bool) -> dict[str, str]:
    """fill is behind texts, with on for the text. accent is for lines and icons."""
    hue, light, deep, *looks, glow = _THEMES[NAMES.get(name, NAMES[DEFAULT])]
    fill, accent = looks[2:] if dark else looks[:2]
    if dark:
        c = dict(window=_gray(hue, deep, 13), base=_gray(hue, deep, 17.5),
                 button=_gray(hue, deep, 21), border=_gray(hue, deep, 28),
                 muted=_gray(hue, deep * 0.6, 70), text=_gray(hue, deep * 0.6, 93))
    else:
        c = dict(window=_gray(hue, light, 96), base="#ffffff", button="#ffffff",
                 border=_gray(hue, light * 0.8, 86), muted=_gray(hue, min(light, 14), 37),
                 text=_gray(hue, min(light, 18), 14))
    on = "#ffffff" if contrast("#ffffff", fill) >= 4.5 else "#1f1a10"
    chosen = mix(accent, c["base"], CHOSEN[dark]).name()
    return {**c, "fill": fill, "accent": accent, "on": on, "glow": glow, "chosen": chosen,
            **_STATES[dark]}


##################
# The one in use #
##################

_now = colors(DEFAULT, False)


def color(key: str, opacity: float = 1) -> QColor:
    """A color of the theme in use, for what is not drawn by the style sheet."""
    found = QColor(_now[key])
    found.setAlphaF(opacity)
    return found


def is_dark(app: QApplication, mode: str) -> bool:
    """mode is "light", "dark", or "system"."""
    if mode in ("light", "dark"):
        return mode == "dark"
    return app.styleHints().colorScheme() == Qt.ColorScheme.Dark


def apply(app: QApplication, name: str, mode: str) -> None:
    """Use these colors in every window."""
    global _now
    c = _now = colors(name, is_dark(app, mode))
    palette, roles = QPalette(), QPalette.ColorRole
    for role, key in ((roles.Window, "window"), (roles.Base, "base"), (roles.Text, "text"),
                      (roles.WindowText, "text"), (roles.Button, "button"),
                      (roles.ButtonText, "text"), (roles.AlternateBase, "window"),
                      (roles.Highlight, "fill"), (roles.HighlightedText, "on"),
                      (roles.PlaceholderText, "muted"), (roles.Link, "accent"),
                      (roles.ToolTipBase, "base"), (roles.ToolTipText, "text")):
        palette.setColor(role, QColor(c[key]))
    for role in (roles.Text, roles.WindowText, roles.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(c["muted"]))
    app.setPalette(palette)
    app.setStyleSheet(_style(c))
    if app.font().family() == "Inter":
        # A new style sheet brings back the Windows font for lists, menus and messages.
        app.setFont(app.font())


def _style(c: dict[str, str]) -> str:
    check = (IMAGES / ("check.svg" if c["on"] == "#ffffff" else "check-dark.svg")).as_posix()
    arrow = (IMAGES / "arrow.svg").as_posix()
    return f"""
        QPushButton {{ background: {c['button']}; border: 1px solid {c['border']};
            border-radius: 6px; padding: 7px 14px; }}
        QPushButton:hover, QPushButton:focus {{ border-color: {c['accent']}; }}
        QPushButton#primary {{ background: {c['fill']}; color: {c['on']}; font-weight: 600;
            border-color: {c['fill']}; }}
        QPushButton#primary:focus, QPushButton#primary:hover {{ border-color: {c['text']}; }}
        QPushButton:disabled, QPushButton#primary:disabled {{ background: {c['window']};
            color: {c['muted']}; border-color: {c['border']}; }}
        QPushButton#left {{ border-top-right-radius: 0; border-bottom-right-radius: 0; }}
        QPushButton#middle {{ border-radius: 0; border-left: none; border-right: none; }}
        QPushButton#right {{ border-top-left-radius: 0; border-bottom-left-radius: 0; }}
        QPushButton#left:checked, QPushButton#middle:checked, QPushButton#right:checked {{
            background: {c['fill']}; border-color: {c['fill']}; color: {c['on']}; }}
        QMenuBar {{ background: {c['window']}; border-bottom: 1px solid {c['border']};
            padding: 3px 12px; }}
        QMenuBar::item {{ background: transparent; border-radius: 4px; padding: 5px 10px; }}
        QMenuBar::item:selected {{ background: {c['border']}; color: {c['text']}; }}
        QMenuBar QPushButton {{ padding: 3px 12px; }}
        QMenu {{ background: {c['base']}; border: 1px solid {c['border']}; padding: 5px; }}
        QMenu::item {{ border-radius: 4px; padding: 6px 28px 6px 14px; }}
        QMenu::item:selected {{ background: {c['fill']}; color: {c['on']}; }}
        QMenu::item:disabled {{ background: transparent; color: {c['muted']}; }}
        QLabel#group {{ color: {c['muted']}; font-weight: 600; padding: 5px 14px 3px 11px; }}
        QMenu::separator {{ background: {c['border']}; height: 1px; margin: 5px 8px; }}
        QLineEdit {{ background: {c['base']}; border: 1px solid {c['border']};
            border-radius: 6px; padding: 6px 8px; }}
        QComboBox {{ background: {c['button']}; border: 1px solid {c['border']};
            border-radius: 6px; padding: 6px 8px 6px 10px; }}
        QComboBox:hover, QComboBox:focus {{ border-color: {c['accent']}; }}
        QComboBox:disabled {{ background: {c['window']}; color: {c['muted']}; }}
        QComboBox::drop-down {{ border: none; width: 24px; }}
        QComboBox::down-arrow {{ image: url("{arrow}"); width: 12px; height: 12px; }}
        QComboBox QAbstractItemView {{ background: {c['base']}; border: 1px solid {c['border']};
            selection-background-color: {c['fill']}; selection-color: {c['on']}; }}
        QCheckBox::indicator, QTableWidget::indicator, QTreeWidget::indicator {{
            background: {c['base']}; border: 1px solid {c['muted']};
            border-radius: 3px; width: 14px; height: 14px; }}
        QCheckBox::indicator:checked, QTableWidget::indicator:checked,
        QTreeWidget::indicator:checked {{ background: {c['fill']}; border-color: {c['fill']};
            image: url("{check}"); }}
        QCheckBox::indicator:focus {{ border: 2px solid {c['accent']}; width: 12px;
            height: 12px; }}
        QCheckBox::indicator:checked:focus {{ border-color: {c['text']}; }}
        QTableWidget {{ border: 1px solid {c['border']}; border-radius: 6px; outline: 0;
            selection-background-color: transparent; }}
        QTableWidget::item {{ padding: 4px 8px; }}
        QTableWidget::item:selected {{ background: {c['chosen']}; color: {c['text']}; }}
        QWidget#divider {{ background: {c['border']}; }}
        QPushButton#tool {{ background: transparent; border-color: transparent;
            padding: 7px 12px; }}
        QPushButton#tool:hover:enabled {{ background: {c['button']}; border-color: {c['border']}; }}
        QPushButton#tool:focus {{ border-color: {c['accent']}; }}
        QPushButton#link {{ background: transparent; border: 1px solid transparent; padding: 0 4px;
            color: {c['accent']}; }}
        QPushButton#link:hover, QPushButton#link:focus {{ border-color: {c['accent']}; }}
        QPushButton#page {{ background: transparent; border-color: transparent; text-align: left;
            padding: 9px 12px; }}
        QPushButton#page:hover {{ background: {c['base']}; }}
        QPushButton#page:focus {{ border-color: {c['accent']}; }}
        QPushButton#page:checked {{ background: {c['chosen']}; font-weight: 600; }}
        QPushButton#start, QPushButton#found {{ background: {c['base']}; border-radius: 10px; }}
        QPushButton#found {{ border: 2px solid {c['accent']}; }}
        QHeaderView::section {{ background: {c['window']}; color: {c['muted']}; border: none;
            border-bottom: 1px solid {c['border']}; padding: 7px 8px; }}
        QProgressBar {{ background: {c['base']}; border: 1px solid {c['border']};
            border-radius: 6px; text-align: center; min-height: 20px; }}
        QProgressBar#slim {{ min-height: 0; }}
        QListWidget, QTreeWidget {{ border: 1px solid {c['border']}; border-radius: 6px; }}
        QTreeWidget {{ outline: 0; }}
        QTreeWidget::item {{ padding: 5px 4px; }}
        QTreeWidget::item:selected {{ background: {c['chosen']}; color: {c['text']}; }}
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 4px;
            min-height: 30px; margin: 1px; }}
        QScrollBar::handle:vertical:hover {{ background: {c['muted']}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
        QLabel#title {{ font-size: 17px; font-weight: 600; }}
        QLabel#heading {{ font-size: 15px; font-weight: 600; }}
        QLabel#name {{ font-weight: 600; }}
        QLabel#muted {{ color: {c['muted']}; }}
        QLabel#maker {{ background: {c['fill']}; color: {c['on']}; font-weight: 600;
            border-radius: 12px; padding: 5px 16px; }}
        QFrame#card {{ background: {c['base']}; border: 1px solid {c['border']};
            border-radius: 8px; }}
    """
