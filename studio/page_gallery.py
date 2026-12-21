"""Browse a project's pages by their design references without changing the editor."""
from __future__ import annotations

from functools import lru_cache
from html import escape

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget,
    QListWidgetItem, QStyle, QStyledItemDelegate, QTabBar, QVBoxLayout,
)

from .layout_guides import screen_path
from .layout_project import LayoutProject
from .theme import ACCENT, BORDER, INK, SECONDARY, SELECTED, SURFACE, WORKSPACE


def _thumbnail(project, asset, width, height):
    try:
        reader = QImageReader(str(project.path_for(asset)))
        size = reader.size()
        if size != QSize(width, height):
            return QImage()
        if max(width, height) > 256:
            reader.setScaledSize(size.scaled(256, 256, Qt.KeepAspectRatio))
        return reader.read()
    except (OSError, ValueError, RuntimeError):
        return QImage()


class _PageCards(QStyledItemDelegate):
    def __init__(self, project, view):
        super().__init__(view)
        self.project = project
        # Read only visible items. Duplicate pages can share a thumbnail.
        self.thumbnail = lru_cache(maxsize=64)(_thumbnail)

    def sizeHint(self, option, index):
        return self.parent().gridSize()

    def paint(self, painter, option, index):
        page = self.project.pages[index.data(Qt.UserRole)]
        selected = option.state & QStyle.State_Selected
        hover = option.state & QStyle.State_MouseOver
        card = QRectF(option.rect).adjusted(4, 4, -4, -4)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(QColor("#f5fcf9" if selected else SURFACE))
        painter.setPen(QPen(QColor(ACCENT if selected else "#9abaaf" if hover else BORDER),
                            2 if selected else 1))
        painter.drawRoundedRect(card, 9, 9)
        preview = card.adjusted(10, 10, -10, -58)
        image = (self.thumbnail(self.project, page.reference, page.width, page.height)
                 if page.reference else QImage())
        painter.save()
        factor = min(preview.width() / page.width, preview.height() / page.height)
        painter.translate(preview.center())
        painter.scale(factor, factor)
        painter.translate(-page.width / 2, -page.height / 2)
        path = screen_path(page)
        painter.fillPath(path, QColor(WORKSPACE if image.isNull() else "#30423f"))
        if not image.isNull():
            painter.setClipPath(path)
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawImage(QRectF(0, 0, page.width, page.height), image)
        painter.restore()
        if image.isNull():
            painter.setPen(QColor("#a64b25" if page.reference else SECONDARY))
            painter.drawText(preview, Qt.AlignCenter, "底片缺失" if page.reference else "无底片")

        title = QRectF(card.left() + 12, card.bottom() - 51, card.width() - 24, 21)
        font = option.font
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(INK))
        name = painter.fontMetrics().elidedText(page.name, Qt.ElideMiddle, int(title.width()))
        painter.drawText(title, Qt.AlignLeft | Qt.AlignVCenter, name)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(SECONDARY))
        info = title.translated(0, 22)
        painter.drawText(info, Qt.AlignLeft | Qt.AlignVCenter, f"{len(page.layers)} 个图层")
        if page.id == self.project.active_page:
            badge = QRectF(info.right() - 50, info.top(), 50, 20)
            painter.setBrush(QColor(SELECTED))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(badge, 5, 5)
            painter.setPen(QColor(ACCENT))
            painter.drawText(badge, Qt.AlignCenter, "当前页")
        painter.restore()


class _GalleryGrid(QListWidget):
    def __init__(self, project):
        super().__init__()
        self.setAccessibleName("页面缩略图")
        self.setViewMode(QListView.IconMode)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.setStyleSheet("QListWidget { background: transparent; border: none; padding: 0; }")
        self.setGridSize(QSize(170, 188))
        self.setItemDelegate(_PageCards(project, self))

    def resizeEvent(self, event):
        old = QRect(QPoint(), event.oldSize())
        anchor = self.currentItem()
        if anchor and old.isValid() and not old.intersects(self.visualItemRect(anchor)):
            anchor = self.itemAt(QPoint(1, 1))
        super().resizeEvent(event)
        width = self.viewport().width()
        columns = max(3, min(6, width // 166))
        self.setGridSize(QSize(width // columns, 188))
        if anchor:
            self.scrollToItem(anchor)


class PageGallery(QDialog):
    def __init__(self, project: LayoutProject, parent=None):
        super().__init__(parent)
        self.project = project
        self.page_id = ""
        self.setWindowTitle("页面总览")
        available = self.screen().availableGeometry()
        self.setMinimumSize(558, 380)
        self.resize(min(948, available.width() - 40), min(720, available.height() - 56))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        top = QHBoxLayout()
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        placed = sum(bool(page.layers) for page in project.pages)
        for label, count in (("全部", len(project.pages)), ("已放置", placed),
                             ("未布局", len(project.pages) - placed)):
            self.tabs.addTab(f"{label}  {count}")
        top.addWidget(self.tabs)
        top.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索页面或底片文件名")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(200)
        self.search.setMaximumWidth(334)
        top.addWidget(self.search, 1)
        layout.addLayout(top)
        self.grid = _GalleryGrid(project)
        layout.addWidget(self.grid, 1)
        self.empty = QLabel("没有匹配的页面，请更换筛选条件或搜索词。")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setObjectName("DialogHint")
        layout.addWidget(self.empty, 1)
        footer = QHBoxLayout()
        self.summary = QLabel()
        self.summary.setObjectName("DialogHint")
        footer.addWidget(self.summary, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Open | QDialogButtonBox.Cancel)
        self.open_page = buttons.button(QDialogButtonBox.Open)
        self.open_page.setText("打开页面")
        self.open_page.setProperty("primary", True)
        self.open_page.setDefault(True)
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        layout.addLayout(footer)
        self.search.textChanged.connect(self._filter)
        self.tabs.currentChanged.connect(self._filter)
        self.grid.itemActivated.connect(self.accept)
        QShortcut(QKeySequence.Find, self).activated.connect(self._focus_search)
        down = QShortcut(QKeySequence(Qt.Key_Down), self.search)
        down.setContext(Qt.WidgetShortcut)
        down.activated.connect(self.grid.setFocus)
        self._filter()
        self.grid.setFocus()

    def _focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def _filter(self):
        terms = self.search.text().casefold().split()
        mode = self.tabs.currentIndex()
        self.grid.clear()
        selected = 0
        for i, page in enumerate(self.project.pages):
            if mode and bool(page.layers) != (mode == 1):
                continue
            source = page.reference.name if page.reference else ""
            target = f"{page.name} {source}".casefold()
            if not all(term in target for term in terms):
                continue
            if page.id == self.project.active_page:
                selected = self.grid.count()
            item = QListWidgetItem(page.name)
            item.setData(Qt.UserRole, i)
            item.setToolTip(f"<qt>{escape(page.name)}<br>{page.width} × {page.height} · "
                            f"{len(page.layers)} 个图层<br>{escape(source) or '无底片'}</qt>")
            self.grid.addItem(item)
        count = self.grid.count()
        self.grid.setVisible(bool(count))
        self.empty.setVisible(not count)
        self.open_page.setEnabled(bool(count))
        self.summary.setText(f"{count} 个页面    双击或按 Enter 打开" if count else "0 个页面")
        if count:
            self.grid.setCurrentRow(selected)
            self.grid.scrollToItem(self.grid.currentItem())

    def accept(self):
        item = self.grid.currentItem()
        if item is not None:
            self.page_id = self.project.pages[item.data(Qt.UserRole)].id
            super().accept()
