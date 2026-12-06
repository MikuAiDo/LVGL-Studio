import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

from studio.layout_canvas import ASSET_ROLE
from studio.layout_dialog import LayoutDialog
from studio.layout_project import Asset, Layer, LayoutProject, Page
from studio.settings_model import StudioSettings


class AssetDeletionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = LayoutProject(self.root / "project")
        self.source = self.root / "icon.png"
        Image.new("RGB", (8, 8), "red").save(self.source)
        self.asset = self.project.store_raster(self.source)
        self.other = self.project.store_raster(self.source)
        self.project.assets = [self.asset, self.other]
        self.project.pages = [
            Page("时钟", 240, 240, "circle", layers=[
                Layer(kind="container", key="page_1"), Layer(self.asset, parent="page_1", visible=False),
                Layer(self.other, x=9)]),
            Page("菜单", 240, 240, "circle", layers=[Layer(self.asset)])]
        self.project.save()

    def open_dialog(self):
        d = LayoutDialog(self.project, StudioSettings())
        self.addCleanup(d.close)
        d.show()
        d.activateWindow()
        self.app.processEvents()
        return d

    def select_asset(self, d, asset):
        item = next(d.assets.item(i) for i in range(d.assets.count())
                    if d.assets.item(i).data(ASSET_ROLE) == asset)
        d.assets.setCurrentItem(item)

    def answer(self, role, messages):
        def respond(box):
            self.assertEqual(box.buttonRole(box.defaultButton()), QMessageBox.RejectRole)
            messages.append(box.informativeText())
            next(b for b in box.buttons() if box.buttonRole(b) == role).click()
            return 0
        return patch.object(QMessageBox, "exec", respond)

    def test_delete_shortcut_cancel_then_confirm_with_cross_page_use(self):
        d = self.open_dialog()
        self.select_asset(d, self.asset)
        d._canvas_select(2)
        d.x.setValue(33)
        d.undo.click()  # Both histories may hold the removed import.
        d.assets.setFocus()
        messages = []
        with self.answer(QMessageBox.RejectRole, messages):
            QTest.keyClick(d.assets, Qt.Key_Delete)
        self.assertIn("时钟", messages[0])
        self.assertIn("菜单", messages[0])
        self.assertEqual(len(self.project.pages[0].layers), 3)
        self.assertTrue(self.project.path_for(self.asset).exists())
        with self.answer(QMessageBox.DestructiveRole, messages):
            QTest.keyClick(d.assets, Qt.Key_Delete)
        self.assertEqual(d.assets.count(), 1)
        self.assertEqual(d._index(), 1)
        self.assertEqual(self.project.pages[0].layers[0].key, "page_1")
        self.assertFalse(self.project.path_for(self.asset).parent.exists())
        self.assertTrue(self.project.path_for(self.other).exists())
        self.assertTrue(self.source.exists())
        d.redo.click()
        self.assertEqual(self.project.pages[0].layers[1].x, 33)
        self.assertTrue(d.flush())
        loaded = LayoutProject(self.project.workspace)
        self.assertFalse(loaded.load_error)
        self.assertEqual(loaded.assets, [self.other])
        self.assertEqual(loaded.pages, self.project.pages)
        self.assertFalse(loaded.pages[1].layers)
        self.assertFalse(loaded.pending_image_deletes)

    def test_manifest_failure_keeps_edits_and_both_files(self):
        page = self.project.pages[0]
        page.layers[1].x = 42
        self.project.dirty = True
        original = self.project.file.read_bytes()
        with patch.object(self.project, "save", side_effect=OSError("read only")), self.assertRaises(OSError):
            self.project.delete_import(self.asset)
        self.assertTrue(self.project.dirty)
        self.assertFalse(self.project.pending_image_deletes)
        self.assertEqual(page.layers[1].x, 42)
        self.assertEqual(self.project.assets, [self.asset, self.other])
        self.assertEqual(self.project.file.read_bytes(), original)
        self.assertTrue(self.project.path_for(self.asset).is_file())

    def test_locked_copy_is_retried_after_reopening(self):
        d = self.open_dialog()
        self.select_asset(d, self.asset)
        with self.answer(QMessageBox.DestructiveRole, []), patch.object(Path, "unlink", side_effect=PermissionError("locked")):
            d.delete_asset.click()
            self.assertFalse(d.retry.isHidden())
            self.assertTrue(self.project.path_for(self.asset).exists())
            self.assertNotIn(self.asset, LayoutProject(self.project.workspace).assets)
            d.reject()
            self.assertFalse(d.isVisible())
        loaded = LayoutProject(self.project.workspace)
        self.assertEqual(loaded.pending_image_deletes, [self.asset.path])
        reopened = LayoutDialog(loaded, StudioSettings())
        self.addCleanup(reopened.close)
        self.assertFalse(loaded.path_for(self.asset).exists())
        self.assertFalse(LayoutProject(loaded.workspace).pending_image_deletes)

    def test_missing_import_can_be_removed_and_scanned_source_is_protected(self):
        self.project.path_for(self.asset).unlink()
        c_path = self.project.workspace / "assets/images/solid.c"
        c_path.parent.mkdir(parents=True)
        c_path.write_text("static const uint8_t pixels[] = {255,255};"
                          "const lv_image_dsc_t solid = {.header.cf=LV_COLOR_FORMAT_RGB565,"
                          ".header.w=1,.header.h=1,.data=pixels,};", encoding="ascii")
        d = self.open_dialog()
        self.select_asset(d, self.asset)
        self.assertFalse(d.add_asset.isEnabled())
        self.assertTrue(d.delete_asset.isEnabled())
        with self.answer(QMessageBox.DestructiveRole, []):
            d.delete_asset.click()
        self.assertFalse(d.asset_errors)
        self.select_asset(d, Asset("assets/images/solid.c", "solid"))
        self.assertTrue(d.add_asset.isEnabled())
        self.assertFalse(d.delete_asset.isEnabled())
        self.assertTrue(c_path.is_file())

    def test_cleanup_only_unlinks_private_copies_and_preserves_shared_file(self):
        source = self.project.workspace / "legacy.png"
        Image.new("RGB", (9, 9)).save(source)
        legacy = Asset(source.name)
        self.project.assets.append(legacy)
        self.project.delete_import(legacy)
        self.project.finish_image_deletes()
        self.assertTrue(source.exists())
        # A legacy layout can refer to the same file using a different relative path.
        self.project.pages[1].reference = Asset("./" + self.asset.path)
        self.project.delete_import(self.asset)
        self.project.finish_image_deletes()
        self.assertTrue(self.project.path_for(self.asset).exists())

    def test_unused_import_can_be_deleted_before_first_page(self):
        self.project.pages.clear()
        self.project.save()
        d = self.open_dialog()
        self.select_asset(d, self.other)
        messages = []
        with self.answer(QMessageBox.DestructiveRole, messages):
            d.delete_asset.click()
        self.assertIn("均未使用", messages[0])
        self.assertEqual(self.project.assets, [self.asset])
        self.assertTrue(self.source.exists())
        self.assertFalse(self.project.path_for(self.other).exists())
        self.assertEqual(LayoutProject(self.project.workspace).assets, [self.asset])

    def test_filtered_select_all_context_delete_and_mixed_sources(self):
        keep_source = self.root / "keep.png"
        Image.new("RGB", (4, 4)).save(keep_source)
        keep = self.project.store_raster(keep_source)
        self.project.assets.append(keep)
        source = self.project.workspace / "assets/images/icon_c.c"
        source.parent.mkdir(parents=True)
        source.write_text("static const uint8_t pixels[] = {0,0};"
                          "const lv_image_dsc_t icon_c = {.header.cf=LV_COLOR_FORMAT_RGB565,"
                          ".header.w=1,.header.h=1,.data=pixels,};", encoding="ascii")
        d = self.open_dialog()
        d.select_assets.click()
        self.assertEqual(len(d.assets.selectedItems()), 4)
        d.search.setText("icon")
        d.assets.setFocus()
        QTest.keyClick(d.assets, Qt.Key_A, Qt.ControlModifier)
        self.assertEqual(len(d.assets.selectedItems()), 3)
        self.assertIn("2", d.delete_asset.text())
        messages = []
        with self.answer(QMessageBox.RejectRole, messages):
            QTest.keyClick(d.assets, Qt.Key_Delete)
        self.assertEqual(len(messages), 1)
        self.assertIn("1 项工程素材将保留", messages[0])
        self.assertIn("移除 2 个图片图层", messages[0])
        self.assertEqual(len(d.assets.selectedItems()), 3)
        # Opening the menu on a member of a multi-selection retains the whole selection.
        pos = d.assets.visualItemRect(d.assets.selectedItems()[0]).center()
        def choose_delete():
            menu = QApplication.activePopupWidget()
            if isinstance(menu, QMenu):
                menu.setActiveAction(menu.actions()[0])
                QTest.keyClick(menu, Qt.Key_Return)
        with self.answer(QMessageBox.DestructiveRole, messages):
            QTimer.singleShot(0, choose_delete)
            d._asset_context_menu(pos)
        self.assertEqual(len(messages), 2)
        self.assertEqual(self.project.assets, [keep])
        self.assertEqual(LayoutProject(self.project.workspace).assets, [keep])
        self.assertEqual(len(self.project.pages[0].layers), 1)
        self.assertTrue(source.is_file())
        self.assertTrue(self.project.path_for(keep).is_file())
        for asset in (self.asset, self.other):
            self.assertFalse(self.project.path_for(asset).exists())

    def test_ctrl_and_shift_select_and_deselect_by_mouse(self):
        new = self.project.store_raster(self.source)
        self.project.assets.append(new)
        d = self.open_dialog()
        positions = [d.assets.visualItemRect(d.assets.item(i)).center() for i in range(3)]
        for i, modifier, expected in [(0, Qt.NoModifier, 1), (2, Qt.ControlModifier, 2),
                                      (2, Qt.ControlModifier, 1), (0, Qt.NoModifier, 1),
                                      (2, Qt.ShiftModifier, 3)]:
            QTest.mouseClick(d.assets.viewport(), Qt.LeftButton, modifier, positions[i])
            self.assertEqual(len(d.assets.selectedItems()), expected)
        self.assertFalse(d.add_asset.isEnabled())
        self.assertTrue(d.delete_asset.isEnabled())

    def test_batch_commit_and_locked_file_retry(self):
        batch = {self.asset, self.other}
        with patch.object(self.project, "save", side_effect=OSError("full")), self.assertRaises(OSError):
            self.project.delete_imports(batch)
        self.assertEqual(set(self.project.assets), batch)
        self.assertEqual(self.project.pages, LayoutProject(self.project.workspace).pages)
        self.project.delete_imports(batch)
        locked = self.project.path_for(self.asset)
        unlink = Path.unlink
        def remove(path, **kwargs):
            if path == locked:
                raise PermissionError("busy")
            unlink(path, **kwargs)
        with patch.object(Path, "unlink", remove), self.assertRaises(PermissionError):
            self.project.finish_image_deletes()
        self.assertFalse(self.project.path_for(self.other).is_file())
        loaded = LayoutProject(self.project.workspace)
        self.assertEqual(loaded.pending_image_deletes, [self.asset.path])
        loaded.finish_image_deletes()
        self.assertFalse(locked.exists())
