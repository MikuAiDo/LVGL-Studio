"""Workspace font browser for the layout editor."""
from pathlib import Path

from PySide6.QtCore import QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from .layout_fonts import paint_label
from .layout_project import Layer


class FontShelf(QWidget):
    apply_requested = Signal(str)
    changed = Signal()
    feedback = Signal(str)

    def __init__(self, project):
        super().__init__()
        self.project = project
        self.fonts = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 5, 4, 4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索字体符号或文件名")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.itemSelectionChanged.connect(self._selection)
        self.list.itemActivated.connect(lambda *_: self.apply.click())
        self.search.returnPressed.connect(lambda: self.apply.click())
        layout.addWidget(self.list, 1)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.preview.setMinimumHeight(36)
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.preview)
        self.info = QLabel()
        self.info.setObjectName("LayoutCaption")
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.apply = QPushButton("用此字体添加文本")
        self.apply.clicked.connect(lambda: self.apply_requested.emit(self._selected()[0].text()))
        layout.addWidget(self.apply)
        actions = QHBoxLayout()
        add = QPushButton("导入字体…")
        add.clicked.connect(self._import)
        self.remove = QPushButton("移除字体…")
        self.remove.clicked.connect(self._remove)
        for button in (add, self.remove, self.apply):
            button.setAutoDefault(False)
        actions.addWidget(add)
        actions.addWidget(self.remove)
        layout.addLayout(actions)
        delete = QShortcut(QKeySequence.Delete, self.list)
        delete.setContext(Qt.WidgetShortcut)
        delete.activated.connect(self.remove.click)

    def reload(self, fonts, preferred=None):
        self.fonts = fonts
        current = self.list.currentItem()
        preferred = preferred or (current.text() if current else "")
        with QSignalBlocker(self.list):
            self.list.clear()
            for name in sorted(fonts.files, key=str.casefold):
                path = fonts.files.get(name)
                item = QListWidgetItem(name, self.list)
                item.setToolTip(str(path))
                if name == preferred:
                    self.list.setCurrentItem(item)
        self._filter()

    def _filter(self):
        query = self.search.text().strip().casefold()
        first = None
        with QSignalBlocker(self.list):
            for row in range(self.list.count()):
                item = self.list.item(row)
                visible = query in item.text().casefold() or query in Path(item.toolTip()).name.casefold()
                item.setHidden(not visible)
                if not visible:
                    item.setSelected(False)
                elif first is None:
                    first = item
            if first and not self._selected():
                self.list.setCurrentItem(first)
                first.setSelected(True)
        self._selection()

    def showEvent(self, event):
        super().showEvent(event)
        self._selection()

    def _selected(self):
        return [item for item in self.list.selectedItems() if not item.isHidden()]

    def _selection(self):
        if self.fonts is None:
            return
        items = self._selected()
        self.remove.setEnabled(any(i.text() in self.fonts.imports for i in items))
        self.apply.setEnabled(False)
        self.preview.clear()
        if len(items) != 1:
            self.info.setText(f"已选 {len(items)} 项" if items else
                              "没有匹配的字体" if self.list.count() else "导入 LVGL 字体 .c，或刷新工程字体")
            return
        if not self.isVisible():
            return
        name = items[0].text()
        try:
            chain = self.fonts.resolve(name)
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        font = chain[0]
        origin = "已导入" if name in self.fonts.imports else "工程字体"
        self.info.setText(f"{origin} · 行高 {font.height} px")
        self.apply.setEnabled(True)
        sample = font.sample()
        # Render at device resolution using the exact same glyphs and spacing as the canvas.
        h = min(256, font.height)
        pixmap = QPixmap(240, h)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        try:
            paint_label(painter, QRectF(0, 0, 240, h), Layer(text=sample, color="#244a3c"), chain)
        finally:
            painter.end()
        if h > 52:
            pixmap = pixmap.scaledToHeight(52, Qt.SmoothTransformation)
        self.preview.setPixmap(pixmap)

    def _import(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "导入 LVGL 点阵字体", "", "LVGL 字体 (*.c)")
        if not paths:
            return
        imported, problems = [], []
        for source in map(Path, paths):
            try:
                imported.extend(self.fonts.import_file(source))
            except (OSError, ValueError) as exc:
                problems.append(f"{source.name} · {exc}")
        if imported:
            self.search.clear()
            self._updated(imported[0])
            self.feedback.emit(f"已导入 {len(imported)} 款字体")
        if problems:
            QMessageBox.warning(self, "部分字体未导入", "\n".join(problems))

    def _remove(self):
        files = {self.fonts.imports[i.text()] for i in self._selected() if i.text() in self.fonts.imports}
        if not files:
            return
        names = sorted(n for n, p in self.fonts.imports.items() if p in files)
        used_on = []
        for page in self.project.pages:
            count = sum(layer.kind == "text" and (layer.font_symbol or self.fonts.default) in names
                        for layer in page.layers)
            if count:
                used_on.append(f"「{page.name}」{count} 个文本")
        impact = "\n当前使用：" + "、".join(used_on) if used_on else ""
        if QMessageBox.question(self, "移除导入字体",
                                "从素材库移除以下字体副本？\n" + "、".join(names) + impact
                                + "\n文本保留字体符号。重新导入同名字体后即可恢复预览。",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        problems = []
        for path in files:
            try:
                self.fonts.remove_import(path)
            except (OSError, ValueError) as exc:
                problems.append(str(exc))
        self._updated()
        if problems:
            QMessageBox.warning(self, "部分字体未移除", "\n".join(problems))

    def _updated(self, preferred=None):
        self.fonts.refresh_imports()
        self.reload(self.fonts, preferred)
        self.changed.emit()
