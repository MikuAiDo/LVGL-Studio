"""Live property editor for a line chart."""
from PySide6.QtCore import QEvent, QSignalBlocker, Signal
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSpinBox, QToolTip, QWidget

from .layout_colors import ColorInput


class ChartInspector(QWidget):
    edited = Signal(str, object)

    def __init__(self):
        super().__init__()
        self.loading = False
        self.style = None
        self.layer = None
        self._original_values = ()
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
        self.color = ColorInput()
        self.color.color_edited.connect(lambda color: self._edit("color", color))
        form.addRow("曲线颜色", self.color)
        self.values = QLineEdit()
        self.values.installEventFilter(self)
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

    def eventFilter(self, watched, event):
        if watched is self.values and event.type() == QEvent.FocusIn and self.style:
            self._original_values = self.style.values
        return super().eventFilter(watched, event)

    def _parse_values(self, text):
        parts = text.split(",")
        if not 2 <= len(parts) <= 128:
            return None
        try:
            values = tuple(int(part.strip()) for part in parts)
        except ValueError:
            return None
        if all(self.style.minimum <= v <= self.style.maximum for v in values):
            return values
        return None

    def _values(self, text):
        values = self._parse_values(text)
        if values is not None:
            self._edit("values", values)

    def _finish_values(self):
        values = self._parse_values(self.values.text())
        if values is None:
            values = self._original_values
            if values != self.style.values:
                self._edit("values", values)
            QToolTip.showText(self.values.mapToGlobal(self.values.rect().bottomLeft()),
                              "数据点无效，已恢复到编辑前的数值。", self.values)
        self._original_values = values
        self.values.setText(", ".join(map(str, values)))

    def commit_pending(self):
        self.color.commit_pending()
        if self.values.hasFocus() and self.values.isModified():
            self._finish_values()

    def load(self, layer):
        self.loading = True
        try:
            changed = self.layer is not layer
            self.layer = layer
            self.style = layer.chart
            if changed:
                self._original_values = self.style.values
            for key, field in self.numbers.items():
                with QSignalBlocker(field):
                    if key == "minimum":
                        field.setMaximum(min(self.style.values) if min(self.style.values) < self.style.maximum else self.style.maximum - 1)
                    elif key == "maximum":
                        field.setMinimum(max(self.style.values) if max(self.style.values) > self.style.minimum else self.style.minimum + 1)
                    field.setValue(getattr(layer, key) if key in ("width", "height") else getattr(self.style, key))
            self.color.set_color(self.style.color, reset=changed)
            if changed or not self.values.hasFocus():
                self.values.setText(", ".join(map(str, self.style.values)))
        finally:
            self.loading = False
