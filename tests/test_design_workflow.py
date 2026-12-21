import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog

from studio.app import ProjectSession
from studio.design_dialog import DesignDialog
from studio.layout_project import Layer, LayoutProject, Page
from studio.page_gallery import PageGallery
from studio.project_copy import create_layout_project


class DesignWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.source = self.root / "设计" / "饮水机"
        assets = self.source / "切片"
        refs = self.source / "底片" / "不带外圈"
        refs.mkdir(parents=True)
        assets.mkdir()
        ref = Image.new("RGBA", (240, 240), "#132032")
        ref.save(refs / "画面 2.png")
        for i, (x, y, color) in enumerate(((90, 94, "#fda200"), (150, 138, "#56eeff"))):
            icon = Image.new("RGBA", (31, 34))
            ink = ImageDraw.Draw(icon)
            ink.ellipse((2, 2, 24, 24), fill=color)
            ink.rectangle((13, 12, 16, 30), fill="white")
            icon.save(assets / f"icon{i}.png")
            ref.alpha_composite(icon, (x, y))
        ref.save(refs / "画面 1.png")
        self.old = create_layout_project(self.root / "旧项目", Page("开机", 240, 240, "circle"))
        self.session = ProjectSession(None)
        self.assertTrue(self.session.open_workspace(self.old.workspace))
        self.addCleanup(lambda: self.session.window.close())
        self.session.window.activateWindow()
        self.app.processEvents()

    def load(self):
        with (patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.source)),
              patch.object(DesignDialog, "exec", return_value=QDialog.Accepted)):
            self.assertTrue(self.session.request_design())
        w = self.session.window
        w.activateWindow()
        self.app.processEvents()
        return w

    def test_select_category_cancel_then_import_and_visit_gallery(self):
        (self.source.parent / "其他" / "底片").mkdir(parents=True)
        before = self.old.file.read_bytes()
        with (patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.source.parent)),
              patch.object(QInputDialog, "getItem", return_value=(self.source.name, True)),
              patch.object(DesignDialog, "exec", return_value=QDialog.Rejected)):
            self.assertFalse(self.session.request_design())
        self.assertEqual(self.old.workspace, self.session.window.project.workspace)
        self.assertFalse((self.root / self.source.name).exists())
        w = self.load()
        self.assertEqual(w.pages.count(), 2)
        self.assertEqual(len(w.images), 2)
        self.assertEqual(w.page.name, "画面 1")

        def switch(gallery):
            gallery.search.setText("画面 2")
            gallery.accept()
            return gallery.result()
        with patch.object(PageGallery, "exec", switch):
            QTest.keyClick(w.canvas, Qt.Key_P, Qt.ControlModifier)
        self.assertEqual(w.page.name, "画面 2")
        self.assertEqual(before, self.old.file.read_bytes())
        self.assertFalse((self.source / ".lvgl-studio").exists())

    def test_import_then_align_only_the_placed_image_inside_its_container(self):
        w = self.load()
        self.assertFalse(w.page.layers)
        self.assertFalse(w.match.isEnabled())
        group = Layer(kind="container", name="组", x=80, y=90, width=120, height=104, key="page_1")
        w._append_layer(group)
        icon = next(a for a in w.images if a.name == "icon0.png")
        w._add_layer(icon, 93, 103)
        self.assertTrue(w.match.isEnabled())
        self.assertEqual((w.page.layers[1].x, w.page.layers[1].y), (13, 13))
        QTest.keyClick(w.canvas, Qt.Key_A)
        self.assertEqual(len(w.page.layers), 2)
        layer = w.page.layers[1]
        self.assertEqual((layer.asset, layer.parent, layer.x, layer.y), (icon, "page_1", 10, 4))
        self.assertEqual((layer.scale, layer.align), (256, "CENTER"))
        w.undo.click()
        self.assertEqual((w.page.layers[1].x, w.page.layers[1].y), (13, 13))
        w.redo.click()
        self.assertTrue(w.flush())
        self.assertEqual(LayoutProject(w.project.workspace).pages[0].layers, w.page.layers)
