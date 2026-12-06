"""C/C++ code editor with line numbers and syntax highlighting."""
from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QPainter, QTextCharFormat,
                           QTextCursor, QTextFormat, QSyntaxHighlighter)
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget


class CppHighlighter(QSyntaxHighlighter):
    KEYWORDS = [
        "auto", "break", "case", "const", "continue", "default", "do", "else",
        "enum", "extern", "for", "goto", "if", "inline", "register", "restrict",
        "return", "sizeof", "static", "struct", "switch", "typedef", "union",
        "volatile", "while", "class", "namespace", "public", "private",
        "protected", "template", "typename", "using", "new", "delete", "try",
        "catch", "throw", "constexpr", "nullptr", "true", "false", "this",
    ]
    TYPES = [
        "void", "bool", "char", "short", "int", "long", "float", "double",
        "signed", "unsigned", "size_t", "uint8_t", "uint16_t", "uint32_t",
        "uint64_t", "int8_t", "int16_t", "int32_t", "int64_t", "lv_obj_t",
        "lv_display_t", "lv_indev_t", "lv_color_t", "lv_event_t",
        "lv_timer_t", "lv_area_t", "lv_point_t",
    ]

    def __init__(self, document, dark: bool = True):
        super().__init__(document)
        self._rules: list[tuple[re.Pattern[str], QTextCharFormat]] = []
        self._comment_format = self._fmt("#6a9955" if dark else "#66756e")
        self._string_format = self._fmt("#ce9178" if dark else "#984629")
        self._preproc_format = self._fmt("#c586c0" if dark else "#854776")

        keyword = self._fmt("#569cd6" if dark else "#31569a")
        keyword.setFontWeight(QFont.Weight.DemiBold)
        for word in self.KEYWORDS:
            self._rules.append((re.compile(rf"\b{word}\b"), keyword))

        type_format = self._fmt("#4ec9b0" if dark else "#146557")
        for word in self.TYPES:
            self._rules.append((re.compile(rf"\b{word}\b"), type_format))

        number = self._fmt("#b5cea8" if dark else "#796019")
        self._rules.append((re.compile(r"\b(0[xX][0-9a-fA-F]+|\d+(\.\d+)?[fFuUlL]*)\b"),
                            number))
        function = self._fmt("#dcdcaa" if dark else "#5a417a")
        self._rules.append((re.compile(r"\b[A-Za-z_]\w*(?=\s*\()"), function))
        self._rules.append((re.compile(r"^\s*#\s*\w+"), self._preproc_format))
        self._rules.append((re.compile(r'"(?:\\.|[^"\\])*"'), self._string_format))
        self._rules.append((re.compile(r"'(?:\\.|[^'\\])*'"), self._string_format))
        self._rules.append((re.compile(r"//[^\n]*"), self._comment_format))

    def _fmt(self, color: str, italic: bool = False) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if italic:
            fmt.setFontItalic(True)
        return fmt

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        for pattern, fmt in self._rules:
            for match in pattern.finditer(text):
                self.setFormat(match.start(), match.end() - match.start(), fmt)

        # Multi-line /* ... */ comments.
        start_expr = re.compile(r"/\*")
        end_expr = re.compile(r"\*/")
        self.setCurrentBlockState(0)
        start = 0
        if self.previousBlockState() != 1:
            m = start_expr.search(text)
            start = m.start() if m else -1
        while start >= 0:
            end_m = end_expr.search(text, start)
            if end_m:
                length = end_m.end() - start
                self.setFormat(start, length, self._comment_format)
                m = start_expr.search(text, end_m.end())
                start = m.start() if m else -1
            else:
                self.setCurrentBlockState(1)
                self.setFormat(start, len(text) - start, self._comment_format)
                break


class LineNumberArea(QWidget):
    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:  # noqa: N802
        self._editor.line_number_area_paint_event(event)


class CodeEditor(QPlainTextEdit):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.line_number_area = LineNumberArea(self)
        self._file_path: Path | None = None
        self._encoding = "utf-8"
        self._has_bom = False
        self._newline = "\n"
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(QFontMetrics(self.font()).horizontalAdvance(" ") * 4)
        self.setFont(QFont("Consolas", 10))
        self.setStyleSheet(
            "QPlainTextEdit { background: #ffffff; color: #293a36; "
            "font: 10pt 'Consolas'; selection-background-color: #c9e9df; "
            "selection-color: #193b31; border: none; "
            "padding: 4px 0 4px 4px; }"
        )
        self.highlighter = CppHighlighter(self.document(), dark=False)
        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._highlight_current_line)
        self._update_line_number_area_width(0)
        self._highlight_current_line()

    # ------------------------------------------------------------------ file
    def load_file(self, path: Path) -> None:
        raw = path.read_bytes()
        encoding = "utf-8"
        has_bom = raw.startswith(b"\xef\xbb\xbf")
        if has_bom:
            raw = raw[3:]
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = raw.decode("gbk")
                encoding = "gbk"
            except UnicodeDecodeError:
                text = raw.decode("utf-8", "replace")
        newline = "\r\n" if "\r\n" in text else "\n"
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        self._file_path = path
        self._encoding = encoding
        self._has_bom = has_bom
        self._newline = newline
        self.setPlainText(text)
        self.document().setModified(False)
        self.moveCursor(QTextCursor.MoveOperation.Start)
        self._highlight_current_line()

    def save_file(self, path: Path | None = None) -> bool:
        target = path or self._file_path
        if target is None:
            return False
        text = self.toPlainText()
        if self._newline == "\r\n":
            text = text.replace("\n", "\r\n")
        data = text.encode(self._encoding, "replace")
        if self._has_bom and self._encoding == "utf-8":
            data = b"\xef\xbb\xbf" + data
        target.write_bytes(data)
        self.document().setModified(False)
        self._file_path = target
        return True

    @property
    def file_path(self) -> Path | None:
        return self._file_path

    # --------------------------------------------------------------- line nums
    def line_number_area_width(self) -> int:
        digits = max(1, len(str(max(1, self.blockCount()))))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_line_number_area_width(self, _count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(),
                                         rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width(0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_number_area.setGeometry(QRect(cr.left(), cr.top(),
                                                self.line_number_area_width(),
                                                cr.height()))

    def line_number_area_paint_event(self, event) -> None:
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor("#f4f7f5"))
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()
        current = self.textCursor().blockNumber()
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                color = QColor("#275e4c") if block_number == current else QColor("#667971")
                painter.setPen(color)
                painter.setFont(QFont("Consolas", 9))
                painter.drawText(0, int(top), self.line_number_area.width() - 8,
                                 self.fontMetrics().height(),
                                 Qt.AlignmentFlag.AlignRight, str(block_number + 1))
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            block_number += 1
        painter.end()

    def _highlight_current_line(self) -> None:
        selection = QTextEdit.ExtraSelection()
        selection.format.setBackground(QColor("#eff6f2"))
        selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        self.setExtraSelections([selection])

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Tab and not event.modifiers():
            self.insertPlainText("    ")
            return
        super().keyPressEvent(event)
