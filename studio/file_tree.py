"""Workspace file tree."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QDir, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtWidgets import QFileSystemModel, QTreeView, QWidget

HIDDEN_DIRS = {
    ".git", ".idea", ".vscode", ".lvgl-studio", "__pycache__",
    "build", "build-studio", "build-debug", "build-selftest",
    "dist", "third_party",
}
ALLOWED_SUFFIXES = {
    ".c", ".h", ".cpp", ".hpp", ".cc", ".cxx", ".md", ".json",
    ".txt", ".cmake", ".py", ".ps1", ".bat", ".ui",
}
ALLOWED_NAMES = {"CMakeLists.txt", ".gitignore", "user.cmake"}


class SourceFilterProxy(QSortFilterProxyModel):
    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        index = model.index(source_row, 0, source_parent)
        if not index.isValid():
            return False
        name = model.fileName(index)
        if model.isDir(index):
            return name not in HIDDEN_DIRS and not name.startswith(".")
        return name in ALLOWED_NAMES or Path(name).suffix.lower() in ALLOWED_SUFFIXES


class WorkspaceTree(QTreeView):
    file_open_requested = Signal(Path)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._workspace: Path | None = None
        self._model = QFileSystemModel(self)
        self._model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files |
                              QDir.Filter.NoDotAndDotDot)
        self._model.setReadOnly(True)
        self._proxy = SourceFilterProxy(self)
        self._proxy.setSourceModel(self._model)
        self.setModel(self._proxy)
        self.setHeaderHidden(True)
        self.setAnimated(False)
        self.setIndentation(14)
        self.setUniformRowHeights(True)
        self.setSortingEnabled(False)
        for column in range(1, 4):
            self.setColumnHidden(column, True)
        self.doubleClicked.connect(self._on_double_click)

    @property
    def model(self) -> QFileSystemModel:
        return self._model

    def set_workspace(self, path: Path) -> None:
        self._workspace = path
        self._model.setRootPath(str(path))
        root = self._model.index(str(path))
        self.setRootIndex(self._proxy.mapFromSource(root))
        self.expand(self._proxy.mapFromSource(root))
        # Open the most useful folder by default.
        user_app = self._model.index(str(path / "user_app"))
        if user_app.isValid():
            mapped = self._proxy.mapFromSource(user_app)
            if mapped.isValid():
                self.expand(mapped)
        sample = self._model.index(str(path / "user_app" / "sample"))
        if sample.isValid():
            mapped = self._proxy.mapFromSource(sample)
            if mapped.isValid():
                self.expand(mapped)

    def expand_path(self, path: Path) -> None:
        index = self._model.index(str(path))
        if index.isValid():
            mapped = self._proxy.mapFromSource(index)
            if mapped.isValid():
                self.expand(mapped)
                self.scrollTo(mapped)

    def _on_double_click(self, proxy_index: QModelIndex) -> None:
        source = self._proxy.mapToSource(proxy_index)
        if self._model.isDir(source):
            return
        path = Path(self._model.filePath(source))
        if path.is_file():
            self.file_open_requested.emit(path)

    def path_for_index(self, index: QModelIndex) -> Path | None:
        source = self._proxy.mapToSource(index)
        if not source.isValid() or self._model.isDir(source):
            return None
        p = Path(self._model.filePath(source))
        return p if p.is_file() else None
