"""Review uncertain positions without moving or saving a layer."""
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QSlider, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from .layout_bounds import render_sprite
from .layout_guides import screen_path
from .layout_project import POSITION_LIMIT


class _Compare(QWidget):
    def __init__(self, page, layer, image, reference):
        super().__init__()
        self.setMinimumSize(560, 280)
        self.page, self.layer, self.reference = page, layer, reference
        self.container = page.container(layer.parent)
        opacity = layer.opacity / 100 * (self.container.opacity / 100 if self.container else 1)
        self.image, self.x, self.y = render_sprite(layer, image, opacity)
        self.x -= layer.x
        self.y -= layer.y
        if self.container:
            self.x += self.container.x
            self.y += self.container.y
        self.amount = .5
        self.choice = None

    def paintEvent(self, event):
        if not self.choice:
            return
        box = QRectF(*self.choice.bounds)
        device = QRectF(self.reference.rect())
        half = self.width() / 2
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor("#152324"))
            for i in (0, 1):
                p.save()
                view = QRectF(i * half, 0, half, self.height())
                p.setClipRect(view)
                p.translate(view.center())
                area = box.adjusted(-5, -5, 5, 5) if i else device
                scale = min(12, (half - 14) / area.width(), (self.height() - 14) / area.height())
                p.scale(scale, scale)
                p.translate(-area.center())
                p.setRenderHint(QPainter.SmoothPixmapTransform, scale < 1)
                p.setClipPath(screen_path(self.page), Qt.IntersectClip)
                p.fillRect(device, Qt.black)
                p.drawImage(0, 0, self.reference)
                if i:
                    if self.container:
                        c = self.container
                        p.setClipRect(QRectF(c.x, c.y, c.width, c.height), Qt.IntersectClip)
                    p.setOpacity(self.amount)
                    p.drawImage(QPointF(self.x + self.choice.x, self.y + self.choice.y), self.image)
                else:
                    for color, width in (("#112826", 3), ("#6affcc", 1)):
                        pen = QPen(QColor(color), width)
                        pen.setCosmetic(True)
                        p.setPen(pen)
                        p.drawRect(box)
                p.restore()


class PlacementDialog(QDialog):
    def __init__(self, parent, layer, choices):
        super().__init__(parent)
        self.setWindowTitle("贴合底片 · 核对位置")
        self.resize(664, 480)
        self.choices = choices
        layout = QVBoxLayout(self)
        label = QLabel("请核对图案和位置。← / → 切换候选，可微调局部坐标，确认后才移动图层。")
        layout.addWidget(label)
        self.options = QComboBox()
        for i, point in enumerate(choices):
            self.options.addItem(f"位置 {i + 1} / {len(choices)}     X {point.x}    Y {point.y}"
                                 f"       ΔX {point.x - layer.x:+d}    ΔY {point.y - layer.y:+d}")
        layout.addWidget(self.options)
        caption = QHBoxLayout()
        caption.addWidget(QLabel("底片位置"), 1)
        caption.addWidget(QLabel("局部叠加"), 1)
        layout.addLayout(caption)
        self.preview = _Compare(parent.page, layer, parent.images[layer.asset], parent.reference)
        layout.addWidget(self.preview, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("预览不透明度"))
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setValue(50)
        self.opacity.valueChanged.connect(self._blend)
        row.addWidget(self.opacity)
        peek = QPushButton("按住看底片")
        peek.pressed.connect(lambda: self._blend(0))
        peek.released.connect(lambda: self._blend(self.opacity.value()))
        peek.setAutoDefault(False)
        row.addWidget(peek)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("应用此位置")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        actions = QHBoxLayout()
        self.fields = []
        for name in ("X", "Y"):
            actions.addWidget(QLabel(name))
            field = QSpinBox()
            field.setRange(-POSITION_LIMIT, POSITION_LIMIT)
            field.setAccessibleName("局部 " + name)
            field.valueChanged.connect(self._nudge)
            self.fields.append(field)
            actions.addWidget(field)
        actions.addStretch()
        actions.addWidget(buttons)
        layout.addLayout(actions)
        self.options.currentIndexChanged.connect(self._select)
        for key, delta in (("Left", -1), ("Right", 1)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(lambda d=delta: self.options.setCurrentIndex(
                (self.options.currentIndex() + d) % len(choices)))
        self._select(0)

    def _select(self, row):
        self.original = self.choices[row]
        for field, value in zip(self.fields, (self.original.x, self.original.y)):
            field.blockSignals(True)
            field.setValue(value)
            field.blockSignals(False)
        self._nudge()

    def _nudge(self):
        x, y = (f.value() for f in self.fields)
        a, b, w, h = self.original.bounds
        bounds = a + x - self.original.x, b + y - self.original.y, w, h
        self.preview.choice = replace(self.original, x=x, y=y, bounds=bounds)
        self.preview.update()

    def _blend(self, value):
        self.preview.amount = value / 100
        self.preview.update()
