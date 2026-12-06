"""Main LVGL Studio window."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from PySide6.QtCore import QSize, QSignalBlocker, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QFont, QImage, QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
                               QPushButton, QSizePolicy, QSlider, QSplitter,
                               QStackedWidget, QTabWidget, QToolBar, QToolButton,
                               QVBoxLayout, QWidget)

from .build_service import BuildResult, BuildService
from .editor import CodeEditor
from .file_tree import WorkspaceTree
from .icons import app_icon
from .knob_events import EVENT_LABELS
from .knob_panel import KnobPanel
from .layout_dialog import LayoutDialog
from .layout_project import LayoutProject
from .new_project_dialog import NewProjectDialog
from .preview_process import PreviewProcess
from .preview_widget import PreviewWidget
from .project_template import create_knob_project
from .settings_dialog import SettingsDialog
from .settings_model import StudioSettings, load_settings, save_settings


class BuildThread(QThread):
    line = Signal(str)
    result = Signal(object)

    def __init__(self, service: BuildService, parent=None):
        super().__init__(parent)
        self._service = service

    def run(self) -> None:
        self.result.emit(self._service.build(self.line.emit))

    def cancel(self) -> None:
        self._service.cancel()


class MainWindow(QMainWindow):
    demo_build_started = Signal()
    _DEPTH_NAMES = {1: "I1", 8: "L8", 16: "RGB565", 24: "RGB888", 32: "ARGB8888"}

    def _depth_name(self) -> str:
        return self._DEPTH_NAMES.get(self._settings.display.color_depth, "?")

    def __init__(self, engine_root: Path, workspace: Path, parent=None):
        super().__init__(parent)
        self._engine_root = engine_root.resolve()
        self._workspace = workspace.resolve()
        self._settings: StudioSettings = load_settings(self._workspace)
        self._settings.workspace = str(self._workspace)
        self._tabs: dict[Path, CodeEditor] = {}
        self._tab_paths: dict[CodeEditor, Path] = {}
        self._build_thread: BuildThread | None = None
        self._build_service = BuildService(self._settings, self._engine_root, self._workspace)
        self._preview: PreviewProcess | None = None
        self._preview_fps = 0.0
        self._last_source_mtime = 0.0
        self._suppress_auto = False
        self._demo_mode = False
        self._layout_dialog: LayoutDialog | None = None
        self._layout_project: LayoutProject
        self._layout_reference = QImage()

        self.setWindowIcon(app_icon())
        self.setMinimumSize(960, 580)
        available = self.screen().availableGeometry()
        self.resize(min(1500, available.width() - 32), min(950, available.height() - 56))
        self.setWindowTitle("LVGL Studio")
        self._build_ui()
        self._build_actions()
        self._connect()
        self._apply_settings_to_ui()
        self._set_workspace(self._workspace, initial=True)
        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(800)
        self._auto_timer.timeout.connect(self._check_auto_reload)
        self._auto_timer.start()

    # ------------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        self._toolbar = QToolBar("主工具栏")
        self._toolbar.setMovable(False)
        self._toolbar.setIconSize(QSize(16, 16))
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self._toolbar)

        brand = QLabel("LVGL Studio")
        brand.setObjectName("Brand")
        mark = QLabel()
        mark.setPixmap(self.windowIcon().pixmap(QSize(26, 26)))
        self._toolbar.addWidget(mark)
        self._toolbar.addWidget(brand)
        self._alignment_btn = QPushButton("布局对齐")
        self._alignment_btn.setProperty("primary", True)
        self._alignment_btn.setToolTip("按设计底片对齐素材并复制坐标（Ctrl+Shift+D）")
        self._alignment_btn.clicked.connect(self.open_layout_alignment)
        self._toolbar.addWidget(self._alignment_btn)

        self._build_btn = QPushButton("编译并预览")
        self._build_btn.setToolTip("编译当前工程并启动 LVGL 预览（Ctrl+B）")
        self._build_btn.clicked.connect(self.trigger_build)
        self._toolbar.addWidget(self._build_btn)

        self._stop_btn = QPushButton("停止")
        self._stop_btn.setProperty("quiet", True)
        self._stop_btn.setToolTip("停止当前编译或预览（Shift+F5）")
        self._stop_btn.clicked.connect(self.stop_all)
        self._toolbar.addWidget(self._stop_btn)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._toolbar.addWidget(spacer)

        self._new_btn = QPushButton("新建工程")
        self._new_btn.setProperty("quiet", True)
        self._new_btn.setToolTip("新建旋钮工程（Ctrl+Shift+N）")
        self._new_btn.clicked.connect(self.new_project)
        self._toolbar.addWidget(self._new_btn)

        self._open_btn = QPushButton("打开工程")
        self._open_btn.setProperty("quiet", True)
        self._open_btn.clicked.connect(self.open_folder)
        self._toolbar.addWidget(self._open_btn)

        self._settings_btn = QToolButton()
        self._settings_btn.setText("设置")
        self._settings_btn.setToolTip("打开设置（Ctrl+,）")
        self._settings_btn.clicked.connect(self.open_settings)
        self._toolbar.addWidget(self._settings_btn)

        self._top_split = QSplitter(Qt.Orientation.Horizontal)
        self._top_split.setChildrenCollapsible(False)

        self._tree = WorkspaceTree()
        self._tree.setMinimumWidth(180)
        project_panel = QFrame()
        project_panel.setObjectName("ProjectPanel")
        files = QVBoxLayout(project_panel)
        files.setContentsMargins(10, 10, 10, 8)
        files_title = QLabel("工程文件")
        files_title.setObjectName("SectionTitle")
        files.addWidget(files_title)
        files.addWidget(self._tree)
        self._top_split.addWidget(project_panel)

        self._editor_stack = QStackedWidget()
        self._welcome = QLabel(
            "从左侧工程树打开 C 文件，或点击「布局对齐」开始排版。")
        self._welcome.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._welcome.setStyleSheet("color: #6b7280; font-size: 11pt;")
        self._welcome.setWordWrap(True)
        self._editor_stack.addWidget(self._welcome)

        self._tab_widget = QTabWidget()
        self._tab_widget.setTabsClosable(True)
        self._tab_widget.setMovable(True)
        self._tab_widget.setDocumentMode(True)
        self._tab_widget.tabCloseRequested.connect(self._close_tab)
        self._tab_widget.currentChanged.connect(self._on_tab_changed)
        self._editor_stack.addWidget(self._tab_widget)
        self._top_split.addWidget(self._editor_stack)

        self._preview_panel = QFrame()
        self._preview_panel.setObjectName("PreviewPanel")
        preview_layout = QVBoxLayout(self._preview_panel)
        preview_layout.setContentsMargins(12, 10, 12, 10)
        preview_layout.setSpacing(8)
        header = QHBoxLayout()
        header.setContentsMargins(4, 2, 4, 2)
        preview_title = QLabel("设备预览")
        preview_title.setObjectName("PreviewTitle")
        self._preview_meta = QLabel("800x480 · RGB565 · 20 fps target")
        self._preview_meta.setObjectName("PreviewMeta")
        self._screenshot_btn = QToolButton()
        self._screenshot_btn.setText("截图")
        self._screenshot_btn.setToolTip("将当前 LVGL 帧保存为 PNG")
        self._screenshot_btn.clicked.connect(self.save_preview_screenshot)
        self._restart_btn = QToolButton()
        self._restart_btn.setText("重新预览")
        self._restart_btn.setToolTip("运行已编译的预览程序，首次运行时先编译")
        self._restart_btn.clicked.connect(self.restart_preview)
        header.addWidget(preview_title)
        header.addSpacing(8)
        header.addWidget(self._preview_meta)
        header.addStretch(1)
        header.addWidget(self._screenshot_btn)
        header.addWidget(self._restart_btn)
        preview_layout.addLayout(header)

        self._preview_widget = PreviewWidget()
        self._preview_widget.frame_size_changed.connect(self._update_reference_overlay)
        preview_layout.addWidget(self._preview_widget, 1)
        self._add_reference_controls(preview_layout)
        self._knob_panel = KnobPanel()
        self._knob_panel.knob_event.connect(self.send_knob_event)
        preview_layout.addWidget(self._knob_panel)
        self._top_split.addWidget(self._preview_panel)
        self._top_split.setStretchFactor(0, 0)
        self._top_split.setStretchFactor(1, 1)
        self._top_split.setStretchFactor(2, 1)
        self._top_split.setSizes([210, 660, 590])

        self._bottom_tabs = QTabWidget()
        self._bottom_tabs.setObjectName("BottomTabs")
        self._build_log = self._make_log_widget()
        self._runtime_log = self._make_log_widget()
        self._bottom_tabs.addTab(self._build_log, "编译输出")
        self._bottom_tabs.addTab(self._runtime_log, "运行日志")

        self._vertical_split = QSplitter(Qt.Orientation.Vertical)
        self._vertical_split.setChildrenCollapsible(False)
        self._vertical_split.addWidget(self._top_split)
        self._vertical_split.addWidget(self._bottom_tabs)
        self._vertical_split.setStretchFactor(0, 4)
        self._vertical_split.setStretchFactor(1, 1)
        self._vertical_split.setSizes([730, 170])
        self._vertical_split.setHandleWidth(7)
        self._top_split.setHandleWidth(7)
        workspace = QWidget()
        content = QVBoxLayout(workspace)
        content.setContentsMargins(10, 8, 10, 8)
        content.addWidget(self._vertical_split)
        self.setCentralWidget(workspace)

        status = self.statusBar()
        status.setSizeGripEnabled(False)
        self._build_status = QLabel("就绪")
        self._preview_state = QLabel("预览已停止")
        self._resolution_status = QLabel("800x480 · RGB565")
        self._fps_status = QLabel("0 fps")
        self._cursor_status = QLabel("Ln 1, Col 1")
        for widget in (self._build_status, self._preview_state,
                       self._resolution_status, self._fps_status,
                       self._cursor_status):
            status.addPermanentWidget(widget)
        status.showMessage("LVGL Studio 已就绪", 3000)

    def _make_log_widget(self) -> QPlainTextEdit:
        widget = QPlainTextEdit()
        widget.setReadOnly(True)
        widget.setMaximumBlockCount(6000)
        widget.setFont(QFont("Consolas", 9))
        widget.setObjectName("LogOutput")
        return widget

    def _build_actions(self) -> None:
        self._act_build = QAction("编译并预览", self)
        self._act_build.setShortcut(QKeySequence("Ctrl+B"))
        self._act_build.triggered.connect(self.trigger_build)

        self._act_alignment = QAction("布局对齐…", self)
        self._act_alignment.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self._act_alignment.triggered.connect(self.open_layout_alignment)

        self._act_stop = QAction("停止", self)
        self._act_stop.setShortcut(QKeySequence("Shift+F5"))
        self._act_stop.triggered.connect(self.stop_all)

        self._act_new = QAction("新建工程…", self)
        self._act_new.setShortcut(QKeySequence("Ctrl+Shift+N"))
        self._act_new.triggered.connect(self.new_project)

        self._act_open = QAction("打开工程…", self)
        self._act_open.setShortcut(QKeySequence("Ctrl+K, Ctrl+O"))
        self._act_open.triggered.connect(self.open_folder)

        self._act_save = QAction("保存", self)
        self._act_save.setShortcut(QKeySequence.StandardKey.Save)
        self._act_save.triggered.connect(self.save_current)

        self._act_save_all = QAction("全部保存", self)
        self._act_save_all.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self._act_save_all.triggered.connect(self.save_all)

        self._act_settings = QAction("设置…", self)
        self._act_settings.setShortcut(QKeySequence("Ctrl+,"))
        self._act_settings.triggered.connect(self.open_settings)

        self._act_screenshot = QAction("保存预览截图", self)
        self._act_screenshot.setShortcut(QKeySequence("Ctrl+Alt+S"))
        self._act_screenshot.triggered.connect(self.save_preview_screenshot)

        self._act_clear_logs = QAction("清空日志", self)
        self._act_clear_logs.triggered.connect(self._clear_logs)

        self._act_exit = QAction("退出", self)
        self._act_exit.triggered.connect(self.close)

        self._act_about = QAction("关于 LVGL Studio", self)
        self._act_about.triggered.connect(self._about)

        menubar = self.menuBar()
        file_menu = menubar.addMenu("文件(&F)")
        file_menu.addAction(self._act_new)
        file_menu.addAction(self._act_open)
        file_menu.addSeparator()
        file_menu.addAction(self._act_save)
        file_menu.addAction(self._act_save_all)
        file_menu.addSeparator()
        file_menu.addAction(self._act_exit)
        build_menu = menubar.addMenu("编译(&B)")
        build_menu.addAction(self._act_build)
        build_menu.addAction(self._act_stop)
        build_menu.addSeparator()
        build_menu.addAction(self._act_settings)
        tools_menu = menubar.addMenu("工具(&T)")
        tools_menu.addAction(self._act_alignment)
        view_menu = menubar.addMenu("视图(&V)")
        view_menu.addAction(self._act_clear_logs)
        view_menu.addAction(self._act_screenshot)
        help_menu = menubar.addMenu("帮助(&H)")
        help_menu.addAction(self._act_about)
        for action in (self._act_new, self._act_build, self._act_stop,
                       self._act_alignment,
                       self._act_save, self._act_save_all, self._act_settings,
                       self._act_screenshot):
            self.addAction(action)

    def _connect(self) -> None:
        self._tree.file_open_requested.connect(self.open_file)
        self._preview_widget.mouse_moved.connect(self._on_preview_mouse_move)
        self._preview_widget.mouse_pressed.connect(self._on_preview_mouse_pressed)
        self._preview_widget.mouse_released.connect(self._on_preview_mouse_released)
        self._preview_widget.wheel_delta.connect(self._on_preview_wheel)

    # ------------------------------------------------------------- workspace
    def new_project(self) -> None:
        if not self._maybe_save_all():
            return
        dialog = NewProjectDialog(self, self._workspace.parent)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        target = dialog.project_path()
        template = self._engine_root / "templates" / "knob_app"
        if not template.is_dir():
            QMessageBox.critical(self, "Template missing",
                                 f"找不到旋钮模板目录：\n{template}")
            return
        created = not target.exists()
        if not self._flush_layout():
            return
        try:
            self.stop_all()
            create_knob_project(template, target)
            self._set_workspace(target)
            self._append_build_log(f"[studio] new project: {target}\n")
        except OSError as exc:
            if created:
                shutil.rmtree(target, ignore_errors=True)
            QMessageBox.critical(self, "New project failed", str(exc))

    def _set_workspace(self, workspace: Path, initial: bool = False) -> None:
        if self._layout_dialog is not None:
            self._layout_dialog.close()
            self._layout_dialog.deleteLater()
            self._layout_dialog = None
        self._workspace = workspace.resolve()
        self._layout_project = LayoutProject(self._workspace)
        self._reference_enabled.setChecked(False)
        self._refresh_reference_pages()
        self._settings = load_settings(self._workspace)
        self._settings.workspace = str(self._workspace)
        self._build_service = BuildService(self._settings, self._engine_root, self._workspace)
        self._tree.set_workspace(self._workspace)
        self._apply_settings_to_ui()
        self.setWindowTitle(f"LVGL Studio - {self._workspace.name}")
        self._preview_meta.setText(
            f"{self._settings.display.width}x{self._settings.display.height} · "
            f"{self._depth_name()} · "
            f"{self._settings.preview.fps} fps target")
        if not initial:
            self._close_all_tabs(force=True)
        self._last_source_mtime = self._latest_mtime()
        self._build_status.setText("就绪")
        self._preview_state.setText("预览已停止")
        self._knob_panel.set_active(False)
        self._append_build_log(f"Workspace: {self._workspace}\n")

        if self._tab_widget.count() == 0:
            for relative in ("user_app/sample/app_ui.c",
                             "ui_main_menu.c", "app_ui.c"):
                candidate = self._workspace / relative
                if candidate.is_file():
                    QTimer.singleShot(0, lambda p=candidate: self.open_file(p))
                    break

    def open_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "打开工程", str(self._workspace))
        if not path:
            return
        if not self._maybe_save_all() or not self._flush_layout():
            return
        self.stop_all()
        self._set_workspace(Path(path))

    def _add_reference_controls(self, preview_layout: QVBoxLayout) -> None:
        self._reference_enabled = QCheckBox("叠加底片")
        self._reference_enabled.toggled.connect(self._update_reference_overlay)
        self._reference_pages = QComboBox()
        self._reference_pages.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._reference_pages.setMinimumContentsLength(10)
        self._reference_pages.setPlaceholderText("尚无底片")
        self._reference_pages.currentIndexChanged.connect(self._load_preview_reference)
        self._reference_opacity = QSlider(Qt.Orientation.Horizontal)
        self._reference_opacity.setRange(0, 100)
        self._reference_opacity.setValue(50)
        self._reference_opacity.setFixedWidth(76)
        self._reference_opacity.setAccessibleName("预览底片透明度")
        self._reference_opacity.valueChanged.connect(self._update_reference_overlay)
        self._reference_percent = QLabel("50%")
        self._reference_status = QLabel()
        self._reference_status.setObjectName("PreviewMeta")
        self._reference_status.setWordWrap(True)
        row = QHBoxLayout()
        for widget in (self._reference_enabled, self._reference_pages,
                       self._reference_opacity, self._reference_percent):
            row.addWidget(widget)
        row.addStretch(1)
        preview_layout.addLayout(row)
        preview_layout.addWidget(self._reference_status)

    def open_layout_alignment(self) -> None:
        if self._layout_project.load_error:
            QMessageBox.warning(self, "无法打开布局", self._layout_project.load_error)
            return
        if self._layout_dialog is None:
            dialog = LayoutDialog(self._layout_project, self._settings, self)
            dialog.references_changed.connect(self._refresh_reference_pages)
            self._layout_dialog = dialog
        else:
            self._layout_dialog.update_settings(self._settings)
        self._layout_dialog.show()
        self._layout_dialog.raise_()
        self._layout_dialog.activateWindow()

    def _flush_layout(self) -> bool:
        if self._layout_dialog is None or self._layout_dialog.flush():
            return True
        self.open_layout_alignment()
        return False

    def _refresh_reference_pages(self) -> None:
        current = self._reference_pages.currentData()
        with QSignalBlocker(self._reference_pages):
            self._reference_pages.clear()
            for page in self._layout_project.pages:
                if page.reference:
                    self._reference_pages.addItem(page.name, page.id)
            index = self._reference_pages.findData(current)
            self._reference_pages.setCurrentIndex(index if index >= 0 else 0)
        available = self._reference_pages.count() > 0
        self._reference_enabled.setEnabled(available)
        self._reference_pages.setEnabled(available)
        self._reference_opacity.setEnabled(available)
        self._load_preview_reference()

    def _load_preview_reference(self, *_args) -> None:
        page_id = self._reference_pages.currentData()
        page = next((page for page in self._layout_project.pages if page.id == page_id), None)
        self._layout_reference = self._layout_project.reference_image(page) if page else QImage()
        self._update_reference_overlay()

    def _update_reference_overlay(self, *_args) -> None:
        image = self._layout_reference
        opacity = self._reference_opacity.value()
        self._reference_percent.setText(f"{opacity}%")
        status = ""
        if self._reference_enabled.isChecked():
            frame = self._preview_widget.image()
            if image.isNull():
                status = "无法读取所选页面的底片"
            elif frame is None:
                status = "等待 LVGL 预览帧"
            elif image.size() != frame.size():
                status = (f"暂停叠加 · 底片 {image.width()}×{image.height()}，"
                          f"预览 {frame.width()}×{frame.height()}")
        else:
            image = QImage()
        self._reference_status.setText(status)
        self._reference_status.setVisible(bool(status))
        self._reference_status.setVisible(bool(status))
        self._preview_widget.set_reference_overlay(image if not status else QImage(), opacity)

    # ---------------------------------------------------------------- actions
    def trigger_build(self) -> None:
        if self._build_thread is not None and self._build_thread.isRunning():
            return
        if not self._maybe_save_all():
            return
        # Windows cannot replace a running executable. Stop the preview before
        # relinking lvgl_preview.exe; it is restarted on a successful build.
        if self._preview is not None:
            self._append_build_log("[studio] stopping preview before build...\n")
            self._stop_preview()
        self._settings.workspace = str(self._workspace)
        self._build_service = BuildService(self._settings, self._engine_root, self._workspace)
        self._build_btn.setEnabled(False)
        self._build_status.setText("正在编译…")
        self._build_status.setStyleSheet("")
        self._build_log.clear()
        self._append_build_log(
            f"===== Build & Preview {time.strftime('%H:%M:%S')} =====\n")
        self._suppress_auto = True
        self._build_thread = BuildThread(self._build_service, self)
        self._build_thread.line.connect(self._append_build_log)
        self._build_thread.result.connect(self._on_build_result)
        self._build_thread.finished.connect(self._on_build_thread_finished)
        self._build_thread.start()
        self.demo_build_started.emit()

    def stop_all(self) -> None:
        if self._build_thread is not None and self._build_thread.isRunning():
            self._append_build_log("[studio] stopping build...\n")
            self._build_thread.cancel()
            self._build_thread.wait(2000)
        self._stop_preview()
        self._build_btn.setEnabled(True)
        self._build_status.setText("已停止")
        self._preview_state.setText("预览已停止")

    def _on_build_result(self, result: BuildResult) -> None:
        if result.success:
            self._build_status.setText(f"编译完成 · {result.duration:.1f} 秒")
            self._build_status.setStyleSheet("color: #16634e;")
            self._append_build_log(
                f"[studio] Build succeeded in {result.duration:.1f}s\n")
            self._last_source_mtime = self._latest_mtime()
            self._start_preview()
        else:
            self._build_status.setText("编译失败")
            self._build_status.setStyleSheet("color: #993f37;")
            self._append_build_log("[studio] Build failed; keeping the old preview.\n")
            self._bottom_tabs.setCurrentWidget(self._build_log)
        self._build_btn.setEnabled(True)
        self._suppress_auto = False

    def _on_build_thread_finished(self) -> None:
        if self._build_thread is not None:
            self._build_thread.deleteLater()
            self._build_thread = None
        self._build_btn.setEnabled(True)

    # ---------------------------------------------------------------- preview
    def _start_preview(self) -> None:
        self._stop_preview()
        preview_exe = self._build_service.preview_exe
        if not preview_exe.is_file():
            self._append_runtime_log(f"[studio] preview executable not found: {preview_exe}\n")
            self._preview_state.setText("找不到预览程序")
            return
        self._preview = PreviewProcess(preview_exe, self._workspace, self)
        self._preview.frame_ready.connect(self._on_frame)
        self._preview.log_line.connect(self._append_runtime_log)
        self._preview.state_changed.connect(self._on_preview_state)
        self._preview.error.connect(self._on_preview_error)
        self._preview.fps_changed.connect(self._on_fps)
        self._preview_state.setText("预览启动中…")
        self._knob_panel.set_active(False)
        self._preview.start(self._settings.display.width,
                            self._settings.display.height,
                            self._settings.preview.fps)

    def _stop_preview(self) -> None:
        if self._preview is not None:
            self._preview.stop()
            self._preview.deleteLater()
            self._preview = None
        self._preview_widget.clear_image()
        self._preview_state.setText("预览已停止")
        self._knob_panel.set_active(False)
        self._fps_status.setText("0 fps")

    def restart_preview(self) -> None:
        if self._build_service.preview_exe.is_file():
            self._start_preview()
        else:
            self.trigger_build()

    def _on_frame(self, image) -> None:
        self._preview_widget.set_image(image)
        self._preview_meta.setText(
            f"{image.width()}x{image.height()} · "
            f"{self._depth_name()} · "
            f"{self._settings.preview.fps} fps target")

    def _on_preview_state(self, state: str) -> None:
        labels = {
            "starting": "预览启动中…",
            "running": "预览运行中",
            "stopped": "预览已停止",
            "error": "预览出错",
        }
        text = labels.get(state, f"Preview: {state}")
        self._preview_state.setText(text)
        self._knob_panel.set_active(state == "running")

    def _on_preview_error(self, message: str) -> None:
        self._append_runtime_log(f"[studio] {message}\n")
        self._preview_state.setText("预览出错")
        self._knob_panel.set_active(False)
        self._bottom_tabs.setCurrentWidget(self._runtime_log)

    def _on_fps(self, fps: float) -> None:
        self._preview_fps = fps
        self._fps_status.setText(f"{fps:.0f} fps")

    def _on_preview_mouse_move(self, x: int, y: int) -> None:
        if self._preview:
            self._preview.send_mouse_move(x, y)

    def _on_preview_mouse_pressed(self, x: int, y: int) -> None:
        if self._preview:
            self._preview.send_mouse_button(True, x, y)

    def _on_preview_mouse_released(self, x: int, y: int) -> None:
        if self._preview:
            self._preview.send_mouse_button(False, x, y)

    def _on_preview_wheel(self, delta: int) -> None:
        if self._preview:
            self._preview.send_wheel(delta)

    def send_knob_event(self, event: int) -> None:
        if self._preview is None:
            return
        self._preview.send_knob_event(event)
        name = EVENT_LABELS.get(event, str(event))
        self._append_runtime_log(f"[knob] {name}\n")

    def save_preview_screenshot(self) -> None:
        image = self._preview_widget.image()
        if image is None or image.isNull():
            self._append_runtime_log("[studio] no preview image to save\n")
            return
        folder = self._workspace / "screenshots"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"preview_{time.strftime('%Y%m%d_%H%M%S')}.png"
        if image.save(str(path), "PNG"):
            self._append_runtime_log(f"[studio] screenshot saved: {path}\n")
        else:
            self._append_runtime_log(f"[studio] failed to save screenshot: {path}\n")

    # ---------------------------------------------------------------- settings
    def _apply_settings_to_ui(self) -> None:
        s = self._settings
        self._preview_widget.set_fit(s.display.fit)
        self._preview_widget.set_zoom(s.display.zoom)
        self._preview_widget.set_device_frame(s.preview.device_frame)
        self._preview_widget.set_frame_shape(s.preview.frame_shape)
        self._preview_widget.set_show_coords(s.preview.show_coords)
        self._preview_widget.set_background(s.display.background)
        self._preview_meta.setText(
            f"{s.display.width}x{s.display.height} · "
            f"{self._depth_name()} · "
            f"{s.preview.fps} fps target")
        self._resolution_status.setText(
            f"{s.display.width}x{s.display.height} · "
            f"{self._depth_name()}")

    def open_settings(self) -> None:
        dialog = SettingsDialog(self._settings, self._workspace,
                                self._engine_root, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_settings = dialog.result_settings
        old_fp = self._settings.build_fingerprint()
        new_fp = new_settings.build_fingerprint()
        self._settings = new_settings
        if self._layout_dialog is not None:
            self._layout_dialog.update_settings(new_settings)
        self._settings.workspace = str(self._workspace)
        save_settings(self._settings)
        self._build_service = BuildService(self._settings, self._engine_root, self._workspace)
        self._apply_settings_to_ui()
        self._append_build_log("[studio] settings saved\n")
        if new_fp != old_fp:
            self.trigger_build()
        else:
            self._last_source_mtime = self._latest_mtime()
            if self._preview is not None:
                self._start_preview()
            elif self._build_service.preview_exe.is_file():
                self._start_preview()

    # ----------------------------------------------------------------- editing
    def open_file(self, path: Path) -> None:
        path = path.resolve()
        if path in self._tabs:
            editor = self._tabs[path]
            self._tab_widget.setCurrentWidget(editor)
            self._editor_stack.setCurrentWidget(self._tab_widget)
            return
        editor = CodeEditor()
        try:
            editor.load_file(path)
        except OSError as exc:
            self._append_runtime_log(f"[studio] cannot open {path}: {exc}\n")
            return
        self._tabs[path] = editor
        self._tab_paths[editor] = path
        self._tree.expand_path(path.parent)
        index = self._tab_widget.addTab(editor, path.name)
        self._tab_widget.setTabToolTip(index, str(path))
        self._tab_widget.setCurrentIndex(index)
        self._editor_stack.setCurrentWidget(self._tab_widget)
        editor.document().modificationChanged.connect(
            lambda modified, p=path: self._update_tab_title(p))
        editor.cursorPositionChanged.connect(self._update_cursor_status)
        self._update_cursor_status()

    def _update_tab_title(self, path: Path) -> None:
        editor = self._tabs.get(path)
        if editor is None:
            return
        index = self._tab_widget.indexOf(editor)
        if index >= 0:
            star = " *" if editor.document().isModified() else ""
            self._tab_widget.setTabText(index, path.name + star)

    def _close_tab(self, index: int) -> None:
        editor = self._tab_widget.widget(index)
        if not isinstance(editor, CodeEditor):
            return
        path = self._tab_paths.get(editor)
        if editor.document().isModified():
            answer = QMessageBox.question(
                self, "Unsaved changes",
                f"{path.name if path else 'File'} has unsaved changes. Save it?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard |
                QMessageBox.StandardButton.Cancel)
            if answer == QMessageBox.StandardButton.Cancel:
                return
            if answer == QMessageBox.StandardButton.Save:
                if not editor.save_file():
                    return
        self._tab_widget.removeTab(index)
        if path:
            self._tabs.pop(path, None)
        self._tab_paths.pop(editor, None)
        editor.deleteLater()
        if self._tab_widget.count() == 0:
            self._editor_stack.setCurrentWidget(self._welcome)

    def _close_all_tabs(self, force: bool = False) -> None:
        if not force and not self._maybe_save_all():
            return
        while self._tab_widget.count() > 0:
            widget = self._tab_widget.widget(0)
            self._tab_widget.removeTab(0)
            if isinstance(widget, CodeEditor):
                path = self._tab_paths.pop(widget, None)
                if path:
                    self._tabs.pop(path, None)
            widget.deleteLater()
        self._editor_stack.setCurrentWidget(self._welcome)

    def _on_tab_changed(self, _index: int) -> None:
        self._update_cursor_status()

    def _update_cursor_status(self) -> None:
        editor = self._tab_widget.currentWidget()
        if isinstance(editor, CodeEditor):
            pos = editor.textCursor()
            self._cursor_status.setText(
                f"Ln {pos.blockNumber() + 1}, Col {pos.positionInBlock() + 1}")
        else:
            self._cursor_status.setText("Ln 1, Col 1")

    def save_current(self) -> bool:
        editor = self._tab_widget.currentWidget()
        if not isinstance(editor, CodeEditor):
            return True
        try:
            ok = editor.save_file()
        except OSError as exc:
            QMessageBox.critical(self, "Save failed", str(exc))
            return False
        if ok and editor.file_path:
            self._update_tab_title(editor.file_path)
        return ok

    def save_all(self) -> bool:
        for path, editor in list(self._tabs.items()):
            if editor.document().isModified():
                try:
                    if not editor.save_file():
                        return False
                except OSError as exc:
                    QMessageBox.critical(self, "Save failed", f"{path}\n{exc}")
                    return False
                self._update_tab_title(path)
        return True

    def _maybe_save_all(self) -> bool:
        modified = [(p, e) for p, e in self._tabs.items() if e.document().isModified()]
        if not modified:
            return True
        answer = QMessageBox.question(
            self, "Save modified files",
            "There are unsaved changes. Save all files before continuing?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard |
            QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            return self.save_all()
        return True

    # ------------------------------------------------------------------- logs
    def _append_build_log(self, text: str) -> None:
        if not text:
            return
        for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            if line:
                self._build_log.appendPlainText(line)
        self._build_log.verticalScrollBar().setValue(
            self._build_log.verticalScrollBar().maximum())

    def _append_runtime_log(self, text: str) -> None:
        if not text:
            return
        stamp = time.strftime("%H:%M:%S")
        for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            if line:
                self._runtime_log.appendPlainText(f"[{stamp}] {line}")
        self._runtime_log.verticalScrollBar().setValue(
            self._runtime_log.verticalScrollBar().maximum())

    def _clear_logs(self) -> None:
        self._build_log.clear()
        self._runtime_log.clear()

    # ------------------------------------------------------------- auto reload
    def _latest_mtime(self) -> float:
        try:
            user_dir = self._settings.user_source_dir(self._workspace).resolve()
            build_dir = self._settings.build_directory(self._workspace).resolve()
        except Exception:
            return 0.0
        if not user_dir.is_dir():
            return 0.0
        generated_parts = {
            ".git", ".lvgl-studio", "__pycache__", "build", "build-studio",
            "build-debug", "build-selftest", "dist", "third_party",
            "CMakeFiles",
        }
        latest = 0.0
        for path in user_dir.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in (".c", ".h", ".cpp", ".hpp"):
                continue
            try:
                resolved = path.resolve()
                if resolved == build_dir or build_dir in resolved.parents:
                    continue
                try:
                    relative = resolved.relative_to(user_dir)
                except ValueError:
                    continue
                if any(part in generated_parts for part in relative.parts):
                    continue
                latest = max(latest, resolved.stat().st_mtime)
            except OSError:
                pass
        return latest

    def _check_auto_reload(self) -> None:
        if not self._settings.preview.auto_reload or self._suppress_auto:
            return
        if self._build_thread is not None and self._build_thread.isRunning():
            return
        latest = self._latest_mtime()
        if latest > self._last_source_mtime + 0.001:
            self._last_source_mtime = latest
            self._append_build_log("[studio] source change detected; rebuilding...\n")
            self.trigger_build()

    # ------------------------------------------------------------------- misc
    def _about(self) -> None:
        QMessageBox.about(
            self, "关于 LVGL Studio",
            "<b>LVGL Studio</b><br>"
            "A VS Code-style LVGL 9.2 C preview host.<br><br>"
            "Left: workspace/editor - Right: live LVGL preview<br>"
            "Native C preview engine, no Emscripten required.")

    def set_demo_mode(self, enabled: bool) -> None:
        self._demo_mode = enabled

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._maybe_save_all() or not self._flush_layout():
            event.ignore()
            return
        if self._layout_dialog is not None:
            self._layout_dialog.close()
        self._auto_timer.stop()
        if self._build_thread is not None and self._build_thread.isRunning():
            self._build_thread.cancel()
            self._build_thread.wait(2000)
        self._stop_preview()
        event.accept()
