import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QListWidget, QMessageBox, QSpinBox

from studio.app import LayoutWindow
from studio.layout_canvas import ASSET_ROLE
from studio.layout_project import Layer, LayoutProject, Page


class LayoutReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = LayoutProject(Path(temp.name) / "工作区")
        self.original = Path(temp.name) / "底片.png"
        Image.new("RGBA", (16, 16), (61, 72, 83, 220)).save(self.original)
        self.asset = self.project.store_raster(self.original)
        self.project.assets.append(self.asset)
        self.page = Page("菜单", 8, 8, "square", layers=[Layer(self.asset, 2, 3)])
        self.project.pages.append(self.page)
        self.window = LayoutWindow(self.project)
        self.addCleanup(self.window.close)
        self.window.show()

    def test_library_picker_scale_remove_and_reopen(self):
        def choose(dialog):
            choices = dialog.findChild(QListWidget)
            self.assertEqual(choices.currentItem().data(ASSET_ROLE), self.asset)
            return QDialog.Accepted

        with patch.object(QDialog, "exec", choose):
            self.window.library_reference.click()
        ref = self.page.reference
        self.assertNotEqual(self.asset, ref)
        self.assertEqual(self.window.canvas.reference.width(), 8)
        self.assertTrue(self.window.flush())
        self.assertEqual(LayoutProject(self.project.workspace).pages[0].reference, ref)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.window.remove_reference.click()
        self.assertEqual(self.page.reference, ref)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.window.remove_reference.click()
        self.assertTrue(self.window.canvas.reference.isNull())
        with patch.object(self.project, "save", side_effect=OSError("只读")):
            self.assertFalse(self.window.flush())
        self.assertTrue(self.project.path_for(ref).exists())
        self.assertTrue(self.window.flush())
        restored = LayoutProject(self.project.workspace)
        self.assertIsNone(restored.pages[0].reference)
        self.assertEqual(restored.pages[0].layers, [Layer(self.asset, 2, 3)])
        self.assertTrue(restored.path_for(self.asset).is_file())
        self.assertTrue(self.original.is_file())
        self.assertFalse(restored.path_for(ref).exists())

    def test_shared_and_missing_old_reference(self):
        shared = self.project.store_raster(self.original, (8, 8))
        self.page.reference = shared
        other = Page("另一页", 8, 8, "circle", reference=shared)
        self.project.pages.append(other)
        self.window._refresh_pages(self.page.id)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.window._use_library_reference(self.asset)
        self.assertTrue(self.window.flush())
        self.assertFalse(self.project.reference_image(other).isNull())
        self.project.path_for(shared).unlink()
        self.window._refresh_pages(other.id)
        self.assertTrue(self.window.remove_reference.isVisible())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.window.remove_reference.click()
        self.assertTrue(self.window.flush())
        self.assertIsNone(LayoutProject(self.project.workspace).pages[1].reference)

    def test_scanned_c_image_can_supply_reference(self):
        source = self.project.workspace / "assets/images/mark.c"
        source.parent.mkdir(parents=True)
        source.write_text("static const uint8_t pixels[]={0,248,128};"
                          "const lv_image_dsc_t mark={.header.cf=LV_COLOR_FORMAT_RGB565A8,"
                          ".header.w=1,.header.h=1,.data=pixels,};", encoding="ascii")
        self.window._refresh_assets()
        asset = next(asset for asset in self.window.images if asset.symbol == "mark")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.window._use_library_reference(asset)
        self.assertTrue(self.window.flush())
        project = LayoutProject(self.project.workspace)
        image = project.reference_image(project.pages[0])
        self.assertEqual(image.pixelColor(4, 4).getRgb(), (255, 0, 0, 128))
        self.assertTrue(source.is_file())

    def test_adapts_portrait_landscape_and_extreme_images(self):
        self.page.width = self.page.height = 240
        for size, bounds in (((480, 240), (0, 60, 240, 180)),
                             ((120, 240), (60, 0, 180, 240)),
                             ((1000, 1), (0, 119, 240, 120)),
                             ((480, 480), (0, 0, 240, 240))):
            with self.subTest(size=size):
                source = self.original.with_name(f"design_{size[0]}_{size[1]}.png")
                Image.new("RGBA", size, (35, 80, 200, 128)).save(source)
                self.window._use_reference(source)
                self.assertTrue(self.window.flush())
                restored = LayoutProject(self.project.workspace)
                reference = restored.pages[0].reference
                with Image.open(restored.path_for(reference)) as result:
                    self.assertEqual(result.size, (240, 240))
                    self.assertEqual(result.getchannel("A").getbbox(), bounds)
                    self.assertEqual(result.getpixel((120, 119))[3], 128)
                with Image.open(source) as original:
                    self.assertEqual(original.size, size)

    def test_library_image_uses_same_adaptation(self):
        source = self.original.with_name("wide.png")
        Image.new("RGB", (400, 200), "red").save(source)
        asset = self.project.store_raster(source)
        self.project.assets.append(asset)
        self.page.width = self.page.height = 240
        self.window._refresh_assets()
        self.window._use_library_reference(asset)
        self.assertTrue(self.window.flush())
        image = self.project.reference_image(self.page)
        self.assertEqual((image.width(), image.height()), (240, 240))
        self.assertEqual(image.pixelColor(120, 30).alpha(), 0)
        self.assertEqual(image.pixelColor(120, 120).red(), 255)
        self.assertTrue(self.project.path_for(asset).exists())

    def test_standalone_page_size_and_escape(self):
        def configure(dialog):
            width, height = dialog.findChildren(QSpinBox)
            width.setValue(320)
            height.setValue(240)
            return QDialog.Accepted

        with patch.object(QDialog, "exec", configure):
            self.window._new_page()
        QTest.keyClick(self.window, Qt.Key_Escape)
        self.assertTrue(self.window.isVisible())
        self.assertTrue(self.window.close())
        page = LayoutProject(self.project.workspace).pages[-1]
        self.assertEqual((page.width, page.height, page.shape), (320, 240, "square"))
