"""Interactive device-pixel canvas for layout alignment."""
from __future__ import annotations

import json
from dataclasses import asdict, replace
from math import floor
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QItemSelection, QItemSelectionModel, QMimeData, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QListWidget, QScrollArea, QWidget

from .layout_project import Asset, Page, POSITION_LIMIT, image_geometry
from .layout_fonts import paint_label
from .layout_arc import arc_paths, paint_arc
from .layout_chart import paint_chart


ASSET_MIME = "application/x-lvgl-studio-layout-asset"
ASSET_ROLE = Qt.ItemDataRole.UserRole
ZOOM_LEVELS = (0.25, 0.5, 1, 2, 3, 4, 8)


def _dropped_image_paths(mime):
    if not mime.hasUrls():
        return []
    paths = [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]
    if not any(Path(path).suffix.lower() in {".png", ".jpg", ".jpeg"} for path in paths):
        return []
    return paths


class CanvasScrollArea(QScrollArea):
    zoom_changed = Signal(float)

    def __init__(self, canvas):
        super().__init__()
        self.canvas = canvas
        self._pan_origin = None
        self._wheel_delta = 0
        self.setWidgetResizable(True)
        self.setWidget(canvas)

    def set_canvas_zoom(self, factor, anchor=None):
        if anchor is None:
            anchor = QPointF(self.viewport().rect().center())
        viewport = self.viewport()
        before = self.canvas._device_position(self.canvas.mapFrom(viewport, anchor))
        self.canvas.set_zoom(factor)
        self.canvas.resize(viewport.size().expandedTo(self.canvas.minimumSize()))
        # Shrinking the minimum size and showing scroll bars can queue layout requests.
        QCoreApplication.sendPostedEvents(self, QEvent.LayoutRequest)
        origin, scale = self.canvas._transform()
        target = origin + before * scale - anchor
        self.horizontalScrollBar().setValue(round(target.x()))
        self.verticalScrollBar().setValue(round(target.y()))
        self.zoom_changed.emit(factor)

    def wheelEvent(self, event):
        if not self.canvas.page or not event.modifiers() & Qt.ControlModifier:
            self._wheel_delta = 0
            super().wheelEvent(event)
            return
        self._wheel_delta += event.angleDelta().y()
        steps = int(self._wheel_delta / 120)
        self._wheel_delta -= steps * 120
        if steps:
            current = self.canvas._transform()[1]
            options = ([z for z in ZOOM_LEVELS if z > current] if steps > 0 else
                       [z for z in reversed(ZOOM_LEVELS) if z < current])
            if options:
                self.set_canvas_zoom(options[min(abs(steps), len(options)) - 1], event.position())
        event.accept()

    def eventFilter(self, obj, event):
        if obj is self.canvas:
            kind = event.type()
            if kind == QEvent.MouseButtonPress and event.button() == Qt.MiddleButton:
                if not event.buttons() & Qt.LeftButton:
                    self._pan_origin = (event.globalPosition(), self.horizontalScrollBar().value(),
                                        self.verticalScrollBar().value())
                    self.canvas.setCursor(Qt.ClosedHandCursor)
                return True
            if self._pan_origin is not None:
                if kind == QEvent.MouseButtonPress:
                    return True
                if kind == QEvent.MouseMove:
                    origin, x, y = self._pan_origin
                    delta = (event.globalPosition() - origin).toPoint()
                    self.horizontalScrollBar().setValue(x - delta.x())
                    self.verticalScrollBar().setValue(y - delta.y())
                    return True
                if kind in (QEvent.MouseButtonRelease, QEvent.Hide, QEvent.UngrabMouse):
                    self._pan_origin = None
                    self.canvas.setCursor(Qt.CrossCursor if self.canvas.editing_pivot else Qt.ArrowCursor)
                    if kind == QEvent.MouseButtonRelease and event.button() == Qt.MiddleButton:
                        return True
        return super().eventFilter(obj, event)


class AssetList(QListWidget):
    add_requested = Signal(object)
    files_dropped = Signal(object)

    def select_visible(self):
        selection = QItemSelection()
        start = None
        for row in range(self.count() + 1):
            if row < self.count() and not self.item(row).isHidden():
                if start is None:
                    start = row
            elif start is not None:
                selection.select(self.model().index(start, 0), self.model().index(row - 1, 0))
                start = None
        self.selectionModel().select(selection, QItemSelectionModel.ClearAndSelect)
        self.setFocus()

    def single_selected(self):
        items = self.selectedItems()
        return items[0] if len(items) == 1 and not items[0].isHidden() else None

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.matches(QKeySequence.SelectAll):
            self.select_visible()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            item = self.single_selected()
            if item is not None:
                self.add_requested.emit(item)
            event.accept()
            return
        super().keyPressEvent(event)

    def mimeTypes(self):
        return [ASSET_MIME]

    def mimeData(self, items):
        data = QMimeData()
        if len(items) == 1:
            asset = items[0].data(ASSET_ROLE)
            data.setData(ASSET_MIME, json.dumps(asdict(asset)).encode("utf-8"))
        return data

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if _dropped_image_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if _dropped_image_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = _dropped_image_paths(event.mimeData())
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


class LayoutCanvas(QWidget):
    selected = Signal(int)
    moved = Signal(int, int, int)
    pivot_moved = Signal(int, int, int)
    move_started = Signal()
    drag_finished = Signal()
    asset_dropped = Signal(object, int, int)
    files_dropped = Signal(object, int, int)
    cursor_changed = Signal(str)

    def __init__(self):
        super().__init__()
        tile = QPixmap(18, 18)
        tile.fill(QColor("#edf1ef"))
        dots = QPainter(tile)
        dots.setPen(QColor("#becbc5"))
        dots.drawPoint(9, 9)
        dots.end()
        self._work_surface = QBrush(tile)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.page: Page | None = None
        self.fonts = None
        self.images: dict[Asset, QImage] = {}
        self.reference = QImage()
        self.selected_index = -1
        self.zoom = 1
        self._drag_origin: tuple[QPointF, int, int] | None = None
        self._drag_moved = False
        self._key_move = None
        self.editing_pivot = False
        self._placing_pivot = False
        self.peeking = False
        self._text_color_preview = ""

    def configure(self, page: Page | None, images: dict[Asset, QImage],
                  reference: QImage, selected: int) -> None:
        if self.page is not page or reference.isNull():
            self.set_peek(False)
        if self.page is not page or self.selected_index != selected:
            self._key_move = None
            self._text_color_preview = ""
            self._drag_origin = None
            self.set_pivot_edit(False)
        self.page, self.images, self.reference = page, images, reference
        self.selected_index = selected
        self.set_zoom(self.zoom)

    def set_zoom(self, zoom: float) -> None:
        self.zoom = zoom
        if self.page and zoom:
            self.setMinimumSize(round(self.page.width * zoom) + 32, round(self.page.height * zoom) + 32)
        else:
            self.setMinimumSize(0, 0)
        self.update()

    def _transform(self) -> tuple[QPointF, float]:
        page = self.page
        if page is None:
            return QPointF(), 1.0
        scale = float(self.zoom) if self.zoom else min(
            max(1, self.width() - 32) / page.width,
            max(1, self.height() - 32) / page.height,
        )
        return QPointF((self.width() - page.width * scale) / 2,
                       (self.height() - page.height * scale) / 2), scale

    def _device_position(self, position: QPointF) -> QPointF:
        origin, scale = self._transform()
        return (position - origin) / scale

    def _screen_path(self) -> QPainterPath:
        path = QPainterPath()
        page = self.page
        rect = QRectF(0, 0, page.width, page.height)
        if page.shape == "circle":
            side = max(page.width, page.height)
            circle = QRectF(0, 0, side, side)
            circle.moveCenter(rect.center())
            path.addEllipse(circle)
            if not rect.contains(circle):
                device_rect = QPainterPath()
                device_rect.addRect(rect)
                path = path.intersected(device_rect)
        elif page.shape == "rounded":
            path.addRoundedRect(rect, 12, 12)
        else:
            path.addRect(rect)
        return path

    def _layer_geometry(self, index: int, *, sampling=False) -> tuple[QRectF, QTransform]:
        layer = self.page.layers[index]
        parent = self.page.container(layer.parent)
        if parent:
            layer = replace(layer, x=parent.x + layer.x, y=parent.y + layer.y)
        if self.editing_pivot and index == self.selected_index:
            layer = replace(layer, scale=256, rotation=0)
        return image_geometry(layer, *layer.size(self.images), sampling=sampling)

    def set_pivot_edit(self, enabled):
        self.editing_pivot = enabled
        self._placing_pivot = False
        self.setCursor(Qt.CrossCursor if enabled else Qt.ArrowCursor)
        self.update()

    def _image_origin(self, layer):
        p = self.page.container(layer.parent)
        return QPointF(layer.x + (p.x if p else 0), layer.y + (p.y if p else 0))

    def _place_pivot(self, point):
        layer = self.page.layers[self.selected_index]
        local = point - self._image_origin(layer)
        x, y = (max(-POSITION_LIMIT, min(POSITION_LIMIT, floor(v))) for v in (local.x(), local.y()))
        if (x, y) != layer.pivot(*layer.size(self.images)):
            if not self._drag_moved:
                self.move_started.emit()
                self._drag_moved = True
            self.pivot_moved.emit(self.selected_index, x, y)

    @staticmethod
    def _container_rect(parent):
        return QRectF(parent.x, parent.y, parent.width, parent.height)

    def _draw_reference(self, painter: QPainter) -> None:
        page = self.page
        if page.reference_visible and not self.reference.isNull():
            painter.save()
            painter.setOpacity(page.opacity / 100)
            painter.drawImage(QRectF(0, 0, page.width, page.height), self.reference)
            painter.restore()

    def _ink_bounds(self, layer, rect, rotation):
        bounds = rotation.mapRect(rect)
        if layer.kind == "text" and self.fonts is not None:
            try:
                bleed = self.fonts.resolve(layer.font_symbol)[0].height // 4
            except ValueError:
                bleed = 0
            bounds.adjust(-bleed, -bleed, bleed, bleed)
        return bounds

    def move_damage(self, index, dx, dy):
        """Invalidate both positions, including clipped children and external pivot handles."""
        layer = self.page.layers[index]
        rect, rotation = self._layer_geometry(index)
        bounds = self._ink_bounds(layer, rect, rotation)
        # Missing images use an unrotated placeholder.
        if layer.kind == "image" and layer.asset not in self.images:
            bounds = bounds.united(rect)
        origin, scale = self._transform()
        transform = QTransform.fromTranslate(origin.x(), origin.y()).scale(scale, scale)
        pixels = transform.mapRect(bounds)
        if layer.kind == "image" and (self.editing_pivot or layer.pivot_x is not None):
            pivot = self._image_origin(layer) + QPointF(*layer.pivot(*layer.size(self.images)))
            p = transform.map(pivot + QPointF(0.5, 0.5))
            pixels = pixels.united(QRectF(p.x() - 10, p.y() - 10, 20, 20))
        pixels = pixels.adjusted(-2, -2, 2, 2)
        self.update(pixels.toAlignedRect())
        self.update(pixels.translated(dx * scale, dy * scale).toAlignedRect())

    def set_peek(self, pressed):
        self.peeking = pressed and not self.reference.isNull()
        if self.peeking:
            self._drag_origin = None
            self._placing_pivot = False
        self.update()

    def set_text_color_preview(self, color):
        self._text_color_preview = color
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._work_surface)
        page = self.page
        if page is None:
            painter.setPen(QColor("#536a60"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "新建页面开始对齐")
            painter.end()
            return
        origin, scale = self._transform()
        exposed = QRectF(event.rect()).adjusted(-2, -2, 2, 2)
        exposed = QRectF((exposed.topLeft() - origin) / scale, exposed.size() / scale)
        painter.translate(origin)
        painter.scale(scale, scale)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, scale < 1)
        path = self._screen_path()
        painter.fillPath(path, QColor("#000000"))
        painter.setClipPath(path)
        if self.peeking:
            painter.drawImage(QRectF(0, 0, page.width, page.height), self.reference)
            painter.end()
            return
        if not page.reference_on_top:
            self._draw_reference(painter)
        for index in page.draw_order():
            layer = page.layers[index]
            parent = page.container(layer.parent)
            if not layer.visible or (parent and not parent.visible):
                continue
            rect, rotation = self._layer_geometry(index)
            image = self.images.get(layer.asset)
            bounds = self._ink_bounds(layer, rect, rotation)
            if layer.kind == "image" and image is None:
                bounds = bounds.united(rect)
            if not bounds.intersects(exposed):
                continue
            painter.save()
            if parent:
                painter.setClipRect(self._container_rect(parent), Qt.ClipOperation.IntersectClip)
            painter.setOpacity(layer.opacity / 100 * (parent.opacity / 100 if parent else 1))
            if layer.kind == "text":
                try:
                    if self.fonts is None:
                        raise ValueError("尚未加载工程字体")
                    chain = self.fonts.resolve(layer.font_symbol)
                except ValueError:
                    painter.setPen(QPen(QColor("#ef9c45"), 0, Qt.PenStyle.DashLine))
                    painter.drawRect(rect)
                    painter.drawText(rect, Qt.AlignCenter, "字体未加载")
                else:
                    if index == self.selected_index and self._text_color_preview:
                        layer = replace(layer, color=self._text_color_preview)
                    paint_label(painter, rect, layer, chain)
            elif layer.kind == "arc":
                paint_arc(painter, rect, layer.arc, image)
            elif layer.kind == "chart":
                paint_chart(painter, rect, layer.chart)
            elif layer.kind == "container":
                painter.setPen(QPen(QColor("#708a82"), 0, Qt.PenStyle.DotLine))
                painter.drawRect(rect)
            elif image is not None:
                painter.setClipRect(rotation.mapRect(rect).toAlignedRect(), Qt.IntersectClip)
                rect, rotation = self._layer_geometry(index, sampling=True)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                                      scale < 1 or layer.scale != 256 or layer.rotation != 0)
                painter.setWorldTransform(rotation, True)
                painter.drawImage(rect, image)
            else:
                pen = QPen(QColor("#ef9c45"), 0, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.drawRect(rect)
            painter.restore()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, scale < 1)
        if page.reference_on_top:
            self._draw_reference(painter)
        selected = page.layers[self.selected_index] if 0 <= self.selected_index < len(page.layers) else None
        parent = page.container(selected.parent) if selected else None
        if selected and selected.visible and (not parent or parent.visible):
            rect, rotation = self._layer_geometry(self.selected_index)
            painter.save()
            if parent:
                painter.setClipRect(self._container_rect(parent), Qt.ClipOperation.IntersectClip)
            painter.setWorldTransform(rotation, True)
            painter.setPen(QPen(QColor("#6ce1bb"), 0, Qt.PenStyle.DashLine))
            painter.drawRect(rect)
            painter.restore()
            if selected.kind == "image" and (self.editing_pivot or selected.pivot_x is not None):
                point = self._image_origin(selected) + QPointF(*selected.pivot(*selected.size(self.images)))
                painter.save()
                painter.setClipping(False)
                painter.translate(point + QPointF(0.5, 0.5))
                painter.scale(1 / scale, 1 / scale)
                for color, thickness in (("#192e28", 3), ("#ffe07a", 1)):
                    painter.setPen(QPen(QColor(color), thickness))
                    painter.drawEllipse(QPointF(), 4, 4)
                    painter.drawLine(-8, 0, 8, 0)
                    painter.drawLine(0, -8, 0, 8)
                painter.restore()
        painter.setClipping(False)
        painter.setPen(QPen(QColor("#596475"), 0))
        painter.drawPath(path)
        painter.end()

    def _move(self, index: int, x: int, y: int, dragging: bool = False, *, continued: bool = False) -> bool:
        x = max(-POSITION_LIMIT, min(POSITION_LIMIT, x))
        y = max(-POSITION_LIMIT, min(POSITION_LIMIT, y))
        layer = self.page.layers[index]
        if (layer.x, layer.y) != (x, y):
            if (not dragging and not continued) or (dragging and not self._drag_moved):
                self.move_started.emit()
                self._drag_moved = dragging
            self.moved.emit(index, x, y)
            return True
        return False

    @property
    def dragging(self):
        return self._drag_origin is not None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.peeking or self.page is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self.setFocus()
        point = self._device_position(event.position())
        self._drag_origin = None
        self._drag_moved = False
        if self.editing_pivot and self.selected_index >= 0:
            self._placing_pivot = True
            self._place_pivot(point)
            return
        if self._screen_path().contains(point):
            for index in reversed(self.page.draw_order()):
                layer = self.page.layers[index]
                parent = self.page.container(layer.parent)
                if parent and (not parent.visible or not parent.opacity or not self._container_rect(parent).contains(point)):
                    continue
                if not layer.visible or layer.opacity == 0:
                    continue
                rect, rotation = self._layer_geometry(index)
                if layer.kind == "image" and layer.asset in self.images:
                    if not QRectF(rotation.mapRect(rect).toAlignedRect()).contains(point):
                        continue
                    rect, rotation = self._layer_geometry(index, sampling=True)
                inverse, _ = rotation.inverted()
                local = inverse.map(point)
                if rect.isEmpty() or not rect.contains(local):
                    continue
                image = self.images.get(layer.asset)
                if layer.kind == "arc":
                    _, paths = arc_paths(rect, layer.arc)
                    if not any(path.contains(local) for path in paths):
                        continue
                elif image is not None and image.hasAlphaChannel():
                    ix = min(image.width() - 1, int((local.x() - rect.left()) * image.width() / rect.width()))
                    iy = min(image.height() - 1, int((local.y() - rect.top()) * image.height() / rect.height()))
                    if image.pixelColor(ix, iy).alpha() == 0:
                        continue
                self.selected.emit(index)
                self._drag_origin = point, layer.x, layer.y
                return
        self.selected.emit(-1)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self.page is None:
            return
        point = self._device_position(event.position())
        coordinate = (f"{floor(point.x())}, {floor(point.y())}"
                      if self._screen_path().contains(point) else "")
        self.cursor_changed.emit(coordinate)
        if self._placing_pivot:
            self._place_pivot(point)
            return
        if self._drag_origin is not None and self.selected_index >= 0:
            start, x, y = self._drag_origin
            self._move(self.selected_index, x + round(point.x() - start.x()),
                       y + round(point.y() - start.y()), dragging=True)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self._drag_origin is not None:
            start, x, y = self._drag_origin
            point = self._device_position(event.position())
            self._move(self.selected_index, x + round(point.x() - start.x()),
                       y + round(point.y() - start.y()), dragging=True)
            self.drag_finished.emit()
        self._placing_pivot = False
        self._drag_origin = None

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.cursor_changed.emit("")

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Space and not event.modifiers() and not self.reference.isNull():
            if not event.isAutoRepeat():
                self.set_peek(True)
            event.accept()
            return
        keys = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if event.key() in keys and self.page and self.selected_index >= 0 and not self.peeking:
            dx, dy = keys[event.key()]
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            layer = self.page.layers[self.selected_index]
            gesture = (event.key(), id(self.page), self.selected_index, id(layer))
            continued = event.isAutoRepeat() and self._key_move == gesture
            if self._move(self.selected_index, layer.x + dx * step, layer.y + dy * step,
                          continued=continued):
                self._key_move = gesture
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if not event.isAutoRepeat() and self._key_move and event.key() == self._key_move[0]:
            self._key_move = None
        if event.key() == Qt.Key_Space and self.peeking:
            if not event.isAutoRepeat():
                self.set_peek(False)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self._key_move = None
        self.set_peek(False)
        super().focusOutEvent(event)

    def hideEvent(self, event):
        self._key_move = None
        self.set_peek(False)
        super().hideEvent(event)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self.page and (event.mimeData().hasFormat(ASSET_MIME) or _dropped_image_paths(event.mimeData())):
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        supported = event.mimeData().hasFormat(ASSET_MIME) or _dropped_image_paths(event.mimeData())
        if self.page and supported and self._screen_path().contains(self._device_position(event.position())):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        if self.page is None:
            return
        point = self._device_position(event.position())
        if not self._screen_path().contains(point):
            return
        paths = _dropped_image_paths(event.mimeData())
        if paths:
            self.files_dropped.emit(paths, floor(point.x()), floor(point.y()))
            event.acceptProposedAction()
            return
        if not event.mimeData().hasFormat(ASSET_MIME):
            return
        try:
            asset = Asset(**json.loads(bytes(event.mimeData().data(ASSET_MIME))))
        except (TypeError, ValueError):
            return
        if asset in self.images:
            self.asset_dropped.emit(asset, floor(point.x()), floor(point.y()))
            event.acceptProposedAction()
