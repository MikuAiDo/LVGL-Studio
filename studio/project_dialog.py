"""Choose an independent folder for a new layout or a copy of the current one."""
from __future__ import annotations

import os
from pathlib import Path, PureWindowsPath

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout,
)

from .layout_project import Page


def project_destination(location: str, name: str, current: Path) -> Path:
    name = name.strip()
    if not name:
        raise ValueError("请填写项目名称。")
    if (name.endswith(".") or PureWindowsPath(name).is_reserved()
            or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name)):
        raise ValueError("请使用有效的 Windows 文件夹名称。")
    parent = Path(location.strip()).expanduser()
    if not parent.is_absolute():
        raise ValueError("请选择项目的保存位置。")
    parent = parent.resolve()
    if parent.exists() and not parent.is_dir():
        raise ValueError("保存位置需要是文件夹。")
    target = parent / name
    if any(part.casefold() == ".lvgl-studio" for part in target.parts):
        raise ValueError("请将项目保存在 .lvgl-studio 数据目录之外。")
    if os.path.lexists(target):
        raise ValueError("同名文件或文件夹已存在，请换个名称或保存位置。")
    if target.is_relative_to(current) or any(
        (p / ".lvgl-studio" / "layout" / "pages.json").is_file()
        for p in (parent, *parent.parents)
    ):
        raise ValueError("请保存到现有项目之外，避免两个项目共用素材。")
    return target


class ProjectDialog(QDialog):
    def __init__(self, current: Path, *, save_as: bool, parent=None):
        super().__init__(parent)
        self.current = current
        self.save_as = save_as
        self.setWindowTitle("项目另存为" if save_as else "新建项目")
        self.setMinimumWidth(470)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        title = QLabel("保存独立副本" if save_as else "新建布局项目")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        hint = QLabel("复制全部页面、底片、图片和字体。保存后将编辑副本，原项目保留。"
                      if save_as else "当前项目会先保存。新项目使用独立的页面和素材库。")
        hint.setObjectName("DialogHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        form = QFormLayout()
        form.setSpacing(10)
        base = f"{current.name} - 副本" if save_as else "未命名项目"
        name = base
        number = 2
        while (current.parent / name).exists():
            name = f"{base} {number}"
            number += 1
        self.name = QLineEdit(name)
        self.name.selectAll()
        form.addRow("项目名称", self.name)
        row = QHBoxLayout()
        self.location = QLineEdit(str(current.parent))
        self.location.setCursorPosition(0)
        row.addWidget(self.location, 1)
        browse = QPushButton("浏览…")
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        form.addRow("保存位置", row)
        if not save_as:
            row = QHBoxLayout()
            self.width_px, self.height_px = QSpinBox(), QSpinBox()
            for field in (self.width_px, self.height_px):
                field.setRange(1, 4096)
                field.setValue(240)
                field.setSuffix(" px")
            self.width_px.setAccessibleName("画布宽度")
            self.height_px.setAccessibleName("画布高度")
            self.shape = QComboBox()
            for label, value in (("圆形", "circle"), ("矩形", "square"), ("圆角矩形", "rounded")):
                self.shape.addItem(label, value)
            row.addWidget(self.width_px, 1)
            row.addWidget(QLabel("×"))
            row.addWidget(self.height_px, 1)
            row.addWidget(self.shape, 1)
            form.addRow("首页画布", row)
        layout.addLayout(form)
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.PlainText)
        self.preview.setObjectName("DialogHint")
        self.preview.setWordWrap(True)
        layout.addWidget(self.preview)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.confirm = buttons.button(QDialogButtonBox.Ok)
        self.confirm.setText("保存并打开副本" if save_as else "创建项目")
        self.confirm.setProperty("primary", True)
        self.confirm.setDefault(True)
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.name.textChanged.connect(self._validate)
        self.location.textChanged.connect(self._validate)
        self._validate()

    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, "选择项目的保存位置", self.location.text())
        if folder:
            self.location.setText(str(Path(folder)))

    def _validate(self):
        try:
            self.destination = project_destination(self.location.text(), self.name.text(), self.current)
        except (ValueError, OSError, RuntimeError) as exc:
            self.confirm.setEnabled(False)
            self.preview.setToolTip("")
            self.preview.setText(str(exc))
            self.preview.setStyleSheet("color: #ab4128")
            return False
        self.confirm.setEnabled(True)
        self.preview.setStyleSheet("")
        path = str(self.destination)
        self.preview.setToolTip(path)
        self.preview.setText("项目文件夹  " + self.preview.fontMetrics().elidedText(path, Qt.ElideMiddle, 354))
        return True

    def accept(self):
        if self._validate():
            super().accept()

    def first_page(self) -> Page:
        return Page("页面 1", self.width_px.value(), self.height_px.value(), self.shape.currentData())
