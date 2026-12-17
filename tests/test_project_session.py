import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox, QPushButton

from studio.app import ProjectSession
from studio.layout_project import Layer, LayoutProject, Page
from studio.project_copy import create_layout_project
from studio.project_dialog import ProjectDialog, project_destination


class ProjectSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.settings = QSettings(str(self.root / "settings.ini"), QSettings.IniFormat)
        self.session = ProjectSession(self.settings)
        self.addCleanup(self.close_editor)
        self.folder = self.root / "项目一"
        self.other = self.root / "茶桌 & 旋钮"
        self.project = LayoutProject(self.folder)
        icon = self.root / "旋钮.png"
        Image.new("RGB", (15, 10), "blue").save(icon)
        source = self.project.store_raster(icon)
        reference = self.project.store_raster(icon, (240, 240))
        self.project.assets.append(source)
        self.project.pages = [
            Page("首页", 800, 480, "square"),
            Page("设置", 240, 240, "circle", reference=reference,
                 layers=[Layer(source, x=7, y=-22, scale=137, align="CENTER")])]
        self.project.active_page = self.project.pages[1].id
        self.project.save()
        self.assertTrue(self.session.open_workspace(self.folder))
        self.focus()

    def close_editor(self):
        self.session.window.close()
        self.app.processEvents()

    def focus(self):
        window = self.session.window
        window.activateWindow()
        self.app.processEvents()
        return window

    def type_x(self, number):
        window = self.session.window
        window._canvas_select(0)
        window.x.setFocus()
        window.x.lineEdit().selectAll()
        QTest.keyClicks(window.x.lineEdit(), str(number))

    def fill_dialog(self):
        dialog = self.app.activeModalWidget()
        if isinstance(dialog, ProjectDialog):
            dialog.name.setText(self.other.name)
            if not dialog.save_as:
                dialog.width_px.setValue(320)
                dialog.shape.setCurrentIndex(dialog.shape.findData("rounded"))
            dialog.confirm.click()

    def test_new_shortcut_then_reopen_previous_from_recent_and_restart(self):
        old = self.session.window
        self.type_x(42)
        QTimer.singleShot(0, self.fill_dialog)
        QTest.keyClick(old.x, Qt.Key_N, Qt.ControlModifier)
        new = self.focus()
        self.assertEqual(new.project.workspace, self.other)
        self.assertTrue(new.project.file.is_file())
        self.assertEqual((new.page.width, new.page.height, new.page.shape), (320, 240, "rounded"))
        self.assertFalse(new.images or new.canvas.fonts.files or new.page.layers or new.undo_history)
        self.assertIsNone(new.page.reference)
        self.assertEqual(LayoutProject(self.folder).pages[1].layers[0].x, 42)
        new._new_widget("arc")
        new.recent_menu.actions()[0].trigger()
        back = self.focus()
        self.assertEqual(back.project.workspace, self.folder)
        self.assertEqual(back.page.name, "设置")
        self.assertEqual((back.page.layers[0].x, back.page.layers[0].y), (42, -22))
        self.assertFalse(back.reference.isNull())
        self.assertIn(back.page.layers[0].asset, back.images)
        self.assertEqual(LayoutProject(self.other).pages[0].layers[0].kind, "arc")
        back.close()
        self.settings.sync()
        self.session = ProjectSession(QSettings(self.settings.fileName(), QSettings.IniFormat))
        self.assertTrue(self.session.open_workspace(self.settings.value("layout/workspace")))
        self.assertEqual(self.session.recent, [self.folder, self.other])
        self.assertEqual(len(self.session.window.recent_menu.actions()), 1)
        self.session.window.recent_menu.actions()[0].trigger()
        self.assertEqual(self.focus().project.workspace, self.other)

    def test_save_as_shortcut_keeps_original_and_selected_layer(self):
        window = self.session.window
        window.scroll.set_canvas_zoom(2)
        before = self.project.file.read_bytes()
        self.type_x(-39)
        QTimer.singleShot(0, self.fill_dialog)
        QTest.keyClick(window.x, Qt.Key_S, Qt.ControlModifier | Qt.ShiftModifier)
        copy = self.focus()
        self.assertEqual(copy.project.workspace, self.other)
        self.assertEqual((copy._index(), copy.x.value(), copy.canvas.zoom), (0, -39, 2))
        self.assertEqual(self.project.file.read_bytes(), before)
        self.assertEqual(LayoutProject(self.other).pages[1].layers[0].x, -39)
        copy.x.setValue(101)
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.project.directory)):
            QTest.keyClick(copy.x, Qt.Key_O, Qt.ControlModifier)
        self.assertEqual(self.focus().page.layers[0].x, 7)
        self.assertEqual(LayoutProject(self.other).pages[1].layers[0].x, 101)

    def test_save_failure_blocks_switch_and_can_be_rescued_by_save_as(self):
        current = self.session.window
        self.type_x(123)
        alternate = create_layout_project(self.root / "已有项目", Page("首页", 240, 240, "circle"))
        with patch.object(current.project, "save", side_effect=PermissionError("只读")), \
                patch.object(QMessageBox, "warning") as warning:
            self.assertFalse(self.session.open_workspace(alternate.workspace))
            self.assertIs(self.session.window, current)
            self.assertTrue(current.retry.isVisible())
            QTimer.singleShot(0, self.fill_dialog)
            self.assertTrue(self.session.request_project(True))
            warning.assert_called_once()
        self.assertEqual(LayoutProject(self.folder).pages[1].layers[0].x, 7)
        self.assertEqual(LayoutProject(self.other).pages[1].layers[0].x, 123)

    def test_failed_and_cancelled_save_as_keep_current_edits_and_resume_timer(self):
        current = self.session.window
        self.type_x(71)
        def cancel(dialog):
            self.assertFalse(current.save_timer.isActive())
            return QDialog.Rejected
        with patch.object(ProjectDialog, "exec", cancel):
            self.assertFalse(self.session.request_project(True))
        self.assertTrue(current.save_timer.isActive())
        with patch("studio.app.copy_layout_project", side_effect=OSError("磁盘空间不足")), \
                patch.object(QMessageBox, "warning") as warning:
            QTimer.singleShot(0, self.fill_dialog)
            self.assertFalse(self.session.request_project(True))
            warning.assert_called_once()
        self.assertTrue(current.save_timer.isActive())
        self.assertIs(self.session.window, current)
        self.assertTrue(current.flush())
        self.assertEqual(LayoutProject(self.folder).pages[1].layers[0].x, 71)
        self.assertFalse(self.other.exists())
        self.assertEqual(self.session.recent, [self.folder])

    def test_external_edit_blocks_overwrite_and_preserves_both_versions(self):
        editor = self.session.window
        elsewhere = LayoutProject(self.folder)
        elsewhere.pages[1].layers[0].x = 88
        elsewhere.save()
        self.type_x(19)
        self.assertFalse(editor.flush())
        self.assertIn("另存为", editor.save_status.text())
        self.assertTrue(editor.project.dirty)
        QTimer.singleShot(0, self.fill_dialog)
        self.assertTrue(self.session.request_project(True))
        self.assertEqual(LayoutProject(self.folder).pages[1].layers[0].x, 88)
        self.assertEqual(LayoutProject(self.other).pages[1].layers[0].x, 19)

    def test_racing_creation_and_stale_deletion_cannot_overwrite_a_saved_layout(self):
        empty = LayoutProject(self.other)
        created = create_layout_project(self.other, Page("已有页面", 240, 240, "circle"))
        with self.assertRaises(OSError):
            empty.save()
        self.assertEqual(LayoutProject(self.other).pages, created.pages)
        stale = LayoutProject(self.folder)
        asset = stale.assets[0]
        stale.pending_image_deletes.append(asset.path)
        stale.assets.clear()
        stale.pages.clear()
        self.project.pages[0].name = "其他窗口已修改"
        self.project.save()
        with self.assertRaises(OSError):
            stale.finish_image_deletes()
        self.assertTrue(self.project.path_for(asset).is_file())

    def test_missing_asset_requires_confirmation_before_copy(self):
        asset = self.project.assets[0]
        self.project.path_for(asset).unlink()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            QTimer.singleShot(0, self.fill_dialog)
            self.assertFalse(self.session.request_project(True))
            self.assertFalse(self.other.exists())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            QTimer.singleShot(0, self.fill_dialog)
            self.assertTrue(self.session.request_project(True))
        self.assertEqual(LayoutProject(self.other).pages, self.project.pages)
        self.assertTrue(self.session.window.asset_errors)
        self.assertFalse(self.session.window.reference.isNull())

    def test_open_bad_or_missing_project_never_replaces_current_layout(self):
        old = self.session.window
        bad = LayoutProject(self.other)
        bad.directory.mkdir(parents=True)
        with patch.object(QMessageBox, "warning") as warning:
            self.assertFalse(self.session.open_workspace(self.root / "丢失", True))
            self.assertFalse(self.session.open_workspace(self.other, True))
            bad.file.write_text("broken", encoding="utf-8")
            self.assertFalse(self.session.open_workspace(self.other))
            self.assertEqual(warning.call_count, 3)
        self.assertIs(self.session.window, old)
        self.assertEqual(Path(self.settings.value("layout/workspace")), self.folder)
        self.assertFalse((self.root / "丢失").exists())
        self.assertEqual(bad.file.read_text(encoding="utf-8"), "broken")

    def test_empty_workspace_and_explicit_save_create_a_reopenable_project(self):
        self.other.mkdir()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.assertFalse(self.session.open_workspace(self.other))
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.assertTrue(self.session.open_workspace(self.other))
        window = self.focus()
        self.assertTrue(window.empty_panel.isVisible())
        self.assertFalse(window.project.file.exists())
        next(b for b in window.findChildren(QPushButton) if b.text() == "保存项目").click()
        self.assertTrue(window.project.file.is_file())
        self.assertFalse(LayoutProject(self.other).load_error)

    def test_invalid_duplicate_and_nested_names_are_rejected(self):
        for name in ("", ".", "..", "CON", "nul.txt", "tail.", "a/b", r"b\c", "a:",
                     ".LVGL-studio", self.folder.name):
            with self.subTest(name=name), self.assertRaises(ValueError):
                project_destination(str(self.root), name, self.folder)
        with self.assertRaises(ValueError):
            project_destination(str(self.folder / "ui"), "新项目", self.other)
        dialog = ProjectDialog(self.folder, save_as=False)
        self.addCleanup(dialog.close)
        self.assertEqual((dialog.first_page().width, dialog.first_page().height, dialog.first_page().shape),
                         (240, 240, "circle"))
        dialog.name.setText(self.folder.name)
        self.assertFalse(dialog.confirm.isEnabled())
        dialog.name.setText(self.other.name)
        self.assertTrue(dialog.confirm.isEnabled())
        self.assertEqual(dialog.destination, self.other)
