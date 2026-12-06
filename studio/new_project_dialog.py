"""Create a new independent knob workspace from the standard template."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)


class NewProjectDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, default_location: Path | None = None):
        super().__init__(parent)
        self.setWindowTitle("New Project")
        self.setMinimumWidth(520)
        self._project_path: Path | None = None

        layout = QVBoxLayout(self)
        title = QLabel("New Knob Project")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        info = QLabel("标准模板：240×240，黑色背景，ui_main_menu.c，旋钮事件队列")
        info.setWordWrap(True)
        info.setObjectName("DialogHint")
        layout.addWidget(info)

        form = QFormLayout()
        self.name_edit = QLineEdit("knob_project")
        self.name_edit.setPlaceholderText("project name")
        form.addRow("项目名称", self.name_edit)

        location_row = QHBoxLayout()
        self.location_edit = QLineEdit(str(default_location or Path.cwd()))
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        location_row.addWidget(self.location_edit, 1)
        location_row.addWidget(browse)
        location_wrap = QWidget()
        location_wrap.setLayout(location_row)
        form.addRow("父目录", location_wrap)
        layout.addLayout(form)

        path_hint = QLabel("将创建独立目录，不会复制 Studio 引擎或第三方库。")
        path_hint.setObjectName("DialogHint")
        path_hint.setWordWrap(True)
        layout.addWidget(path_hint)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("创建")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择父目录",
                                                  self.location_edit.text())
        if folder:
            self.location_edit.setText(folder)

    def project_path(self) -> Path:
        if self._project_path is not None:
            return self._project_path
        return Path(self.location_edit.text().strip()) / self.name_edit.text().strip()

    def accept(self) -> None:
        name = self.name_edit.text().strip()
        location = self.location_edit.text().strip()
        if not name or name in (".", "..") or any(c in name for c in '<>:"/\\|?*'):
            QMessageBox.warning(self, "项目名称无效",
                                "项目名称不能为空，且不能包含路径分隔符或 Windows 保留字符。")
            return
        if not location:
            QMessageBox.warning(self, "父目录无效", "请选择项目父目录。")
            return
        parent = Path(location)
        if not parent.is_dir():
            QMessageBox.warning(self, "父目录不存在", f"父目录不存在：\n{parent}")
            return
        target = parent / name
        if target.exists() and (not target.is_dir() or any(target.iterdir())):
            QMessageBox.warning(self, "目录非空",
                                f"目标目录已存在且非空：\n{target}\n请换一个名称或目录。")
            return
        self._project_path = target
        super().accept()
