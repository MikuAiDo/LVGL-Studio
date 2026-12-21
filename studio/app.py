"""LVGL Studio application entry point."""
from __future__ import annotations

import argparse
import ctypes
import sys
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QSettings, QSignalBlocker, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLineEdit,
    QInputDialog, QLabel, QMenu, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from .icons import app_icon
from .design_pack import create_design_project, scan_design_pack
from .design_dialog import DesignDialog
from .layout_dialog import LayoutDialog
from .layout_project import LayoutProject, Page
from .project_copy import MissingResourcesError, copy_layout_project, create_layout_project
from .project_dialog import ProjectDialog
from .runtime import default_workspace
from .settings_model import load_settings
from .theme import apply_theme


@contextmanager
def busy_cursor():
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()


class LayoutWindow(LayoutDialog):
    workspace_requested = Signal(str, bool)
    project_requested = Signal(bool)
    design_requested = Signal()
    project_shortcuts = ("项目\nCtrl + N　新建项目　　Ctrl + O　打开项目\n"
                         "Ctrl + Shift + S　项目另存为　　Ctrl + Shift + N　从切片新建\n")

    def __init__(self, project: LayoutProject):
        super().__init__(project, load_settings(project.workspace))
        self.setWindowFlags(Qt.Window)
        self.setWindowTitle(f"{project.workspace.name} · 布局对齐 · LVGL Studio")
        self.pages.setMinimumContentsLength(6)
        self.pages.setMaximumWidth(178)
        self.page_bar.setStretch(self.page_bar.indexOf(self.pages), 1)
        self.project_button = QPushButton("项目")
        self.project_button.setAutoDefault(False)
        self.project_button.setProperty("primary", True)
        self.project_button.setToolTip("新建、打开、保存或切换项目")
        self.project_menu = QMenu(self.project_button)
        self.project_button.setMenu(self.project_menu)
        self.page_bar.insertWidget(0, self.project_button)
        save = self._button("保存项目", self.save_action.trigger)
        save.setToolTip(f"保存当前项目的所有页面（Ctrl+S）\n{project.workspace}")
        self.page_bar.insertWidget(1, save)
        self.page_bar.insertSpacing(2, 8)
        self._project_action("新建项目…", "Ctrl+N", lambda: self.project_requested.emit(False))
        self._project_action("从切片文件夹新建…", "Ctrl+Shift+N", lambda: self.design_requested.emit())
        self._project_action("打开项目…", "Ctrl+O", self._browse)
        self.recent_menu = self.project_menu.addMenu("最近项目")
        self.recent_menu.setToolTipsVisible(True)
        self.recent_menu.setEnabled(False)
        self.project_menu.addSeparator()
        self.project_menu.addAction(self.save_action)
        self._project_action("项目另存为…", "Ctrl+Shift+S", lambda: self.project_requested.emit(True))
        self.project_menu.addSeparator()
        self.project_menu.addAction("在文件夹中查看项目").triggered.connect(self._show_folder)

        title = self.fontMetrics().elidedText(project.workspace.name, Qt.ElideMiddle, 220)
        location = self._button("当前项目  ·  " + title.replace("&", "&&"), self._show_folder)
        location.setProperty("quiet", True)
        location.setToolTip(f"{project.workspace}\n点击打开项目文件夹")
        self.reference_actions.addWidget(location)
        self.save_status.setToolTip(str(project.file))
        if not self.save_status.text() and project.file.is_file():
            self.save_status.setText("布局已保存")

    def _project_action(self, title, shortcut, callback):
        action = self.project_menu.addAction(title)
        action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(callback)
        self.addAction(action)

    def set_recent_projects(self, paths: list[Path]):
        self.recent_menu.clear()
        for path in paths:
            if path == self.project.workspace:
                continue
            text = self.fontMetrics().elidedText(f"{path.name}    {path.parent}", Qt.ElideMiddle, 480)
            action = self.recent_menu.addAction(text.replace("&", "&&"))
            action.setToolTip(str(path))
            action.triggered.connect(lambda checked=False, p=path: self.workspace_requested.emit(str(p), True))
        self.recent_menu.setEnabled(not self.recent_menu.isEmpty())

    def _empty_canvas(self):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.addStretch()
        title = self._heading("开始布局")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        for label, callback in (("新建项目…", lambda: self.project_requested.emit(False)),
                                ("从切片文件夹新建…", lambda: self.design_requested.emit()),
                                ("打开项目…", self._browse), ("在当前项目新建页面", self._new_page)):
            button = self._button(label, callback)
            button.setFixedWidth(174)
            button.setProperty("primary", label.startswith("新建"))
            layout.addWidget(button, alignment=Qt.AlignHCenter)
        layout.addStretch()
        return panel

    def _save_now(self):
        if not self.project.file.is_file():
            self.project.dirty = True
        if self.flush():
            self._notify("项目已保存")

    def _show_folder(self):
        path = self.project.workspace
        if not path.is_dir():
            self._save_now()
            if not path.is_dir():
                return
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.warning(self, "无法打开文件夹", str(path))

    def _save_before_open(self):
        if self.flush():
            return True
        QMessageBox.warning(self, "当前项目未保存",
                            "已保留当前编辑。请重试保存，或使用「项目另存为」保存到其他位置。")
        return False

    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, "打开项目 · 选择项目文件夹",
                                                   str(self.project.workspace.parent))
        if folder:
            self.workspace_requested.emit(folder, False)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            event.accept()
        else:
            super().keyPressEvent(event)

    def _request_page(self) -> Page | None:
        dialog = QDialog(self)
        dialog.setWindowTitle("新建页面")
        form = QFormLayout(dialog)
        name = QLineEdit(f"页面 {len(self.project.pages) + 1}")
        name.selectAll()
        form.addRow("页面名称", name)
        width, height = self._spin(1, 4096), self._spin(1, 4096)
        use_default_screen = self.page is None and not (self.project.workspace / ".lvgl-studio" / "settings.json").is_file()
        width.setValue(self.page.width if self.page else 240 if use_default_screen else self.settings.display.width)
        height.setValue(self.page.height if self.page else 240 if use_default_screen else self.settings.display.height)
        form.addRow("画布宽度 (px)", width)
        form.addRow("画布高度 (px)", height)
        shape = QComboBox()
        for label, value in (("矩形", "square"), ("圆角矩形", "rounded"), ("圆形", "circle")):
            shape.addItem(label, value)
        shape.setCurrentIndex(shape.findData(self.page.shape if self.page else self.settings.preview.frame_shape))
        form.addRow("屏形", shape)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        create = buttons.button(QDialogButtonBox.Ok)
        create.setText("创建")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        name.textChanged.connect(lambda text: create.setEnabled(bool(text.strip())))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        result = None
        if dialog.exec() == QDialog.Accepted:
            result = Page(name.text().strip(), width.value(), height.value(), shape.currentData())
        dialog.deleteLater()
        return result


class ProjectSession:
    """Replace the editor only after the next layout has been successfully loaded."""

    def __init__(self, preferences: QSettings | None):
        self.preferences = preferences
        self.window: LayoutWindow | None = None
        values = preferences.value("layout/recentProjects", []) if preferences is not None else []
        if not isinstance(values, list):
            values = [values] if isinstance(values, str) else []
        self.recent = [Path(p) for p in values if p and isinstance(p, str) and Path(p).is_absolute()]

    def _activate(self, project: LayoutProject, *, duplicate=False):
        if project.load_error:
            raise ValueError(project.load_error)
        old = self.window
        window = LayoutWindow(project)
        if self.preferences is not None:
            window.snap_menu.use_preferences(self.preferences)
            for tool, key, attr in ((window.snap, "layout/snap", "snap_enabled"),
                                    (window.guides, "layout/guides", "show_guides")):
                checked = self.preferences.value(key, tool.isChecked(), type=bool)
                with QSignalBlocker(tool):
                    tool.setChecked(checked)
                setattr(window.canvas, attr, checked)
                tool.toggled.connect(lambda value, name=key: self.preferences.setValue(name, value))
        window.workspace_requested.connect(self.open_workspace)
        window.project_requested.connect(self.request_project)
        window.design_requested.connect(self.request_design)
        if old:
            window.setGeometry(old.normalGeometry() if old.isMaximized() else old.geometry())
            if duplicate:
                window.scroll.set_canvas_zoom(old.zoom.currentData())
                window._canvas_select(old._index())
        paths = [project.workspace] if project.file.is_file() else []
        if old and old.project.file.is_file():
            paths.append(old.project.workspace)
        self.recent = list(dict.fromkeys(paths + self.recent))[:9]
        window.set_recent_projects(self.recent)
        self.window = window
        if old and old.isMaximized():
            window.showMaximized()
        else:
            window.show()
        if old:
            # The old document has been flushed or copied. A second close/flush
            # would write pending Save As edits back into the original.
            old.save_timer.stop()
            old.hide()
            old.deleteLater()
        if self.preferences is not None:
            self.preferences.setValue("layout/workspace", str(project.workspace))
            self.preferences.setValue("layout/recentProjects", [str(p) for p in self.recent])

    def open_workspace(self, folder, recent=False) -> bool:
        try:
            root = Path(folder).resolve()
            if root.name.lower() == "layout" and root.parent.name.lower() == ".lvgl-studio":
                root = root.parent.parent
            elif root.name.lower() == ".lvgl-studio":
                root = root.parent
            if ".lvgl-studio" in (p.lower() for p in root.parts):
                raise ValueError("请选择包含 .lvgl-studio 的项目根文件夹。")
            if self.window and root == self.window.project.workspace:
                self.window._notify("当前已打开此项目")
                return True
            if (self.window or recent or root.exists()) and not root.is_dir():
                raise ValueError(f"找不到项目文件夹，请重新选择项目位置。\n{root}")
            project = LayoutProject(root)
            if not project.file.is_file():
                if recent or root in self.recent:
                    raise ValueError(f"找不到已保存的布局。请检查项目是否已移动。\n{project.file}")
                if self.window and QMessageBox.question(
                        self.window, "未找到已有布局",
                        f"该文件夹中没有布局记录。要将它作为空白项目打开吗？\n{root}",
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                    return False
            if project.load_error:
                raise ValueError(project.load_error)
            if self.window and not self.window._save_before_open():
                return False
            with busy_cursor():
                self._activate(project)
            return True
        except (OSError, ValueError, TypeError, RuntimeError, OverflowError) as exc:
            QMessageBox.warning(self.window, "无法打开项目", str(exc))
            return False

    def request_design(self) -> bool:
        old = self.window
        folder = QFileDialog.getExistingDirectory(
            old, "选择含「底片」和「切片」的产品目录或其上级目录", str(old.project.workspace.parent))
        if not folder:
            return False
        dialog = None
        try:
            root = Path(folder)
            if not (root / "底片").is_dir() and not (root.parent / "底片").is_dir():
                products = sorted(p.name for p in root.iterdir() if (p / "底片").is_dir())
                if len(products) > 1:
                    product, ok = QInputDialog.getItem(old, "选择产品", "每个产品使用独立的项目和素材库",
                                                       products, 0, False)
                    if not ok:
                        return False
                    root /= product
                elif products:
                    root /= products[0]
            with busy_cursor():
                pack = scan_design_pack(root)
            if not pack.references:
                details = "\n".join(pack.errors[:6])
                raise ValueError(f"「底片」中没有可读取的 PNG 或 JPG 文件。\n{details}")
            dialog = DesignDialog(pack, old.project.workspace, old)
            if dialog.exec() != QDialog.Accepted or not old._save_before_open():
                return False
            with busy_cursor():
                project = create_design_project(pack, dialog.destination, dialog.first_page(),
                                                references=dialog.references)
                self._activate(project)
            self.window._notify(f"已创建 {len(project.pages)} 个页面，导入 {len(project.assets)} 张切片")
            return True
        except (OSError, ValueError, TypeError, RuntimeError, OverflowError) as exc:
            QMessageBox.warning(old, "无法从切片新建项目", str(exc))
            return False
        finally:
            if dialog is not None:
                dialog.deleteLater()

    def request_project(self, save_as: bool) -> bool:
        old = self.window
        if save_as:
            # A modal folder picker runs a nested event loop. Freeze the snapshot
            # first, including an unconfirmed coordinate in the focused editor.
            old.commit_edits()
        dialog = None
        try:
            dialog = ProjectDialog(old.project.workspace, save_as=save_as, parent=old)
            if dialog.exec() != QDialog.Accepted:
                return False
            if not save_as and not old._save_before_open():
                return False
            if save_as:
                try:
                    with busy_cursor():
                        project = copy_layout_project(old.project, dialog.destination)
                except MissingResourcesError as exc:
                    if QMessageBox.question(
                            old, "部分素材缺失",
                            f"{exc}\n\n仍要另存为吗？副本会保留图层位置，缺失的图片和底片需重新关联或导入。",
                            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                        return False
                    with busy_cursor():
                        project = copy_layout_project(old.project, dialog.destination, allow_missing=True)
            else:
                project = create_layout_project(dialog.destination, dialog.first_page())
            with busy_cursor():
                self._activate(project, duplicate=save_as)
            self.window._notify("已保存并切换到副本" if save_as else "项目已创建")
            return True
        except (OSError, ValueError, TypeError, RuntimeError, OverflowError) as exc:
            QMessageBox.warning(old, "项目另存失败" if save_as else "无法新建项目", str(exc))
            return False
        finally:
            if dialog is not None:
                dialog.deleteLater()
            if save_as and self.window is old and old.project.dirty and old.retry.isHidden():
                old.save_timer.start()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="LVGL Studio 布局对齐工具")
    parser.add_argument("--workspace", default="", help="workspace/code folder")
    parser.add_argument("--screenshot", default="", help="save a screenshot of the Studio window")
    parser.add_argument("--exit-after", type=int, default=0,
                        help="exit after N milliseconds")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LVGLStudio.Desktop")
    app = QApplication(sys.argv if argv is None else [sys.argv[0], *argv])
    app.setApplicationName("LVGL Studio")
    app.setOrganizationName("LVGL Studio")
    app.setWindowIcon(app_icon())
    apply_theme(app)

    preferences = QSettings()
    last = preferences.value("layout/workspace", "", type=str)
    workspace = (Path(args.workspace) if args.workspace else
                 Path(last) if last and Path(last).is_dir() else default_workspace())
    session = ProjectSession(None if args.exit_after or args.screenshot else preferences)
    while not session.open_workspace(workspace):
        workspace = QFileDialog.getExistingDirectory(None, "打开其他项目文件夹")
        if not workspace:
            return 1

    screenshot = Path(args.screenshot).resolve() if args.screenshot else None
    if screenshot is not None:
        screenshot.parent.mkdir(parents=True, exist_ok=True)

    if screenshot is not None:
        timeout = args.exit_after or 500

        def capture() -> None:
            pixmap = session.window.grab()
            if pixmap.isNull() or not pixmap.save(str(screenshot), "PNG"):
                print(f"failed to save screenshot: {screenshot}", file=sys.stderr)
            else:
                print(f"screenshot saved: {screenshot}")
            session.window.close()
            app.quit()

        QTimer.singleShot(timeout, capture)
    elif args.exit_after:
        QTimer.singleShot(args.exit_after, lambda: session.window.close())

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
