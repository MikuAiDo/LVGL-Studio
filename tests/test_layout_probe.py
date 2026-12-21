import os
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QKeySequence, QShortcut, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QVBoxLayout

from studio.layout_canvas import CanvasScrollArea, LayoutCanvas
from studio.layout_dialog import LayoutDialog
from studio.layout_project import Asset, Layer, LayoutProject, Page
from studio.settings_model import StudioSettings


class ProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = QDialog()
        self.addCleanup(self.window.close)
        layout = QVBoxLayout(self.window)
        self.canvas = LayoutCanvas()
        self.tool = self.canvas.probe
        self.scroll = CanvasScrollArea(self.canvas)
        layout.addWidget(self.scroll)
        self.other = QLineEdit()
        layout.addWidget(self.other)
        self.window.resize(364, 374)
        self.image = QImage(240, 240, QImage.Format_ARGB32)
        self.image.fill(QColor("#123456"))
        self.image.setPixelColor(125, 126, QColor("#cf0ab0"))
        self.image.setPixelColor(120, 120, QColor(Qt.transparent))
        self.page = Page("Test", 240, 240, "circle", opacity=7, reference_visible=False,
                         layers=[Layer(kind="chart", x=80, y=110)])
        self.canvas.configure(self.page, {}, self.image, 0)
        self.window.show()
        self.window.activateWindow()
        self.canvas.setFocus()
        self.app.processEvents()
        self.log = []
        self.tool.feedback.connect(self.log.append)
        self.edits = []
        self.canvas.selected.connect(self.edits.append)
        self.canvas.move_started.connect(lambda: self.edits.append("move"))
        self.clipboard = QApplication.clipboard()
        self.clipboard.setText("untouched")

    def at(self, x, y):
        origin, factor = self.canvas._transform()
        return (origin + QPointF(x + .4, y + .4) * factor).toPoint()

    def test_measure_device_positions_copy_and_suppress_edits(self):
        c = self.canvas
        self.scroll.set_canvas_zoom(2)
        conflicts = []
        for key in ("Ctrl+C", "Ctrl+D", "Delete"):
            shortcut = QShortcut(QKeySequence(key), c)
            shortcut.activated.connect(lambda: conflicts.append(True))
        self.tool.set_mode("measure")
        QTest.mousePress(c, Qt.LeftButton, pos=self.at(125, 126))
        QTest.mouseMove(c, self.at(101, 94))
        QTest.mouseRelease(c, Qt.LeftButton, pos=self.at(95, 86))
        for key in (Qt.Key_C, Qt.Key_D):
            QTest.keyClick(c, key, Qt.ControlModifier)
        QTest.keyClick(c, Qt.Key_Delete)
        self.assertFalse(conflicts or self.edits or c.dragging)
        self.assertIn("ΔX -30   ΔY -40   50 px", self.clipboard.text())
        self.assertIn("(125, 126)  →  (95, 86)", self.clipboard.text())
        original = self.clipboard.text()
        self.scroll.set_canvas_zoom(0)
        QTest.keyPress(c, Qt.Key_Space)
        self.assertTrue(c.peeking)
        QTest.keyRelease(c, Qt.Key_Space)
        self.assertFalse(c.peeking)
        frame = self.scroll.viewport().grab().toImage()
        QTest.keyClick(c, Qt.Key_C, Qt.ControlModifier)
        self.assertEqual(self.clipboard.text(), original)
        QTest.keyClick(c, Qt.Key_Escape)
        self.assertEqual(self.tool.mode, "")
        self.assertTrue(self.window.isVisible())
        self.assertNotEqual(self.scroll.viewport().grab().toImage(), frame)
        QTest.mousePress(c, Qt.LeftButton, pos=self.at(125, 126))
        self.assertTrue(c.dragging)
        QTest.mouseRelease(c, Qt.LeftButton, pos=self.at(125, 126))

    def test_measurement_end_nudges_and_stops_at_round_screen(self):
        c = self.canvas
        self.tool.set_mode("measure")
        QTest.mousePress(c, Qt.LeftButton, pos=self.at(120, 120))
        QTest.mouseRelease(c, Qt.LeftButton, pos=self.at(128, 120))
        QTest.keyClick(c, Qt.Key_Right)
        QTest.keyClick(c, Qt.Key_Up, Qt.ShiftModifier)
        QTest.keyClick(c, Qt.Key_C, Qt.ControlModifier)
        self.assertIn("(120, 120)  →  (129, 110)", self.clipboard.text())
        QTest.mousePress(c, Qt.LeftButton, pos=self.at(120, 120))
        QTest.mouseRelease(c, Qt.LeftButton, pos=self.at(241, 120))
        QTest.keyClick(c, Qt.Key_Right, Qt.ShiftModifier)
        QTest.keyClick(c, Qt.Key_C, Qt.ControlModifier)
        self.assertIn("(239, 120)", self.clipboard.text())
        QTest.mouseClick(c, Qt.LeftButton, pos=self.at(203, 203))
        QTest.keyClick(c, Qt.Key_Down, Qt.ShiftModifier)
        QTest.keyClick(c, Qt.Key_C, Qt.ControlModifier)
        self.assertIn("(203, 203)  →  (203, 205)", self.clipboard.text())
        self.assertFalse(self.edits)

    def test_underlying_reference_color_and_compact_loupe(self):
        c = self.canvas
        self.scroll.set_canvas_zoom(8)
        self.app.processEvents()
        self.tool.set_mode("color")
        QTest.mouseMove(c, self.at(125, 126))
        frame = self.scroll.viewport().grab().toImage()
        # A 76x23 swatch in the loupe, not just the 8x8 source pixel.
        samples = sum(frame.pixelColor(x, y).name() == "#cf0ab0"
                      for x in range(0, frame.width(), 4) for y in range(0, frame.height(), 4))
        self.assertGreater(samples, 60)
        QTest.mouseClick(c, Qt.LeftButton, pos=self.at(125, 126))
        self.assertEqual(self.clipboard.text(), "0xcf, 0x0a, 0xb0")
        self.assertFalse(self.tool.mode or self.edits or c.dragging)
        self.tool.set_mode("color")
        QTest.mouseClick(c, Qt.LeftButton, Qt.ShiftModifier, self.at(125, 126))
        self.assertEqual(self.clipboard.text(), "#CF0AB0")
        self.assertFalse(self.tool.mode)
        self.assertEqual((self.page.opacity, self.page.reference_visible), (7, False))

    def test_margins_circle_and_transparent_points_do_not_copy(self):
        self.tool.set_mode("color")
        for pos in (self.at(0, 0), self.at(-2, 120), self.at(120, 120)):
            QTest.mouseClick(self.canvas, Qt.LeftButton, pos=pos)
            self.assertEqual(self.clipboard.text(), "untouched")
            self.assertEqual(self.tool.mode, "color")
        self.assertIn("透明", self.log[-1])
        QTest.mouseClick(self.canvas, Qt.RightButton, pos=self.at(130, 130))
        self.assertFalse(self.tool.mode or self.edits)
        self.tool.set_mode("measure")
        QTest.mouseClick(self.canvas, Qt.LeftButton, pos=self.at(2, 2))
        QTest.keyClick(self.canvas, Qt.Key_C, Qt.ControlModifier)
        self.assertEqual(self.clipboard.text(), "untouched")
        self.other.setFocus()
        self.app.processEvents()
        self.assertEqual(self.tool.mode, "")

    def test_zoom_pan_and_focus_loss(self):
        self.tool.set_mode("color")
        c = self.canvas
        viewport = self.scroll.viewport()
        pos = QPointF(viewport.rect().center())
        wheel = QWheelEvent(pos, viewport.mapToGlobal(pos), QPoint(), QPoint(0, 240),
                            Qt.NoButton, Qt.ControlModifier, Qt.NoScrollPhase, False)
        QApplication.sendEvent(viewport, wheel)
        self.app.processEvents()
        self.assertEqual(c.zoom, 3)
        bar = self.scroll.horizontalScrollBar()
        before = bar.value()
        anchor = c.mapFrom(viewport, pos.toPoint())
        QTest.mousePress(c, Qt.MiddleButton, pos=anchor)
        QTest.mouseMove(c, anchor - QPoint(20, 0))
        QTest.mouseRelease(c, Qt.MiddleButton, pos=anchor)
        self.assertEqual(bar.value(), before + 20)
        self.assertEqual(self.tool.mode, "color")
        self.assertFalse(self.edits)
        self.other.setFocus()
        self.app.processEvents()
        self.assertFalse(self.tool.mode)

    def test_tool_shortcuts_keep_project_and_selection_intact(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        project = LayoutProject(Path(temp.name))
        self.page.reference = Asset("design.png")
        self.assertTrue(self.image.save(str(project.path_for(self.page.reference))))
        project.pages = [self.page, Page("Second", 240, 240, "circle")]
        project.active_page = self.page.id
        project.save()
        original = project.file.read_bytes()
        dialog = LayoutDialog(project, StudioSettings())
        self.addCleanup(dialog.close)
        dialog.show()
        dialog.activateWindow()
        dialog._canvas_select(0)
        c = dialog.canvas
        c.setFocus()
        self.app.processEvents()
        QTest.keyClick(c, Qt.Key_M)
        self.assertTrue(dialog.measure.isChecked())
        origin, zoom = c._transform()
        point = (origin + QPointF(125.4, 126.4) * zoom).toPoint()
        QTest.mouseClick(c, Qt.LeftButton, pos=point)
        QTest.keyClick(c, Qt.Key_Down)
        QTest.keyClick(c, Qt.Key_C, Qt.ControlModifier)
        self.assertIn("ΔY +1", self.clipboard.text())
        QTest.keyClick(c, Qt.Key_I)
        self.assertFalse(dialog.measure.isChecked())
        self.assertTrue(dialog.color_pick.isChecked())
        QTest.mouseClick(c, Qt.LeftButton, pos=point)
        self.assertFalse(dialog.color_pick.isChecked())
        self.assertEqual(self.clipboard.text(), "0xcf, 0x0a, 0xb0")
        self.assertEqual(dialog._index(), 0)
        self.assertFalse(dialog.undo.isEnabled() or project.dirty)
        self.assertEqual(original, project.file.read_bytes())
        dialog.measure.click()
        dialog.pages.setCurrentIndex(1)
        self.assertFalse(dialog.measure.isChecked() or c.probe.mode)
        self.assertFalse(dialog.color_pick.isEnabled())
