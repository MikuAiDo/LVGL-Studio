import os
import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from studio.app import LayoutWindow
from studio.layout_fonts import BitmapFont, measure_label
from studio.layout_project import Layer, LayoutProject, Page, alignment_offset, widget_code


ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "third_party/lvgl/src/font/lv_font_montserrat_14.c"
SYMBOL = "lv_font_montserrat_14"


class AutoTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def test_measurement_matches_lvgl_922(self):
        font = BitmapFont(FONT, SYMBOL)
        # Results from lv_text_get_size in LVGL 9.2.2, with spacing 2 and 3.
        for text, expected in (("AVA", (33, 16)), ("A\nBB", (24, 35)),
                               ("", (0, 16)), ("A\n", (10, 35)),
                               ("To VAj", (53, 16)), ("A\r\nB", (11, 35))):
            with self.subTest(text=text):
                layer = Layer(kind="text", text=text, letter_space=2, line_space=3)
                self.assertEqual(measure_label(layer, [font]), expected)

    def test_live_size_anchor_export_missing_font_and_reload(self):
        with tempfile.TemporaryDirectory() as temp:
            project = LayoutProject(Path(temp))
            parent = Layer(kind="container", key="page_1", x=13, y=7, width=211, height=179)
            old = Layer(kind="text", text="old", x=4, y=9, width=120, height=24)
            page = Page("喂食", 240, 240, "square", layers=[parent, old])
            project.pages = [page]
            window = LayoutWindow(project)
            try:
                window.show()
                window._canvas_select(0)
                window._new_widget("text")
                layer = page.layers[-1]
                self.assertTrue(layer.auto_size)
                self.assertEqual(layer.text_align, "AUTO")
                self.assertEqual(layer.parent, "page_1")
                self.assertFalse(window.copy_code.isEnabled())
                # An imported font is immediately measured while preserving the alignment offset.
                offset = alignment_offset(page, layer, layer.width, layer.height)
                window.canvas.fonts.import_file(FONT)
                window.canvas.fonts.refresh_imports()
                window._fonts_changed()
                self.assertTrue(window.copy_code.isEnabled())
                self.assertEqual(alignment_offset(page, layer, layer.width, layer.height), offset)
                editor = window.text_fields
                editor.content.setPlainText("AVA")
                self.assertEqual((layer.width, layer.height), (29, 16))
                self.assertEqual(alignment_offset(page, layer, layer.width, layer.height), offset)
                editor.numbers["letter_space"].setValue(2)
                editor.numbers["line_space"].setValue(3)
                editor.content.setPlainText("A\nBB")
                self.assertEqual((layer.width, layer.height), (24, 35))
                self.assertEqual(alignment_offset(page, layer, layer.width, layer.height), offset)
                code = widget_code(page, 2, window.images)
                self.assertIn("lv_obj_set_size(label_3, LV_SIZE_CONTENT, LV_SIZE_CONTENT);", code)
                self.assertNotIn("LV_LABEL_LONG_CLIP", code)
                self.assertNotIn("lv_obj_set_style_text_align", code)
                self.assertTrue(window.flush())
                loaded = LayoutProject(project.workspace)
                self.assertFalse(loaded.load_error)
                self.assertEqual(loaded.pages[0].layers[-1].auto_size, True)
                self.assertEqual(loaded.pages[0].layers[-1].text_align, "AUTO")
                self.assertFalse(loaded.pages[0].layers[1].auto_size)
                editor.auto_size.setChecked(False)
                self.assertTrue(editor.numbers["width"].isEnabled())
                self.assertIn("LV_LABEL_LONG_CLIP", widget_code(page, 2, window.images))
            finally:
                window.close()
