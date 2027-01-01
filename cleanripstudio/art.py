"""The logo, the covers in 3D, and the pictures with an animation while they load."""

import functools
import math
import threading

from PySide6.QtCore import QElapsedTimer, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QConicalGradient, QFont, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPalette, QPen, QPixmap, QPolygonF, QTextOption,
                           QTransform)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QWidget

from . import themes
from .dump import DiscHeader
from .online import COVER_KINDS, DISC_KINDS, find_art, saved_kind

#####################
# Colors and timing #
#####################

FADE = 350  # ms


def _alpha(color: QColor, value: float) -> QColor:
    color = QColor(color)
    color.setAlphaF(value)
    return color


############
# The logo #
############

class LogoView(QLabel):
    """The logo, scaled once for the screen it is on so that it stays sharp."""

    def __init__(self, path: str, width: int):
        super().__init__()
        self.picture = QPixmap(path)
        self.scaled = QPixmap()
        self.logo_width = width
        if not self.picture.isNull():
            height = width * self.picture.height() / self.picture.width()
            # One spare pixel, because paintEvent may move the logo by part of a pixel.
            self.setFixedSize(width + 1, math.ceil(height) + 1)
        self.setAccessibleName("CleanRip Studio")

    def paintEvent(self, _event) -> None:
        if self.picture.isNull():
            return
        ratio = self.devicePixelRatioF()
        if self.scaled.isNull() or self.scaled.devicePixelRatio() != ratio:
            self.scaled = self.picture.scaledToWidth(
                round(self.logo_width * ratio), Qt.TransformationMode.SmoothTransformation)
            self.scaled.setDevicePixelRatio(ratio)
        # At 150% a widget can start in the middle of a pixel, which would blur the logo.
        corner = self.mapTo(self.window(), QPointF(0, 0)) * ratio
        QPainter(self).drawPixmap(QPointF(math.ceil(corner.x()) - corner.x(),
                                          math.ceil(corner.y()) - corner.y()) / ratio,
                                  self.scaled)


###########################################################################
# The case in 3D                                                          #
# Measured on the 3D covers of GameTDB, in their pixels (176 x 248).      #
# Those have "USB Loader" on the spine, so this draws the same case with  #
# the spine and the front of the real cover.                              #
###########################################################################

CASE = (176, 248)
CASE_SCALE = 3  # about the size of the large scans
SPINE_WIDTH, FRONT_WIDTH = 52 / 680, 486 / 680  # on the scan, for a height of 1


def _corners(*points: tuple[float, float]) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in points])


OUTLINE = _corners((9, 8.9), (15.8, 3.9), (166, 13.38), (166, 220.78), (16.2, 235.12), (9, 228.55))
FRONT = _corners((16.55, 6.66), (162.75, 16.5), (162.7, 217.4), (16.5, 232))
SPINE = _corners((9, 11), (16.55, 6.66), (16.5, 232), (9, 227.4))
INNER = _corners((9.7, 9.23), (16.03, 4.62), (165.3, 14.04), (165.3, 220.14), (16.4, 234.39),
                 (9.7, 228.24))  # for a pen of 1.4
SPINE_SHADE = _corners((10, 10.43), (16.55, 6.66), (16.5, 232), (10, 228))
EDGE = _corners((9, 10.6), (16.5, 6.2), (163.3, 16), (163.3, 217.9), (16.5, 232.5), (9, 227.8))
SHADOW_OPACITY, SHADOW_DOWN = 0.557, 5.3
# Mixing the shadow with itself, moved by each of these pixels, blurs it by 4.45 case pixels.
SHADOW_STEPS = 16, -14, 10, -8, -8, 4, 2, -3
# The plastic, the line around the paper, and the plastic of the spine.
WHITE = QColor(245, 245, 245), QColor(222, 222, 222), QColor(233, 233, 233)
BLACK = QColor(18, 18, 18), QColor(0, 0, 0), QColor(4, 4, 4)
RED = QColor(195, 28, 28), QColor(148, 26, 26), QColor(177, 28, 28)


def _canvas() -> QImage:
    image = QImage(CASE[0] * CASE_SCALE, CASE[1] * CASE_SCALE,
                   QImage.Format.Format_RGBA64_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    return image


def _case_painter(image: QImage) -> QPainter:
    p = QPainter(image)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(CASE_SCALE, CASE_SCALE)
    p.setPen(Qt.PenStyle.NoPen)
    return p


@functools.cache
def _shadow() -> QImage:
    """The soft shadow, the same for every case."""
    image = _canvas()
    p = _case_painter(image)
    p.setBrush(QColor("black"))
    p.drawPolygon(OUTLINE.translated(0, SHADOW_DOWN))
    p.end()
    for step in SHADOW_STEPS:
        for x, y in ((step, 0), (0, step)):
            sharp, image = image, image.copy()
            p = QPainter(image)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            p.setOpacity(0.5)
            p.drawImage(x, y, sharp)
            p.end()
    return image


def _plastic(spine: QImage, black: bool) -> tuple[QColor, QColor, QColor]:
    """Most Wii cases are white. The spine shows the few that are red or black."""
    if black:
        return BLACK
    if not spine.isNull():
        small = spine.scaled(8, 64, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        colors = [small.pixelColor(x, y) for x in range(8) for y in range(64)]
        red, green, blue = (sorted(channel)[len(colors) // 2] for channel in
                            zip(*((c.red(), c.green(), c.blue()) for c in colors)))
        if max(red, green, blue) < 60:
            return BLACK
        if red > 150 and max(green, blue) < 90:
            return RED
    return WHITE


def _put(p: QPainter, picture: QImage, place: QPolygonF) -> None:
    """Draw a flat picture in perspective."""
    box = place.boundingRect().size() * CASE_SCALE
    # Made smaller first: the perspective alone would skip pixels.
    picture = picture.scaled(math.ceil(box.width()), math.ceil(box.height()),
                             Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    p.save()
    width, height = picture.width(), picture.height()
    flat = _corners((0, 0), (width, 0), (width, height), (0, height))
    p.setTransform(QTransform.quadToQuad(flat, place), True)
    p.drawImage(0, 0, picture)
    p.restore()


def case_image(cover: QImage, black: bool) -> QImage:
    """Draw the case from the whole paper (back, spine and front) or from a front alone."""
    front, spine = cover, QImage()
    if cover.width() > cover.height():
        width, height = cover.width(), cover.height()
        left = width - round(FRONT_WIDTH * height)
        thick = round(SPINE_WIDTH * height)
        front = cover.copy(left, 0, width - left, height)
        spine = cover.copy(left - thick, 0, thick, height)
    plastic, line, side = _plastic(spine, black)
    image = _canvas()
    p = _case_painter(image)
    p.save()
    p.resetTransform()
    p.setOpacity(SHADOW_OPACITY)
    p.drawImage(0, 0, _shadow())
    p.restore()
    # The soft corners on the right.
    p.setPen(QPen(plastic, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.setBrush(plastic)
    p.drawPolygon(INNER)
    p.setBrush(side)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPolygon(SPINE)
    if not spine.isNull():
        _put(p, spine, SPINE)
        p.setBrush(QColor(0, 0, 0, 22))  # the side is a little darker
        p.drawPolygon(SPINE_SHADE)
    _put(p, front, FRONT)
    p.setPen(QPen(line, 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(EDGE)
    p.end()
    return image


def case_picture(cover: QImage, black: bool) -> QPixmap:
    return QPixmap.fromImage(case_image(cover, black))


####################################################
# A place without its picture                      #
# States: "offer", "off", "loading" or "missing".  #
# "off" is an offer that needs internet access.    #
####################################################

OFF = "Internet access is off. Click to turn it on."
NO_COVER = "No cover available"


def _place(rect: QRectF, disc: bool) -> QRectF:
    return rect.adjusted(7, 7, -7, -7) if disc else rect.adjusted(12, 6, -12, -6)


def arrow_place(rect: QRectF, disc: bool = False) -> tuple[QPointF, float]:
    """The center and the radius of the arrow that offers a download."""
    area = _place(rect, disc)
    return (area.center() if disc else area.center() - QPointF(0, 12)), area.width() * 0.17


def draw_empty(p: QPainter, rect: QRectF, palette: QPalette, state: str, active: bool,
               time: float, disc: bool = False, title: str = "") -> None:
    """active lights up the arrow. time is in seconds, for the animation."""
    text = palette.color(QPalette.ColorRole.WindowText)
    area, shape = _place(rect, disc), QPainterPath()
    if disc:
        hole = area.width() * 0.13
        shape.addEllipse(area)
        shape.addEllipse(area.center(), hole, hole)
    else:
        shape.addRoundedRect(area, 10, 10)
    p.fillPath(shape, _alpha(text, 0.07))
    p.setPen(QPen(_alpha(text, 0.16), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(shape)
    if state == "loading":
        _draw_loading(p, area, shape, palette, time, disc)
    elif state in ("offer", "off"):
        _draw_offer(p, rect, palette, active, disc, state == "off")
    elif disc:
        p.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
        p.drawText(area.adjusted(0, area.height() * 0.45, 0, 0), Qt.AlignmentFlag.AlignCenter,
                   "No disc art")
    else:
        _draw_name(p, area, palette, title)


def draw_small_empty(p: QPainter, rect: QRectF, palette: QPalette, state: str, active: bool,
                     time: float, title: str = "") -> None:
    """The same for a small cover. Only the largest ones have room for words."""
    text = palette.color(QPalette.ColorRole.WindowText)
    area, shape = rect.adjusted(2, 1.5, -2, -1.5), QPainterPath()
    shape.addRoundedRect(area, 5, 5)
    p.fillPath(shape, _alpha(text, 0.07))
    p.setPen(QPen(_alpha(text, 0.16), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(shape)
    if state == "loading":
        _draw_loading(p, area, shape, palette, time, False, small=True)
    elif state in ("offer", "off"):
        center, radius = area.center(), min(area.width() * 0.32, 22)
        _draw_arrow(p, center, radius, active, off=state == "off")
        if state == "off" and area.width() > 90:
            p.setPen(themes.color("text" if active else "muted"))
            p.drawText(QRectF(area.left(), center.y() + radius + 6, area.width(), 20),
                       Qt.AlignmentFlag.AlignCenter, "Internet is off")
    elif state == "missing" and area.width() > 90:
        _draw_name(p, area, palette, title)
    elif state == "missing":
        _draw_no_picture(p, area)


def _draw_name(p: QPainter, area: QRectF, palette: QPalette, title: str) -> None:
    """The name of a game that has no cover, so that it does not look like an error."""
    p.save()
    room = area.adjusted(8, 8, -8, -8)
    wrap = QTextOption(Qt.AlignmentFlag.AlignHCenter)
    wrap.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)

    def height(text: str) -> float:
        return p.boundingRect(QRectF(0, 0, room.width(), 1000), text, wrap).height()
    font, name = p.font(), QFont(p.font())
    name.setWeight(QFont.Weight.DemiBold)
    note = height(NO_COVER)
    p.setFont(name)
    while len(title) > 1 and height(title) > room.height() - note - 8:
        title = title.rstrip("…")[:-1].rstrip() + "…"
    used = height(title) + 8 if title else 0
    room.setTop(room.top() + (room.height() - used - note) / 2)
    p.setPen(palette.color(QPalette.ColorRole.WindowText))
    p.drawText(room, title, wrap)
    p.setFont(font)
    p.setPen(themes.color("muted"))
    p.drawText(room.adjusted(0, used, 0, 0), NO_COVER, wrap)
    p.restore()


def _draw_no_picture(p: QPainter, area: QRectF) -> None:
    """An empty picture, for a cover without room for words."""
    size = area.width() * 0.28
    pen = QPen(themes.color("muted"), max(1.2, size * 0.1))
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    at = area.center()
    p.drawRoundedRect(QRectF(at.x() - size, at.y() - size * 0.8, size * 2, size * 1.6), 2, 2)
    p.drawPolyline([at + QPointF(x, y) * size for x, y in (
        (-1, 0.55), (-0.4, -0.1), (0.05, 0.35), (0.4, 0.05), (1, 0.55))])


def _draw_arrow(p: QPainter, center: QPointF, radius: float, active: bool,
                solid: float = 0, off: bool = False) -> None:
    """solid is for an arrow on a picture, which needs a background. off crosses it out."""
    color = "muted" if off else "accent"
    p.setPen(QPen(themes.color(color), 1.5))
    p.setBrush(themes.color("fill") if active and not off
               else themes.color("base", solid) if solid
               else themes.color(color, 0.3 if active else 0.16 if not off else 0.08))
    p.drawEllipse(center, radius, radius)
    front = themes.color("text" if active else "muted") if off else themes.color(
        "on" if active else "accent")
    pen = QPen(front, radius * 0.13)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    def line(*points: tuple[float, float]) -> None:
        p.drawPolyline([center + QPointF(x, y) * radius for x, y in points])
    if off:  # a larger arrow without the tray, so that it can be read below the bar
        line((0, -0.56), (0, 0.54))
        line((-0.42, 0.12), (0, 0.56), (0.42, 0.12))
        pen.setColor(themes.color("warn"))
        pen.setWidthF(radius * 0.16)
        p.setPen(pen)
        line((-0.68, -0.68), (0.68, 0.68))
        return
    line((0, -0.5), (0, 0.2))
    line((-0.3, -0.08), (0, 0.22), (0.3, -0.08))
    line((-0.45, 0.28), (-0.45, 0.5), (0.45, 0.5), (0.45, 0.28))


def _draw_offer(p: QPainter, rect: QRectF, palette: QPalette, active: bool, disc: bool,
                off: bool) -> None:
    """An arrow to a tray, in a circle that lights up under the mouse."""
    area = _place(rect, disc)
    center, radius = arrow_place(rect, disc)
    _draw_arrow(p, center, radius, active, off=off)
    p.setPen(palette.color(QPalette.ColorRole.WindowText if active
                           else QPalette.ColorRole.PlaceholderText))
    top = center.y() + radius + (4 if disc else 12)
    p.drawText(QRectF(area.left(), top, area.width(), 20), Qt.AlignmentFlag.AlignCenter,
               "Internet is off" if off else "Get disc" if disc else "Get cover")


def _draw_loading(p: QPainter, area: QRectF, shape: QPainterPath, palette: QPalette, time: float,
                  disc: bool, small: bool = False) -> None:
    text = palette.color(QPalette.ColorRole.WindowText)
    if disc:
        # A comet running around the edge of a spinning disc.
        angle = -time * 300 % 360
        sheen = QConicalGradient(area.center(), angle * 0.4)
        for stop, value in ((0, 0), (0.12, 0.12), (0.25, 0), (0.5, 0), (0.62, 0.12),
                            (0.75, 0), (1, 0)):
            sheen.setColorAt(stop, _alpha(text, value))
        p.fillPath(shape, sheen)
        comet = QConicalGradient(area.center(), angle)
        comet.setColorAt(0, themes.color("accent"))
        comet.setColorAt(0.3, themes.color("glow", 0.75))
        comet.setColorAt(0.65, themes.color("glow", 0))
        comet.setColorAt(1, themes.color("glow", 0))
        for width, opacity in ((11, 0.2), (4, 1.0)):
            pen = QPen(comet, width)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setOpacity(opacity)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(area)
        p.setOpacity(1)
        head = QPointF(area.center())
        radius = area.width() / 2
        head += QPointF(math.cos(math.radians(angle)) * radius,
                        -math.sin(math.radians(angle)) * radius)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(themes.color("accent", 0.3))
        p.drawEllipse(head, 6, 6)
        p.setBrush(QColor("white"))
        p.drawEllipse(head, 2.6, 2.6)
        return
    # A band of light crossing the case, above a glowing bar.
    p.save()
    p.setClipPath(shape)
    x = area.left() + (time * 0.55 % 1 * 2.4 - 0.7) * area.width()
    half = min(70, area.width() * 0.6)
    band = QLinearGradient(x - half, area.top(), x + half, area.top() + half * 0.85)
    band.setColorAt(0, _alpha(text, 0))
    band.setColorAt(0.5, _alpha(text, 0.13))
    band.setColorAt(1, _alpha(text, 0))
    p.fillRect(area, band)
    p.restore()

    side = area.width() * 0.16 if small else 24
    thick = 4 if small else 6
    track = QRectF(area.left() + side, area.center().y() - thick / 2,
                   area.width() - 2 * side, thick)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_alpha(text, 0.12))
    p.drawRoundedRect(track, 3, 3)
    phase = time * 0.75 % 1
    eased = phase * phase * (3 - 2 * phase)
    length = track.width() * 0.45
    left = track.left() - length + eased * (track.width() + length)
    beam = QLinearGradient(left, 0, left + length, 0)
    beam.setColorAt(0, themes.color("glow", 0))
    beam.setColorAt(0.55, themes.color("glow"))
    beam.setColorAt(1, themes.color("accent"))
    for grow, opacity in ((5, 0.14), (2.5, 0.22), (0, 1.0)):
        limit, light = QPainterPath(), QPainterPath()
        limit.addRoundedRect(track.adjusted(-grow, -grow, grow, grow), 3 + grow, 3 + grow)
        light.addRoundedRect(QRectF(left, track.top(), length, track.height()).adjusted(
            -grow, -grow, grow, grow), 3 + grow, 3 + grow)
        p.setOpacity(opacity)
        p.fillPath(limit.intersected(light), beam)
    p.setOpacity(1)
    if small:
        return
    p.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
    p.drawText(area.adjusted(0, area.height() / 2 + 14, 0, 0),
               Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, "Loading cover")


####################################################################
# Covers and discs                                                 #
# One widget for both, which can offer to download its picture.    #
####################################################################

class ArtView(QWidget):
    """Shows one picture. States: "offer", "off", "loading", "ready" or "missing"."""

    clicked = Signal()  # only if there is an arrow

    def __init__(self, width: int, height: int, disc: bool = False):
        super().__init__()
        self.setFixedSize(width, height)
        self.disc = disc
        self.title = ""  # of the game, for one without a picture
        self.state = "missing"
        self.better = False  # a small arrow offers the whole cover
        self.pixmap = QPixmap()
        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.tick)

    def _set(self, state: str) -> None:
        self.state, self.better = state, False
        self.clock.restart()
        offer = state in ("offer", "off")
        name = "Download the disc" if self.disc else "Download the cover"
        self.setAccessibleName({"offer": name, "loading": "Loading picture", "ready": "Picture",
                                "off": f"{name}. Internet access is off",
                                "missing": "No disc art" if self.disc else NO_COVER}[state])
        self.setToolTip(OFF if state == "off" else f"{name} from GameTDB" if offer else "")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if offer else Qt.FocusPolicy.NoFocus)
        if offer:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()
        if state in ("loading", "ready"):
            self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def load(self) -> None:
        self.pixmap = QPixmap()
        self._set("loading")

    def show_picture(self, pixmap: QPixmap) -> None:
        ratio = self.devicePixelRatioF()
        self.pixmap = pixmap.scaled(self.size() * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
        self.pixmap.setDevicePixelRatio(ratio)
        self._set("ready")

    def show_data(self, data: bytes, system: str) -> None:
        """Show a downloaded picture, a cover as a case in 3D, or that there is none."""
        image = QImage.fromData(data)
        if image.isNull():
            self.show_missing()
        elif self.disc:
            self.show_picture(QPixmap.fromImage(image))
        else:
            self.show_picture(case_picture(image, system == "gc"))

    def offer_better(self, on: bool) -> None:
        """This is only the front of the cover, and the site may have all of it."""
        self.better = on and self.state == "ready"
        if self.better:
            self.setAccessibleName("Download the whole cover")
            self.setToolTip("Download the whole cover from GameTDB")
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def show_missing(self) -> None:
        self._set("missing")

    def show_offer(self, online: bool = True) -> None:
        self._set("offer" if online else "off")

    def can_click(self) -> bool:
        return self.state in ("offer", "off") or self.better

    def mouseReleaseEvent(self, event) -> None:
        if (self.can_click() and event.button() == Qt.MouseButton.LeftButton
                and self.rect().contains(event.position().toPoint())):
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:
        if self.can_click() and event.key() in (
                Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def enterEvent(self, _event) -> None:
        self.update()

    def leaveEvent(self, _event) -> None:
        self.update()

    def tick(self) -> None:
        if self.state == "ready" and self.clock.elapsed() > FADE:
            self.timer.stop()
        if self.isVisible():
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.state == "ready":
            p.setOpacity(min(1.0, self.clock.elapsed() / FADE))
            size = self.pixmap.deviceIndependentSize()
            p.drawPixmap(QPointF((self.width() - size.width()) / 2,
                                 (self.height() - size.height()) / 2), self.pixmap)
            if self.better:
                center = QPointF(self.width() - 28, self.height() - 30)
                _draw_arrow(p, center, 15, self.underMouse() or self.hasFocus(), 0.85)
            return
        draw_empty(p, QRectF(self.rect()), self.palette(), self.state,
                   self.underMouse() or self.hasFocus(), self.clock.elapsed() / 1000, self.disc,
                   self.title)


class Downloads(QObject):
    """The pictures that are being downloaded, whichever window asked for them."""

    arrived = Signal(str, str, str)  # game ID, "cover" or "disc", "ready", "missing" or "offer"
    finished = Signal(str, str)  # the same, after active and missing are up to date
    started = Signal(str, str)
    allowed = Signal()  # the user turned internet access on, to download a picture

    def __init__(self):
        super().__init__()
        self.active: set[tuple[str, str]] = set()
        self.missing: set[tuple[str, str]] = set()  # GameTDB does not have them
        self.arrived.connect(self.on_arrived)

    def on_arrived(self, game_id: str, slot: str, state: str) -> None:
        self.active.discard((game_id, slot))
        if state == "missing":
            self.missing.add((game_id, slot))
        self.finished.emit(game_id, slot)

    def state(self, game_id: str, slot: str, online: bool) -> str:
        """Of a picture that is not saved."""
        key = game_id, slot
        return ("loading" if key in self.active else "missing" if key in self.missing
                else "offer" if online else "off")

    def allow(self, parent: QWidget, what: str) -> bool:
        """Ask to turn on internet access. Every window hears about a yes."""
        yes = QMessageBox.question(
            parent, "Internet Access Is Off", f"Turn on internet access and download {what}?\n\n"
            "This changes Allow Internet Access in Settings, where you can turn it off again."
            ) == QMessageBox.StandardButton.Yes
        if yes:
            self.allowed.emit()
        return yes

    def start(self, header: DiscHeader, slot: str, kinds: tuple[str, ...]) -> None:
        """Download one picture in a thread."""
        self.active.add((header.game_id, slot))
        self.started.emit(header.game_id, slot)

        def work() -> None:
            try:
                find_art(header, kinds, strict=True)
                state = "ready" if saved_kind(header, kinds) not in ("", "front") else "missing"
            except OSError:
                state = "offer"  # the internet failed, so it can be tried again
            try:
                self.arrived.emit(header.game_id, slot, state)
            except RuntimeError:
                pass  # the program was closed
        threading.Thread(target=work, daemon=True).start()


downloads = Downloads()


class GameArt(QWidget):
    """The cover and the disc of a game. Only what the user asks for is downloaded."""

    def __init__(self, cover: tuple[int, int], disc: tuple[int, int]):
        super().__init__()
        self.header = DiscHeader()
        self.online = False
        self.cover, self.disc = ArtView(*cover), ArtView(*disc, disc=True)
        self.slots = {"cover": (self.cover, COVER_KINDS), "disc": (self.disc, DISC_KINDS)}
        self.kinds = {"cover": "", "disc": ""}  # of the pictures that are shown
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        for slot, (view, _) in self.slots.items():
            row.addWidget(view)
            view.clicked.connect(lambda slot=slot: self.download(slot))
        self.setFixedHeight(cover[1])
        downloads.started.connect(self.on_change)
        downloads.finished.connect(self.on_change)
        downloads.allowed.connect(self.on_allowed)

    def on_allowed(self) -> None:
        self.online = True
        self.refresh()

    def show_game(self, header: DiscHeader, online: bool) -> None:
        """Show the saved pictures. The others can be downloaded, if the internet is allowed."""
        self.cover.title = header.title
        same = (header.game_id, header.system) == (self.header.game_id, self.header.system)
        if same and online == self.online:
            return
        self.header, self.online = header, online
        if same:
            self.refresh()
        else:
            for slot in self.slots:
                self.show_saved(slot)

    def show_saved(self, slot: str) -> None:
        view, kinds = self.slots[slot]
        key = self.header.game_id, slot
        kind = self.kinds[slot] = saved_kind(self.header, kinds)
        if key in downloads.active:
            if view.state != "loading":
                view.load()
        elif kind:
            view.show_data(find_art(self.header, kinds, False), self.header.system)
            view.offer_better(kind == "front" and self.online and key not in downloads.missing)
        elif key in downloads.missing:
            view.show_missing()
        else:
            view.show_offer(self.online)

    def refresh(self) -> None:
        """Pictures may be new or deleted. One that is still the same does not move."""
        for slot, (view, kinds) in self.slots.items():
            kind = saved_kind(self.header, kinds)
            if view.state != "ready" or kind != self.kinds[slot] or kind == "front":
                self.show_saved(slot)

    def download(self, slot: str) -> None:
        """Goes on if another game is shown."""
        if not self.online and not downloads.allow(self.window(), f"this {slot}"):
            return
        downloads.start(self.header, slot, self.slots[slot][1])

    def on_change(self, game_id: str, slot: str) -> None:
        if game_id == self.header.game_id:
            self.show_saved(slot)
