"""Window icon shared by the Studio toolbar and Windows executable."""
from __future__ import annotations

from PySide6.QtGui import QIcon

from .runtime import resource_root


def app_icon() -> QIcon:
    return QIcon(str(resource_root() / "packaging" / "lvgl_studio.ico"))
