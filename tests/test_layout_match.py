import os
import unittest
from copy import deepcopy

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from studio.layout_canvas import LayoutCanvas
from studio.layout_match import match_reference, reference_placements, ReviewNeeded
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

    def test_full_page_finds_far_icon_but_honours_explicit_local_radius(self):
        with QPainter(self.ref) as painter:
            painter.drawImage(168, 137, self.sprite)
        before = deepcopy(self.page)
        with self.assertRaises(ValueError):
            self.match(radius=24)
        self.assertEqual(self.match(), (168, 137))
        self.assertEqual(self.page, before)

    def test_duplicate_distant_icons_require_confirmation(self):
        with QPainter(self.ref) as painter:
            painter.drawImage(46, 64, self.sprite)
            painter.drawImage(162, 142, self.sprite)
        with self.assertRaises(ReviewNeeded) as ex:
            self.match()
        self.assertEqual({(p.x, p.y) for p in ex.exception.choices[:2]}, {(46, 64), (162, 142)})
        self.assertEqual((self.layer.x, self.layer.y), (80, 90))

    def test_full_page_uses_parent_local_coordinates_and_skips_outside_copy(self):
        parent = Layer(kind="container", key="page_1", x=52, y=61, width=114, height=100)
        self.page.layers.insert(0, parent)
        self.layer.parent = parent.key
        with QPainter(self.ref) as painter:
            painter.drawImage(177, 103, self.sprite)
            painter.drawImage(62, 75, self.sprite)
        self.assertEqual(self.match(), (10, 14))

    def test_low_alpha_fade_has_a_distinct_peak_on_a_flat_backing(self):
        self.ref.fill(QColor(12, 16, 19))
        faint = solid(81, 4, Qt.transparent)
        for x in range(1, 80):
            faint.setPixelColor(x, 1, QColor(255, 255, 255, 76 - abs(x - 40)))
            faint.setPixelColor(x, 2, QColor(255, 255, 255, 42 - abs(x - 40)))
        self.images[self.asset] = faint
        with QPainter(self.ref) as painter:
            painter.drawImage(42, 150, faint)
        pts = reference_placements(self.page, 0, self.images, self.ref)
        self.assertEqual((pts[0].x, pts[0].y), (42, 150))

    def test_partial_clip_keeps_negative_coordinates_and_requires_review(self):
        self.page.shape = "square"
        with QPainter(self.ref) as painter:
            painter.drawImage(-10, 100, self.sprite)
        with self.assertRaises(ReviewNeeded) as ex:
            self.match()
        point = ex.exception.choices[0]
        self.assertEqual((point.x, point.y), (-10, 100))

    def test_large_display_refines_distant_small_icon_to_one_pixel(self):
        self.page.width, self.page.height, self.page.shape = 1920, 1080, "square"
        self.ref = solid(1920, 1080, "#080808")
        with QPainter(self.ref) as painter:
            painter.drawImage(1863, 123, self.sprite)
        self.assertEqual(self.match(), (1863, 123))

    def test_scaled_rotated_far_match_uses_rendered_pivot_and_source_position(self):
        from studio.layout_bounds import render_sprite
        self.layer.scale = 205
        self.layer.rotation = -324
        self.layer.pivot_x, self.layer.pivot_y = 23, 2
        sprite, left, top = render_sprite(self.layer, self.sprite, 1)
        with QPainter(self.ref) as painter:
            painter.drawImage(left + 55, top - 30, sprite)
        self.assertEqual(self.match(), (135, 60))
