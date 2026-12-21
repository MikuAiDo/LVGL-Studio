import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from studio.design_dialog import DesignDialog
from studio.design_pack import create_design_project, scan_design_pack


class DesignDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / "设计文件" / "示例设备"
        screens = self.source / "底片" / "不带外圈"
        screens.mkdir(parents=True)
        for number in (1, 2, 10):
            image = Image.new("RGB", (241, 241), (number * 20, 50, 120))
            image.save(screens / f"示例设备_界面导出_V2.0_Demo_20240101-{number}.png")
        self.current = self.root / "旧项目"
        self.current.mkdir()
        self.pack = scan_design_pack(self.source)

    def open_dialog(self, current=None):
        dialog = DesignDialog(self.pack, current or self.current)
        self.addCleanup(dialog.close)
        dialog.resize(720, 500)
        dialog.show()
        self.app.processEvents()
        return dialog

    def test_small_window_preview_and_check_by_thumbnail_checkbox_and_keyboard(self):
        d = self.open_dialog()
        self.assertEqual(d.destination, self.root / self.source.name)
        self.assertEqual(d.references, self.pack.references)
        self.assertEqual(d.screens.item(2).text(), "画面 10")
        self.assertIn(self.pack.references[2].name, d.screens.item(2).toolTip())
        self.assertFalse(d.picture.pixmap().isNull())
        self.assertLessEqual(d.picture.pixmap().height(), d.picture.height())
        self.assertLessEqual(d.minimumSizeHint().height(), 500)
        self.assertTrue(d.confirm.isVisible())
        row = d.screens.visualItemRect(d.screens.item(1))
        QTest.mouseClick(d.screens.viewport(), Qt.LeftButton, pos=row.center())
        self.assertEqual(d.references, (self.pack.references[0], self.pack.references[2]))
        self.assertIn("画面 2", d.caption.text())
        QTest.mouseClick(d.screens.viewport(), Qt.LeftButton, pos=QPoint(row.left() + 10, row.center().y()))
        self.assertEqual(d.references, self.pack.references)
        QTest.keyClick(d.screens, Qt.Key_Space)
        self.assertEqual(len(d.references), 2)
        d.clear_button.click()
        self.assertFalse(d.references or d.confirm.isEnabled())
        d.accept()
        self.assertNotEqual(d.result(), QDialog.Accepted)
        d.all_button.click()
        self.assertEqual(d.references, self.pack.references)
        self.assertTrue(d.confirm.isEnabled())
        self.assertFalse(d.destination.exists())

    def test_selection_and_device_settings_reach_the_created_project(self):
        d = self.open_dialog()
        self.assertEqual(d.first_page().shape, "circle")
        self.assertEqual((d.width_px.value(), d.height_px.value()), (240, 240))
        d.clear_button.click()
        d.screens.item(2).setCheckState(Qt.Checked)
        d.name.setText("控件验证")
        d.width_px.setValue(320)
        d.shape.setCurrentIndex(d.shape.findData("rounded"))
        d.confirm.click()
        self.assertEqual(d.result(), QDialog.Accepted)
        project = create_design_project(self.pack, d.destination, d.first_page(), references=d.references)
        page, = project.pages
        self.assertEqual((page.name, page.width, page.height, page.shape), ("画面 10", 320, 240, "rounded"))
        self.assertFalse(any(self.current.iterdir()))

    def test_no_overwrite_and_protect_the_source_folder(self):
        d = self.open_dialog(self.source.parent / "相邻项目")
        self.assertEqual(d.location.text(), str(self.source.parent))
        self.assertNotEqual(d.destination, self.source)
        self.assertTrue(d.confirm.isEnabled())
        d.location.setText(str(self.source / "切片"))
        self.assertFalse(d.confirm.isEnabled())
        self.assertIn("来源", d.preview.text())
        d.location.setText(str(self.source.parent))
        d.name.setText(self.source.name)
        self.assertFalse(d.confirm.isEnabled())

    def test_missing_or_invalid_screens_cannot_create_an_empty_project(self):
        folder = self.root / "损坏" / "底片"
        folder.mkdir(parents=True)
        (folder / "损坏.png").write_bytes(b"invalid")
        self.pack = scan_design_pack(folder)
        d = self.open_dialog()
        self.assertFalse(d.confirm.isEnabled() or d.clear_button.isEnabled() or d.all_button.isEnabled())
        self.assertIn("未找到", d.preview.text())
