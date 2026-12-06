import os
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from studio.app import LayoutWindow
from studio.layout_project import Layer, LayoutProject, Page, widget_code


class ChartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_chart_edit_undo_and_restore_in_parent(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            parent = Layer(kind="container", key="page_1", width=210, height=160)
            page = Page("咖啡", 240, 240, "square", layers=[parent])
            project.pages = [page]
            window = LayoutWindow(project)
            try:
                window.show()
                window._canvas_select(0)
                window._new_widget("chart")
                chart = page.layers[1]
                self.assertEqual((chart.parent, chart.width, chart.height), ("page_1", 165, 120))
                editor = window.chart_fields
                editor.numbers["width"].setValue(171)
                editor.numbers["minimum"].setValue(-5)
                editor.color.setFocus()
                editor.color.selectAll()
                QTest.keyClicks(editor.color, "0xff, 0x50, 0x00")
                editor.values.setFocus()
                editor.values.selectAll()
                QTest.keyClicks(editor.values, "-5, 3, 12, 15")
                self.assertEqual(chart.chart.values, (-5, 3, 12, 15))
                self.assertEqual(chart.chart.color, "#ff5000")
                self.app.processEvents()
                self.assertFalse(window.canvas.grab().isNull())
                code = widget_code(page, 0, window.images)
                for value in ("lv_chart_create(page_1)", "lv_chart_set_point_count(chart_2, 4)",
                              "LV_CHART_AXIS_PRIMARY_Y, -5, 15", "0xff5000",
                              "lv_chart_set_value_by_id(chart_2", "lv_obj_set_size(chart_2, 171, 120)"):
                    self.assertIn(value, code)
                self.assertTrue(window.flush())
                restored = LayoutProject(project.workspace)
                self.assertFalse(restored.load_error)
                self.assertEqual(restored.pages[0], page)
                window.undo.click()
                self.assertNotEqual(page.layers[1].chart.values, (-5, 3, 12, 15))
            finally:
                window.close()
