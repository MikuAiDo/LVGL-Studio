"""Compact, keyboard-accessible controls for aligning device layouts."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QActionGroup, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QSizePolicy, QToolButton, QWidget

from .layout_guides import SnapOptions


class ReferenceLabel(QLabel):
    """Keep the canvas stationary even when a design has a very long name."""

    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(84)

    def show_name(self, title):
        self.setToolTip(title)
        self.setText(self.fontMetrics().elidedText(title, Qt.ElideMiddle, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.show_name(self.toolTip())


def _symbol(name):
    # Draw at 2x so the 18 px icons stay sharp on high-DPI displays.
    pixmap = QPixmap(36, 36)
    pixmap.fill(Qt.transparent)
    pixmap.setDevicePixelRatio(2)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor("#246359"), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(pen)

    def line(x1, y1, x2, y2):
        painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    if name in ("center", "guides"):
        line(1.5, 9, 16.5, 9)
        line(9, 1.5, 9, 16.5)
        if name == "center":
            painter.drawEllipse(QPointF(9, 9), 5.5, 5.5)
        else:
            painter.drawRoundedRect(QRectF(3, 3, 12, 12), 2, 2)
    elif name == "snap":
        painter.drawArc(QRectF(3, 4, 12, 12), 180 * 16, 180 * 16)
        painter.drawArc(QRectF(6, 7, 6, 6), 180 * 16, 180 * 16)
        for x in (3, 12):
            line(x, 10, x, 3)
            line(x + 3, 10, x + 3, 3)
            line(x, 3, x + 3, 3)
            line(x, 6, x + 3, 6)
    elif name == "measure":
        painter.translate(9, 9)
        painter.rotate(-42)
        painter.drawRoundedRect(QRectF(-7.5, -3.5, 15, 7), 1, 1)
        for x in (-4, 0, 4):
            line(x, -3.5, x, 0 if not x else -1)
    elif name == "color":
        line(8, 5, 13, 10)
        line(9, 6, 3, 12)
        line(12, 9, 6, 15)
        line(3, 12, 2, 16)
        line(6, 15, 2, 16)
        pen.setWidthF(4)
        painter.setPen(pen)
        line(11, 6, 14, 3)
    elif name == "match":
        for _ in range(4):
            line(2, 6, 2, 2)
            line(2, 2, 6, 2)
            painter.translate(18, 0)
            painter.rotate(90)
        painter.drawEllipse(QPointF(9, 9), 3.2, 3.2)
    else:
        if name in ("top", "vcenter", "bottom"):
            painter.translate(18, 0)
            painter.rotate(90)
        x = {"left": 2, "top": 2, "right": 16, "bottom": 16}.get(name, 9)
        line(x, 1.5, x, 16.5)
        painter.setPen(Qt.NoPen)
        painter.setBrush(pen.color())
        for y, width in ((4, 10), (10.5, 6)):
            left = {2: 4.5, 9: 9 - width / 2, 16: 13.5 - width}[x]
            painter.drawRoundedRect(QRectF(left, y, width, 3.5), 0.8, 0.8)
    painter.end()
    return QIcon(pixmap)


def tool_button(name, label, tip, *, toggle=False, icon_only=False):
    button = QToolButton()
    button.setObjectName("LayoutTool")
    button.setIcon(_symbol(name))
    button.setIconSize(QSize(18, 18))
    button.setText(label)
    button.setAccessibleName(label)
    button.setToolTip(tip)
    button.setCheckable(toggle)
    button.setFocusPolicy(Qt.NoFocus)
    button.setAutoRaise(True)
    button.setToolButtonStyle(Qt.ToolButtonIconOnly if icon_only else Qt.ToolButtonTextBesideIcon)
    if icon_only:
        button.setFixedSize(28, 28)
    return button


def asset_icon(image):
    """Give white and black transparent icons the same neutral contrast mat."""
    pixmap = QPixmap(56, 56)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.transparent)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#69787b" if image.hasAlphaChannel() else "#e6edeb"))
        painter.drawRoundedRect(QRectF(0, 0, 28, 28), 5, 5)
        scaled = image.size().scaled(22, 22, Qt.KeepAspectRatio)
        w, h = max(1, scaled.width()), max(1, scaled.height())
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawImage(QRectF((28 - w) / 2, (28 - h) / 2, w, h), image)
    return QIcon(pixmap)


class SnapMenu(QMenu):
    """Editor preferences. No values are stored in the user's layout file."""
    changed = Signal(object)

    def __init__(self, button):
        super().__init__(button)
        self.flags = {}
        self.levels = QActionGroup(self)
        for field, text in (("parent", "画布和所属 page"), ("siblings", "同级图层的边缘和中心"),
                            ("spacing", "同排、同列的等间距"), ("visible", "吸附和对齐时忽略图片透明边")):
            if field == "visible":
                self.addSeparator()
            action = self.addAction(text)
            action.setCheckable(True)
            action.setChecked(getattr(SnapOptions(), field))
            action.triggered.connect(self._emit_options)
            self.flags[field] = action
        self.addSeparator()
        for title, distance in (("精细", 2), ("标准", 4), ("宽松", 7)):
            action = self.addAction(f"{title}吸附    {distance} px")
            action.setCheckable(True)
            action.setData(distance)
            self.levels.addAction(action)
            action.setChecked(distance == SnapOptions().distance)
        self.levels.triggered.connect(self._emit_options)
        button.setMenu(self)
        button.setPopupMode(QToolButton.MenuButtonPopup)

    def _emit_options(self):
        flags = {k: action.isChecked() for k, action in self.flags.items()}
        self.changed.emit(SnapOptions(**flags, distance=self.levels.checkedAction().data()))

    def use_preferences(self, preferences):
        for name, action in self.flags.items():
            key = f"layout/snapping/{name}"
            action.setChecked(preferences.value(key, action.isChecked(), type=bool))
            action.toggled.connect(lambda value, k=key: preferences.setValue(k, value))
        distance = preferences.value("layout/snapping/distance", 4, type=int)
        for action in self.levels.actions():
            if action.data() == distance:
                action.setChecked(True)
        self.levels.triggered.connect(lambda a: preferences.setValue("layout/snapping/distance", a.data()))
        self._emit_options()


class AlignmentBar(QWidget):
    requested = Signal(str)
    commands = (("left", "左对齐"), ("hcenter", "水平居中"), ("right", "右对齐"),
                ("top", "顶部对齐"), ("vcenter", "垂直居中"), ("bottom", "底部对齐"),
                ("center", "整体居中"))

    def __init__(self):
        super().__init__()
        bar = QHBoxLayout(self)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(1)
        self.label = QToolButton()
        self.label.setText("按外框")
        self.label.setCheckable(True)
        self.label.setFocusPolicy(Qt.NoFocus)
        self.label.setObjectName("LayoutTool")
        self.label.setToolTip("切换图片对齐方式\n按外框保留透明边，按图案忽略透明边。拖动吸附也会同步切换。")
        bar.addWidget(self.label)
        bar.addStretch(1)
        self.buttons = {}
        for key, title in self.commands:
            if key in ("top", "center"):
                line = QFrame()
                line.setFrameShape(QFrame.VLine)
                line.setFixedSize(1, 16)
                line.setStyleSheet("background: #cfdbd7; border: none")
                bar.addWidget(line)
                bar.addStretch(1)
            button = tool_button(key, title, title, icon_only=True)
            button.clicked.connect(lambda checked=False, command=key: self.requested.emit(command))
            bar.addWidget(button)
            self.buttons[key] = button
        bar.addStretch(1)

    def set_target(self, multiple, container, target="selection", visible=False):
        parent = "所属 page" if container else "画布"
        self.label.setChecked(visible)
        self.label.setText("按图案" if visible else "按外框")
        bounds = "忽略图片透明边" if visible else "按变换后外框移动"
        for key, title in self.commands:
            if isinstance(target, int):
                relative = "参考层（黄色选框）"
                if key == "center":
                    title = "重合中心"
            elif target == "parent" and multiple:
                relative = parent
                if key != "center":
                    title = f"整组{title}"
            else:
                relative = "所选图层外框" if multiple and key != "center" else parent
            self.buttons[key].setToolTip(f"{title} · 相对{relative}\n{bounds}，保持 LVGL 定位基准")
