import os
import unittest
from dataclasses import replace
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from studio.layout_bounds import alignment_bounds, render_sprite
from studio.layout_canvas import LayoutCanvas
from studio.layout_project import Asset, Layer, Page, drawn_bounds, positioning_code


class VisibleBoundsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.asset = Asset("image.c", "icon")
        self.image = QImage(37, 29, QImage.Format_ARGB32_Premultiplied)
        self.image.fill(Qt.transparent)
        with QPainter(self.image) as painter:
            painter.fillRect(4, 4, 14, 11, QColor("#aaffff"))
            painter.fillRect(6, 12, 6, 15, QColor("#dddddd"))
        self.images = {self.asset: self.image}
        self.layer = Layer(self.asset, x=-15, y=31, align="CENTER")

    def visible(self, layer=None):
        return alignment_bounds(layer or self.layer, self.images, visible=True)

    def test_local_visible_box_preserves_original_size_and_lvgl_offsets(self):
        group = Layer(kind="container", key="page_1", x=54, y=12, width=71, height=49)
        self.layer.parent = group.key
        page = Page("A", 240, 240, "circle", layers=[group, self.layer])
        code = positioning_code(page, self.layer, 37, 29)
        self.assertEqual(alignment_bounds(self.layer, self.images), (-15, 31, 37, 29))
        self.assertEqual(self.visible(), (-11, 35, 14, 23))
        self.assertEqual(self.layer.size(self.images), (37, 29))
        self.assertEqual(code, positioning_code(page, self.layer, *self.layer.size(self.images)))

    def test_low_alpha_and_odd_scanline_widths_count_only_real_pixels(self):
        self.image.setPixelColor(35, 2, QColor(255, 0, 0, 1))
        self.assertEqual(self.visible(), (-11, 33, 32, 25))
        self.image.setPixelColor(35, 2, QColor(Qt.transparent))
        self.assertEqual(self.visible(), (-11, 35, 14, 23))
        self.images[self.asset] = QImage(23, 21, QImage.Format_RGB32)
        self.images[self.asset].fill(Qt.black)
        self.assertEqual(self.visible(), (-15, 31, 23, 21))

    def test_unavailable_or_fully_transparent_uses_whole_box(self):
        self.image.fill(Qt.transparent)
        for layer in (self.layer, replace(self.layer, rotation=330), replace(self.layer, opacity=0),
                      Layer(Asset("missing.png"), 12, 24, scale=137)):
            self.assertEqual(self.visible(layer), alignment_bounds(layer, self.images))

    def test_non_image_layers_keep_their_bounds_even_when_referencing_a_texture(self):
        for kind in ("text", "arc", "container", "chart"):
            layer = Layer(kind=kind, asset=self.asset if kind == "arc" else None,
                          width=113, height=45, x=-22, y=-18)
            self.assertEqual(self.visible(layer), (-22, -18, 113, 45))

    def test_translation_reuses_transform_but_pixel_or_transform_changes_recompute(self):
        layer = replace(self.layer, rotation=450, scale=137)
        with patch("studio.layout_bounds.render_sprite", wraps=render_sprite) as render:
            x, y, w, h = self.visible(layer)
            for i in range(-20, 20):
                translated = replace(layer, x=layer.x + i, y=layer.y - i)
                self.assertEqual(self.visible(translated), (x + i, y - i, w, h))
            self.assertEqual(render.call_count, 1)
            self.visible(replace(layer, pivot_x=-7, pivot_y=52))
            self.visible(replace(layer, scale=315))
            self.visible(replace(layer, opacity=25))
            self.image.fill(Qt.black)
            self.visible(layer)
            self.assertEqual(render.call_count, 5)

    def test_rotated_visible_box_matches_device_paint_including_external_pivot(self):
        canvas = LayoutCanvas()
        self.addCleanup(canvas.close)
        for angle, scale, opacity in ((0, 137, 100), (900, 256, 60), (450, 137, 91),
                                      (-373, 312, 37), (1350, 256, 100)):
            with self.subTest(angle=angle, scale=scale):
                layer = replace(self.layer, x=120, y=137, pivot_x=44, pivot_y=-6,
                                rotation=angle, scale=scale, opacity=opacity)
                target = QImage(300, 300, QImage.Format_ARGB32_Premultiplied)
                target.fill(Qt.transparent)
                canvas.configure(Page("A", 300, 300, "square", layers=[layer]), self.images, QImage(), -1)
                with QPainter(target) as painter:
                    painter.setRenderHint(QPainter.Antialiasing)
                    canvas._paint_layers(painter, QRectF(target.rect()), 1, clean=True)
                mask = target.convertToFormat(QImage.Format_RGBA8888)
                rendered = Image.frombytes("RGBA", (300, 300), bytes(mask.constBits()))
                x, y, right, bottom = rendered.getchannel("A").getbbox()
                self.assertEqual(self.visible(layer), (x, y, right - x, bottom - y))

    def test_oversized_transform_falls_back_before_allocating_device_mask(self):
        layer = replace(self.layer, scale=65535, rotation=490, pivot_x=90, pivot_y=-42)
        with patch("studio.layout_bounds.QImage") as alloc:
            self.assertEqual(self.visible(layer), drawn_bounds(layer, 37, 29))
            alloc.assert_not_called()
