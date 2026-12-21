import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from studio.layout_project import Asset, Layer, LayoutProject, Page
from studio.page_gallery import PageGallery


class GalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = LayoutProject(self.root / "测试")
        self.original = "设计组导出的多语言主菜单_V1.2_菜单长名称-107.png"
        ref = self.project.store_raster(self.root / self.original, (240, 240),
                                        image=Image.new("RGBA", (240, 240), "#ec134c"))
        self.pages = [
            Page("菜单", 240, 240, "circle", reference=ref, layers=[Layer(kind="text")]),
            Page("待机", 240, 240, "square"),
            Page("待机 02", 240, 240, "circle", reference=Asset("missing.png")),
            Page("菜单" * 30 + "副本", 240, 240, "square", reference=ref),
        ]
        self.project.pages = self.pages
        self.project.active_page = self.pages[1].id
        self.project.save()

    def show_gallery(self):
        gallery = PageGallery(self.project)
        self.addCleanup(gallery.close)
        gallery.resize(744, 525)
        gallery.show()
        gallery.activateWindow()
        self.app.processEvents()
        return gallery

    def test_filter_by_source_name_layer_count_and_accept_from_search(self):
        d = self.show_gallery()
        self.assertEqual(d.grid.currentRow(), 1)
        QTest.keyClick(d.grid, Qt.Key_F, Qt.ControlModifier)
        self.assertTrue(d.search.hasFocus())
        d.search.setText("v1.2 107")
        self.assertEqual(d.grid.count(), 2)
        self.assertIn(self.original, d.grid.item(0).toolTip())
        self.assertIn(self.pages[3].name, d.grid.item(1).toolTip())
        d.tabs.setCurrentIndex(1)
        self.assertEqual(d.grid.count(), 1)
        self.assertEqual(d.grid.currentItem().text(), self.pages[0].name)
        d.tabs.setCurrentIndex(2)
        self.assertEqual(d.grid.currentItem().text(), self.pages[3].name)
        QTest.keyClick(d.search, Qt.Key_Return)
        self.assertEqual(d.result(), QDialog.Accepted)
        self.assertEqual(d.page_id, self.pages[3].id)
        self.assertEqual(self.project.active_page, self.pages[1].id)

    def test_double_click_button_and_keyboard_open_correct_filtered_id(self):
        for method in ("double", "button", "keyboard"):
            with self.subTest(method=method):
                d = self.show_gallery()
                d.search.setFocus()
                d.search.setText("待机")
                QTest.keyClick(d.search, Qt.Key_Down)
                self.assertTrue(d.grid.hasFocus())
                pos = d.grid.visualItemRect(d.grid.item(1)).center()
                if method == "keyboard":
                    QTest.keyClick(d.grid, Qt.Key_Right)
                    QTest.keyClick(d.grid, Qt.Key_Return)
                else:
                    QTest.mouseClick(d.grid.viewport(), Qt.LeftButton, pos=pos)
                    self.assertTrue(d.isVisible())
                    if method == "button":
                        d.open_page.click()
                    else:
                        QTest.mouseDClick(d.grid.viewport(), Qt.LeftButton, pos=pos)
                self.assertEqual(d.result(), QDialog.Accepted)
                self.assertEqual(d.page_id, self.pages[2].id)

    def test_no_match_no_selection_and_cancel_preserve_project(self):
        before = self.project.file.read_bytes()
        d = self.show_gallery()
        d.search.setText("无结果")
        self.assertFalse(d.open_page.isEnabled())
        self.assertTrue(d.empty.isVisible())
        d.accept()
        self.assertTrue(d.isVisible())
        d.search.clear()
        self.assertTrue(d.open_page.isEnabled())
        d.grid.setCurrentRow(3)
        QTest.keyClick(d.grid, Qt.Key_Escape)
        self.assertEqual(d.result(), QDialog.Rejected)
        self.assertEqual(d.page_id, "")
        self.assertEqual(self.project.active_page, self.pages[1].id)
        self.assertEqual(self.project.file.read_bytes(), before)
        self.assertFalse(self.project.dirty)

    def test_reference_is_clipped_to_page_shape_and_shared_by_copies(self):
        with patch.object(self.project, "path_for", wraps=self.project.path_for) as read:
            d = self.show_gallery()
            image = d.grid.viewport().grab().toImage()
            self.assertEqual(read.call_count, 2)  # One shared reference and one missing file.
            for i in (0, 3):
                rect = d.grid.visualItemRect(d.grid.item(i))
                center = QPoint(rect.center().x(), rect.top() + 70)
                self.assertEqual(image.pixelColor(center).name(), "#ec134c")
                corner = image.pixelColor(center - QPoint(48, 48)).name()
                self.assertEqual(corner == "#ec134c", i == 3)

    def test_lazy_loading_and_grid_reflow_keep_last_selection_in_view(self):
        self.pages.extend(Page(f"页面 {i}", 240, 240, "circle", reference=Asset(f"missing_{i}.png"))
                          for i in range(60))
        self.project.active_page = self.pages[-1].id
        with patch.object(self.project, "path_for", wraps=self.project.path_for) as read:
            d = self.show_gallery()
            self.assertLess(read.call_count, len(self.pages))
            for width, columns in ((560, 3), (1190, 6)):
                d.resize(width, 610)
                self.app.processEvents()
                visible = d.grid.viewport().rect()
                self.assertTrue(visible.intersects(d.grid.visualItemRect(d.grid.currentItem())))
                rects = [d.grid.visualItemRect(d.grid.item(i)) for i in range(columns + 1)]
                self.assertEqual(rects[0].y(), rects[columns - 1].y())
                self.assertLess(rects[0].y(), rects[columns].y())
