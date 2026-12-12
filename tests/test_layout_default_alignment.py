import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtWidgets import QApplication, QDialog

from studio.app import LayoutWindow
from studio.layout_project import Layer, LayoutProject, Page, alignment_offset, widget_code


class DefaultAlignmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_new_widgets_images_and_existing_layers(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            page = Page("页面", 241, 241, "square", layers=[Layer(kind="text", x=7, y=9)])
            project.pages = [page]
            project.save()
            source = Path(temp) / "odd.png"
            Image.new("RGB", (15, 17), "red").save(source)
            asset = project.store_raster(source)
            project.assets.append(asset)
            window = LayoutWindow(project)
            try:
                window.show()
                self.assertEqual(page.layers[0].align, "TOP_LEFT")
                for kind in ("container", "text", "arc", "chart"):
                    window._canvas_select(-1)
                    with patch.object(QDialog, "exec", return_value=QDialog.Accepted):
                        window._new_widget(kind)
                    layer = page.layers[-1]
                    self.assertEqual(layer.align, "CENTER")
                    self.assertEqual(window.align.currentData(), "CENTER")
                    self.assertIn("LV_ALIGN_CENTER", widget_code(page, len(page.layers) - 1, window.images))
                window._refresh_assets()
                window._canvas_select(-1)
                window._add_current_asset()
                image = page.layers[-1]
                self.assertEqual(image.align, "CENTER")
                self.assertEqual(alignment_offset(page, image, 15, 17), (0, 0))
                window._add_layer(asset, 21, 24)
                image = page.layers[-1]
                self.assertEqual((image.x, image.y, image.align), (21, 24, "CENTER"))
                group = page.layers[1]
                window._canvas_select(1)
                window._new_widget("chart")
                chart = page.layers[-1]
                self.assertEqual(chart.parent, group.key)
                self.assertEqual(alignment_offset(page, chart, chart.width, chart.height), (0, 0))
                window._duplicate_layer()
                self.assertEqual(page.layers[-1].align, "CENTER")
                self.assertTrue(window.flush())
                loaded = LayoutProject(project.workspace)
                self.assertEqual(loaded.pages[0].layers[0].align, "TOP_LEFT")
                self.assertTrue(all(layer.align == "CENTER" for layer in loaded.pages[0].layers[1:]))
            finally:
                window.close()
