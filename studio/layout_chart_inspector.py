"""Live property editor for a line chart."""
from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QWidget

from .layout_colors import parse_color


class ChartInspector(QWidget):
    edited = Signal(str, object)

    def __init__(self):
        super().__init__()
        self.loading = False
        self.style = None
        self.layer = None
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        self.numbers = {}
        for key, title, low, high in (("width", "图表宽度", 1, 4096), ("height", "图表高度", 1, 4096),
                                      ("minimum", "最小值", -32767, 32766),
                                      ("maximum", "最大值", -32766, 32767),
                                      ("line_width", "线宽", 1, 64)):
            field = QSpinBox()
            field.setRange(low, high)
            field.setAccessibleName(title)
            field.valueChanged.connect(lambda value, k=key: self._edit(k, value))
            self.numbers[key] = field
        for title, keys in (("宽 / 高", ("width", "height")), ("范围", ("minimum", "maximum"))):
            row = QHBoxLayout()
            for key in keys:
                row.addWidget(self.numbers[key])
            form.addRow(title, row)
        form.addRow("线宽", self.numbers["line_width"])
        self.color = QLineEdit()
        self.color.setPlaceholderText("#RRGGBB 或 RGB")
        self.color.setToolTip("输入 #RRGGBB、0xff, 0xff, 0xff 或 255, 255, 255")
        self.color.textEdited.connect(self._color)
        self.color.editingFinished.connect(self._finish_color)
        form.addRow("曲线颜色", self.color)
        self.values = QLineEdit()
        self.values.setPlaceholderText("以逗号分隔数据点")
        self.values.textEdited.connect(self._values)
        self.values.editingFinished.connect(self._finish_values)
        form.addRow("数据点", self.values)
        self.hint = QLabel("输入 2–128 个范围内的整数，用逗号分隔")
        self.hint.setObjectName("LayoutCaption")
        self.hint.setWordWrap(True)
        form.addRow(self.hint)

    def _edit(self, key, value):
        if not self.loading:
            self.edited.emit(key, value)

    def _color(self, value):
        color = parse_color(value)
        if color:
            self._edit("color", color)

    def _values(self, text):
        parts = text.split(",")
        if not 2 <= len(parts) <= 128:
            return
        try:
            values = tuple(int(part.strip()) for part in parts)
        except ValueError:
            return
        if all(self.style.minimum <= v <= self.style.maximum for v in values):
            self._edit("values", values)

    def _finish_color(self):
        self.color.setText(self.style.color)

    def _finish_values(self):
        self.values.setText(", ".join(map(str, self.style.values)))

    def load(self, layer):
        self.loading = True
        try:
            changed = self.layer is not layer
            self.layer = layer
            self.style = layer.chart
            for key, field in self.numbers.items():
                with QSignalBlocker(field):
                    if key == "minimum":
                        field.setMaximum(min(self.style.values) if min(self.style.values) < self.style.maximum else self.style.maximum - 1)
                    elif key == "maximum":
                        field.setMinimum(max(self.style.values) if max(self.style.values) > self.style.minimum else self.style.minimum + 1)
                    field.setValue(getattr(layer, key) if key in ("width", "height") else getattr(self.style, key))
            if changed or not self.color.hasFocus():
                self._finish_color()
            if changed or not self.values.hasFocus():
                self._finish_values()
        finally:
            self.loading = False
