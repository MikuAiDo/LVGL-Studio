import os
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from studio.layout_dialog import LayoutDialog
from studio.layout_project import Asset, Layer, LayoutProject, Page
from studio.settings_model import StudioSettings


class LayoutNavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        project = LayoutProject(Path(temp.name))
        ref = Asset("design.png")
        image = QImage(800, 480, QImage.Format_RGB32)
        image.fill(QColor("blue"))
        self.assertTrue(image.save(str(project.path_for(ref))))
        self.page = Page("Test", 800, 480, "square", reference=ref, opacity=27,
                         reference_visible=False, layers=[
                             Layer(kind="container", key="page_1", name="卡片", x=45, y=55),
                             Layer(kind="arc", parent="page_1", x=12, y=8)])
        project.pages.append(self.page)
        self.d = LayoutDialog(project, StudioSettings())
        self.addCleanup(self.d.close)
        self.d.resize(990, 640)
        self.d.show()
        self.d.activateWindow()
        self.d._canvas_select(0)
        self.canvas = self.d.canvas
        self.canvas.setFocus()
        self.app.processEvents()
        self.d.flush()

    def test_peek_restores_original_overlay_on_release_and_focus_change(self):
        point = QPoint(170, 150)
        def pixel():
            return self.canvas.grab().toImage().pixelColor(point).name()

        for widget, press, release in ((self.canvas, lambda w: QTest.keyPress(w, Qt.Key_Space),
                                       lambda w: QTest.keyRelease(w, Qt.Key_Space)),
                                      (self.d.peek, lambda w: QTest.mousePress(w, Qt.LeftButton),
                                       lambda w: QTest.mouseRelease(w, Qt.LeftButton))):
            self.assertEqual(pixel(), "#000000")
            press(widget)
            self.assertEqual(pixel(), "#0000ff")
            release(widget)
            self.assertEqual(pixel(), "#000000")
        self.canvas.setFocus()
        QTest.keyPress(self.canvas, Qt.Key_Space)
        self.d.search.setFocus()
        self.assertFalse(self.canvas.peeking)
        self.assertEqual((self.page.reference_visible, self.page.opacity), (False, 27))
        self.assertFalse(self.d.project.dirty)
        self.assertFalse(self.d.undo.isEnabled())

    def test_wheel_zoom_and_middle_pan_leave_device_coordinates_unchanged(self):
        d = self.d
        viewport = d.scroll.viewport()
        anchor = QPointF(180, 140)
        def device_point():
            return self.canvas._device_position(self.canvas.mapFrom(viewport, anchor))

        before = device_point()
        for delta, factor in ((120, 2), (120, 3), (-120, 2), (-120, 1), (240, 3)):
            wheel = QWheelEvent(anchor, viewport.mapToGlobal(anchor), QPoint(), QPoint(0, delta),
                                Qt.NoButton, Qt.ControlModifier, Qt.NoScrollPhase, False)
            QApplication.sendEvent(viewport, wheel)
            self.app.processEvents()
            self.assertEqual((self.canvas.zoom, d.zoom.currentData()), (factor, factor))
            self.assertLess((device_point() - before).manhattanLength(), 1)
        bars = (d.scroll.horizontalScrollBar(), d.scroll.verticalScrollBar())
        x, y = (b.value() for b in bars)
        start = self.canvas.mapFrom(viewport, anchor).toPoint()
        QTest.mousePress(self.canvas, Qt.MiddleButton, pos=start)
        QTest.mouseMove(self.canvas, start + QPoint(-20, -15))
        QTest.mouseRelease(self.canvas, Qt.MiddleButton, pos=start)
        self.assertEqual(tuple(b.value() for b in bars), (x + 20, y + 15))
        self.assertEqual((self.page.layers[0].x, self.page.layers[0].y), (45, 55))
        self.assertFalse(d.undo.isEnabled())

    def test_duplicate_group_and_clipboard_shortcuts(self):
        d = self.d
        QTest.keyClick(self.canvas, Qt.Key_D, Qt.ControlModifier)
        clone = self.page.layers[d._index()]
        self.assertEqual((clone.key, clone.x, clone.y), ("page_2", 45, 55))
        child, = self.page.siblings(clone.key)
        self.assertEqual(self.page.layers[child].x, 12)
        QTest.keyClick(self.canvas, Qt.Key_Right)
        self.assertEqual((self.page.layers[0].x, clone.x), (45, 46))
        QTest.keyClick(self.canvas, Qt.Key_C, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertIn("lv_arc_create(page_2)", QApplication.clipboard().text())
        QTest.keyClick(self.canvas, Qt.Key_C, Qt.ControlModifier)
        self.assertIn("X=46", QApplication.clipboard().text())
        d.flush()
        self.assertEqual(LayoutProject(d.project.workspace).pages, [self.page])
        d.undo.click()
        d.undo.click()
        self.assertEqual(len(self.page.layers), 2)
        self.assertEqual(d._index(), 0)
        d.redo.click()
        self.assertEqual(self.page.layers[d._index()].key, "page_2")

    def test_drag_release_commits_last_position_and_leaves_clean_canvas(self):
        asset = Asset("pointer.png")
        sprite = QImage(17, 36, QImage.Format_ARGB32_Premultiplied)
        sprite.fill(QColor("#ffcc22"))
        self.d.images[asset] = sprite
        # An off-image pivot, text under the pointer and a top reference exercise
        # both the erased and newly exposed regions on a partial repaint.
        self.page.reference_visible = True
        self.page.reference_on_top = True
        self.page.layers.append(Layer(kind="text", x=12, y=50, width=170, text="12:00 120 g"))
        layer = Layer(asset, x=68, y=90, rotation=900, pivot_x=35, pivot_y=-5)
        self.d._append_layer(layer)
        self.app.processEvents()
        c = self.canvas
        origin, zoom = c._transform()
        rect, rotation = c._layer_geometry(self.d._index())
        start = (origin + rotation.map(rect.center()) * zoom).toPoint()
        before = len(self.d.undo_history[self.page.id])
        QTest.mousePress(c, Qt.LeftButton, pos=start)
        for distance in (4, 10, 25):
            QTest.mouseMove(c, start + QPoint(distance, 3))
            self.app.processEvents()
        QTest.mouseRelease(c, Qt.LeftButton, pos=start + QPoint(34, 9))
        self.app.processEvents()
        self.assertEqual((layer.x, layer.y), (102, 99))
        self.assertEqual((self.d.x.value(), self.d.y.value()), (102, 99))
        self.assertEqual(len(self.d.undo_history[self.page.id]), before + 1)
        viewport = self.d.scroll.viewport()
        corner = viewport.mapTo(self.d, QPoint())
        def presented():
            return self.d.screen().grabWindow(self.d.winId(), corner.x(), corner.y(),
                                              viewport.width(), viewport.height()).toImage()
        partial = presented()
        self.assertFalse(partial.isNull())
        c.repaint()
        self.app.processEvents()
        self.assertEqual(partial, presented())
        self.d.undo.click()
        self.assertEqual(self.page.layers[-1].x, 68)
