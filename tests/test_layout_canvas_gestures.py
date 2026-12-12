import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QUrl, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from studio.layout_dialog import LayoutDialog
from studio.layout_project import Layer, LayoutProject, Page
from studio.settings_model import StudioSettings


class CanvasGestureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        project = LayoutProject(self.workspace)
        self.page = Page("主界面", 240, 240, "square", layers=[
            Layer(kind="chart", x=12, y=14), Layer(kind="chart", x=37, y=39)])
        project.pages.append(self.page)
        self.dialog = LayoutDialog(project, StudioSettings())
        self.addCleanup(self.dialog.close)
        self.dialog.show()
        self.dialog.activateWindow()
        self.dialog._canvas_select(0)
        self.canvas = self.dialog.canvas
        self.canvas.setFocus()
        self.app.processEvents()

    def key(self, kind, key, repeat=False, modifiers=Qt.NoModifier):
        event = QKeyEvent(kind, key, modifiers, "", repeat, 1)
        QApplication.sendEvent(self.canvas, event)

    def test_held_arrow_is_one_undo_and_separate_presses_are_independent(self):
        self.key(QEvent.KeyPress, Qt.Key_Right)
        for _ in range(8):
            self.key(QEvent.KeyRelease, Qt.Key_Right, repeat=True)
            self.key(QEvent.KeyPress, Qt.Key_Right, repeat=True)
        self.key(QEvent.KeyRelease, Qt.Key_Right)
        self.assertEqual(self.page.layers[0].x, 21)
        self.assertEqual(len(self.dialog.undo_history[self.page.id]), 1)
        self.dialog.undo.click()
        self.assertEqual(self.page.layers[0].x, 12)
        QTest.keyClick(self.canvas, Qt.Key_Right)
        QTest.keyClick(self.canvas, Qt.Key_Right, Qt.ShiftModifier)
        self.assertEqual(self.page.layers[0].x, 23)
        self.assertEqual(len(self.dialog.undo_history[self.page.id]), 2)
        self.dialog.undo.click()
        self.assertEqual(self.page.layers[0].x, 13)

    def test_selection_and_focus_end_key_gesture(self):
        self.key(QEvent.KeyPress, Qt.Key_Right)
        self.dialog._canvas_select(1)
        self.key(QEvent.KeyPress, Qt.Key_Right, repeat=True)
        self.assertEqual(len(self.dialog.undo_history[self.page.id]), 2)
        self.dialog.search.setFocus()
        self.app.processEvents()
        self.canvas.setFocus()
        self.key(QEvent.KeyPress, Qt.Key_Right, repeat=True)
        self.assertEqual(len(self.dialog.undo_history[self.page.id]), 3)

    def test_external_image_files_to_canvas_and_library(self):
        mime = QMimeData()
        files = [self.workspace / "one.PNG", self.workspace / "bad.txt",
                 self.workspace / "two.jpg"]
        Image.new("RGB", (8, 9), "red").save(files[0])
        files[1].write_text("not an image", encoding="utf-8")
        Image.new("RGB", (10, 12), "blue").save(files[2])
        mime.setUrls([QUrl.fromLocalFile(str(path)) for path in files])
        canvas_received = []
        library_received = []
        self.canvas.files_dropped.connect(lambda paths, x, y: canvas_received.append((paths, x, y)))
        self.dialog.assets.files_dropped.connect(library_received.append)
        origin, scale = self.canvas._transform()
        pos = origin + QPointF(20.5, 30.5) * scale
        enter = QDragEnterEvent(pos.toPoint(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        QApplication.sendEvent(self.canvas, enter)
        self.assertTrue(enter.isAccepted())
        drop = QDropEvent(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        with patch.object(QMessageBox, "warning") as warning:
            QApplication.sendEvent(self.canvas, drop)
            self.assertIn("bad.txt", warning.call_args.args[2])
        self.assertTrue(drop.isAccepted())
        received_paths, x, y = canvas_received[0]
        self.assertEqual([Path(path) for path in received_paths], files)
        self.assertEqual((x, y), (20, 30))
        self.assertEqual([(layer.x, layer.y) for layer in self.page.layers[-2:]], [(20, 30), (28, 38)])
        self.assertEqual(len(self.dialog.project.assets), 2)
        assets = self.dialog.assets
        assets.setAcceptDrops(True)
        assets.viewport().setAcceptDrops(True)
        enter = QDragEnterEvent(QPoint(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        QApplication.sendEvent(assets.viewport(), enter)
        self.assertTrue(enter.isAccepted())
        drop = QDropEvent(QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        with patch.object(QMessageBox, "warning") as warning:
            QApplication.sendEvent(assets.viewport(), drop)
            self.assertIn("bad.txt", warning.call_args.args[2])
        self.assertTrue(drop.isAccepted())
        self.assertEqual([Path(path) for path in library_received[0]], files)
        self.assertEqual(len(self.dialog.project.assets), 4)
        self.assertTrue(self.dialog.flush())
        restored = LayoutProject(self.workspace)
        self.assertFalse(restored.load_error)
        self.assertEqual(len(restored.assets), 4)
        self.assertEqual(restored.pages[0].layers[-2:], self.page.layers[-2:])
        for asset in restored.assets:
            self.assertTrue(restored.path_for(asset).is_file())
        self.assertTrue(all(path.is_file() for path in files))
