"""Physical knob simulator controls shown below the LVGL preview."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from .knob_events import (EVT_DOUBLE_CLICK, EVT_LONG_PRESS, EVT_ROTATE_LEFT,
                          EVT_ROTATE_RIGHT, EVT_SHORT_PRESS)


class KnobPanel(QFrame):
    knob_event = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("KnobPanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)

        header = QHBoxLayout()
        title = QLabel("旋钮输入")
        title.setObjectName("KnobTitle")
        header.addWidget(title)
        layout.addLayout(header)

        row = QHBoxLayout()
        row.setSpacing(6)
        self._buttons: list[QPushButton] = []
        for text, event, tip in (
            ("⟲ 左转", EVT_ROTATE_LEFT, "发送 EVT_ROTATE_LEFT"),
            ("⟳ 右转", EVT_ROTATE_RIGHT, "发送 EVT_ROTATE_RIGHT"),
            ("单击", EVT_SHORT_PRESS, "发送 EVT_SHORT_PRESS"),
            ("双击", EVT_DOUBLE_CLICK, "发送 EVT_DOUBLE_CLICK"),
            ("长按", EVT_LONG_PRESS, "发送 EVT_LONG_PRESS"),
        ):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.setMinimumHeight(26)
            button.clicked.connect(lambda _=False, e=event: self.knob_event.emit(e))
            self._buttons.append(button)
            row.addWidget(button, 1)
        layout.addLayout(row)
        self.set_active(False)

    def set_active(self, active: bool) -> None:
        for button in self._buttons:
            button.setEnabled(active)
