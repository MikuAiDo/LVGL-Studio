import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QMessageBox, QSpinBox

from studio.app import LayoutWindow
from studio.layout_project import Layer, LayoutProject, Page


class PageManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = LayoutProject(self.root / "project")
        source = self.root / "reference.png"
        Image.new("RGB", (240, 240), "red").save(source)
        ref = self.project.store_raster(source, (240, 240))
        self.page = Page("主页面", 240, 240, "circle", reference=ref,
                         layers=[Layer(kind="text", x=5, y=8)])
        self.project.pages = [self.page]
        self.project.save()
        self.window = LayoutWindow(self.project)
        self.addCleanup(self.window.close)
        self.window.show()
        self.window.activateWindow()
        self.app.processEvents()

    def test_duplicate_delete_shared_reference_and_last_page(self):
        self.window._duplicate_page()
        copy = self.window.page
        self.assertNotEqual(copy.id, self.page.id)
        self.assertEqual(copy.reference, self.page.reference)
        copy.layers[0].x = 99
        self.assertEqual(self.page.layers[0].x, 5)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.window._delete_page()
        self.assertEqual(len(self.project.pages), 2)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.window._delete_page()
        self.assertTrue(self.window.flush())
        self.assertTrue(self.project.path_for(self.page.reference).is_file())
        self.assertEqual(len(LayoutProject(self.project.workspace).pages), 1)
        ref_path = self.project.path_for(self.page.reference)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.window._delete_page()
        self.assertIsNone(self.window.page)
        self.assertTrue(self.window.flush())
        self.assertFalse(ref_path.exists())
        self.assertEqual(LayoutProject(self.project.workspace).pages, [])

    def test_edit_dimensions_scales_reference_and_keeps_layers(self):
        def change(dialog):
            width, height = dialog.findChildren(QSpinBox)
            width.setValue(320)
            height.setValue(240)
            shape = dialog.findChild(QComboBox)
            shape.setCurrentIndex(shape.findData("square"))
            return QDialog.Accepted

        with patch.object(QDialog, "exec", change):
            self.window._edit_page()
        self.assertEqual((self.page.width, self.page.height, self.page.shape), (320, 240, "square"))
        self.assertEqual((self.page.layers[0].x, self.page.layers[0].y), (5, 8))
        image = self.project.reference_image(self.page)
        self.assertEqual((image.width(), image.height()), (320, 240))
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        self.assertTrue(self.window.flush())
        self.assertEqual(LayoutProject(self.project.workspace).pages, [self.page])

    def test_delete_save_failure_keeps_reference_until_retry(self):
        ref_path = self.project.path_for(self.page.reference)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.window._delete_page()
        with patch.object(self.project, "save", side_effect=OSError("只读")):
            self.assertFalse(self.window.flush())
            self.assertTrue(ref_path.is_file())
            self.assertEqual(len(LayoutProject(self.project.workspace).pages), 1)
            self.assertEqual(self.project.pages, [])
            self.assertTrue(self.project.dirty)
        self.assertTrue(self.window.flush())
        self.assertFalse(ref_path.exists())
        self.assertEqual(LayoutProject(self.project.workspace).pages, [])

    def test_save_and_close_commit_spinbox_input(self):
        self.window._canvas_select(0)
        self.window.x.setFocus()
        self.window.x.lineEdit().selectAll()
        QTest.keyClicks(self.window.x.lineEdit(), "42")
        QTest.keyClick(self.window.x.lineEdit(), Qt.Key_S, Qt.ControlModifier)
        self.assertEqual(LayoutProject(self.project.workspace).pages[0].layers[0].x, 42)
        self.window.x.setFocus()
        self.window.x.lineEdit().selectAll()
        QTest.keyClicks(self.window.x.lineEdit(), "77")
        self.window.close()
        self.assertEqual(LayoutProject(self.project.workspace).pages[0].layers[0].x, 77)

    def test_new_project_defaults_to_240_square_canvas(self):
        project = LayoutProject(self.root / "empty")
        window = LayoutWindow(project)
        self.addCleanup(window.close)
        def accept(dialog):
            width, height = dialog.findChildren(QSpinBox)
            self.assertEqual((width.value(), height.value()), (240, 240))
            return QDialog.Accepted
        with patch.object(QDialog, "exec", accept):
            page = window._request_page()
        self.assertEqual((page.width, page.height, page.shape), (240, 240, "circle"))
