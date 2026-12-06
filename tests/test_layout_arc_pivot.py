import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from studio.layout_arc import ArcStyle, arc_paths
from studio.layout_assets import read_c_images
from studio.layout_dialog import LayoutDialog
from studio.layout_project import Asset, Layer, LayoutProject, Page, drawn_bounds, widget_code
from studio.settings_model import StudioSettings


class ArcAndPivotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_arc_wrap_full_empty_and_asymmetric_dimensions(self):
        style = ArcStyle(start=140, end=40, minimum=20, maximum=100, value=61)
        self.assertEqual(style.sweeps(), (260, 133))
        rect = QRectF(7, 13, 121, 81)
        center, (track, indicator) = arc_paths(rect, replace(style, start=0, end=360, value=20))
        self.assertEqual(center, QPointF(47, 53))
        self.assertFalse(track.contains(center))
        self.assertTrue(track.contains(QPointF(47, 15)))
        self.assertTrue(indicator.isEmpty())
        self.assertEqual(replace(style, value=100).sweeps(), (260, 260))
        self.assertEqual(replace(style, start=40).sweeps(), (0, 0))

    def test_inline_arc_range_parent_export_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = LayoutProject(Path(tmp))
            group = Layer(kind="container", key="page_1", name="温控", width=120, height=100)
            page = Page("温控", 240, 240, "square", layers=[group])
            project.pages.append(page)
            d = LayoutDialog(project, StudioSettings())
            self.addCleanup(d.close)
            texture = Asset("ui/img/heat.c", "heat")
            d.images[texture] = QImage(120, 120, QImage.Format_RGB32)
            d._canvas_select(0)
            d._new_widget("arc")
            editor = d.arc_fields
            self.assertLess(editor.numbers["minimum"].maximum(), editor.numbers["maximum"].value())
            editor.numbers["minimum"].setValue(20)
            editor.numbers["start"].setValue(140)
            editor.numbers["end"].setValue(40)
            editor.numbers["track_width"].setValue(20)
            editor.texture.setCurrentIndex(1)
            child = page.layers[1]
            self.assertEqual((child.parent, child.x, child.y, child.width), ("page_1", 10, 0, 100))
            editor.numbers["value"].setValue(37)
            self.assertEqual(child.arc.value, 37)
            d.undo.click()
            self.assertEqual(page.layers[1].arc.value, 50)
            d.redo.click()
            code = widget_code(page, 0, d.images)
            for line in ("lv_arc_create(page_1)", "lv_arc_set_bg_angles(arc_2, 140, 40)",
                         "lv_arc_set_value(arc_2, 37)", "lv_obj_set_style_arc_width(arc_2, 20, LV_PART_MAIN)",
                         "lv_obj_set_style_arc_image_src(arc_2, &heat, LV_PART_INDICATOR)"):
                self.assertIn(line, code)
            self.assertTrue(d.flush())
            self.assertEqual(LayoutProject(project.workspace).pages, [page])

    def test_pivot_pick_under_zoom_parent_and_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = LayoutProject(Path(tmp))
            group = Layer(kind="container", key="page_1", x=20, y=10, width=150, height=180)
            asset = Asset("hand.png")
            image = QImage(15, 96, QImage.Format_RGB32)
            image.fill(Qt.white)
            image.save(str(Path(tmp) / asset.path))
            project.assets.append(asset)
            layer = Layer(asset, 30, 20, rotation=900, parent=group.key)
            page = Page("Clock", 240, 240, "square", layers=[group, layer])
            project.pages.append(page)
            d = LayoutDialog(project, StudioSettings())
            self.addCleanup(d.close)
            d._canvas_select(1)
            d.canvas.set_zoom(2)
            d.pick_pivot.click()
            origin, zoom = d.canvas._transform()
            start = (origin + QPointF(54, 101) * zoom).toPoint()
            end = (origin + QPointF(57, 119) * zoom).toPoint()
            QTest.mousePress(d.canvas, Qt.LeftButton, pos=start)
            QTest.mouseMove(d.canvas, end)
            QTest.mouseRelease(d.canvas, Qt.LeftButton, pos=end)
            d.pick_pivot.click()
            self.assertEqual(layer.pivot(15, 96), (7, 89))
            self.assertEqual(drawn_bounds(layer, 15, 96), (30, 102, 96, 15))
            self.assertEqual(len(d.undo_history[page.id]), 1)
            self.assertIn("lv_image_set_pivot(img_2, 7, 89)", widget_code(page, 0, d.images))
            d.pivot_x.setValue(-3)
            d.scale.setValue(137)
            self.assertTrue(d.flush())
            self.assertEqual(LayoutProject(project.workspace).pages, [page])
            d.center_pivot.click()
            self.assertEqual(layer.pivot(15, 96), (7, 48))
            d.undo.click()
            self.assertEqual(page.layers[1].pivot(15, 96), (-3, 89))
            d.flush()

    def test_inline_arc_slider_colors_size_and_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = LayoutProject(Path(tmp))
            page = Page("温控", 240, 240, "square")
            project.pages.append(page)
            d = LayoutDialog(project, StudioSettings())
            self.addCleanup(d.close)
            d._new_widget("arc")
            d._new_widget("arc")
            editor = d.arc_fields
            n = editor.numbers
            before = len(d.undo_history[page.id])
            editor.slider.setSliderDown(True)
            for v in (55, 60, 75):
                editor.slider.setValue(v)
                self.assertEqual(page.layers[1].arc.value, v)
                self.assertEqual(n["value"].value(), v)
            editor.slider.setSliderDown(False)
            self.assertEqual(len(d.undo_history[page.id]), before + 1)
            d.undo.click()
            self.assertEqual(editor.slider.value(), 50)
            n["minimum"].setValue(80)
            self.assertEqual((editor.slider.minimum(), page.layers[1].arc.value), (80, 80))
            n["width"].setValue(123)
            n["height"].setValue(101)
            editor.name.setFocus()
            QTest.keyClicks(editor.name, "heat")
            editor.colors["track_color"].selectAll()
            QTest.keyClicks(editor.colors["track_color"], "#222244")
            editor.rounded.click()
            code = widget_code(page, 1, d.images)
            self.assertIn("lv_obj_set_size(arc_2, 123, 101)", code)
            self.assertIn("lv_color_hex(0x222244)", code)
            self.assertIn("false, LV_PART_MAIN", code)
            self.assertEqual(d.layers.currentItem().text(), "heat")
            history = len(d.undo_history[page.id])
            d._canvas_select(0)
            self.assertEqual((n["width"].value(), editor.slider.value()), (240, 50))
            self.assertEqual(len(d.undo_history[page.id]), history)
            self.assertTrue(d.flush())
            self.assertEqual(LayoutProject(project.workspace).pages, [page])

    def test_rgb565_texture_with_padded_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "heat.c"
            path.write_text("static const uint8_t data[] = {0,248,0,0,31,0,0,0};"
                            "const lv_image_dsc_t heat = {.header.cf=LV_COLOR_FORMAT_RGB565,"
                            ".header.w=1,.header.h=2,.header.stride=4,.data=data,};")
            images, errors = read_c_images(path)
            self.assertFalse(errors)
            self.assertEqual(images["heat"].pixelColor(0, 0).getRgb(), (255, 0, 0, 255))
            self.assertEqual(images["heat"].pixelColor(0, 1).getRgb(), (0, 0, 255, 255))

    def test_quarter_turn_keeps_pivot_pixel_on_its_device_coordinate(self):
        from studio.layout_canvas import LayoutCanvas
        asset = Asset("hand.png")
        image = QImage(15, 96, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        image.setPixelColor(7, 89, Qt.white)
        layer = Layer(asset, 113, 31, rotation=900, pivot_x=7, pivot_y=89)
        canvas = LayoutCanvas()
        canvas.configure(Page("Clock", 240, 240, "square", layers=[layer]), {asset: image}, QImage(), -1)
        canvas.resize(272, 272)
        result = canvas.grab().toImage()
        self.assertGreaterEqual(result.pixelColor(136, 136).red(), 250)
        self.assertLessEqual(result.pixelColor(135, 136).red(), 3)
