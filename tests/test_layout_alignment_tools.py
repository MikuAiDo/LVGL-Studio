import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import (
    QColor, QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent, QFocusEvent, QImage,
    QMouseEvent, QPainter, QWheelEvent,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from studio.app import LayoutWindow, ProjectSession
from studio.layout_match_dialog import PlacementDialog
from studio.layout_project import Layer, LayoutProject, Page, drawn_bounds


class AlignmentToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = LayoutProject(self.root / "布局")
        icon = Image.new("RGBA", (21, 16), "#ffffff")
        icon.paste("#ff8822", (0, 0, 12, 4))
        design = Image.new("RGBA", (240, 240), "#123456")
        design.paste(icon, (38, 48))
        asset = self.project.store_raster(self.root / "图标.png", image=icon)
        self.project.assets = [asset]
        ref = self.project.store_raster(self.root / "设计稿.png", (240, 240), image=design)
        self.layer = Layer(asset, 25, 31, align="CENTER")
        self.page = Page("首页", 240, 240, "square", layers=[self.layer], reference=ref)
        self.project.pages = [self.page]
        self.project.active_page = self.page.id
        self.project.save()
        self.d = LayoutWindow(self.project)
        self.addCleanup(self.d.close)
        self.d.show()
        self.d.activateWindow()
        self.d._canvas_select(0)
        self.c = self.d.canvas
        self.c.setFocus()
        self.app.processEvents()

    def point(self, x, y):
        origin, scale = self.c._transform()
        return (origin + QPointF(x, y) * scale).toPoint()

    def test_adjacent_layers_own_their_first_row_and_column(self):
        self.page.layers[0:0] = [Layer(self.layer.asset, 46, 31), Layer(self.layer.asset, 25, 47)]
        self.d._refresh_layers(2)
        for x, y, expected in ((46, 37, 0), (30, 47, 1), (45.99, 46.99, 2)):
            origin, scale = self.c._transform()
            point = origin + QPointF(x, y) * scale
            for kind, buttons in ((QEvent.MouseButtonPress, Qt.LeftButton),
                                  (QEvent.MouseButtonRelease, Qt.NoButton)):
                QApplication.sendEvent(self.c, QMouseEvent(kind, point, self.c.mapToGlobal(point),
                                                            Qt.LeftButton, buttons, Qt.NoModifier))
            self.assertEqual(self.c.selected_index, expected)
        self.assertFalse(self.project.dirty)

    def test_alt_can_drag_hollow_selection_and_plain_click_passes_through(self):
        self.c.images[self.layer.asset].fill(Qt.transparent)
        start = self.point(33, 36)
        QTest.mouseClick(self.c, Qt.LeftButton, pos=start)
        self.assertFalse(self.c.selection)
        self.d._canvas_select(0)
        QTest.mousePress(self.c, Qt.LeftButton, Qt.AltModifier, start)
        QTest.mouseRelease(self.c, Qt.LeftButton, Qt.AltModifier, start + QPoint(87, 83))
        self.assertEqual((self.layer.x, self.layer.y), (112, 114))
        self.assertTrue(self.d.undo.isEnabled())

    def test_pivot_gesture_ends_when_focus_or_mouse_capture_is_lost(self):
        self.d.pick_pivot.click()
        for event in (QFocusEvent(QEvent.FocusOut), QEvent(QEvent.UngrabMouse), None):
            QTest.mousePress(self.c, Qt.LeftButton, pos=self.point(31, 38))
            saved = self.layer.pivot(21, 16)
            self.assertTrue(self.c._placing_pivot)
            if event is not None:
                QApplication.sendEvent(self.c, event)
                self.assertFalse(self.c._placing_pivot)
            point = self.point(150, 160)
            QApplication.sendEvent(self.c, QMouseEvent(QEvent.MouseMove, point, self.c.mapToGlobal(point),
                                                        Qt.NoButton, Qt.NoButton, Qt.NoModifier))
            self.assertFalse(self.c._placing_pivot)
            QTest.mouseRelease(self.c, Qt.LeftButton, pos=point)
            self.assertEqual(self.layer.pivot(21, 16), saved)

    def test_snap_preview_alt_shift_cancel_and_one_undo(self):
        self.assertTrue(self.c.snap_enabled)
        start = self.point(30, 36)
        delta = QPoint(87, 83)
        QTest.mousePress(self.c, Qt.LeftButton, pos=start)
        QTest.mouseMove(self.c, start + delta)
        self.assertEqual((self.layer.x, self.layer.y), (110, 112))
        self.assertEqual(self.c._snap_lines, (120, 120))
        self.assertIn("ΔX +85", self.d.canvas_hint.text())
        QTest.keyPress(self.c, Qt.Key_Alt)
        self.assertEqual((self.layer.x, self.layer.y), (112, 114))
        self.assertEqual(self.c._snap_lines, (None, None))
        QTest.keyRelease(self.c, Qt.Key_Alt)
        QTest.keyPress(self.c, Qt.Key_Shift)
        self.assertEqual((self.layer.x, self.layer.y), (110, 31))
        QTest.keyRelease(self.c, Qt.Key_Shift)
        QTest.mouseRelease(self.c, Qt.LeftButton, pos=start + delta)
        self.assertEqual((self.d.x.value(), self.d.y.value()), (110, 112))
        self.assertEqual(self.c._snap_lines, (None, None))
        self.assertEqual(len(self.d.undo_history[self.page.id]), 1)
        QTest.keyClick(self.c, Qt.Key_Right)
        self.assertEqual(self.layer.x, 111)
        self.d.undo.click()
        self.assertTrue(self.d.flush())
        last = self.project.file.read_bytes()
        start = self.point(115, 119)
        QTest.mousePress(self.c, Qt.LeftButton, pos=start)
        QTest.mouseMove(self.c, start + QPoint(25, 30))
        self.assertEqual(self.page.layers[0].x, 135)
        QTest.keyClick(self.c, Qt.Key_Escape)
        QTest.mouseRelease(self.c, Qt.LeftButton, pos=start + QPoint(25, 30))
        self.assertEqual((self.page.layers[0].x, self.page.layers[0].y), (110, 112))
        self.assertFalse(self.c.dragging or self.project.dirty)
        self.assertTrue(self.d.redo.isEnabled())
        self.assertEqual(last, self.project.file.read_bytes())
        self.d.redo.click()
        self.assertEqual(self.page.layers[0].x, 111)

    def test_snap_tolerance_in_screen_pixels_and_no_unexpected_movement(self):
        self.d.scroll.set_canvas_zoom(4)
        self.app.processEvents()
        start = self.point(30, 36)
        QTest.mousePress(self.c, Qt.LeftButton, pos=start)
        QTest.mouseMove(self.c, self.point(117, 119))
        self.assertEqual((self.layer.x, self.layer.y), (112, 114))
        QTest.mouseMove(self.c, self.point(116, 118))
        self.assertEqual((self.layer.x, self.layer.y), (110, 112))
        QTest.mouseRelease(self.c, Qt.LeftButton, pos=self.point(116, 118))
        QTest.keyClick(self.c, Qt.Key_S)
        self.assertFalse(self.c.snap_enabled)
        QTest.mousePress(self.c, Qt.LeftButton, pos=self.point(115, 117))
        QTest.mouseRelease(self.c, Qt.LeftButton, pos=self.point(116, 117))
        self.assertEqual((self.layer.x, self.layer.y), (111, 112))
        QTest.keyClick(self.c, Qt.Key_S)
        QTest.mouseClick(self.c, Qt.LeftButton, pos=self.point(116, 117))
        self.assertEqual(self.layer.x, 111)
        # A vertical-only drag must preserve the one-pixel horizontal offset.
        QTest.mousePress(self.c, Qt.LeftButton, pos=self.point(116, 117))
        QTest.mouseRelease(self.c, Qt.LeftButton, pos=self.point(116, 150))
        self.assertEqual((self.layer.x, self.layer.y), (111, 145))

    def test_match_from_shown_and_hidden_reference_uses_one_edit(self):
        self.page.reference_visible = False
        self.d.scroll.set_canvas_zoom(2)
        QTest.keyClick(self.c, Qt.Key_A)
        self.assertEqual((self.layer.x, self.layer.y), (38, 48))
        self.assertEqual((self.d.offset_x.value(), self.d.offset_y.value()), (-72, -64))
        self.d.match.click()
        self.assertEqual(len(self.d.undo_history[self.page.id]), 1)
        self.d.undo.click()
        self.assertEqual((self.page.layers[0].x, self.page.layers[0].y), (25, 31))
        self.d.reference.fill(QColor("blue"))
        self.d.match.click()
        self.assertEqual((self.page.layers[0].x, self.page.layers[0].y), (25, 31))
        self.assertIn("匹配", self.d.feedback.text())
        self.assertTrue(self.d.redo.isEnabled())
        self.d._set_reference(None)
        self.assertFalse(self.d.match.isEnabled())

    def test_review_does_not_edit_until_confirm_and_supports_one_pixel_adjustment(self):
        before = self.project.file.read_bytes()
        QTest.keyClick(self.c, Qt.Key_A, Qt.ShiftModifier)
        self.app.processEvents()
        review = self.d.findChild(PlacementDialog)
        self.assertTrue(review.isVisible())
        self.assertEqual((review.preview.choice.x, review.preview.choice.y), (38, 48))
        review.fields[0].stepUp()
        review.opacity.setValue(0)
        review.grab()
        review.reject()
        self.app.processEvents()
        self.assertEqual((self.layer.x, self.layer.y), (25, 31))
        self.assertFalse(self.d.undo.isEnabled())
        self.assertEqual(before, self.project.file.read_bytes())
        self.d._match_reference(review=True)
        self.app.processEvents()
        review = next(d for d in self.d.findChildren(PlacementDialog) if d.isVisible())
        review.fields[1].stepDown()
        review.accept()
        self.app.processEvents()
        self.assertEqual((self.layer.x, self.layer.y), (38, 47))
        self.assertEqual(self.layer.opacity, 100)
        self.d.undo.click()
        self.assertEqual((self.page.layers[0].x, self.page.layers[0].y), (25, 31))

    def test_measure_color_and_wheel_during_drag_never_displace_layer(self):
        for key in (Qt.Key_M, Qt.Key_I):
            QTest.keyClick(self.c, key)
            QTest.keyClick(self.c, Qt.Key_A)
            self.assertTrue(self.c.probe.mode)
            QTest.keyClick(self.c, Qt.Key_Escape)
        start = self.point(30, 36)
        viewport = self.d.scroll.viewport()
        global_start = self.c.mapToGlobal(start)
        QTest.mousePress(self.c, Qt.LeftButton, pos=start)
        wheel = QWheelEvent(QPointF(viewport.mapFromGlobal(global_start)), QPointF(global_start),
                            QPoint(), QPoint(0, 120), Qt.LeftButton, Qt.ControlModifier,
                            Qt.NoScrollPhase, False)
        QApplication.sendEvent(viewport, wheel)
        self.app.processEvents()
        QTest.mouseRelease(self.c, Qt.LeftButton, pos=self.c.mapFromGlobal(global_start))
        self.assertEqual(self.c.zoom, 1)
        self.assertEqual((self.layer.x, self.layer.y), (25, 31))
        self.assertFalse(self.project.dirty or self.d.undo.isEnabled())

    def test_quick_alignment_and_editable_offsets_keep_local_coords_and_code_consistent(self):
        parent = Layer(kind="container", key="page_1", x=41, y=25, width=139, height=93)
        self.page.layers.insert(0, parent)
        self.layer.parent = parent.key
        self.layer.scale = 137
        self.layer.pivot_x, self.layer.pivot_y, self.layer.rotation = 26, -3, 450
        self.d._refresh_layers(1)
        self.d.alignment_bar.buttons["center"].click()
        box = drawn_bounds(self.layer, 21, 16)
        self.assertEqual((box[0] + box[2] // 2, box[1] + box[3] // 2), (69, 46))
        before = self.layer.x, self.layer.y
        self.d.align.setCurrentIndex(self.d.align.findData("BOTTOM_RIGHT"))
        self.assertEqual((self.layer.x, self.layer.y), before)
        self.d.offset_x.setValue(-12)
        self.d.offset_y.setValue(-9)
        self.assertEqual((self.layer.x, self.layer.y), (106, 68))
        self.d.copy_code.click()
        self.assertIn("LV_ALIGN_BOTTOM_RIGHT, -12, -9", QApplication.clipboard().text())
        self.d.scroll.set_canvas_zoom(3)
        self.d.offset_x.setFocus()
        self.d.offset_x.selectAll()
        QTest.keyClicks(self.d.offset_x.lineEdit(), "-42")
        QTest.keyClick(self.d.offset_x.lineEdit(), Qt.Key_S, Qt.ControlModifier)
        reopened = LayoutProject(self.project.workspace)
        self.assertEqual(reopened.pages[0].layers[1].x, 76)
        self.assertEqual(self.d.x.value(), 76)
        self.assertEqual(self.d.offset_y.value(), -9)
        self.assertEqual(parent.x, 41)

    def test_grid_and_hold_layout_preserve_overlay_and_do_not_edit(self):
        before = self.project.file.read_bytes()
        self.d.scroll.set_canvas_zoom(4)
        self.app.processEvents()
        QTest.keyClick(self.c, Qt.Key_G)
        self.assertTrue(self.c.show_guides)
        edited = self.c.grab().toImage()
        QTest.keyPress(self.c, Qt.Key_P)
        QTest.keyClick(self.c, Qt.Key_Delete)
        clean = self.c.grab().toImage()
        self.assertFalse(edited == clean)
        self.assertEqual(clean.pixelColor(self.point(110, 120)).name(), "#000000")
        self.assertEqual(clean.pixelColor(self.point(30, 39)).name(), "#ffffff")
        self.assertEqual(len(self.page.layers), 1)
        QTest.keyRelease(self.c, Qt.Key_P)
        self.assertEqual(self.c.grab().toImage(), edited)
        QTest.mousePress(self.d.clean_view, Qt.LeftButton)
        self.assertTrue(self.c.clean_preview)
        QTest.mouseRelease(self.d.clean_view, Qt.LeftButton)
        self.assertFalse(self.c.clean_preview)
        self.assertFalse(self.project.dirty or self.d.undo.isEnabled())
        self.assertEqual(before, self.project.file.read_bytes())

    def test_difference_at_device_resolution_and_nudge_to_remove_one_pixel_error(self):
        self.page.reference_visible = False
        self.layer.x, self.layer.y = 37, 48
        self.d.scroll.set_canvas_zoom(4)
        self.app.processEvents()
        self.d.guides.click()
        QTest.keyPress(self.c, Qt.Key_D)
        self.assertTrue(self.c.difference)
        self.assertIn("亮边", self.d.canvas_hint.text())
        QTest.keyClick(self.c, Qt.Key_A)
        QTest.keyClick(self.c, Qt.Key_Delete)
        before = self.c.grab().toImage()
        self.assertEqual(before.pixelColor(self.point(38.5, 56.5)).name(), "#000000")
        self.assertEqual(before.pixelColor(self.point(58.5, 56.5)).name(), "#ffffff")
        self.assertEqual(before.pixelColor(self.point(37.5, 56.5)).name(), "#edcba9")
        self.assertFalse(self.project.dirty)
        QTest.keyClick(self.c, Qt.Key_Right)
        after = self.c.grab().toImage()
        self.assertEqual(after.pixelColor(self.point(58.5, 56.5)).name(), "#000000")
        self.assertEqual(self.layer.x, 38)
        QTest.keyRelease(self.c, Qt.Key_D)
        self.assertFalse(self.c.difference or self.page.reference_visible)
        self.d.undo.click()
        self.assertEqual(self.page.layers[0].x, 37)

    def test_difference_compares_alpha_against_black_and_restores_editor(self):
        ref = QImage(240, 240, QImage.Format_ARGB32_Premultiplied)
        ref.fill(Qt.transparent)
        self.c.images[self.layer.asset].fill(QColor(255, 64, 8, 128))
        with QPainter(ref) as painter:
            painter.drawImage(25, 31, self.c.images[self.layer.asset])
        self.c.reference = ref
        self.d.scroll.set_canvas_zoom(2)
        self.app.processEvents()
        before = self.c.grab().toImage()
        QTest.mousePress(self.d.difference_view, Qt.LeftButton)
        diff = self.c.grab().toImage()
        self.assertEqual(diff.pixelColor(self.point(30, 39)).name(), "#000000")
        QTest.mouseRelease(self.d.difference_view, Qt.LeftButton)
        self.assertEqual(before, self.c.grab().toImage())
        QTest.keyPress(self.c, Qt.Key_D)
        QApplication.sendEvent(self.c, QFocusEvent(QEvent.FocusOut))
        self.assertFalse(self.c.difference or self.project.dirty)
        QTest.keyRelease(self.c, Qt.Key_D)

    def test_long_reference_name_does_not_move_canvas_or_hide_comparison_controls(self):
        self.d.resize(940, 590)
        self.app.processEvents()
        before = self.c.geometry()
        title = "底片 · " + "ProductScreen_0123456789_" * 5 + ".png"
        label = self.d.reference_label
        label.show_name(title)
        self.app.processEvents()
        self.assertEqual(label.toolTip(), title)
        self.assertLess(len(label.text()), len(title))
        self.assertLessEqual(self.d.minimumSizeHint().width(), 940)
        self.assertEqual(before, self.c.geometry())
        self.assertTrue(self.d.difference_view.isVisible())

    def test_tool_preferences_are_separate_from_saved_project(self):
        self.d.close()
        prefs = QSettings(str(self.root / "preferences.ini"), QSettings.IniFormat)
        original = self.project.file.read_bytes()
        session = ProjectSession(prefs)
        self.assertTrue(session.open_workspace(self.project.workspace))
        session.window.snap.click()
        session.window.guides.click()
        menu = session.window.snap_menu
        menu.flags["parent"].trigger()
        menu.flags["spacing"].trigger()
        menu.flags["visible"].trigger()
        menu.levels.actions()[-1].trigger()
        session.window.close()
        session = ProjectSession(prefs)
        self.assertTrue(session.open_workspace(self.project.workspace))
        self.addCleanup(session.window.close)
        self.assertTrue(session.window.canvas.show_guides)
        self.assertFalse(session.window.canvas.snap_enabled)
        options = session.window.canvas.snap_options
        self.assertEqual((options.distance, options.parent, options.siblings, options.spacing, options.visible),
                         (7, False, True, False, True))
        self.assertEqual(original, self.project.file.read_bytes())

    def test_visible_edges_switch_applies_to_snap_and_align_but_preserves_image_size(self):
        d = self.d
        image = d.images[self.layer.asset]
        image.fill(Qt.transparent)
        with QPainter(image) as painter:
            painter.fillRect(5, 2, 12, 10, Qt.white)
        d.alignment_bar.label.click()
        self.assertTrue(self.c.snap_options.visible)
        self.assertTrue(d.snap_menu.flags["visible"].isChecked())
        self.assertFalse(self.project.dirty)
        d.alignment_bar.buttons["left"].click()
        self.assertEqual(self.layer.x, -5)
        self.assertEqual(self.layer.size(d.images), (21, 16))
        self.assertEqual(self.layer.align, "CENTER")
        start = self.point(5, 36)
        QTest.mousePress(self.c, Qt.LeftButton, pos=start)
        QTest.mouseMove(self.c, start + QPoint(113, 0))
        QTest.mouseRelease(self.c, Qt.LeftButton, pos=start + QPoint(113, 0))
        self.assertEqual(self.layer.x, 109)
        d.snap_menu.flags["visible"].trigger()
        self.assertFalse(d.alignment_bar.label.isChecked())
        d.alignment_bar.buttons["hcenter"].click()
        self.assertEqual(self.layer.x, 110)

    def test_spacing_preview_drag_pause_cancel_and_disable_independently(self):
        self.page.layers.extend([Layer(self.layer.asset, 55, 31), Layer(self.layer.asset, 135, 31)])
        self.d._refresh_layers(0)
        start, end = self.point(30, 36), self.point(102, 36)
        QTest.mousePress(self.c, Qt.LeftButton, pos=start)
        QTest.mouseMove(self.c, end)
        self.assertEqual(self.layer.x, 95)
        self.assertIn("间距 19 px", self.d.canvas_hint.text())
        QTest.keyPress(self.c, Qt.Key_Alt)
        self.assertEqual(self.layer.x, 97)
        QTest.keyRelease(self.c, Qt.Key_Alt)
        self.assertEqual(self.layer.x, 95)
        QTest.keyClick(self.c, Qt.Key_Escape)
        QTest.mouseRelease(self.c, Qt.LeftButton, pos=end)
        self.assertEqual(self.layer.x, 25)
        self.assertEqual(self.c._snap_guides, (None, None))
        self.d.snap_menu.flags["spacing"].trigger()
        QTest.mousePress(self.c, Qt.LeftButton, pos=start)
        QTest.mouseMove(self.c, end)
        QTest.mouseRelease(self.c, Qt.LeftButton, pos=end)
        self.assertEqual(self.layer.x, 97)

    def test_library_preview_does_not_edit_and_drop_uses_previewed_gap(self):
        self.page.layers.append(Layer(self.layer.asset, 105, 31))
        self.d._refresh_layers(-1)
        mime = self.d.assets.mimeData([self.d.assets.item(0)])
        for kind, x, y in ((QDragEnterEvent, 62, 33), (QDragMoveEvent, 67, 34)):
            event = kind(QPointF(self.point(x, y)), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
            self.app.sendEvent(self.c, event)
            self.assertTrue(event.isAccepted())
            self.assertEqual((self.c._drop_preview.x, self.c._drop_preview.y), (65, 31))
            self.assertIn("间距 19 px", self.d.canvas_hint.text())
            self.assertEqual(len(self.page.layers), 2)
            self.assertFalse(self.project.dirty)
        self.c.grab()
        self.app.sendEvent(self.c, QDragLeaveEvent())
        self.assertIsNone(self.c._drop_preview)
        self.assertEqual(self.c._snap_guides, (None, None))
        self.assertFalse(self.d.undo.isEnabled())
        for kind in (QDragEnterEvent, QDropEvent):
            event = kind(QPointF(self.point(67, 34)), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
            self.app.sendEvent(self.c, event)
        self.assertEqual(self.page.layers[-1], Layer(self.layer.asset, 65, 31, align="CENTER"))
        self.assertIsNone(self.c._drop_preview)
        self.d.undo.click()
        self.assertEqual(len(self.page.layers), 2)
        self.assertFalse(self.d.undo.isEnabled())

    def test_library_drag_crosses_container_and_alt_bypasses_snap(self):
        self.page.layers.append(Layer(kind="container", key="page_1", x=50, y=65, width=80, height=80))
        self.d._refresh_layers(-1)
        mime = self.d.assets.mimeData([self.d.assets.item(0)])
        events = [(QDragEnterEvent, (39, 80), Qt.NoModifier), (QDragMoveEvent, (81, 99), Qt.NoModifier),
                  (QDragMoveEvent, (81, 99), Qt.AltModifier), (QDropEvent, (81, 99), Qt.AltModifier)]
        for kind, pos, mods in events:
            event = kind(QPointF(self.point(*pos)), Qt.CopyAction, mime, Qt.LeftButton, mods)
            self.app.sendEvent(self.c, event)
            if kind == QDragEnterEvent:
                self.assertFalse(self.c._drop_preview.parent)
            if kind == QDragMoveEvent:
                layer = self.c._drop_preview
                self.assertEqual(layer.parent, "page_1")
                self.assertEqual((layer.x, layer.y), (31, 34) if mods else (30, 32))
                self.c.grab()
        self.assertEqual(self.page.layers[-1], Layer(self.layer.asset, 31, 34, parent="page_1", align="CENTER"))
