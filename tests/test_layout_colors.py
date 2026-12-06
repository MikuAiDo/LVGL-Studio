import os
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from studio.app import LayoutWindow
from studio.layout_colors import parse_color
from studio.layout_project import LayoutProject, Page, widget_code


class ColorInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_parse_formats_and_bounds(self):
        for value, expected in (("#aBc123", "#abc123"), ("0xff, 0x80, 0x00", "#ff8000"),
                                ("255, 128, 0", "#ff8000"), ("0Xf, 15, 0x0", "#0f0f00")):
            self.assertEqual(parse_color(value), expected)
        for value in ("256, 0, 0", "0x100, 0, 0", "-1, 0, 0", "255, 0", "#fff"):
            self.assertIsNone(parse_color(value))

    def test_edit_colors_preview_and_save(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            project.pages = [Page("颜色", 240, 240, "square")]
            window = LayoutWindow(project)
            try:
                window.show()
                window.activateWindow()
                window._new_widget("text")
                field = window.text_fields.color
                field.setFocus()
                field.selectAll()
                QTest.keyClicks(field, "0xff, 0x12, 0x34")
                self.assertEqual(field.text(), "0xff, 0x12, 0x34")
                self.assertEqual(window.page.layers[0].color, "#ff1234")
                self.assertIn("background-color: #ff1234", window.text_fields.swatch.styleSheet())
                QTest.keyClick(field, Qt.Key_Return)
                self.assertEqual(field.text(), "#ff1234")
                window._new_widget("arc")
                for name, value, expected in (("track_color", "0x12, 0x34, 0x56", "#123456"),
                                              ("indicator_color", "255, 128, 1", "#ff8001")):
                    field = window.arc_fields.colors[name]
                    field.setFocus()
                    field.selectAll()
                    QTest.keyClicks(field, value)
                    self.assertEqual(field.text(), value)
                    self.assertEqual(getattr(window.page.layers[-1].arc, name), expected)
                    QTest.keyClick(field, Qt.Key_Return)
                    self.assertEqual(field.text(), expected)
                field.selectAll()
                QTest.keyClicks(field, "256, 1, 1")
                QTest.keyClick(field, Qt.Key_Return)
                self.assertEqual(field.text(), "#ff8001")
                self.assertIn("0xff8001", widget_code(window.page, 1, window.images))
                self.assertTrue(window.flush())
                saved = LayoutProject(project.workspace).pages[0]
                self.assertEqual(saved.layers[0].color, "#ff1234")
                self.assertEqual(saved.layers[1].arc.track_color, "#123456")
            finally:
                window.close()
