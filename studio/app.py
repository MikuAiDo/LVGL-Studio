"""LVGL Studio application entry point."""
from __future__ import annotations

import argparse
import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLineEdit,
    QMessageBox,
)

from .icons import app_icon
from .layout_dialog import LayoutDialog
from .layout_project import LayoutProject, Page
from .runtime import default_workspace
from .settings_model import load_settings
from .theme import apply_theme


class LayoutWindow(LayoutDialog):
    workspace_requested = Signal(str)

    def __init__(self, project: LayoutProject):
        super().__init__(project, load_settings(project.workspace))
        self.setWindowFlags(Qt.Window)
        self.setWindowTitle(f"{project.workspace.name} · 布局对齐 · LVGL Studio")
        open_project = self._button("打开工程…", self._browse)
        open_project.setToolTip(str(project.workspace))
        self.page_bar.insertWidget(0, open_project)

    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, "打开布局工程文件夹", str(self.project.workspace))
        if folder and Path(folder).resolve() != self.project.workspace:
            self.workspace_requested.emit(folder)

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
    window = None

    def open_workspace(folder):
        nonlocal window
        if window and not window.flush():
            return False
        project = LayoutProject(Path(folder))
        if project.load_error or project.workspace.is_file():
            QMessageBox.warning(window, "无法打开布局工程", project.load_error or f"请选择工程文件夹。\n{folder}")
            return False
        old_window = window
        window = LayoutWindow(project)
        window.workspace_requested.connect(open_workspace)
        if old_window:
            window.setGeometry(old_window.geometry())
        window.show()
        if old_window:
            old_window.close()
            old_window.deleteLater()
        if not args.exit_after and not args.screenshot:
            preferences.setValue("layout/workspace", str(project.workspace))
        return True

    while not open_workspace(workspace):
        workspace = QFileDialog.getExistingDirectory(None, "打开其他布局工程")
        if not workspace:
            return 1

    screenshot = Path(args.screenshot).resolve() if args.screenshot else None
    if screenshot is not None:
        screenshot.parent.mkdir(parents=True, exist_ok=True)

    if screenshot is not None:
        timeout = args.exit_after or 500

        def capture() -> None:
            pixmap = window.grab()
            if pixmap.isNull() or not pixmap.save(str(screenshot), "PNG"):
                print(f"failed to save screenshot: {screenshot}", file=sys.stderr)
            else:
                print(f"screenshot saved: {screenshot}")
            window.close()
            app.quit()

        QTimer.singleShot(timeout, capture)
    elif args.exit_after:
        QTimer.singleShot(args.exit_after, lambda: window.close())

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
