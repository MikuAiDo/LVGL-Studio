import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from studio.app import LayoutWindow
from studio.layout_fonts import BitmapFont
from studio.layout_project import LayoutProject, Page, widget_code


ROOT = Path(__file__).resolve().parents[1]
FEEDER = ROOT / "docs/项目代码/2.0旋钮/knob2.0xlpetfeeder"


class FontShelfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = LayoutProject(self.root / "布局工程")
        self.project.pages = [Page("菜单", 240, 240, "circle")]
        self.window = LayoutWindow(self.project)
        self.addCleanup(self.window.close)
        self.window.show()
        self.shelf = self.window.font_shelf
        self.window.library_tabs.setCurrentWidget(self.shelf)
        self.app.processEvents()
        self.name = "HarmonyOS_Sans_SC_Bold_16"
        self.source = self.root / (self.name + ".c")
        source = (ROOT / "third_party/lvgl/src/font/lv_font_montserrat_16.c").read_text(encoding="utf-8")
        self.source.write_text(source.replace("lv_font_montserrat_16", self.name), encoding="utf-8")

    def test_import_apply_export_reopen_remove_and_recover(self):
        broken = self.root / "broken.c"
        broken.write_bytes(b"const lv_font_t nope = {};")
        with (patch.object(QFileDialog, "getOpenFileNames", return_value=([str(broken), str(self.source)], "")),
              patch.object(QMessageBox, "warning") as warning,
              patch("studio.layout_dialog.scan_c_images", side_effect=AssertionError("unexpected image scan"))):
            self.shelf._import()
            self.assertIn("broken.c", warning.call_args.args[2])
        self.assertEqual(self.shelf.list.currentItem().text(), self.name)
        self.assertTrue(self.shelf.apply.isEnabled())
        self.assertFalse(self.shelf.preview.pixmap().isNull())
        self.shelf.apply.click()
        layer = self.window.page.layers[0]
        self.assertEqual(layer.font_symbol, self.name)
        self.assertIn(f"LV_FONT_DECLARE({self.name})", widget_code(self.window.page, 0, {}))
        self.assertEqual(self.window.text_fields.font_symbol.currentText(), self.name)
        parsed = self.window.canvas.fonts.resolve(self.name)[0]
        self.assertEqual(parsed.bitmap, BitmapFont(self.source, self.name).bitmap)
        other_name = "HarmonyOS_Sans_SC_Bold_26"
        other_source = self.root / (other_name + ".c")
        source = (ROOT / "third_party/lvgl/src/font/lv_font_montserrat_26.c").read_text(encoding="utf-8")
        other_source.write_text(source.replace("lv_font_montserrat_26", other_name), encoding="utf-8")
        with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(other_source)], "")):
            self.shelf._import()
        self.shelf.search.setText(other_name)
        self.shelf.apply.click()
        self.assertEqual(len(self.window.page.layers), 1)
        self.assertEqual(layer.font_symbol, other_name)
        self.window.undo.click()
        self.assertEqual(self.window.page.layers[0].font_symbol, self.name)
        self.assertTrue(self.window.flush())
        reopened = LayoutWindow(LayoutProject(self.project.workspace))
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.page.layers[0].font_symbol, self.name)
        self.assertEqual(reopened.canvas.fonts.resolve(self.name)[0].bitmap, parsed.bitmap)
        self.shelf.search.setText(self.name)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.shelf.remove.click()
        self.assertTrue(self.source.is_file())
        self.assertEqual(self.window.page.layers[0].font_symbol, self.name)
        self.assertNotIn(self.name, self.shelf.fonts.files)
        with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(self.source)], "")):
            self.shelf._import()
        self.assertEqual(self.shelf.fonts.resolve(self.name)[0].bitmap, parsed.bitmap)

    def test_empty_workspace_has_no_implicit_fonts(self):
        self.assertEqual(self.shelf.list.count(), 0)
        self.assertFalse(self.shelf.apply.isEnabled())
        with self.assertRaisesRegex(ValueError, "导入字体"):
            self.shelf.fonts.resolve("lv_font_montserrat_14")

    def test_duplicate_does_not_replace_project_font_or_managed_copy(self):
        fonts = self.shelf.fonts
        fonts.import_file(self.source)
        with self.assertRaisesRegex(ValueError, "同名"):
            fonts.import_file(self.source)
        fonts.refresh_imports()
        copy = fonts.imports[self.name]
        self.assertEqual(copy.read_bytes(), self.source.read_bytes())
        fonts.remove_import(copy)
        folder = self.project.workspace / "assets/fonts"
        folder.mkdir(parents=True)
        original = folder / "renamed.c"
        original.write_bytes(self.source.read_bytes())
        fonts.refresh()
        with self.assertRaisesRegex(ValueError, "工程中已有"):
            fonts.import_file(self.source)
        with self.assertRaisesRegex(ValueError, "只能移除"):
            fonts.remove_import(original)
        self.assertTrue(original.is_file())
