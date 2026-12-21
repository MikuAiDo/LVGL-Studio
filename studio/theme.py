"""Shared visual theme for LVGL Studio."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from .runtime import resource_root

SURFACE = "#ffffff"
WORKSPACE = "#eef2f2"
INK = "#203331"
SECONDARY = "#526864"
MUTED = "#627672"
BORDER = "#d6dfdd"
ACCENT = "#14675b"
SELECTED = "#daeee8"
ICONS = (resource_root() / "assets" / "studio").as_posix()

STYLE = f"""
QWidget {{
    color: {INK};
    font-family: "Microsoft YaHei UI", "Segoe UI";
    font-size: 9pt;
}}
QMainWindow, QDialog {{ background: {WORKSPACE}; }}
QLabel, QCheckBox, QSlider {{ background: transparent; }}
QToolBar, QMenuBar {{
    background: {SURFACE};
    border: none;
}}
QToolBar {{
    border-bottom: 1px solid {BORDER};
    padding: 6px 14px;
    spacing: 6px;
}}
QMenuBar::item {{ padding: 4px 10px; }}
QMenuBar::item:selected, QMenu::item:selected {{ background: {SELECTED}; color: {INK}; }}
QMenu, QComboBox QAbstractItemView {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    selection-background-color: {SELECTED};
    selection-color: {INK};
}}
QMenu {{ padding: 4px; }}
QMenu::item {{ padding: 6px 24px 6px 12px; border-radius: 4px; }}
QLabel#Brand {{
    font-family: "Segoe UI";
    font-size: 15pt;
    font-weight: 600;
    padding-right: 18px;
}}
QLabel#LayoutHeading, QLabel#PreviewTitle, QLabel#KnobTitle, QLabel#SectionTitle {{
    color: {INK};
    font-weight: 600;
    font-size: 10pt;
}}
QLabel#LayoutCaption, QLabel#PreviewMeta, QLabel#DialogHint {{
    color: {MUTED};
}}
QLabel#DialogTitle {{ font-size: 15pt; font-weight: 600; }}
QLabel#LayoutFeedback {{ color: {ACCENT}; font-weight: 600; }}
QPushButton, QToolButton {{
    background: {SURFACE};
    color: {INK};
    border: 1px solid #c7d3cf;
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 18px;
}}
QToolButton, QPushButton[quiet="true"] {{
    background: transparent;
    border-color: transparent;
    color: {SECONDARY};
}}
QToolButton#LayoutTool {{
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 4px 5px;
    color: {SECONDARY};
}}
QToolButton#LayoutTool:hover {{ background: #edf5f2; border-color: #c8dcd5; }}
QToolButton#LayoutTool:checked {{ background: {SELECTED}; color: {ACCENT}; border-color: #99c9b9; }}
QToolButton#LayoutTool:disabled {{ color: #879591; }}
QPushButton:hover, QToolButton:hover {{
    background: #e8f2ee;
    border-color: #91b5aa;
}}
QPushButton:pressed, QToolButton:pressed {{ background: #d2e6de; }}
QPushButton:focus, QToolButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled, QToolButton:disabled {{
    background: transparent;
    color: #879591;
    border-color: #e1e7e4;
}}
QPushButton[primary="true"] {{
    background: {ACCENT}; color: white; border-color: {ACCENT}; font-weight: 600;
}}
QPushButton[primary="true"]:hover {{ background: #105a50; }}
QPushButton[primary="true"]:pressed {{ background: #0a4b43; }}
QPushButton[primary="true"]:disabled {{ background: #dce6e2; color: #697d75; border-color: #dce6e2; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit#LayoutLabelText {{
    background: #f8faf9;
    border: 1px solid #cad6d1;
    border-radius: 5px;
    padding: 4px 6px;
    min-height: 18px;
    selection-background-color: {ACCENT};
    selection-color: white;
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit#LayoutLabelText:focus {{
    border-color: {ACCENT}; background: white;
}}
QComboBox {{ padding-right: 20px; }}
QComboBox::drop-down {{ width: 20px; border: none; }}
QComboBox::down-arrow, QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url("{ICONS}/chevron-down.svg"); width: 10px; height: 10px;
}}
QSpinBox, QDoubleSpinBox {{ padding-right: 16px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    width: 16px; border: none; background: transparent; subcontrol-origin: padding;
}}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-position: top right; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-position: bottom right; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url("{ICONS}/chevron-up.svg"); width: 10px; height: 10px;
}}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled,
QCheckBox:disabled {{ color: #788681; }}
QCheckBox {{ spacing: 6px; }}
QCheckBox::indicator, QListWidget::indicator {{
    width: 13px; height: 13px; background: white;
    border: 1px solid #80968d; border-radius: 3px;
}}
QCheckBox::indicator:checked, QListWidget::indicator:checked {{
    background: {ACCENT}; border-color: {ACCENT}; image: url("{ICONS}/check.svg");
}}
QCheckBox::indicator:disabled {{ border-color: #bdcac4; background: #e8efeb; }}
QCheckBox::indicator:checked:disabled {{ background: #7c9287; }}
QSlider::groove:horizontal {{ height: 4px; background: #d8e2de; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: #629e8d; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {SURFACE}; border: 2px solid {ACCENT}; width: 10px; margin: -5px 0; border-radius: 7px;
}}
QSlider::handle:horizontal:disabled {{ border-color: #b1c1bb; }}
QAbstractItemView {{ selection-background-color: {SELECTED}; selection-color: {INK}; }}
QTreeView, QListWidget {{
    background: {SURFACE}; border: none; padding: 2px;
}}
QTreeView::item, QListWidget::item {{ padding: 4px 3px; border-radius: 4px; }}
QTreeView::item:hover, QListWidget::item:hover {{ background: #edf5f1; }}
QTreeView::item:selected, QListWidget::item:selected {{ background: {SELECTED}; color: #164e43; }}
QFrame#PreviewPanel, QFrame#ProjectPanel, QFrame#LayoutTools, QFrame#LayoutPane {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 9px;
}}
QFrame#KnobPanel {{ background: #f3f7f5; border: none; border-radius: 6px; }}
QFrame#KnobPanel QPushButton {{ padding: 3px 5px; }}
QScrollArea {{ border: none; }}
QWidget#LayerDetails {{ background: {SURFACE}; }}
QSplitter::handle {{ background: {WORKSPACE}; }}
QSplitter::handle:hover {{ background: #aec6bc; }}
QTabWidget::pane {{ background: {SURFACE}; border: 1px solid {BORDER}; }}
QTabBar::tab {{
    background: transparent; color: {SECONDARY}; border: none;
    border-bottom: 2px solid transparent; padding: 6px 12px;
}}
QTabBar::tab:selected {{ color: {ACCENT}; background: {SURFACE}; border-bottom-color: {ACCENT}; }}
QTabBar::tab:hover:!selected {{ background: #e4ede8; }}
QTabBar::close-button {{ image: url("{ICONS}/close.svg"); width: 12px; height: 12px; }}
QPlainTextEdit, QTextEdit {{ background: {SURFACE}; border: none; }}
QPlainTextEdit#LogOutput {{
    color: {SECONDARY}; font-family: Consolas, monospace; padding: 6px 10px;
}}
QStatusBar {{ background: #e6edeb; color: {SECONDARY}; border: none; padding: 1px 8px; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {SECONDARY}; padding: 0 6px; font-size: 8pt; }}
QGroupBox {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px;
    margin-top: 12px; padding: 8px; font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0 4px; color: {SECONDARY}; }}
QScrollBar:vertical, QScrollBar:horizontal {{ background: transparent; margin: 0; }}
QScrollBar:vertical {{ width: 10px; }}
QScrollBar:horizontal {{ height: 10px; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: #b8c7c1; border-radius: 3px; margin: 2px;
}}
QScrollBar::handle:vertical {{ min-height: 24px; }}
QScrollBar::handle:horizontal {{ min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: #223e36; color: white; border: none; padding: 4px; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    for role, color in {
        QPalette.ColorRole.Window: WORKSPACE,
        QPalette.ColorRole.WindowText: INK,
        QPalette.ColorRole.Base: SURFACE,
        QPalette.ColorRole.AlternateBase: "#f4f7f5",
        QPalette.ColorRole.Text: INK,
        QPalette.ColorRole.Button: SURFACE,
        QPalette.ColorRole.ButtonText: INK,
        QPalette.ColorRole.Highlight: SELECTED,
        QPalette.ColorRole.HighlightedText: INK,
        QPalette.ColorRole.PlaceholderText: MUTED,
        QPalette.ColorRole.ToolTipBase: "#223e36",
        QPalette.ColorRole.ToolTipText: SURFACE,
    }.items():
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setFont(QFont("Microsoft YaHei UI", 9))
    app.setStyleSheet(STYLE)

