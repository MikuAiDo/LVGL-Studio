"""Property editors for page containers and LVGL labels."""
from dataclasses import replace
import re

from PySide6.QtCore import QEvent, QRegularExpression, Qt, Signal
from PySide6.QtGui import QColor, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)

from .layout_project import Layer
from .layout_colors import ColorInput


class ContainerDialog(QDialog):
    def __init__(self, layer: Layer, parent=None):
        super().__init__(parent)
        self.layer = replace(layer)
        self.setWindowTitle("page 容器属性")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.name = QLineEdit(layer.name)
        form.addRow("名称", self.name)
        self.width_px = QSpinBox()
        self.height_px = QSpinBox()
        for label, field, value in (("宽度", self.width_px, layer.width),
                                    ("高度", self.height_px, layer.height)):
            field.setRange(1, 4096)
            field.setSuffix(" px")
            field.setValue(value)
            form.addRow(label, field)
        actions = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        actions.accepted.connect(self.accept)
        actions.rejected.connect(self.reject)
        layout.addWidget(actions)
        self.resize(410, self.sizeHint().height())

    def accept(self):
        self.layer.name = self.name.text().strip() or self.layer.key
        self.layer.width, self.layer.height = self.width_px.value(), self.height_px.value()
        super().accept()


class TextInspector(QWidget):
    edited = Signal(str, object)
    preview_color = Signal(str)

    def __init__(self):
        super().__init__()
        self._loading = False
        self._layer = None
        self._font_choices = ()
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(4)
        self.content = QPlainTextEdit()
        self.content.setObjectName("LayoutLabelText")
        self.content.setFixedHeight(70)
        self.content.setTabChangesFocus(True)
        self.content.setAccessibleName("文字内容")
        self.content.textChanged.connect(lambda: self._edit("text", self.content.toPlainText()))
        form.addRow("文字内容", self.content)

        self.font_symbol = QComboBox()
        self.font_symbol.setEditable(True)
        self.font_symbol.setInsertPolicy(QComboBox.NoInsert)
        self.font_symbol.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.font_symbol.setMinimumContentsLength(6)
        font_input = self.font_symbol.lineEdit()
        font_input.setPlaceholderText("继承父字体")
        font_input.setClearButtonEnabled(True)
        font_input.setValidator(QRegularExpressionValidator(
            QRegularExpression("[A-Za-z_][A-Za-z_0-9]*"), font_input))
        self.font_symbol.currentTextChanged.connect(lambda value: self._edit("font_symbol", value))
        form.addRow("LVGL 字体", self.font_symbol)
        self.metrics = QLabel()
        self.metrics.setObjectName("LayoutCaption")
        self.metrics.setWordWrap(True)
        self.metrics.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        form.addRow(self.metrics)

        self.color = ColorInput()
        self.color.color_edited.connect(lambda color: self._edit("color", color))
        self.swatch = QPushButton()
        self.swatch.setFixedWidth(34)
        self.swatch.setAutoDefault(False)
        self.swatch.setAccessibleName("选择文字颜色")
        self.swatch.clicked.connect(self._choose_color)
        colors = QHBoxLayout()
        colors.addWidget(self.color)
        colors.addWidget(self.swatch)
        form.addRow("文字颜色", colors)

        self.numbers = {}
        self.auto_size = QCheckBox("自动宽高")
        self.auto_size.setToolTip("根据文字和 LVGL 字体计算尺寸")
        self.auto_size.toggled.connect(lambda checked: self._edit("auto_size", checked))
        form.addRow("文本尺寸", self.auto_size)
        for label, fields, minimum, maximum in (
            ("字距 / 行距", (("letter_space", "字距增量"), ("line_space", "行距增量")), -256, 256),
            ("宽 / 高", (("width", "文本框宽度"), ("height", "文本框高度")), 1, 4096),
        ):
            row = QHBoxLayout()
            for key, description in fields:
                field = QSpinBox()
                field.setRange(minimum, maximum)
                field.setSuffix(" px")
                field.setAccessibleName(description)
                field.setToolTip(description)
                field.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                field.valueChanged.connect(lambda value, k=key: self._edit(k, value))
                self.numbers[key] = field
                row.addWidget(field, 1)
            form.addRow(label, row)

        self.text_align = QComboBox()
        for title, value in (("左对齐", "LEFT"), ("居中", "CENTER"), ("右对齐", "RIGHT"), ("自动（默认）", "AUTO")):
            self.text_align.addItem(title, value)
        self.text_align.currentIndexChanged.connect(lambda: self._edit("text_align", self.text_align.currentData()))
        form.addRow("框内对齐", self.text_align)
        for control in (self.font_symbol, self.text_align, *self.numbers.values()):
            control.setFocusPolicy(Qt.StrongFocus)
            control.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel and not obj.hasFocus():
            event.ignore()
            return True
        return super().eventFilter(obj, event)

    def _edit(self, key, value):
        if key == "font_symbol" and value and not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", value):
            return
        if not self._loading and self._layer is not None:
            self.edited.emit(key, value)

    def _choose_color(self):
        layer = self._layer
        picker = QColorDialog(QColor(layer.color), self)
        picker.setOption(QColorDialog.DontUseNativeDialog)
        picker.setWindowTitle("文字颜色")
        picker.currentColorChanged.connect(lambda color: self.preview_color.emit(color.name()))
        try:
            if picker.exec() and self._layer is layer:
                self._edit("color", picker.selectedColor().name())
        finally:
            self.preview_color.emit("")
            picker.deleteLater()

    def show_color(self, value, *, reset=False):
        self.color.set_color(value, reset=reset)
        self.swatch.setStyleSheet(f"background-color: {value}; border: 1px solid #98aaa2;")

    def commit_pending(self):
        self.color.commit_pending()

    def load(self, layer, fonts):
        self._loading = True
        try:
            changed = self._layer is not layer
            if changed or self.content.toPlainText() != layer.text:
                self.content.setPlainText(layer.text)
            self._layer = layer
            choices = ("", *sorted(fonts.files))
            if choices != self._font_choices:
                self._font_choices = choices
                self.font_symbol.clear()
                self.font_symbol.addItems(choices)
            self.font_symbol.setCurrentText(layer.font_symbol)
            if not self.font_symbol.hasFocus():
                self.font_symbol.lineEdit().setCursorPosition(0)
            self.font_symbol.setToolTip(layer.font_symbol or "继承父字体")
            self.metrics.setText(fonts.describe(layer.font_symbol, layer.text))
            self.show_color(layer.color, reset=changed)
            self.auto_size.setChecked(layer.auto_size)
            for key, field in self.numbers.items():
                if key in ("width", "height"):
                    field.setRange(0 if key == "width" and layer.auto_size else 1,
                                   32767 if layer.auto_size else 4096)
                    field.setEnabled(not layer.auto_size)
                field.setValue(getattr(layer, key))
            self.text_align.setCurrentIndex(self.text_align.findData(layer.text_align))
        finally:
            self._loading = False
