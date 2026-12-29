"""The three steps of a job, each with a mark that changes while it runs."""

import math

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from .widgets import Text

#####################
# Stages and states #
#####################

STAGES = ("merge", "verify", "redump")
OK, WARN, BAD, TODO = "#2e9e5b", "#d08700", "#d64545", "#8a8f98"
# state: (color, name read by screen readers)
STATES = {"todo": (TODO, "Not started"), "running": ("", "Running"), "ok": (OK, "Done"),
          "warn": (WARN, "Not certain"), "bad": (BAD, "Failed")}


def progress_states(stage: str, failed: bool) -> list[str]:
    """The three states while a stage runs, or after it failed."""
    now = STAGES.index(stage)
    return ["ok"] * now + ["bad" if failed else "running"] + ["todo"] * (2 - now)


########################
# The mark of one step #
########################

class Mark(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(22, 16)
        self.state = "todo"
        self.clock = QElapsedTimer()
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self.update)
        self.set("todo")

    def set(self, state: str) -> None:
        self.setAccessibleName(STATES[state][1])
        if state == "running" and self.state != "running":
            self.clock.start()
            self.timer.start()
        elif state != "running":
            self.timer.stop()
        self.state = state
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.state == "running":
            p.setPen(Qt.PenStyle.NoPen)
            for n in range(3):
                # One wave runs through the dots, from left to right.
                wave = 0.5 + 0.5 * math.sin(self.clock.elapsed() / 160 - n * 0.9)
                color = self.palette().color(QPalette.ColorRole.Highlight)
                color.setAlphaF(0.45 + 0.55 * wave)
                p.setBrush(color)
                radius = 2.0 + 0.6 * wave
                p.drawEllipse(QPointF(3 + n * 6.5, 8.5 - 2.5 * wave), radius, radius)
            return
        pen = QPen(QColor(STATES[self.state][0]), 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        if self.state == "ok":
            p.drawPolyline([QPointF(4, 8.5), QPointF(7.5, 12), QPointF(14, 4.5)])
        elif self.state == "bad":
            p.drawLine(QPointF(5, 4), QPointF(13, 12))
            p.drawLine(QPointF(13, 4), QPointF(5, 12))
        elif self.state == "warn":
            p.drawLine(QPointF(9, 3), QPointF(9, 8.5))
            p.drawPoint(QPointF(9, 12.7))
        else:
            pen.setWidthF(1.6)
            p.setPen(pen)
            p.drawEllipse(QRectF(5, 4, 8, 8))


#####################
# The list of steps #
#####################

class Steps(QWidget):
    def __init__(self):
        super().__init__()
        self.marks = [Mark() for _ in STAGES]
        self.labels = [Text() for _ in STAGES]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        for mark, label in zip(self.marks, self.labels):
            row = QHBoxLayout()
            row.setSpacing(4)
            row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(label, 1)
            layout.addLayout(row)

    def set(self, states: list[str], texts: list[str]) -> None:
        for mark, label, state, text in zip(self.marks, self.labels, states, texts):
            mark.set(state)
            label.setText(text)
