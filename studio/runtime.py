"""Runtime paths for source and PyInstaller builds."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Repository root in source mode, PyInstaller's extraction root when frozen."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def default_workspace(root: Path | None = None) -> Path:
    """Reopen a previous portable workspace or start a layout under Documents."""
    if not is_frozen():
        return (root or resource_root()).resolve()

    public = os.environ.get("PUBLIC") or r"C:\Users\Public"
    for base in (Path(public) / "Documents", Path.home()):
        previous = base / "LVGL Studio" / "knob_project"
        if previous.is_dir():
            return previous
    documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
    return (Path(documents) if documents else Path.home()) / "LVGL Studio" / "布局工程"
