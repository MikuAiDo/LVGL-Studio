"""Parse color values accepted by the layout property editors."""
import re

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLineEdit, QToolTip


def parse_color(text: str) -> str | None:
    value = text.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return value.lower()
    parts = value.split(",")
    if len(parts) != 3:
        return None
    components = []
    for part in parts:
        part = part.strip()
        if re.fullmatch(r"0[xX][0-9a-fA-F]{1,2}", part):
            number = int(part, 16)
        elif re.fullmatch(r"[0-9]{1,3}", part):
            number = int(part, 10)
        else:
            return None
        if number > 255:
            return None
        components.append(number)
    return "#{:02x}{:02x}{:02x}".format(*components)


class ColorInput(QLineEdit):
    """Live color editor that restores the last committed value on invalid input."""

    color_edited = Signal(str)

    def __init__(self):
        super().__init__()
        self._color = "#000000"
        self._original = self._color
        self._emitting = False
        self.setPlaceholderText("#RRGGBB 或 RGB")
        self.setToolTip("输入 #RRGGBB、0xff, 0xff, 0xff 或 255, 255, 255")
        self.textEdited.connect(self._preview)
        self.editingFinished.connect(self._finish)

    def focusInEvent(self, event):
        self._original = self._color
        super().focusInEvent(event)

    def set_color(self, color, *, reset=False):
        self._color = color
        if reset or not self.hasFocus():
            self._original = color
        if not self._emitting and (reset or not self.hasFocus()):
            self.setText(color)

    def _emit_color(self, color):
        self._color = color
        self._emitting = True
        try:
            self.color_edited.emit(color)
        finally:
            self._emitting = False

    def _preview(self, text):
        color = parse_color(text)
        if color is not None:
            self._emit_color(color)

    def commit_pending(self):
        if self.hasFocus() and self.isModified():
            self._finish()

    def _finish(self):
        color = parse_color(self.text())
        if color is None:
            color = self._original
            if color != self._color:
                self._emit_color(color)
            QToolTip.showText(self.mapToGlobal(self.rect().bottomLeft()),
                              "颜色格式无效，已恢复到编辑前的颜色。", self)
        self._color = self._original = color
        self.setText(color)
