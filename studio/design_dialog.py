"""Choose design screens and a new, independent project destination."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, QSize, Qt
from PySide6.QtGui import QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QFormLayout, QHBoxLayout, QLabel, QListView, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from .design_pack import DesignPack, page_titles
from .project_dialog import ProjectDialog


class _ScreenList(QListWidget):
    """A click anywhere on the thumbnail also toggles the native checkbox."""

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        self._pressed = (item, item.checkState()) if item and event.button() == Qt.LeftButton else None
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        pressed = getattr(self, "_pressed", None)
        self._pressed = None
        if pressed and event.button() == Qt.LeftButton:
            item, old_state = pressed
            if self.itemAt(event.position().toPoint()) is item and item.checkState() == old_state:
                item.setCheckState(Qt.Unchecked if old_state == Qt.Checked else Qt.Checked)


class DesignDialog(ProjectDialog):
    def __init__(self, pack: DesignPack, current: Path, parent=None):
        super().__init__(current, save_as=False, parent=parent)
        self.pack = pack
        self.setWindowTitle("从切片新建项目")
        self.findChild(QLabel, "DialogTitle").setText("从切片新建项目")
        hint = next(label for label in self.findChildren(QLabel, "DialogHint") if label is not self.preview)
        hint.setText(f"每张勾选的底片创建一个页面，所有页面共用 {len(pack.assets)} 张素材切片。")
        hint.setToolTip(str(pack.root))
        self.confirm.setText("创建并打开")

        body = QHBoxLayout()
        body.setSpacing(18)
        form = self.findChild(QFormLayout)
        outer = self.layout()
        outer.removeItem(form)
        outer.insertLayout(outer.indexOf(self.preview), body, 1)
        form.setRowWrapPolicy(QFormLayout.WrapAllRows)
        form.itemAt(form.rowCount() - 1, QFormLayout.LabelRole).widget().setText("画布尺寸与屏形")
        settings = QWidget()
        settings.setMaximumWidth(320)
        left = QVBoxLayout(settings)
        left.setContentsMargins(0, 0, 0, 0)
        left.addLayout(form)
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignCenter)
        self.picture.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.picture.setMinimumHeight(92)
        left.addWidget(self.picture, 1)
        self.caption = QLabel()
        self.caption.setAlignment(Qt.AlignCenter)
        self.caption.setObjectName("LayoutCaption")
        left.addWidget(self.caption)
        body.addWidget(settings, 2)

        right = QVBoxLayout()
        right.setSpacing(6)
        bar = QHBoxLayout()
        self.count = QLabel()
        self.count.setObjectName("LayoutHeading")
        bar.addWidget(self.count, 1)
        self.all_button = self._button("全选", self._check_all)
        self.clear_button = self._button("清空", self._check_all)
        bar.addWidget(self.all_button)
        bar.addWidget(self.clear_button)
        right.addLayout(bar)
        self.screens = _ScreenList()
        self.screens.setAccessibleName("勾选要导入的底片")
        self.screens.setViewMode(QListView.IconMode)
        self.screens.setMovement(QListView.Static)
        self.screens.setResizeMode(QListView.Adjust)
        self.screens.setTextElideMode(Qt.ElideMiddle)
        self.screens.setIconSize(QSize(76, 76))
        self.screens.setGridSize(QSize(119, 112))
        self.screens.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.screens.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.screens.setMinimumWidth(266)
        self._thumbnails = []
        for path, title in zip(pack.references, page_titles(pack.references)):
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(240, 240, Qt.KeepAspectRatio))
            thumb = reader.read()
            self._thumbnails.append((thumb, size))
            item = QListWidgetItem(QIcon(QPixmap.fromImage(thumb)), title, self.screens)
            item.setToolTip(f"{path.name}\n{size.width()} × {size.height()} px")
            item.setCheckState(Qt.Checked)
        self.screens.currentRowChanged.connect(self._show_screen)
        self.screens.itemChanged.connect(self._validate)
        right.addWidget(self.screens, 1)
        if pack.errors or pack.duplicates:
            info = []
            if pack.duplicates:
                info.append(f"合并 {len(pack.duplicates)} 张重复图片")
            if pack.errors:
                info.append(f"跳过 {len(pack.errors)} 项异常")
            details = self._button("，".join(info) + "  ·  查看明细", self._show_details)
            right.addWidget(details)
        body.addLayout(right, 3)

        folder = pack.root.parent if current.parent.is_relative_to(pack.root) else current.parent
        name = pack.root.name
        if (folder / name).exists():
            name += " 布局"
        candidate, n = name, 2
        while (folder / candidate).exists():
            candidate = f"{name} {n}"
            n += 1
        self.location.setText(str(folder))
        self.name.setText(candidate)
        self.name.selectAll()
        self._validate()
        self.picture.installEventFilter(self)
        self.screens.setCurrentRow(0)
        available = self.screen().availableGeometry()
        self.resize(min(904, available.width() - 32), min(638, available.height() - 64))

    @staticmethod
    def _button(title, callback):
        button = QPushButton(title)
        button.setAutoDefault(False)
        button.clicked.connect(callback)
        return button

    @property
    def references(self) -> tuple[Path, ...]:
        return tuple(path for i, path in enumerate(self.pack.references)
                     if self.screens.item(i).checkState() == Qt.Checked)

    def _check_all(self):
        state = Qt.Checked if self.sender() is self.all_button else Qt.Unchecked
        with QSignalBlocker(self.screens):
            for i in range(self.screens.count()):
                self.screens.item(i).setCheckState(state)
        self._validate()

    def _validate(self):
        valid = super()._validate()
        if not hasattr(self, "screens"):  # ProjectDialog validates during construction.
            return valid
        selected, total = len(self.references), len(self.pack.references)
        self.count.setText(f"底片  {selected} / {total}")
        self.all_button.setEnabled(selected < total)
        self.clear_button.setEnabled(selected > 0)
        if not valid:
            return False
        if self.destination.is_relative_to(self.pack.root):
            message = "请将新项目保存到来源文件夹之外。"
        elif selected == 0:
            message = "请至少勾选一张底片。" if total else "未找到可用的底片，请检查来源文件夹。"
        else:
            return True
        self.confirm.setEnabled(False)
        self.preview.setText(message)
        self.preview.setStyleSheet("color: #ab4128")
        return False

    def _show_screen(self, row):
        if row < 0:
            return
        item = self.screens.item(row)
        thumb, size = self._thumbnails[row]
        if not thumb.isNull():
            bounds = self.picture.size().boundedTo(QSize(240, 240))
            scaled = thumb.scaled(bounds, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.picture.setPixmap(QPixmap.fromImage(scaled))
        else:
            self.picture.setText("无法预览")
        title = self.caption.fontMetrics().elidedText(item.text(), Qt.ElideMiddle, 138)
        self.caption.setText(f"{title}   ·   {size.width()} × {size.height()} px")
        self.caption.setToolTip(item.toolTip())

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize and obj is self.picture:
            self._show_screen(self.screens.currentRow())
        return super().eventFilter(obj, event)

    def _show_details(self):
        message = QMessageBox(self)
        message.setWindowTitle("导入明细")
        message.setText("相同的底片只创建一页。切片文件名不同时保留各自的素材。")
        message.setDetailedText("\n".join((*self.pack.errors, *self.pack.duplicates)))
        message.exec()
