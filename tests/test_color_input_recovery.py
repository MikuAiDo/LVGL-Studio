import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolTip

from studio.app import LayoutWindow
from studio.layout_project import LayoutProject, Page


class ColorInputRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_autosave_waits_for_input_and_close_restores_invalid_rgb(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            project.pages = [Page("页面", 240, 240, "square")]
            window = LayoutWindow(project)
            try:
                window.show()
                window.activateWindow()
                window._new_widget("arc")
                window.flush()
                field = window.arc_fields.colors["track_color"]
                field.setFocus()
                self.app.processEvents()
                before = window.page.layers[0].arc.track_color
                field.selectAll()
                QTest.keyClicks(field, "255, 128, 256")
                self.assertEqual(window.page.layers[0].arc.track_color, "#ff8019")
                self.assertTrue(window.flush(automatic=True))
                self.assertEqual(field.text(), "255, 128, 256")
                self.assertEqual(LayoutProject(project.workspace).pages[0].layers[0].arc.track_color, before)
                with patch.object(QToolTip, "showText"):
                    window.close()
                self.assertEqual(LayoutProject(project.workspace).pages[0].layers[0].arc.track_color, before)
            finally:
                window.close()

    def test_switching_layers_commits_input_to_previous_layer(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            project.pages = [Page("页面", 240, 240, "square")]
            window = LayoutWindow(project)
            try:
                window.show()
                window.activateWindow()
                window._new_widget("arc")
                window._new_widget("arc")
                first, second = window.page.layers
                window._canvas_select(0)
                field = window.arc_fields.colors["track_color"]
                field.setFocus()
                self.app.processEvents()
                before = first.arc.track_color
                field.selectAll()
                QTest.keyClicks(field, "255, 128, 256")
                with patch.object(QToolTip, "showText"):
                    window._canvas_select(1)
                self.assertEqual(first.arc.track_color, before)
                self.assertEqual(second.arc.track_color, before)
                self.assertTrue(window.flush())
                self.assertEqual(LayoutProject(project.workspace).pages[0].layers[0].arc.track_color, before)
            finally:
                window.close()

    def test_invalid_rgb_restores_color_for_every_inspector(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            project.pages = [Page("页面", 240, 240, "square")]
            window = LayoutWindow(project)
            try:
                window.show()
                window.activateWindow()
                self.app.processEvents()
                for kind, key in (("text", "color"), ("arc", "track_color"),
                                  ("arc", "indicator_color"), ("chart", "color")):
                    with self.subTest(kind=kind, property=key):
                        window._new_widget(kind)
                        layer = window.page.layers[-1]
                        if kind == "text":
                            field = window.text_fields.color
                            value = lambda: layer.color
                        elif kind == "arc":
                            field = window.arc_fields.colors[key]
                            value = lambda: getattr(layer.arc, key)
                        else:
                            field = window.chart_fields.color
                            value = lambda: layer.chart.color

                        field.setFocus()
                        self.app.processEvents()
                        before = value()
                        field.selectAll()
                        QTest.keyClicks(field, "255, 128, 256")
                        self.assertEqual(value(), "#ff8019")
                        with patch.object(QToolTip, "showText") as tip:
                            QTest.keyClick(field, Qt.Key_Return)
                        self.assertEqual(value(), before)
                        self.assertEqual(field.text(), before)
                        self.assertIn("颜色格式无效", tip.call_args.args[1])

                        field.selectAll()
                        QTest.keyClicks(field, "0xff, 0x12, 0x34")
                        self.assertEqual(value(), "#ff1234")
                        QTest.keyClick(field, Qt.Key_Return)
                        self.assertEqual(field.text(), "#ff1234")
                        field.selectAll()
                        QTest.keyClicks(field, "0x100, 0, 0")
                        with patch.object(QToolTip, "showText"):
                            QTest.keyClick(field, Qt.Key_Return)
                        self.assertEqual(value(), "#ff1234")
                        self.assertEqual(field.text(), "#ff1234")

                        field.selectAll()
                        QTest.keyClicks(field, "255, 128, 256")
                        with patch.object(QToolTip, "showText") as tip:
                            window.canvas.setFocus()
                            self.app.processEvents()
                        self.assertEqual(value(), "#ff1234")
                        self.assertIn("颜色格式无效", tip.call_args.args[1])

                self.assertTrue(window.flush())
                reloaded = LayoutProject(project.workspace)
                self.assertEqual(reloaded.pages[0].layers[0].color, "#ff1234")
                self.assertEqual(reloaded.pages[0].layers[1].arc.track_color, "#ff1234")
                self.assertEqual(reloaded.pages[0].layers[2].arc.indicator_color, "#ff1234")
                self.assertEqual(reloaded.pages[0].layers[3].chart.color, "#ff1234")
            finally:
                window.close()

    def test_chart_data_invalid_input_rolls_back_without_changing_focus(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            project.pages = [Page("页面", 240, 240, "square")]
            window = LayoutWindow(project)
            try:
                window.show()
                window.activateWindow()
                window._new_widget("chart")
                layer = window.page.layers[0]
                field = window.chart_fields.values
                field.setFocus()
                self.app.processEvents()
                before = layer.chart.values
                field.selectAll()
                QTest.keyClicks(field, "1, 2, 999")
                self.assertEqual(layer.chart.values, (1, 2, 9))
                with patch.object(QToolTip, "showText") as tip:
                    window.chart_fields.commit_pending()
                self.assertTrue(field.hasFocus())
                self.assertEqual(layer.chart.values, before)
                self.assertEqual(field.text(), ", ".join(map(str, before)))
                self.assertIn("数据点无效", tip.call_args.args[1])
                field.selectAll()
                QTest.keyClicks(field, "1, 2, 10")
                window.chart_fields.commit_pending()
                self.assertEqual(layer.chart.values, (1, 2, 10))
                field.selectAll()
                QTest.keyClicks(field, "1, 2, 999")
                with patch.object(QToolTip, "showText"):
                    QTest.keyClick(field, Qt.Key_Return)
                self.assertEqual(layer.chart.values, (1, 2, 10))
            finally:
                window.close()
