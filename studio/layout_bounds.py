"""Bounds in parent coordinates for image alignment and snapping."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import replace

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter

from .layout_project import Layer, drawn_bounds, image_geometry


def render_sprite(layer, image, opacity, *, max_pixels=512 * 512):
    """Rasterize once at device resolution, with the same clipping as LayoutCanvas."""
    size = image.width(), image.height()
    left, top, w, h = drawn_bounds(layer, *size)
    if not w or not h or w * h > max_pixels or max(w, h) > 4096:
        raise ValueError("图片尺寸超出贴合范围，请调整缩放后重试。")
    target = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    target.fill(Qt.transparent)
    rect, rotation = image_geometry(layer, *size, sampling=True)
    with QPainter(target) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, layer.scale != 256 or layer.rotation != 0)
        painter.setOpacity(opacity)
        painter.translate(-left, -top)
        painter.setWorldTransform(rotation, True)
        painter.drawImage(rect, image)
    return target, left, top


# Keep only the offsets, not the source images or rendered buffers. QImage's
# cache key changes when a pixel changes, including for reloaded assets.
_bounds: OrderedDict[tuple, tuple[int, int, int, int]] = OrderedDict()
_MAX_PIXELS = 1024 * 1024


def _visible_box(layer, image):
    if layer.scale == 256 and not layer.rotation and layer.opacity == 100:
        # At native size the source alpha is already the device mask.
        if not image.hasAlphaChannel() or image.width() * image.height() > _MAX_PIXELS:
            return None
        sprite, left, top = image, 0, 0
    else:
        try:
            sprite, left, top = render_sprite(layer, image, layer.opacity / 100, max_pixels=_MAX_PIXELS)
        except ValueError:
            return None
    alpha = sprite.convertToFormat(QImage.Format_Alpha8)
    # In Qt each row may contain padding bytes, especially for odd widths.
    mask = Image.frombytes("L", (alpha.width(), alpha.height()), bytes(alpha.constBits()),
                           "raw", "L", alpha.bytesPerLine(), 1)
    bounds = mask.getbbox()
    if not bounds:
        return None
    x, y, right, bottom = bounds
    return left + x, top + y, right - x, bottom - y


def alignment_bounds(layer: Layer, images, *, visible=False) -> tuple[int, int, int, int]:
    """Get the whole transformed box or the nontransparent image footprint.

    Do not clip to the parent or device. A partial offscreen move must not
    change the alignment target, and LVGL offsets still use the source size.
    """
    image = images.get(layer.asset) if visible and layer.kind == "image" else None
    if image is None or image.isNull() or not layer.opacity:
        return drawn_bounds(layer, *layer.size(images))
    key = (image.cacheKey(), layer.scale, layer.rotation, layer.pivot_x, layer.pivot_y, layer.opacity)
    if key not in _bounds:
        local = replace(layer, x=0, y=0)
        _bounds[key] = _visible_box(local, image) or drawn_bounds(local, image.width(), image.height())
        if len(_bounds) > 512:
            _bounds.popitem(last=False)
    else:
        _bounds.move_to_end(key)
    x, y, width, height = _bounds[key]
    return layer.x + x, layer.y + y, width, height
