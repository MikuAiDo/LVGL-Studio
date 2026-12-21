import os
import unittest
from copy import deepcopy

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from studio.layout_canvas import LayoutCanvas
from studio.layout_match import match_reference
from studio.layout_project import Asset, Layer, Page


def solid(w, h, color):
    image = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor(color))
    return image


def icon():
    image = solid(29, 23, Qt.transparent)
    with QPainter(image) as painter:
        painter.fillRect(4, 4, 18, 7, QColor("#60b4ff"))
        painter.fillRect(4, 11, 7, 8, QColor("#f88c00"))
        painter.fillRect(9, 7, 4, 8, QColor("#f0e1f1"))
        painter.fillRect(21, 2, 3, 9, QColor(10, 221, 145, 140))
    return image


class LayoutMatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.asset = Asset("ui/img/example.c", "example")
        self.sprite = icon()
        self.images = {self.asset: self.sprite}
        self.layer = Layer(self.asset, 80, 90, align="CENTER")
        self.page = Page("对齐", 240, 240, "circle", layers=[self.layer], opacity=0, reference_visible=False)
        self.ref = solid(240, 240, "#103351")

    def match(self, **options):
        return match_reference(self.page, len(self.page.layers) - 1, self.images, self.ref, **options)

    def test_exact_radius_and_rgb565_rounding_with_transparent_margin(self):
        with QPainter(self.ref) as painter:
            painter.drawImage(104, 66, self.sprite.convertToFormat(QImage.Format_RGB16)
                              .convertToFormat(QImage.Format_ARGB32))
            # Repaint the transparent area as an unrelated background so that
            # a rectangular crop comparison would miss the actual motif.
            painter.fillRect(104, 66, 3, 23, QColor("#fef800"))
        before = deepcopy(self.page)
        self.assertEqual(self.match(), (104, 66))
        self.assertEqual(self.page, before)
        self.page.opacity = 100
        self.page.reference_visible = True
        self.page.reference_on_top = False
        self.assertEqual(self.match(), (104, 66))
        with self.assertRaises(ValueError):
            self.match(radius=23)

    def test_canvas_rotation_scale_and_offset_parent_return_local_position(self):
        parent = Layer(kind="container", key="page_1", x=60, y=50, width=112, height=125, opacity=81)
        self.layer.parent = parent.key
        self.page.layers.insert(0, parent)
        self.layer.pivot_x, self.layer.pivot_y = 5, 19
        self.layer.scale = 137
        self.layer.opacity = 88
        canvas = LayoutCanvas()
        self.addCleanup(canvas.close)
        canvas.resize(272, 272)
        for angle in (0, 373, 900, -450):
            with self.subTest(angle=angle):
                self.layer.x, self.layer.y, self.layer.rotation = 38, 53, angle
                canvas.configure(self.page, self.images, QImage(), -1)
                frame = canvas.grab().toImage().scaled(272, 272)
                self.ref = frame.copy(16, 16, 240, 240)
                self.layer.x, self.layer.y = 46, 44
                self.assertEqual(self.match(), (38, 53))
                self.assertEqual((self.layer.x, self.layer.y), (46, 44))

    def test_unique_current_match_and_two_identical_candidates(self):
        with QPainter(self.ref) as painter:
            painter.drawImage(80, 90, self.sprite)
        self.assertEqual(self.match(), (80, 90))
        with QPainter(self.ref) as painter:
            painter.drawImage(56, 90, self.sprite)
        with self.assertRaisesRegex(ValueError, "相似"):
            self.match()
        self.assertEqual(self.match(radius=8), (80, 90))

    def test_background_clipping_and_images_outside_parent_are_not_matches(self):
        self.layer.x, self.layer.y = 4, 4
        with QPainter(self.ref) as painter:
            painter.drawImage(1, 1, self.sprite)
        with self.assertRaises(ValueError):
            self.match()
        self.page.shape = "square"
        self.assertEqual(self.match(), (1, 1))
        parent = Layer(kind="container", key="page_1", x=22, y=20, width=90, height=100)
        self.layer.parent = parent.key
        self.page.layers.insert(0, parent)
        with self.assertRaises(ValueError):
            self.match()
        self.ref.fill(QColor("#ee0066"))
        with self.assertRaises(ValueError):
            self.match()

    def test_flat_full_screen_reference_has_no_alignment_evidence(self):
        self.page.shape = "square"
        self.layer.x, self.layer.y = 10, 12
        self.images[self.asset] = self.ref.copy()
        with self.assertRaises(ValueError):
            self.match()

    def test_inactive_signal_bar_is_not_a_match_for_active_signal(self):
        # On a dark background an unlit translucent bar differs visibly from
        # white, even though white falls in its possible compositing interval.
        active = solid(30, 27, Qt.transparent)
        inactive = active.copy()
        for image, opacity in ((active, 255), (inactive, 75)):
            with QPainter(image) as painter:
                for i in range(4):
                    color = QColor(255, 255, 255, 255 if i < 3 else opacity)
                    painter.fillRect(2 + 7 * i, 17 - 5 * i, 5, 7 + 5 * i, color)
        with QPainter(self.ref) as painter:
            painter.drawImage(86, 100, active)
        self.images[self.asset] = inactive
        with self.assertRaises(ValueError):
            self.match()
        self.images[self.asset] = active
        self.assertEqual(self.match(), (86, 100))

    def test_panel_can_match_behind_overlaid_digits(self):
        panel = solid(120, 88, Qt.transparent)
        with QPainter(panel) as painter:
            for y in range(panel.height()):
                painter.fillRect(0, y, 120, 1, QColor(16 + y, 70 + y, 230 - 2 * y))
        self.images[self.asset] = panel
        with QPainter(self.ref) as painter:
            painter.drawImage(66, 74, panel)
            for x in range(82, 166, 12):
                painter.fillRect(x, 97, 6, 39, QColor(Qt.white))
        self.assertEqual(self.match(), (66, 74))

    def test_shared_panel_background_cannot_hide_unrelated_artwork(self):
        for w, h in ((72, 14), (12, 7)):
            with self.subTest(size=(w, h)):
                panel = solid(120, 88, "#111111")
                other = panel.copy()
                with QPainter(panel) as painter:
                    painter.fillRect(12, 16, w, h, QColor(Qt.green))
                with QPainter(other) as painter:
                    painter.fillRect(12, 56, w, h, QColor(Qt.red))
                self.images[self.asset] = panel
                with QPainter(self.ref) as painter:
                    painter.drawImage(66, 74, other)
                with self.assertRaises(ValueError):
                    self.match()

    def test_empty_missing_invisible_or_excessive_image(self):
        for source in (QImage(), solid(15, 15, Qt.transparent), solid(1, 1, Qt.white)):
            self.images[self.asset] = source
            with self.assertRaises(ValueError):
                self.match()
        self.images[self.asset] = self.sprite
        self.layer.scale = 65535
        with self.assertRaises(ValueError):
            self.match()
        self.layer.scale = 256
        self.layer.visible = False
        with self.assertRaises(ValueError):
            self.match()
        self.layer.visible = True
        self.ref = QImage()
        with self.assertRaises(ValueError):
            self.match()
