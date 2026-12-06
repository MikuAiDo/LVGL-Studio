"""Preview canvas that renders LVGL frames with a device-like frame."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget


class PreviewWidget(QWidget):
    mouse_moved = Signal(int, int)
    mouse_pressed = Signal(int, int)
    mouse_released = Signal(int, int)
    wheel_delta = Signal(int)
    frame_size_changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(320, 200)
        self._image: QImage | None = None
        self._reference = QImage()
        self._reference_opacity = 0.5
        self._image_rect = QRectF()
        self._fit = False
        self._zoom = 1
        self._device_frame = True
        self._frame_shape = "circle"
        self._background = QColor("#0b0d10")
        self._show_coords = True
        self._last_display = (-1, -1)
        self._mouse_pressed = False

    def set_image(self, image: QImage) -> None:
        if image.isNull():
            return
        size_changed = self._image is None or self._image.size() != image.size()
        self._image = image
        if size_changed:
            self.frame_size_changed.emit()
        self.update()

    def clear_image(self) -> None:
        had_image = self._image is not None
        self._image = None
        if had_image:
            self.frame_size_changed.emit()
        self.update()

    def set_reference_overlay(self, image: QImage, opacity: int) -> None:
        self._reference = image
        self._reference_opacity = opacity / 100
        self.update()

    def set_fit(self, fit: bool) -> None:
        self._fit = bool(fit)
        self.update()

    def set_zoom(self, zoom: int) -> None:
        self._zoom = max(1, int(zoom))
        self.update()

    def set_device_frame(self, enabled: bool) -> None:
        self._device_frame = bool(enabled)
        self.update()

    def set_frame_shape(self, shape: str) -> None:
        self._frame_shape = shape if shape in ("rounded", "square", "circle") else "rounded"
        self.update()

    def set_background(self, color: str) -> None:
        self._background = QColor(color)
        self.update()

    def set_show_coords(self, enabled: bool) -> None:
        self._show_coords = bool(enabled)

    def image(self) -> QImage | None:
        return self._image

    def save_png(self, path: Path) -> bool:
        if self._image is None or self._image.isNull():
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        return self._image.save(str(path), "PNG")

    # ------------------------------------------------------------------ paint
    def _frame_rect(self) -> QRectF:
        available = QRectF(self.rect()).adjusted(12, 12, -12, -12)
        if available.width() < 10 or available.height() < 10:
            return QRectF()
        if self._image is None or self._image.isNull():
            return available

        margin = 10.0 if self._device_frame else 0.0
        inner_w = max(1.0, available.width() - margin * 2)
        inner_h = max(1.0, available.height() - margin * 2)
        if self._fit:
            aspect = self._image.width() / self._image.height()
            if inner_w / inner_h > aspect:
                inner_w = inner_h * aspect
            else:
                inner_h = inner_w / aspect
        else:
            # Fixed integer zoom; only shrink when the source screen is larger
            # than the available panel area. Window resizing never changes it
            # while it still fits.
            scale = min(float(self._zoom), inner_w / self._image.width(),
                        inner_h / self._image.height())
            inner_w = max(1.0, self._image.width() * scale)
            inner_h = max(1.0, self._image.height() * scale)
        if self._frame_shape == "circle":
            if self._fit:
                side = min(inner_w, inner_h)
            else:
                scale = min(float(self._zoom), inner_w / self._image.width(),
                            inner_h / self._image.height())
                side = min(self._image.width(), self._image.height()) * scale
            inner_w = inner_h = max(1.0, side)
        outer_w = inner_w + margin * 2
        outer_h = inner_h + margin * 2
        x = available.x() + (available.width() - outer_w) / 2
        y = available.y() + (available.height() - outer_h) / 2
        return QRectF(x, y, outer_w, outer_h)

    def _display_rect(self) -> QRectF:
        frame = self._frame_rect()
        if not self._device_frame:
            return frame
        return frame.adjusted(10, 10, -10, -10)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), self._background)

        frame = self._frame_rect()
        if frame.isNull():
            painter.end()
            return

        device_path = QPainterPath()
        if self._frame_shape == "circle":
            device_path.addEllipse(frame)
        elif self._frame_shape == "square":
            device_path.addRect(frame)
        else:
            device_path.addRoundedRect(frame, 14, 14)
        painter.fillPath(device_path, QColor("#1b1e23"))
        painter.setPen(QPen(QColor("#343941"), 1))
        painter.drawPath(device_path)

        display = self._display_rect()
        display_path = QPainterPath()
        if self._frame_shape == "circle":
            display_path.addEllipse(display)
        elif self._frame_shape == "square":
            display_path.addRect(display)
        else:
            radius = 4 if self._device_frame else 0
            display_path.addRoundedRect(display, radius, radius)
        painter.fillPath(display_path, QColor("#000000"))
        painter.setPen(QPen(QColor("#0b0d10"), 1))
        painter.drawPath(display_path)

        if self._image is None or self._image.isNull():
            painter.setPen(QColor("#6b7280"))
            font = QFont("Segoe UI", 11)
            painter.setFont(font)
            painter.drawText(display, Qt.AlignmentFlag.AlignCenter,
                             "点击「编译并预览」运行工程")
            painter.end()
            return

        if self._frame_shape == "circle":
            scale = min(display.width() / self._image.width(),
                        display.height() / self._image.height())
        elif self._fit:
            scale = 1.0
        else:
            scale = min(float(self._zoom), display.width() / self._image.width(),
                        display.height() / self._image.height())
        if self._fit and self._frame_shape != "circle":
            target = display
        else:
            sw = float(self._image.width()) * scale
            sh = float(self._image.height()) * scale
            x = display.x() + (display.width() - sw) / 2
            y = display.y() + (display.height() - sh) / 2
            target = QRectF(x, y, sw, sh)
        painter.setClipPath(display_path)
        painter.drawImage(target, self._image)
        if self._reference.size() == self._image.size() and self._reference_opacity > 0:
            painter.save()
            painter.setOpacity(self._reference_opacity)
            painter.drawImage(target, self._reference)
            painter.restore()
        self._image_rect = target
        painter.setClipping(False)

        if self._show_coords and self._last_display[0] >= 0:
            painter.setPen(QColor("#8b949e"))
            painter.setFont(QFont("Consolas", 8))
            painter.drawText(
                QRectF(frame.right() - 150, frame.bottom() + 2, 150, 16),
                Qt.AlignmentFlag.AlignRight,
                f"{self._last_display[0]}, {self._last_display[1]}")
        painter.end()

    # ------------------------------------------------------------------ mouse
    def _map_pos(self, pos: QPointF) -> tuple[int, int] | None:
        if self._image is None or self._image.isNull() or self._image_rect.isEmpty():
            return None
        if not self._image_rect.contains(pos):
            return None
        if self._frame_shape == "circle":
            display = self._display_rect()
            rx = max(1.0, display.width() / 2)
            ry = max(1.0, display.height() / 2)
            dx = (pos.x() - display.center().x()) / rx
            dy = (pos.y() - display.center().y()) / ry
            if dx * dx + dy * dy > 1.0:
                return None
        x = (pos.x() - self._image_rect.x()) * self._image.width() / self._image_rect.width()
        y = (pos.y() - self._image_rect.y()) * self._image.height() / self._image_rect.height()
        return max(0, min(self._image.width() - 1, int(x))), \
            max(0, min(self._image.height() - 1, int(y)))

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        mapped = self._map_pos(event.position())
        if mapped:
            self._last_display = mapped
            self.mouse_moved.emit(*mapped)
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            mapped = self._map_pos(event.position())
            if mapped:
                self._mouse_pressed = True
                self._last_display = mapped
                self.mouse_pressed.emit(*mapped)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._mouse_pressed:
            mapped = self._map_pos(event.position()) or self._last_display
            if mapped[0] < 0:
                mapped = (0, 0)
            self._mouse_pressed = False
            self.mouse_released.emit(*mapped)

    def wheelEvent(self, event) -> None:  # noqa: N802
        self.wheel_delta.emit(event.angleDelta().y())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
