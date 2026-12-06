"""Inline controls for the selected LVGL arc."""
from PySide6.QtCore import QEvent, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFormLayout, QHBoxLayout, QLineEdit,
    QPushButton, QSizePolicy, QSlider, QSpinBox, QWidget,
)
from .layout_colors import parse_color


class ArcInspector(QWidget):
    edited = Signal(str, object)

    def __init__(self):
        super().__init__()
        self.loading = False
        self._images = None
        self._missing = None
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(4)
        self.name = QLineEdit()
        self.name.setPlaceholderText("圆弧")
        self.name.textEdited.connect(lambda value: self._edit("name", value))
        form.addRow("名称", self.name)
        self.numbers = {}

        def number(key, label, low, high, unit=""):
            field = QSpinBox()
            field.setAccessibleName(label)
            field.setRange(low, high)
            field.setSuffix(unit)
            field.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            field.valueChanged.connect(lambda value: self._edit(key, value))
            self.numbers[key] = field
            return field

        def pair(label, first, second):
            row = QHBoxLayout()
            row.addWidget(first, 1)
            row.addWidget(second, 1)
            form.addRow(label, row)

        pair("宽 / 高", number("width", "圆弧宽度", 1, 4096), number("height", "圆弧高度", 1, 4096))
        pair("起角 / 终角", number("start", "起始角", 0, 359, "°"), number("end", "终止角", 0, 360, "°"))
        self.numbers["start"].setToolTip("正右方为 0°，顺时针增加；整圈用 0° 到 360°")
        pair("最小 / 最大值", number("minimum", "最小值", -32767, 32766),
             number("maximum", "最大值", -32766, 32767))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setAccessibleName("圆弧当前值")
        self.slider.valueChanged.connect(lambda value: self._edit("value", value))
        pair("当前值", self.slider, number("value", "当前值", -32767, 32767))
        pair("轨道 / 指示弧宽", number("track_width", "轨道宽度", 1, 4096),
             number("indicator_width", "指示弧宽度", 1, 4096))
        self.colors = {}
        self.swatches = {}
        self._editing_color = None
        for key, label in (("track_color", "轨道颜色"), ("indicator_color", "指示颜色")):
            row = QHBoxLayout()
            field = QLineEdit()
            field.setPlaceholderText("#RRGGBB 或 RGB")
            field.setToolTip("输入 #RRGGBB、0xff, 0xff, 0xff 或 255, 255, 255")
            field.textEdited.connect(lambda text, k=key: self._color_text(k, text))
            field.editingFinished.connect(lambda k=key: self._finish_color(k))
            button = QPushButton()
            button.setFixedWidth(34)
            button.setAutoDefault(False)
            button.setAccessibleName(f"选择{label}")
            button.clicked.connect(lambda checked=False, k=key: self._choose_color(k))
            self.colors[key], self.swatches[key] = field, button
            row.addWidget(field)
            row.addWidget(button)
            form.addRow(label, row)
        self.texture = QComboBox()
        self.texture.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.texture.setMinimumContentsLength(6)
        self.texture.currentIndexChanged.connect(lambda: self._edit("asset", self.texture.currentData()))
        form.addRow("指示弧纹理", self.texture)
        self.rounded = QCheckBox("圆形端点")
        self.rounded.toggled.connect(lambda value: self._edit("rounded", value))
        form.addRow("", self.rounded)
        for control in (*self.numbers.values(), self.slider, self.texture):
            control.setFocusPolicy(Qt.StrongFocus)
            control.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel and not obj.hasFocus():
            event.ignore()
            return True
        return super().eventFilter(obj, event)

    def _edit(self, key, value):
        if not self.loading:
            self.edited.emit(key, value)

    def _color_text(self, key, text):
        color = parse_color(text)
        if color:
            self._editing_color = key
            try:
                self._edit(key, color)
            finally:
                self._editing_color = None

    def _finish_color(self, key):
        # An incomplete hex entry never replaces the last valid model color.
        self.colors[key].setText(self.swatches[key].property("color"))

    def _choose_color(self, key):
        color = QColorDialog.getColor(QColor(self.swatches[key].property("color")), self)
        if color.isValid():
            self._edit(key, color.name())

    def update_color(self, key, value):
        if self._editing_color != key:
            self.colors[key].setText(value)
        button = self.swatches[key]
        button.setProperty("color", value)
        button.setStyleSheet(f"background-color: {value}; border: 1px solid #98aaa2;")

    def update_range(self, style):
        fields = self.numbers
        with (QSignalBlocker(fields["minimum"]), QSignalBlocker(fields["maximum"]),
              QSignalBlocker(fields["value"]), QSignalBlocker(self.slider)):
            fields["minimum"].setMaximum(style.maximum - 1)
            fields["maximum"].setMinimum(style.minimum + 1)
            fields["minimum"].setValue(style.minimum)
            fields["maximum"].setValue(style.maximum)
            for field in (fields["value"], self.slider):
                field.setRange(style.minimum, style.maximum)
                field.setValue(style.value)

    def load(self, layer, images):
        self.loading = True
        try:
            self.name.setText(layer.name)
            self.update_range(layer.arc)
            for key in ("start", "end", "track_width", "indicator_width"):
                self.numbers[key].setValue(getattr(layer.arc, key))
            self.numbers["width"].setValue(layer.width)
            self.numbers["height"].setValue(layer.height)
            for key in self.colors:
                self.update_color(key, getattr(layer.arc, key))
            self.rounded.setChecked(layer.arc.rounded)
            missing = layer.asset if layer.asset not in images else None
            if self._images is not images or self._missing != missing:
                self._images, self._missing = images, missing
                self.texture.clear()
                self.texture.addItem("纯色", None)
                for asset in sorted((a for a in images if a.symbol), key=lambda a: a.name):
                    self.texture.addItem(asset.name, asset)
                if missing:
                    self.texture.addItem(f"{missing.name}（素材缺失）", missing)
            self.texture.setCurrentIndex(next(i for i in range(self.texture.count())
                                              if self.texture.itemData(i) == layer.asset))
        finally:
            self.loading = False
