"""Temporary canvas tools. All samples and measurements use device pixels."""
from __future__ import annotations

from math import floor, hypot

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import QApplication


_ARROWS = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0),
           Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}


class CanvasProbe(QObject):
    mode_changed = Signal(str)
    feedback = Signal(str)

    def __init__(self, canvas):
        super().__init__(canvas)
        self.canvas = canvas
        self.mode = ""
        self._start = self._end = self._pointer = None
        self._measuring = False
        canvas.installEventFilter(self)

    def set_mode(self, mode: str):
        if mode not in ("", "color", "measure"):
            raise ValueError(mode)
        canvas = self.canvas
        if mode and (not canvas.page or canvas.dragging or canvas.editing_pivot):
            return
        if mode == "color" and canvas.reference.isNull():
            self.feedback.emit("请先导入底片")
            return
        if self.mode == mode:
            return
        self.mode = mode
        self._start = self._end = self._pointer = None
        self._measuring = False
        canvas.set_peek(False)
        canvas.cursor_changed.emit("")
        canvas.setCursor(Qt.CrossCursor if mode else Qt.ArrowCursor)
        if mode:
            canvas.setFocus()
        self.mode_changed.emit(mode)
        if mode == "color" and canvas.underMouse():
            self._track(QPointF(canvas.mapFromGlobal(QCursor.pos())))
        canvas.update()

    def _pixel(self, position) -> QPoint | None:
        point = self.canvas._device_position(position)
        if not self.canvas._screen_path().contains(point):
            return None
        return QPoint(floor(point.x()), floor(point.y()))

    def _track(self, position):
        pixel = self._pixel(position)
        if self._measuring and pixel is None:
            # The device outline is convex. Clamp the active ruler to its edge
            # even if the last mouse event skipped over several device pixels.
            path = self.canvas._screen_path()
            inside = QPointF(self._start) + QPointF(.5, .5)
            outside = self.canvas._device_position(position)
            for _ in range(16):
                mid = (inside + outside) / 2
                if path.contains(mid):
                    inside = mid
                else:
                    outside = mid
            pixel = QPoint(floor(inside.x()), floor(inside.y()))
        self.canvas.cursor_changed.emit(f"{pixel.x()}, {pixel.y()}" if pixel is not None else "")
        if self.mode == "color":
            self._pointer = position if pixel is not None else None
            self.canvas.update()
        elif self._measuring and pixel is not None and pixel != self._end:
            self._end = pixel
            self.canvas.update()
        return pixel

    def _nudge(self, key, step):
        if self._end is None or self._measuring:
            return
        path = self.canvas._screen_path()
        delta = QPoint(*_ARROWS[key])
        for _ in range(step):
            point = self._end + delta
            if not path.contains(QPointF(point) + QPointF(.5, .5)):
                break
            self._end = point
        self.canvas.update()

    def _sample(self, pixel):
        image = self.canvas.reference
        if image.valid(pixel):
            color = image.pixelColor(pixel)
            if color.alpha():
                return color
        return None

    def _copy_color(self, pixel, hex_format):
        color = self._sample(pixel)
        if color is None:
            self.feedback.emit("此处透明，请重新取色")
            return
        text = color.name().upper() if hex_format else ", ".join(
            f"0x{channel:02x}" for channel in color.getRgb()[:3])
        QApplication.clipboard().setText(text)
        self.set_mode("")
        self.feedback.emit(f"已复制 {text}")

    def _measurement(self):
        a, b = self._start, self._end
        delta = b - a
        distance = f"{hypot(delta.x(), delta.y()):.2f}".rstrip("0").rstrip(".")
        return (f"ΔX {delta.x():+d}   ΔY {delta.y():+d}   {distance} px",
                f"({a.x()}, {a.y()})  →  ({b.x()}, {b.y()})")

    def eventFilter(self, obj, event):
        if not self.mode:
            return False
        kind = event.type()
        if kind in (QEvent.Hide, QEvent.FocusOut, QEvent.DragEnter):
            self.set_mode("")
        elif kind == QEvent.Leave:
            self._pointer = None
            obj.update()
        elif kind in (QEvent.Move, QEvent.Resize):
            # Move events also cover scrolling. Keep the panel in the viewport.
            if self._pointer is not None and kind == QEvent.Move:
                self._pointer += QPointF(event.oldPos() - event.pos())
            obj.update()
        elif kind in (QEvent.ShortcutOverride, QEvent.KeyPress):
            key = event.key()
            control = event.modifiers() & Qt.ControlModifier
            # Consume editing shortcuts before a canvas QShortcut can fire.
            if (key in _ARROWS or key in (Qt.Key_Escape, Qt.Key_Delete)
                    or (key == Qt.Key_A and not event.modifiers())
                    or (control and key in (Qt.Key_C, Qt.Key_D, Qt.Key_Z, Qt.Key_Y,
                                            Qt.Key_BracketLeft, Qt.Key_BracketRight))
                    or (key == Qt.Key_Space and self.mode == "color")):
                event.accept()
                if kind == QEvent.KeyPress and key in _ARROWS:
                    self._nudge(key, 10 if event.modifiers() & Qt.ShiftModifier else 1)
                elif kind == QEvent.KeyPress and not event.isAutoRepeat():
                    if key == Qt.Key_Escape:
                        self.set_mode("")
                    elif control and key == Qt.Key_C and self._start is not None:
                        QApplication.clipboard().setText("\n".join(self._measurement()))
                        self.feedback.emit("已复制测量结果")
                return True
        elif kind in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick,
                      QEvent.MouseMove, QEvent.MouseButtonRelease):
            if event.button() == Qt.MiddleButton or event.buttons() & Qt.MiddleButton:
                return False
            event.accept()
            if event.button() == Qt.RightButton:
                if kind == QEvent.MouseButtonPress:
                    self.set_mode("")
                return True
            pixel = self._track(event.position())
            if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton and pixel is not None:
                if self.mode == "color":
                    self._copy_color(pixel, event.modifiers() & Qt.ShiftModifier)
                else:
                    self._start = self._end = pixel
                    self._measuring = True
                    obj.update()
            elif kind == QEvent.MouseButtonRelease and self._measuring:
                self._measuring = False
                self.feedback.emit("已测量 · Ctrl+C 复制")
            return True
        return False

    def paint(self, painter: QPainter):
        """Draw above the device clip with a constant screen-space label size."""
        if not self.mode:
            return
        painter.save()
        try:
            painter.setRenderHint(QPainter.Antialiasing)
            font = painter.font()
            font.setPixelSize(12)
            painter.setFont(font)
            if self.mode == "measure" and self._start is not None:
                self._draw_measurement(painter)
            elif self.mode == "color" and self._pointer is not None:
                pixel = self._pixel(self._pointer)
                if pixel is not None:
                    self._draw_loupe(painter, pixel)
        finally:
            painter.restore()

    def _panel(self, painter, anchor, width, height, start=None):
        area = QRectF(self.canvas.visibleRegion().boundingRect()).adjusted(5, 5, -5, -5)
        scale = max(0.1, min(1, area.width() / width, area.height() / height))

        def place(lo, hi, pos, length, other):
            size = length * scale
            # Keep the readout clear of the measured segment whenever possible.
            if other is not None:
                before = min(pos, other) - size - 14
                after = max(pos, other) + 14
                for candidate in ((before, after) if pos < other else (after, before)):
                    if lo <= candidate <= hi - size:
                        return candidate
            preferred = pos + 14 if hi - pos >= pos - lo else pos - 14 - size
            return max(lo, min(preferred, hi - size))

        painter.translate(place(area.left(), area.right(), anchor.x(), width,
                                start.x() if start is not None else None),
                          place(area.top(), area.bottom(), anchor.y(), height,
                                start.y() if start is not None else None))
        painter.scale(scale, scale)
        painter.setPen(QPen(QColor("#678982"), 1))
        painter.setBrush(QColor(18, 44, 40, 245))
        painter.drawRoundedRect(QRectF(0, 0, width, height), 7, 7)

    def _draw_measurement(self, painter):
        origin, scale = self.canvas._transform()
        a, b = (origin + (QPointF(p) + QPointF(.5, .5)) * scale
                for p in (self._start, self._end))
        corner = QPointF(b.x(), a.y())
        for color, weight in (("#102928", 3), ("#85f4ce", 1.3)):
            if a.x() != b.x() and a.y() != b.y():
                painter.setPen(QPen(QColor(color), weight, Qt.DotLine))
                painter.drawLine(a, corner)
                painter.drawLine(corner, b)
            painter.setPen(QPen(QColor(color), weight))
            painter.drawLine(a, b)
            for point in (a, b):
                painter.drawEllipse(point, 3, 3)
        summary, endpoints = self._measurement()
        width = 22 + max(painter.fontMetrics().horizontalAdvance(line) for line in (summary, endpoints))
        self._panel(painter, b, width, 50, start=a)
        painter.setPen(QColor("#85f4ce"))
        painter.drawText(QRectF(0, 5, width, 20), Qt.AlignCenter, summary)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(QRectF(0, 25, width, 20), Qt.AlignCenter, endpoints)

    def _draw_loupe(self, painter, pixel):
        x, y = pixel.x(), pixel.y()
        color = self._sample(pixel)
        self._panel(painter, self._pointer, 180, 91)
        painter.save()
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform, False)
        lens = QRectF(7, 7, 77, 77)
        painter.fillRect(lens, QColor("#495956"))
        painter.setClipRect(lens)
        painter.save()
        painter.translate(7, 7)
        painter.scale(7, 7)
        painter.translate(5 - x, 5 - y)
        painter.setClipPath(self.canvas._screen_path(), Qt.IntersectClip)
        painter.drawImage(QPointF(), self.canvas.reference)
        painter.restore()
        painter.setPen(QPen(QColor(0, 0, 0, 60), 1))
        for i in range(14, 84, 7):
            painter.drawLine(i, 7, i, 84)
            painter.drawLine(7, i, 84, i)
        painter.setBrush(Qt.NoBrush)
        for ink, width in (("#000000", 3), ("#ffffff", 1)):
            painter.setPen(QPen(QColor(ink), width))
            painter.drawRect(42, 42, 7, 7)
            for start, end in ((27, 37), (54, 64)):
                painter.drawLine(start, 45, end, 45)
                painter.drawLine(45, start, 45, end)
        painter.restore()
        painter.setPen(QPen(QColor("#95b7ae"), 1))
        painter.setBrush(color if color else Qt.NoBrush)
        painter.drawRoundedRect(QRectF(94, 10, 76, 23), 4, 4)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(QRectF(87, 36, 90, 20), Qt.AlignCenter,
                         color.name().upper() if color else "透明")
        painter.setPen(QColor("#85f4ce"))
        painter.drawText(QRectF(87, 57, 90, 22), Qt.AlignCenter, f"{x}, {y}")
