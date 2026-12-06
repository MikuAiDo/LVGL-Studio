import os
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from studio.app import LayoutWindow
from studio.layout_project import Layer, LayoutProject, Page


class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_shortcuts_keep_coordinates_and_follow_active_library(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            project.pages = [Page("菜单", 240, 240, "circle", layers=[Layer(kind="text", x=27, y=-5)])]
            window = LayoutWindow(project)
            try:
                window.show()
                window.activateWindow()
                self.app.processEvents()
                window.canvas.setFocus()
                QTest.keyClick(window.canvas, Qt.Key_Plus, Qt.ControlModifier)
                self.assertEqual(window.canvas.zoom, 2)
                QTest.keyClick(window.canvas, Qt.Key_0, Qt.ControlModifier)
                self.assertEqual(window.canvas.zoom, 1)
                QTest.keyClick(window.canvas, Qt.Key_1, Qt.ShiftModifier)
                self.assertEqual(window.canvas.zoom, 0)
                self.assertEqual((window.page.layers[0].x, window.page.layers[0].y), (27, -5))
                window.library_tabs.setCurrentWidget(window.font_shelf)
                QTest.keyClick(window.canvas, Qt.Key_F, Qt.ControlModifier)
                self.assertTrue(window.font_shelf.search.hasFocus())
                window.page.layers[0].x = 33
                window._changed()
                QTest.keyClick(window.font_shelf.search, Qt.Key_S, Qt.ControlModifier)
                self.assertEqual(LayoutProject(project.workspace).pages[0].layers[0].x, 33)
            finally:
                window.close()
