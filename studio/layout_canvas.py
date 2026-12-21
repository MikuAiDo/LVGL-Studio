"""Interactive device-pixel canvas for layout alignment."""
from __future__ import annotations

import json
from dataclasses import asdict, replace
from math import floor
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QItemSelection, QItemSelectionModel, QMimeData, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QDrag, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QListWidget, QScrollArea, QWidget

from .layout_project import Asset, Page, POSITION_LIMIT, image_geometry, pixel_bounds
from .layout_fonts import paint_label
from .layout_arc import arc_paths, paint_arc
from .layout_chart import paint_chart
from .layout_arrange import can_group, clamp_delta
from .layout_bounds import alignment_bounds
from .layout_guides import SnapOptions, build_snap_targets, screen_path
from .layout_probe import CanvasProbe


ASSET_MIME = "application/x-lvgl-studio-layout-asset"
ASSET_ROLE = Qt.ItemDataRole.UserRole
ZOOM_LEVELS = (0.25, 0.5, 1, 2, 3, 4, 8)


def _contains_pixel(rect: QRectF, point: QPointF) -> bool:
    # QRectF.contains includes both ends. The shared edge of two adjacent
    # controls belongs to the one starting there, regardless of stacking order.
    return rect.left() <= point.x() < rect.right() and rect.top() <= point.y() < rect.bottom()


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
        if self.canvas.dragging or self.canvas._placing_pivot:
            event.accept()
            return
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
                    cross = self.canvas.editing_pivot or self.canvas.probe.mode
                    self.canvas.setCursor(Qt.CrossCursor if cross else Qt.ArrowCursor)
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

    def startDrag(self, supported_actions):  # noqa: N802
        # The canvas paints the actual sprite. Qt's default full-row drag
        # image would cover both it and the distance markers.
        item = self.single_selected()
        if item is not None:
            drag = QDrag(self)
            drag.setMimeData(self.mimeData([item]))
            drag.exec(Qt.CopyAction)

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
    toggle_selected = Signal(int)
    moved = Signal(int, int, int)
    anchor_clicked = Signal(int)
    drag_info = Signal(str)
    difference_changed = Signal()
    pivot_moved = Signal(int, int, int)
    move_started = Signal()
    drag_finished = Signal()
    asset_dropped = Signal(object)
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
        self.selection = ()
        self.zoom = 1
        self.snap_enabled = True
        self.snap_options = SnapOptions()
        self.anchor_layer = None
        self.show_guides = False
        self._snap_targets = None
        self._drop_preview = self._drop_targets = None
        self._snap_guides = None, None
        self._drag_axis = None
        self._drag_point = None
        self._drag_origin: tuple[QPointF, int, int] | None = None
        self._drag_moved = False
        self._key_move = None
        self.editing_pivot = False
        self._placing_pivot = False
        self.peeking = False
        self.clean_preview = False
        self.difference = False
        self._text_color_preview = ""
        self.probe = CanvasProbe(self)

    def configure(self, page: Page | None, images: dict[Asset, QImage],
                  reference: QImage, selected: int, *, selection=()) -> None:
        self._clear_drop()
        selection = tuple(selection) or ((selected,) if selected >= 0 else ())
        if self.page is not page or self.reference.cacheKey() != reference.cacheKey():
            self.probe.set_mode("")
            self.set_difference(False)
        if self.page is not page or reference.isNull():
            self.set_peek(False)
        if self.page is not page or self.selection != selection:
            self.set_clean_preview(False)
            self._key_move = None
            self._text_color_preview = ""
            self._end_drag()
            self.set_pivot_edit(False)
        self.page, self.images, self.reference = page, images, reference
        self.selection = selection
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
        return screen_path(self.page)

    def _layer_geometry(self, index: int, *, sampling=False) -> tuple[QRectF, QTransform]:
        layer = self.page.layers[index]
        parent = self.page.container(layer.parent)
        if parent:
            layer = replace(layer, x=parent.x + layer.x, y=parent.y + layer.y)
        if self.editing_pivot and not (self.clean_preview or self.difference) and index == self.selected_index:
            layer = replace(layer, scale=256, rotation=0)
        return image_geometry(layer, *layer.size(self.images), sampling=sampling)

    def set_pivot_edit(self, enabled):
        if enabled:
            self.probe.set_mode("")
        self.editing_pivot = enabled
        self._placing_pivot = False
        self.setCursor(Qt.CrossCursor if enabled or self.probe.mode else Qt.ArrowCursor)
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
            self._end_drag()
        self.update()

    def set_clean_preview(self, pressed):
        self.clean_preview = pressed and self.page is not None
        if self.clean_preview:
            self._end_drag()
        self.update()

    def set_difference(self, pressed):
        active = bool(pressed and self.page and not self.reference.isNull() and self.probe.mode != "color")
        if active == self.difference:
            return
        if active:
            self.setFocus()
            self._end_drag()
        self.difference = active
        self.difference_changed.emit()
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
        if self.peeking or self.probe.mode == "color":
            painter.drawImage(QRectF(0, 0, page.width, page.height), self.reference)
            painter.setClipping(False)
            painter.resetTransform()
            self.probe.paint(painter)
            painter.end()
            return
        if self.difference and not self.clean_preview:
            self._paint_difference(painter, exposed)
        elif self.clean_preview:
            self._paint_layers(painter, exposed, scale, clean=True)
        else:
            self._paint_editor(painter, exposed, scale, path)
        painter.setClipping(False)
        painter.resetTransform()
        self.probe.paint(painter)
        painter.end()

    def _paint_difference(self, painter, exposed):
        # Subtract at device resolution, then enlarge. Otherwise font smoothing
        # and transformed images produce false edges when zooming in.
        tile = exposed.toAlignedRect().intersected(self.reference.rect())
        if tile.isEmpty():
            return
        image = QImage(tile.size(), QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.black)
        with QPainter(image) as pixels:
            pixels.translate(-tile.topLeft())
            pixels.setRenderHint(QPainter.Antialiasing)
            self._paint_layers(pixels, exposed, 1, clean=True)
            pixels.setCompositionMode(QPainter.CompositionMode_Difference)
            if self.reference.hasAlphaChannel():
                # Compare both sides against the same black screen background.
                design = QImage(tile.size(), QImage.Format_RGB32)
                design.fill(Qt.black)
                with QPainter(design) as background:
                    background.drawImage(-tile.topLeft(), self.reference)
                pixels.drawImage(tile.topLeft(), design)
            else:
                pixels.drawImage(0, 0, self.reference)
        painter.drawImage(tile.topLeft(), image)

    def _paint_editor(self, painter, exposed, scale, path):
        page = self.page
        if not page.reference_on_top:
            self._draw_reference(painter)
        self._paint_layers(painter, exposed, scale, clean=False)
        if page.reference_on_top:
            self._draw_reference(painter)
        if self.show_guides:
            self._draw_guides(painter, scale, exposed)
        self._draw_selection(painter, scale)
        if self._drop_preview:
            self._draw_drop(painter)
        painter.setClipping(False)
        painter.setPen(QPen(QColor("#596475"), 0))
        painter.drawPath(path)
        self._draw_snap_lines(painter)

    def _draw_drop(self, painter):
        layer = self._drop_preview
        parent = self.page.container(layer.parent)
        painter.save()
        if parent:
            painter.setClipRect(self._container_rect(parent), Qt.IntersectClip)
            painter.translate(parent.x, parent.y)
        painter.setOpacity(.82 * (parent.opacity / 100 if parent else 1))
        painter.drawImage(layer.x, layer.y, self.images[layer.asset])
        painter.setOpacity(1)
        painter.setPen(QPen(QColor("#6ce1bb"), 0, Qt.DashLine))
        painter.drawRect(QRectF(*alignment_bounds(layer, self.images, visible=self.snap_options.visible)))
        painter.restore()

    def _paint_layers(self, painter, exposed, scale, *, clean):
        page = self.page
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
                    if not clean:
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
                if not clean:
                    painter.setPen(QPen(QColor("#708a82"), 0, Qt.PenStyle.DotLine))
                    painter.drawRect(rect)
            elif image is not None:
                painter.setClipRect(pixel_bounds(rect, rotation), Qt.IntersectClip)
                rect, rotation = self._layer_geometry(index, sampling=True)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                                      scale < 1 or layer.scale != 256 or layer.rotation != 0)
                painter.setWorldTransform(rotation, True)
                painter.drawImage(rect, image)
            elif not clean:
                pen = QPen(QColor("#ef9c45"), 0, Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.drawRect(rect)
            painter.restore()

    def _draw_selection(self, painter, scale):
        page = self.page
        for selected_index in self.selection:
            selected = page.layers[selected_index]
            parent = page.container(selected.parent)
            if not selected.visible or (parent and not parent.visible):
                continue
            rect, rotation = self._layer_geometry(selected_index)
            painter.save()
            if parent:
                painter.setClipRect(self._container_rect(parent), Qt.ClipOperation.IntersectClip)
            if self.snap_options.visible and selected.kind == "image" and not self.editing_pivot:
                rect = QRectF(*alignment_bounds(selected, self.images, visible=True))
                if parent:
                    rect.translate(parent.x, parent.y)
            else:
                painter.setWorldTransform(rotation, True)
            if selected_index == self.anchor_layer:
                pen = QPen(QColor("#ffcf58"), 2)
                pen.setCosmetic(True)
                painter.setPen(pen)
            else:
                painter.setPen(QPen(QColor("#6ce1bb"), 0, Qt.PenStyle.DashLine))
            painter.drawRect(rect)
            painter.restore()
            if len(self.selection) == 1 and selected.kind == "image" and (self.editing_pivot or selected.pivot_x is not None):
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

    def _draw_guides(self, painter, scale, exposed):
        width, height = self.page.width, self.page.height
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, False)
        if scale >= 4:
            # Bound work by the exposed viewport, even at 8x on a large device.
            painter.setPen(QPen(QColor(132, 176, 191, 54), 0))
            for x in range(max(1, floor(exposed.left())), min(width, int(exposed.right()) + 1)):
                painter.drawLine(x, 0, x, height)
            for y in range(max(1, floor(exposed.top())), min(height, int(exposed.bottom()) + 1)):
                painter.drawLine(0, y, width, y)
        painter.setPen(QPen(QColor("#67cdda"), 0, Qt.DashLine))
        painter.drawLine(width // 2, 0, width // 2, height)
        painter.drawLine(0, height // 2, width, height // 2)
        painter.restore()

    @property
    def _snap_lines(self):
        return tuple(g.line if g else None for g in self._snap_guides)

    def _draw_snap_lines(self, painter):
        if not any(self._snap_guides):
            return
        painter.save()
        origin, scale = self._transform()
        painter.resetTransform()
        painter.translate(origin)
        painter.setRenderHint(QPainter.Antialiasing, False)
        font = painter.font()
        font.setPixelSize(11)
        font.setBold(True)
        painter.setFont(font)
        for axis, guide in enumerate(self._snap_guides):
            if not guide:
                continue
            def point(along, cross):
                return QPointF(cross, along) if axis else QPointF(along, cross)

            start, end = (v * scale for v in guide.span)
            if not guide.gaps:
                line = guide.line * scale
                for color, weight in (("#74224b", 3), ("#ff9bd1", 1)):
                    painter.setPen(QPen(QColor(color), weight))
                    painter.drawLine(point(line, start), point(line, end))
                continue
            # Ticks keep their on-screen size at every zoom. The status line
            # also carries both exact distances where a badge would not fit.
            cross = (start + end) / 2
            for a, b in guide.gaps:
                for color, weight in (("#133d3d", 3), ("#6af4d0", 1)):
                    painter.setPen(QPen(QColor(color), weight))
                    painter.drawLine(point(a * scale, cross), point(b * scale, cross))
                    for v in (a * scale, b * scale):
                        painter.drawLine(point(v, cross - 4), point(v, cross + 4))
                text = str(b - a)
                width = painter.fontMetrics().horizontalAdvance(text) + 8
                if (b - a) * scale >= (17 if axis else width) + 5:
                    badge = QRectF(0, 0, width, 16)
                    badge.moveCenter(point((a + b) * scale / 2, cross))
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(QColor("#0a5248"))
                    painter.drawRoundedRect(badge, 3, 3)
                    painter.setPen(QColor("#dafff4"))
                    painter.drawText(badge, Qt.AlignCenter, text)
        painter.restore()

    def _set_snap_guides(self, guides=(None, None)):
        if self._snap_guides == guides:
            return
        origin, scale = self._transform()
        for axis, (old, new) in enumerate(zip(self._snap_guides, guides)):
            if old == new:
                continue
            for guide in (old, new):
                if not guide:
                    continue
                if not guide.gaps:
                    a, b = guide.span
                    along = guide.line * scale
                    rect = (QRectF(a * scale, along - 3, (b - a) * scale, 6) if axis
                            else QRectF(along - 3, a * scale, 6, (b - a) * scale))
                    self.update(rect.translated(origin).adjusted(-1, -1, 1, 1).toAlignedRect())
                else:
                    cross = sum(guide.span) * scale / 2
                    for a, b in guide.gaps:
                        rect = (QRectF(cross - 25, a * scale, 50, (b - a) * scale) if axis
                                else QRectF(a * scale, cross - 10, (b - a) * scale, 20))
                        self.update(rect.translated(origin).adjusted(-3, -3, 3, 3).toAlignedRect())
        self._snap_guides = guides

    def _move(self, index: int, x: int, y: int, dragging: bool = False, *, continued: bool = False) -> bool:
        layer = self.page.layers[index]
        if len(self.selection) > 1 and not can_group(self.page, self.selection):
            return False
        dx, dy = clamp_delta(self.page, self.selection or (index,), x - layer.x, y - layer.y)
        x, y = layer.x + dx, layer.y + dy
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

    def _end_drag(self, *, cancel=False):
        self._placing_pivot = False
        if not self.dragging:
            return
        if cancel and self._drag_moved:
            _, x, y = self._drag_origin
            self._move(self._drag_index, x, y, dragging=True)
        self._drag_origin = None
        self._drag_point = None
        self._drag_axis = self._snap_targets = None
        self._set_snap_guides()
        self.drag_finished.emit()

    def _resolve_guides(self, targets, x, y, landing, *, lock_x=False, lock_y=False, releasing=False):
        tolerance = self.snap_options.distance / max(1, self._transform()[1])
        return targets.resolve(x, y, tolerance, lock_x=lock_x, lock_y=lock_y,
                               previous=self._snap_guides, hold=tolerance / 2,
                               releasing=releasing, landing=landing)

    def _drag_to(self, point, modifiers, *, releasing=False):
        self._drag_point = point
        start, x, y = self._drag_origin
        dx, dy = round(point.x() - start.x()), round(point.y() - start.y())
        if (dx or dy) and modifiers & Qt.ShiftModifier:
            if not self._drag_axis:
                self._drag_axis = "x" if abs(dx) >= abs(dy) else "y"
            if self._drag_axis == "x":
                dy = 0
            else:
                dx = 0
        else:
            self._drag_axis = None
        guides = (None, None)
        nx, ny = x + dx, y + dy
        if self.snap_enabled and not modifiers & Qt.AltModifier and (dx or dy):
            previewed = self._snap_targets is not None
            if not previewed:
                self._snap_targets = build_snap_targets(self.page, self._drag_index, self.images,
                                                        group=self.selection, options=self.snap_options)
            # Compare against raw pointer travel, not a rounded layer position.
            # At 4x the difference between these can be two screen pixels.
            guides = self._resolve_guides(
                self._snap_targets, x + (point.x() - start.x() if dx else 0),
                y + (point.y() - start.y() if dy else 0), (nx, ny),
                lock_x=not dx, lock_y=not dy, releasing=releasing and previewed)
            if guides[0]:
                nx = guides[0].position
            if guides[1]:
                ny = guides[1].position
        self._set_snap_guides(guides)
        self._move(self._drag_index, nx, ny, dragging=True)
        if dx or dy or self._drag_moved:
            layer = self.page.layers[self._drag_index]
            info = f"X {layer.x}   Y {layer.y}     ΔX {layer.x - x:+d}   ΔY {layer.y - y:+d}"
            labels = [guide.caption(i) for i, guide in enumerate(guides) if guide]
            if labels:
                info += "\n" + "   ·   ".join(labels)
            self.drag_info.emit(info)

    def _hit(self, index, point, *, whole=False):
        layer = self.page.layers[index]
        if not layer.visible or not layer.opacity:
            return False
        parent = self.page.container(layer.parent)
        if parent and (not parent.visible or not parent.opacity
                       or not _contains_pixel(self._container_rect(parent), point)):
            return False
        rect, rotation = self._layer_geometry(index)
        image = self.images.get(layer.asset)
        if layer.kind == "image" and image is not None:
            if not _contains_pixel(QRectF(pixel_bounds(rect, rotation)), point):
                return False
            if not whole:
                rect, rotation = self._layer_geometry(index, sampling=True)
        inverse, _ = rotation.inverted()
        local = inverse.map(point)
        if not _contains_pixel(rect, local):
            return False
        if whole:
            return True
        if layer.kind == "arc":
            _, paths = arc_paths(rect, layer.arc)
            return any(path.contains(local) for path in paths)
        if image is not None and image.hasAlphaChannel():
            ix = min(image.width() - 1, int((local.x() - rect.left()) * image.width() / rect.width()))
            iy = min(image.height() - 1, int((local.y() - rect.top()) * image.height() / rect.height()))
            return bool(image.pixelColor(ix, iy).alpha())
        return True

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if (self.peeking or self.clean_preview or self.difference or self.page is None
                or event.button() != Qt.MouseButton.LeftButton):
            return
        self.setFocus()
        point = self._device_position(event.position())
        self._end_drag()
        self._drag_moved = False
        if self.editing_pivot and self.selected_index >= 0:
            self._placing_pivot = True
            self._place_pivot(point)
            return
        if self._screen_path().contains(point):
            toggle = event.modifiers() & Qt.ControlModifier
            # A hollow icon or a thin arc can be hard to grab at 1x. Alt gives
            # the existing selection priority, while normal clicks pass through.
            index = None
            if not toggle and event.modifiers() & Qt.AltModifier:
                index = next((i for i in self.selection if self._hit(i, point, whole=True)), None)
            if index is None:
                index = next((i for i in reversed(self.page.draw_order()) if self._hit(i, point)), None)
            if index is not None:
                if toggle:
                    self.toggle_selected.emit(index)
                    return
                if index not in self.selection:
                    self.selected.emit(index)
                elif not can_group(self.page, self.selection):
                    return
                layer = self.page.layers[index]
                self._drag_index = index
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
        if not event.buttons() & Qt.LeftButton:
            self._end_drag()
            return
        if self._placing_pivot:
            self._place_pivot(point)
            return
        if self.dragging:
            self._drag_to(point, event.modifiers())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            if self.dragging:
                point = self._device_position(event.position())
                if (len(self.selection) > 1 and not self._drag_moved and self._drag_point is None
                        and point == self._drag_origin[0] and not event.modifiers()):
                    self.anchor_clicked.emit(self._drag_index)
                else:
                    self._drag_to(point, event.modifiers(), releasing=True)
                self._end_drag()
            self._placing_pivot = False

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.cursor_changed.emit("")

    def event(self, event):
        if event.type() == QEvent.UngrabMouse:
            self._end_drag()
        if event.type() == QEvent.ShortcutOverride:
            if self.dragging or ((self.peeking or self.clean_preview or self.difference) and event.key() in
                                 (Qt.Key_Delete, Qt.Key_A, Qt.Key_D, Qt.Key_Z, Qt.Key_Y,
                                  Qt.Key_BracketLeft, Qt.Key_BracketRight)):
                event.accept()
                return True
        return super().event(event)

    def _update_drag_modifier(self, event, pressed):
        flags = {Qt.Key_Alt: Qt.AltModifier, Qt.Key_Shift: Qt.ShiftModifier}
        if self.dragging and self._drag_point is not None and event.key() in flags:
            flag = flags[event.key()]
            mods = event.modifiers() | flag if pressed else event.modifiers() & ~flag
            self._drag_to(self._drag_point, mods)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            if self.dragging:
                self._end_drag(cancel=True)
            elif self.editing_pivot:
                self.set_pivot_edit(False)
                self.selected.emit(-1)
            else:
                self.selected.emit(-1)
            event.accept()
            return
        if self.dragging:
            self._update_drag_modifier(event, True)
            event.accept()
            return
        if event.key() == Qt.Key_D and not event.modifiers() and not self.reference.isNull():
            if not event.isAutoRepeat():
                self.set_difference(True)
            event.accept()
            return
        if event.key() == Qt.Key_P and not event.modifiers():
            if not event.isAutoRepeat():
                self.set_clean_preview(True)
            event.accept()
            return
        if event.key() == Qt.Key_Space and not event.modifiers() and not self.reference.isNull():
            if not event.isAutoRepeat():
                self.set_peek(True)
            event.accept()
            return
        keys = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if event.key() in keys and self.page and self.selected_index >= 0 and not self.peeking and not self.clean_preview:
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
        if self.dragging:
            self._update_drag_modifier(event, False)
            event.accept()
            return
        if event.key() == Qt.Key_D and self.difference:
            if not event.isAutoRepeat():
                self.set_difference(False)
            event.accept()
            return
        if event.key() == Qt.Key_P and self.clean_preview:
            if not event.isAutoRepeat():
                self.set_clean_preview(False)
            event.accept()
            return
        if not event.isAutoRepeat() and self._key_move and event.key() == self._key_move[0]:
            self._key_move = None
        if event.key() == Qt.Key_Space and self.peeking:
            if not event.isAutoRepeat():
                self.set_peek(False)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self._end_drag()
        self.set_difference(False)
        self.set_clean_preview(False)
        self._key_move = None
        self.set_peek(False)
        super().focusOutEvent(event)

    def hideEvent(self, event):
        self._clear_drop()
        self._end_drag()
        self.set_difference(False)
        self.set_clean_preview(False)
        self._key_move = None
        self.set_peek(False)
        super().hideEvent(event)

    def _invalidate_drop(self, layer):
        if layer is None:
            return
        parent = self.page.container(layer.parent)
        origin, scale = self._transform()
        offset = QPointF(layer.x + (parent.x if parent else 0), layer.y + (parent.y if parent else 0))
        width, height = layer.size(self.images)
        xy = origin + offset * scale
        rect = QRectF(xy.x(), xy.y(), width * scale, height * scale)
        self.update(rect.adjusted(-3, -3, 3, 3).toAlignedRect())

    def _clear_drop(self):
        if self._drop_preview is not None:
            self._invalidate_drop(self._drop_preview)
            self._drop_preview = self._drop_targets = None
            self._set_snap_guides()
            self.drag_finished.emit()

    def _preview_asset(self, event, *, releasing=False):
        point = self._device_position(event.position())
        if not self._screen_path().contains(point):
            self._clear_drop()
            return None
        try:
            asset = Asset(**json.loads(bytes(event.mimeData().data(ASSET_MIME))))
        except (TypeError, ValueError):
            return None
        if asset not in self.images:
            return None
        layer = self.page.image_at(asset, floor(point.x()), floor(point.y()))
        old = self._drop_preview
        if old is None or old.asset != asset or old.parent != layer.parent:
            self._clear_drop()
            # Build the ordinary drag index without editing the page.
            if self.snap_enabled:
                page = replace(self.page, layers=[*self.page.layers, layer])
                self._drop_targets = build_snap_targets(page, len(page.layers) - 1, self.images,
                                                        options=self.snap_options)
            releasing = False
        parent = self.page.container(layer.parent)
        guides = None, None
        if self._drop_targets and not event.modifiers() & Qt.AltModifier:
            guides = self._resolve_guides(self._drop_targets, point.x() - (parent.x if parent else 0),
                                           point.y() - (parent.y if parent else 0), (layer.x, layer.y),
                                           releasing=releasing)
            if guides[0]:
                layer.x = guides[0].position
            if guides[1]:
                layer.y = guides[1].position
        if self._drop_preview != layer or self._snap_guides != guides:
            self._invalidate_drop(self._drop_preview)
            self._drop_preview = layer
            self._invalidate_drop(layer)
            self._set_snap_guides(guides)
            label = parent.title if parent else "画布"
            details = "   ·   ".join(g.caption(i) for i, g in enumerate(guides) if g)
            self.drag_info.emit(f"{label}   X {layer.x}   Y {layer.y}\n{details or '松开放置 · Alt 暂停吸附'}")
        return layer

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self.page and event.mimeData().hasFormat(ASSET_MIME):
            self.probe.set_mode("")
            self._preview_asset(event)
            event.acceptProposedAction()
        elif self.page and _dropped_image_paths(event.mimeData()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if self.page and event.mimeData().hasFormat(ASSET_MIME):
            supported = self._preview_asset(event) is not None
        else:
            supported = (self.page and _dropped_image_paths(event.mimeData())
                         and self._screen_path().contains(self._device_position(event.position())))
        if supported:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._clear_drop()
        event.accept()

    def dropEvent(self, event) -> None:  # noqa: N802
        if self.page is None:
            return
        if event.mimeData().hasFormat(ASSET_MIME):
            layer = self._preview_asset(event, releasing=True)
            self._clear_drop()
            if layer:
                self.asset_dropped.emit(layer)
                event.acceptProposedAction()
            return
        point = self._device_position(event.position())
        paths = _dropped_image_paths(event.mimeData())
        if paths and self._screen_path().contains(point):
            self.files_dropped.emit(paths, floor(point.x()), floor(point.y()))
            event.acceptProposedAction()
