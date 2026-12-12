from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from studio.layout_assets import read_c_images
from studio.layout_canvas import LayoutCanvas
from studio.layout_dialog import LayoutDialog
from studio.layout_widget_dialog import ContainerDialog
from studio.layout_project import (
    Asset, Layer, LayoutProject, Page, alignment_offset, drawn_bounds, positioning_code,
)
from studio.main_window import MainWindow
from studio.settings_model import StudioSettings, save_settings


class LayoutProjectTests(unittest.TestCase):
    def test_lvgl_alignment_and_scale_use_unscaled_odd_dimensions(self):
        page = Page("Knob", 240, 241, "circle")
        layer = Layer(Asset("asset.png"), x=-2, y=50, scale=137, align="CENTER")
        self.assertEqual(alignment_offset(page, layer, 15, 16), (-115, -62))
        self.assertEqual(drawn_bounds(layer, 15, 16), (1, 53, 8, 9))
        self.assertEqual(positioning_code(page, layer, 15, 16),
                         "lv_obj_align(img, LV_ALIGN_CENTER, -115, -62);\n"
                         "lv_image_set_scale(img, 137);\n"
                         "lv_image_set_rotation(img, 0);\n"
                         "lv_obj_set_style_image_opa(img, 255, LV_PART_MAIN);")
        layer.align, layer.scale = "TOP_LEFT", 256
        self.assertEqual(alignment_offset(page, layer, 15, 16), (-2, 50))
        self.assertEqual(drawn_bounds(layer, 15, 16), (-2, 50, 15, 16))

    def test_older_pages_default_to_opaque_and_unrotated(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            project.pages.append(Page("Menu", 240, 240, "circle", layers=[
                Layer(Asset("image.png")),
            ]))
            project.save()
            data = json.loads(project.file.read_text(encoding="utf-8"))
            del data["pages"][0]["layers"][0]["opacity"]
            del data["pages"][0]["layers"][0]["rotation"]
            project.file.write_text(json.dumps(data), encoding="utf-8")
            loaded = LayoutProject(project.workspace)
            self.assertEqual(loaded.pages[0].layers, [Layer(Asset("image.png"))])

    def test_converter_images_keep_color_alpha_stride_and_skip_bad_descriptor(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "images.c"
            path.write_text("""
                static const uint8_t rgb_map[] = {0x00, 0xf8, 0x1f, 0x00, 0, 0, 128, 64, 0};
                const lv_image_dsc_t rgb = {
                    .header.cf = LV_COLOR_FORMAT_RGB565A8,
                    .header.w = 2, .header.h = 1, .header.stride = 6, .data = rgb_map,
                };
                static const uint8_t argb_map[] = {5, 7, 240, 91};
                const lv_image_dsc_t argb = {
                    .header = {.cf = LV_COLOR_FORMAT_ARGB8888, .w = 1, .h = 1},
                    .data = argb_map,
                };
                const lv_image_dsc_t unsupported = {
                    .header.cf = LV_COLOR_FORMAT_I4,
                    .header.w = 1, .header.h = 1, .data = argb_map,
                };
            """, encoding="utf-8")
            images, errors = read_c_images(path)
            self.assertEqual(set(images), {"rgb", "argb"})
            self.assertEqual(images["rgb"].pixelColor(0, 0).getRgb(), (255, 0, 0, 128))
            self.assertEqual(images["rgb"].pixelColor(1, 0).getRgb(), (0, 0, 255, 64))
            self.assertEqual(images["argb"].pixelColor(0, 0).getRgb(), (240, 7, 5, 91))
            self.assertIn("LV_COLOR_FORMAT_I4", errors[0])


class LayoutWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_text_inspector_updates_rendered_glyphs_and_keeps_frame_position(self):
        from PySide6.QtWidgets import QColorDialog

        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            fonts = Path(temp) / "fonts"
            fonts.mkdir()
            (fonts / "lv_font_montserrat_20.c").write_bytes(
                (Path(__file__).resolve().parents[1] / "third_party/lvgl/src/font/lv_font_montserrat_20.c").read_bytes())
            page = Page("文字", 240, 240, "square")
            project.pages.append(page)
            d = LayoutDialog(project, StudioSettings())
            try:
                d.show()
                d._new_widget("text")
                self.app.processEvents()
                editor = d.text_fields
                editor.auto_size.setChecked(False)
                layer = page.layers[0]
                original = layer.x, layer.y
                history = len(d.undo_history[page.id])
                QTest.keyClicks(editor.content, "AVA")
                self.assertEqual(layer.text, "AVA")
                self.assertEqual(len(d.undo_history[page.id]), history + 1)
                d.undo.click()
                self.assertEqual(editor.content.toPlainText(), "文本")
                d.redo.click()
                layer = page.layers[0]
                self.assertEqual(layer.text, "AVA")
                editor.font_symbol.setCurrentText("lv_font_montserrat_20")
                self.assertIn("行高", editor.metrics.text())
                editor.numbers["width"].setValue(124)
                editor.numbers["height"].setValue(50)
                editor.color.selectAll()
                QTest.keyClicks(editor.color, "#ff0000")

                def ink_bounds(channel):
                    origin, zoom = d.canvas._transform()
                    self.assertEqual(zoom, 1)
                    p = (origin + QPointF(layer.x, layer.y)).toPoint()
                    image = d.canvas.grab().toImage()
                    points = []
                    for y in range(1, layer.height - 1):
                        for x in range(1, layer.width - 1):
                            rgb = image.pixelColor(p.x() + x, p.y() + y).getRgb()
                            if rgb[channel] > 130 and rgb[(channel + 1) % 3] < 50:
                                points.append((x, y))
                    return min(x for x, _ in points), max(x for x, _ in points), max(y for _, y in points)

                left, right, _ = ink_bounds(0)
                editor.numbers["letter_space"].setValue(3)
                self.assertGreater(ink_bounds(0)[1], right)
                editor.text_align.setCurrentIndex(editor.text_align.findData("RIGHT"))
                self.assertGreater(ink_bounds(0)[0], left + 40)
                self.assertEqual((layer.x, layer.y), original)
                editor.content.setPlainText("AVA\n12")
                bottom = ink_bounds(0)[2]
                editor.numbers["line_space"].setValue(3)
                self.assertEqual(ink_bounds(0)[2], bottom + 3)

                def cancel_after_preview(picker):
                    picker.setCurrentColor(QColor("#0000ff"))
                    self.assertGreater(ink_bounds(2)[1], 100)
                    self.assertEqual(layer.color, "#ff0000")
                    return 0

                history = len(d.undo_history[page.id])
                with patch.object(QColorDialog, "exec", cancel_after_preview):
                    editor.swatch.click()
                self.assertEqual(len(d.undo_history[page.id]), history)
                self.assertGreater(ink_bounds(0)[1], 100)
                d._new_widget("arc")
                self.assertTrue(editor.isHidden())
                d._canvas_select(0)
                self.assertEqual(editor.content.toPlainText(), "AVA\n12")
                self.assertEqual(editor.text_align.currentData(), "RIGHT")
                self.assertTrue(d.flush())
                self.assertEqual(LayoutProject(project.workspace).pages, [page])
            finally:
                d.close()

    def test_container_and_label_edit_reparent_undo_and_reload(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            page = Page("Feed", 240, 240, "square")
            project.pages.append(page)
            dialog = LayoutDialog(project, StudioSettings())
            try:
                def configure(editor):
                    editor.name.setText("喂食卡片")
                    editor.width_px.setValue(101)
                    editor.height_px.setValue(80)
                    editor.accept()
                    return editor.result()

                with patch.object(ContainerDialog, "exec", configure):
                    dialog._new_widget("container")
                dialog._new_widget("text")
                editor = dialog.text_fields
                editor.auto_size.setChecked(False)
                editor.content.setPlainText('时间 "12:30"\n20 g')
                editor.color.selectAll()
                QTest.keyClicks(editor.color, "#fefe80")
                editor.font_symbol.setCurrentText("HarmonyOS_Sans_SC_Bold_16")
                editor.numbers["letter_space"].setValue(-1)
                editor.numbers["line_space"].setValue(3)
                editor.text_align.setCurrentIndex(2)
                group, label = page.layers
                self.assertEqual(label.parent, group.key)
                self.assertEqual((label.text_align, label.font_size), ("RIGHT", 16))
                dialog.x.setValue(-3)
                dialog.y.setValue(6)
                dialog.align.setCurrentIndex(dialog.align.findData("CENTER"))
                dialog._canvas_select(0)
                dialog.x.setValue(32)
                dialog.y.setValue(41)
                rect, _ = dialog.canvas._layer_geometry(1)
                self.assertEqual((rect.x(), rect.y()), (29, 47))
                self.assertEqual((label.x, label.y), (-3, 6))
                dialog.copy_code.click()
                code = QApplication.clipboard().text()
                self.assertIn("lv_label_create(page_1)", code)
                self.assertIn("LV_TEXT_ALIGN_RIGHT", code)
                self.assertIn("lv_obj_set_style_text_letter_space(label_2, -1, 0);", code)
                self.assertIn("lv_obj_set_style_text_line_space(label_2, 3, 0);", code)
                self.assertIn("lv_color_hex(0xfefe80)", code)
                self.assertIn(r'\"12:30\"', code)
                dialog._canvas_select(1)
                dialog.parent_box.setCurrentIndex(0)
                self.assertEqual((label.parent, label.x, label.y), ("", 29, 47))
                dialog.undo.click()
                dialog._canvas_select(0)
                dialog.remove.click()
                self.assertFalse(page.layers)
                dialog.undo.click()
                self.assertEqual(len(page.layers), 2)
                self.assertTrue(dialog.flush())
                loaded = LayoutProject(project.workspace)
                self.assertFalse(loaded.load_error)
                self.assertEqual(loaded.pages, project.pages)
            finally:
                dialog.close()

    def test_container_clips_child_rendering_and_hit_tests(self):
        icon = Asset("solid.png")
        image = QImage(30, 20, QImage.Format.Format_RGB32)
        image.fill(QColor("red"))
        group = Layer(kind="container", key="page_1", x=30, y=20, width=50, height=50)
        page = Page("Feed", 100, 100, "square", layers=[group, Layer(icon, -15, 12, parent=group.key)])
        canvas = LayoutCanvas()
        canvas.configure(page, {icon: image}, QImage(), -1)
        canvas.resize(180, 180)
        origin, _ = canvas._transform()
        selected = []
        canvas.selected.connect(selected.append)
        for visible, inside in ((True, 1), (False, -1)):
            group.visible = visible
            rendered = canvas.grab().toImage()
            for x, expected in ((25, -1), (33, inside)):
                point = (origin + QPointF(x, 38)).toPoint()
                self.assertEqual(rendered.pixelColor(point).red(), 255 if expected == 1 else 0)
                QTest.mouseClick(canvas, Qt.LeftButton, pos=point)
                self.assertEqual(selected[-1], expected)

    def test_asset_search_keyboard_and_page_local_undo(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            for name in ("menu", "timer"):
                path = project.workspace / f"{name}.png"
                Image.new("RGBA", (10, 10), "red").save(path)
                project.assets.append(project.store_raster(path))
            project.pages = [Page(name, 240, 240, "circle") for name in ("A", "B")]
            dialog = LayoutDialog(project, StudioSettings())
            try:
                dialog.show()
                dialog.activateWindow()
                self.app.processEvents()
                dialog.search.setFocus()
                dialog.search.setText("absent")
                self.assertFalse(dialog.add_asset.isEnabled())
                dialog.search.setText("TIME")
                self.assertEqual(dialog.asset_count.text(), "1 / 2")
                QTest.keyClick(dialog.search, Qt.Key.Key_Return)
                self.assertEqual(len(dialog.page.layers), 1)
                layer = dialog.page.layers[0]
                self.assertEqual((layer.asset.name, layer.x, layer.y), ("timer.png", 115, 115))
                QTest.keyClick(dialog.canvas, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
                self.assertEqual(layer.x, 125)
                QTest.keyClick(dialog.canvas, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
                self.assertEqual(dialog.page.layers[0].x, 115)
                dialog.redo.click()
                self.assertEqual(dialog.page.layers[0].x, 125)
                origin, zoom = dialog.canvas._transform()
                start = (origin + QPointF(128, 118) * zoom).toPoint()
                QTest.mousePress(dialog.canvas, Qt.MouseButton.LeftButton, pos=start)
                for n in (2, 5, 8):
                    QTest.mouseMove(dialog.canvas, start + QPointF(n, n).toPoint())
                QTest.mouseRelease(dialog.canvas, Qt.MouseButton.LeftButton, pos=start + QPointF(8, 8).toPoint())
                self.assertEqual(dialog.page.layers[0].x, 133)
                dialog.undo.click()
                self.assertEqual(dialog.page.layers[0].x, 125)
                dialog.pages.setCurrentIndex(1)
                self.assertFalse(dialog.undo.isEnabled())
                dialog.pages.setCurrentIndex(0)
                self.assertTrue(dialog.redo.isEnabled())
                dialog.layers.setCurrentRow(0)
                dialog.x.setFocus()
                dialog.x.selectAll()
                QTest.keyClicks(dialog.x, "28")
                QTest.keyClick(dialog.x, Qt.Key.Key_Return)
                self.assertEqual(dialog.page.layers[0].x, 28)
                self.assertFalse(dialog.redo.isEnabled())
                dialog.search.setFocus()
                QTest.keyClick(dialog.search, Qt.Key.Key_Delete)
                self.assertEqual(len(dialog.page.layers), 1)
                dialog.canvas.setFocus()
                QTest.keyClick(dialog.canvas, Qt.Key.Key_Delete)
                self.assertFalse(dialog.page.layers)
                dialog.undo.click()
                self.assertEqual(dialog.page.layers[0].x, 28)
                self.assertTrue(dialog.copy_coords.isEnabled())
                dialog.copy_coords.click()
                dialog.flush()
                self.assertIn("已复制", dialog.feedback.text())
                self.assertEqual(LayoutProject(project.workspace).pages[0].layers, dialog.page.layers)
            finally:
                dialog.close()

    def test_canvas_renders_and_hit_tests_rotated_translucent_layer(self):
        asset = Asset("icon.png")
        layer = Layer(asset, x=30, y=45, opacity=50, rotation=900)
        page = Page("Menu", 120, 120, "square", layers=[layer])
        image = QImage(40, 20, QImage.Format.Format_RGBA8888)
        image.fill(QColor(255, 0, 0, 128))
        canvas = LayoutCanvas()
        self.addCleanup(canvas.close)
        canvas.configure(page, {asset: image}, QImage(), -1)
        canvas.resize(180, 180)
        canvas.show()
        self.app.processEvents()
        origin, zoom = canvas._transform()
        rotated_point = (origin + QPointF(50, 70) * zoom).toPoint()
        old_point = (origin + QPointF(36, 55) * zoom).toPoint()
        rendered = canvas.grab().toImage()
        self.assertEqual(drawn_bounds(layer, 40, 20), (40, 35, 20, 40))
        self.assertAlmostEqual(rendered.pixelColor(rotated_point).red(), 64, delta=1)
        self.assertEqual(rendered.pixelColor(old_point).red(), 0)
        selected = []
        canvas.selected.connect(selected.append)
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=rotated_point)
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=old_point)
        layer.opacity = 0
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=rotated_point)
        self.assertEqual(selected, [0, -1, -1])

    def test_click_through_transparent_pixels_after_rotation_and_scaling(self):
        back, front = Asset("back.png"), Asset("front.png")
        background = QImage(120, 120, QImage.Format.Format_RGB32)
        background.fill(QColor("red"))
        sprite = QImage(20, 10, QImage.Format.Format_RGBA8888)
        sprite.fill(Qt.GlobalColor.transparent)
        for y in range(10):
            for x in range(10):
                sprite.setPixelColor(x, y, QColor("blue"))
        page = Page("test", 120, 120, "square", layers=[
            Layer(back), Layer(front, 50, 55, rotation=900, scale=512)])
        canvas = LayoutCanvas()
        canvas.configure(page, {back: background, front: sprite}, QImage(), -1)
        canvas.resize(180, 180)
        origin, scale = canvas._transform()
        selected = []
        canvas.selected.connect(selected.append)
        for y in (50, 70):
            point = (origin + QPointF(60, y) * scale).toPoint()
            QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=point)
        self.assertEqual(selected, [1, 0])

    def test_pages_reference_overlay_and_layout_actions(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            settings = StudioSettings(workspace=str(workspace))
            settings.display.width = settings.display.height = 240
            save_settings(settings)
            first = workspace / "first.png"
            second = workspace / "second.jpg"
            invalid = workspace / "invalid.png"
            damaged = workspace / "damaged.png"
            Image.new("RGB", (240, 240), "red").save(first)
            Image.new("RGB", (480, 480), "blue").save(second)
            Image.new("RGB", (480, 240), "black").save(invalid)
            damaged.write_bytes(b"bad image")

            root = Path(__file__).resolve().parents[1]
            window = MainWindow(root, workspace)
            self.addCleanup(window.close)
            window.show()
            window._alignment_btn.click()
            dialog = window._layout_dialog

            with patch.object(QInputDialog, "getText", return_value=("Menu", True)):
                dialog._new_page()
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(first), "")):
                dialog.reference_button.click()
            item = dialog.page.reference
            with (patch.object(QFileDialog, "getOpenFileName", return_value=(str(damaged), "")),
                  patch.object(QMessageBox, "warning") as warning):
                dialog.reference_button.click()
                warning.assert_called_once()
                self.assertEqual(dialog.page.reference, item)
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(invalid), "")):
                dialog.reference_button.click()
            self.assertEqual(dialog.reference.pixelColor(120, 0).alpha(), 0)
            self.assertEqual(dialog.reference.pixelColor(120, 120).alpha(), 255)
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(first), "")):
                dialog.reference_button.click()

            with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(first)], "")):
                dialog._import_assets()
            self.app.processEvents()
            asset = dialog.assets.item(0)
            mime = dialog.assets.mimeData([asset])
            origin, scale = dialog.canvas._transform()
            location = origin + QPointF(100.25, 101.25) * scale
            drag = QDragEnterEvent(location, Qt.DropAction.CopyAction, mime,
                                   Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(dialog.canvas, drag)
            drop = QDropEvent(location, Qt.DropAction.CopyAction, mime,
                              Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(dialog.canvas, drop)
            self.assertTrue(drop.isAccepted())
            layer = dialog.page.layers[0]
            self.assertEqual((layer.x, layer.y), (100, 101))
            point = (origin + QPointF(108, 108) * scale).toPoint()
            QTest.mousePress(dialog.canvas, Qt.MouseButton.LeftButton, pos=point)
            QTest.mouseMove(dialog.canvas, point + QPointF(8, 9).toPoint())
            QTest.mouseRelease(dialog.canvas, Qt.MouseButton.LeftButton,
                               pos=point + QPointF(8, 9).toPoint())
            self.assertEqual((layer.x, layer.y), (108, 110))
            QTest.keyClick(dialog.canvas, Qt.Key.Key_Left)
            self.assertEqual(layer.x, 107)
            dialog.x.setValue(-8)
            dialog.scale.setValue(137)
            dialog.layer_opacity.setValue(50)
            dialog.rotation.setValue(-22.5)
            dialog.align.setCurrentIndex(dialog.align.findData("CENTER"))
            dialog.copy_code.click()
            code = QApplication.clipboard().text()
            self.assertIn("LV_ALIGN_CENTER, -8, 110", code)
            self.assertIn("lv_image_set_rotation(img, -225);", code)
            self.assertIn("lv_obj_set_style_image_opa(img, 128, LV_PART_MAIN);", code)
            dialog.copy_coords.click()
            self.assertIn("Opacity=50%, Rotation=-22.5°", QApplication.clipboard().text())
            dialog.canvas.set_zoom(3)
            dialog.copy_code.click()
            self.assertEqual(QApplication.clipboard().text(), code)

            with patch.object(QInputDialog, "getText", return_value=("Timer", True)):
                dialog._new_page()
            with (patch.object(QFileDialog, "getOpenFileName", return_value=(str(second), "")),
                  patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes)):
                dialog.reference_button.click()
            self.assertTrue(dialog.flush())
            loaded = LayoutProject(workspace)
            self.assertEqual([page.name for page in loaded.pages], ["Menu", "Timer"])
            self.assertEqual(loaded.pages[0].layers, [layer])
            self.assertEqual(loaded.reference_image(loaded.pages[1]).width(), 240)
            self.assertEqual(window._reference_pages.count(), 2)

            window._reference_enabled.setChecked(True)
            preview = window._preview_widget
            frame = QImage(240, 240, QImage.Format.Format_RGB32)
            frame.fill(QColor("black"))
            preview.set_image(frame)
            window._reference_opacity.setValue(100)
            self.app.processEvents()
            shown = preview.grab().toImage()
            center = preview._image_rect.center().toPoint()
            self.assertEqual(shown.pixelColor(center).name(), "#ff0000")
            self.assertNotEqual(shown.pixelColor(preview._image_rect.topLeft().toPoint()).name(),
                                "#ff0000")
            self.assertEqual(preview.image().pixelColor(120, 120).name(), "#000000")
            mouse = []
            preview.mouse_pressed.connect(lambda x, y: mouse.append((x, y)))
            QTest.mouseClick(preview, Qt.MouseButton.LeftButton, pos=center)
            self.assertEqual(len(mouse), 1)
            window._reference_pages.setCurrentIndex(1)
            shown = preview.grab().toImage()
            self.assertGreater(shown.pixelColor(center).blue(), 240)
            mismatched = frame.scaled(200, 200)
            preview.set_image(mismatched)
            self.assertIn("200×200", window._reference_status.text())
            self.assertTrue(preview._reference.isNull())

            # A failed save keeps the in-memory layer and can be retried.
            dialog.pages.setCurrentIndex(0)
            dialog.layers.setCurrentRow(0)
            self.assertEqual(dialog.layer_opacity.value(), 50)
            self.assertEqual(dialog.rotation.value(), -22.5)
            dialog.y.setValue(109)
            with patch.object(dialog.project, "save", side_effect=OSError("test")):
                self.assertFalse(dialog.flush())
                self.assertTrue(dialog.project.dirty)
            self.assertTrue(dialog.flush())
            # Missing imports keep the layout record and recover via relink.
            dialog.project.path_for(layer.asset).unlink()
            dialog._refresh_assets()
            self.assertEqual(dialog.page.layers[0].y, 109)
            self.assertNotIn(layer.asset, dialog.images)
            self.assertIn("素材缺失", dialog.layers.item(0).text())
            with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(second)], "")):
                dialog._import_assets()
            dialog.assets.setCurrentRow(0)
            dialog.relink.click()
            self.assertIn(layer.asset, dialog.images)
            self.assertEqual((layer.x, layer.y), (-8, 109))
            window.close()


if __name__ == "__main__":
    unittest.main()
