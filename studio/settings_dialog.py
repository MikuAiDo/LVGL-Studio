"""Categorized settings dialog for LVGL Studio."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QScrollArea,
                               QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from .settings_model import (COLOR_DEPTHS, DEFAULT_FONTS, FONT_KEYS, FRAME_SHAPES,
                             LOG_LEVELS, StudioSettings, WIDGET_KEYS)


class SettingsDialog(QDialog):
    def __init__(self, settings: StudioSettings, workspace: Path,
                 engine_root: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("LVGL Studio Settings")
        self.setModal(True)
        self.resize(760, 620)
        self._workspace = workspace
        self._engine_root = engine_root
        self._original = settings.clone()
        self._settings = settings.clone()
        self._build_ui()
        self._load(self._settings)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(8)

        title = QLabel("Settings")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        hint = QLabel(
            "显示尺寸、FPS、预览外观即时生效；色深、LVGL 内存/字体/widget 与构建参数需要重新编译。"
        )
        hint.setObjectName("DialogHint")
        layout.addWidget(hint)

        tabs = QTabWidget()
        tabs.addTab(self._display_tab(), "Display")
        tabs.addTab(self._lvgl_tab(), "LVGL")
        tabs.addTab(self._build_tab(), "Build")
        tabs.addTab(self._preview_tab(), "Preview")
        tabs.addTab(self._advanced_tab(), "Advanced")
        layout.addWidget(tabs, 1)

        buttons = QDialogButtonBox()
        self._restore_btn = buttons.addButton("Restore Defaults",
                                              QDialogButtonBox.ButtonRole.ResetRole)
        cancel = buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
        apply = buttons.addButton(QDialogButtonBox.StandardButton.Apply)
        apply.setProperty("primary", True)
        apply.setText("Apply")
        self._restore_btn.clicked.connect(self._restore_defaults)
        cancel.clicked.connect(self.reject)
        apply.clicked.connect(self._apply)
        layout.addWidget(buttons)

    # ------------------------------------------------------------------ tabs
    def _form(self) -> QFormLayout:
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        return form

    def _display_tab(self) -> QWidget:
        page = QWidget()
        form = self._form()
        self.width_spin = QSpinBox()
        self.width_spin.setRange(64, 4096)
        self.width_spin.setSuffix(" px")
        self.height_spin = QSpinBox()
        self.height_spin.setRange(64, 4096)
        self.height_spin.setSuffix(" px")
        self.depth_combo = QComboBox()
        for depth, label in COLOR_DEPTHS.items():
            self.depth_combo.addItem(label, depth)
        self.depth_combo.setToolTip(
            "LVGL LV_COLOR_DEPTH。图片素材自身的颜色格式由 LVGL image converter 决定，"
            "与这里的显示色深独立。")
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(1, 60)
        self.fps_spin.setSuffix(" fps")
        self.fps_spin.setToolTip("目标预览帧率；实际帧率显示在 Studio 状态栏。")
        self.zoom_combo = QComboBox()
        for zoom in (1, 2, 3, 4):
            self.zoom_combo.addItem(f"{zoom}x", zoom)
        self.zoom_combo.setToolTip("固定像素缩放；窗口变大时不会自动拉伸。")
        self.fit_check = QCheckBox("适应窗口缩放（覆盖固定缩放）")
        self.show_fps_check = QCheckBox("在预览上显示 FPS")
        self.background_edit = QLineEdit()
        self.background_edit.setPlaceholderText("#101418")
        form.addRow("宽度", self.width_spin)
        form.addRow("高度", self.height_spin)
        form.addRow("色深", self.depth_combo)
        form.addRow("预览 FPS", self.fps_spin)
        form.addRow("预览缩放", self.zoom_combo)
        form.addRow("", self.fit_check)
        form.addRow("", self.show_fps_check)
        form.addRow("预览背景", self.background_edit)
        page.setLayout(form)
        return page

    def _lvgl_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 8, 0, 0)

        general = QGroupBox("Memory and Logging")
        form = self._form()
        self.mem_spin = QSpinBox()
        self.mem_spin.setRange(256, 262144)
        self.mem_spin.setSuffix(" KB")
        self.log_check = QCheckBox("启用 LVGL 日志")
        self.log_level_combo = QComboBox()
        self.log_level_combo.addItems(LOG_LEVELS)
        self.default_font_combo = QComboBox()
        self.default_font_combo.addItems(DEFAULT_FONTS)
        form.addRow("LVGL 内存", self.mem_spin)
        form.addRow("", self.log_check)
        form.addRow("日志级别", self.log_level_combo)
        form.addRow("默认字体", self.default_font_combo)
        general.setLayout(form)
        layout.addWidget(general)

        font_group = QGroupBox("Montserrat Fonts")
        font_layout = QGridLayout(font_group)
        self.font_checks: dict[str, QCheckBox] = {}
        for i, key in enumerate(FONT_KEYS):
            cb = QCheckBox(f"Montserrat {key}")
            self.font_checks[key] = cb
            font_layout.addWidget(cb, i // 2, i % 2)
        layout.addWidget(font_group)

        widget_group = QGroupBox("Widgets")
        widget_layout = QGridLayout(widget_group)
        self.widget_checks: dict[str, QCheckBox] = {}
        for i, key in enumerate(WIDGET_KEYS):
            cb = QCheckBox(key)
            self.widget_checks[key] = cb
            widget_layout.addWidget(cb, i // 3, i % 3)
        layout.addWidget(widget_group)
        layout.addStretch(1)
        return page

    def _build_tab(self) -> QWidget:
        page = QWidget()
        form = self._form()
        self.user_dir_edit = QLineEdit()
        self.user_dir_edit.setPlaceholderText("user_app")
        self.user_dir_btn = QPushButton("浏览…")
        self.user_dir_btn.clicked.connect(lambda: self._browse_dir(self.user_dir_edit))
        self.entry_edit = QLineEdit()
        self.entry_edit.setPlaceholderText("app_ui_init")
        self.sample_check = QCheckBox("编译内置示例 UI")
        self.hal_check = QCheckBox("提供 HAL_GetTick/HAL_Delay 默认桩")
        self.build_type_combo = QComboBox()
        self.build_type_combo.addItems(["Release", "Debug", "RelWithDebInfo"])
        self.gcc_edit = QLineEdit()
        self.gxx_edit = QLineEdit()
        self.cmake_edit = QLineEdit()
        self.ninja_edit = QLineEdit()
        self.gcc_btn = QPushButton("浏览…")
        self.gxx_btn = QPushButton("浏览…")
        self.cmake_btn = QPushButton("浏览…")
        self.ninja_btn = QPushButton("浏览…")
        self.gcc_btn.clicked.connect(lambda: self._browse_file(self.gcc_edit))
        self.gxx_btn.clicked.connect(lambda: self._browse_file(self.gxx_edit))
        self.cmake_btn.clicked.connect(lambda: self._browse_file(self.cmake_edit))
        self.ninja_btn.clicked.connect(lambda: self._browse_file(self.ninja_edit))
        self.defines_edit = QPlainTextEdit()
        self.defines_edit.setPlaceholderText("每行一个，例如 MY_DEFINE=1")
        self.defines_edit.setFixedHeight(58)
        self.includes_edit = QPlainTextEdit()
        self.includes_edit.setPlaceholderText("每行一个额外 include 目录")
        self.includes_edit.setFixedHeight(58)
        self.build_dir_edit = QLineEdit()
        self.build_dir_edit.setPlaceholderText(".lvgl-studio/build")

        form.addRow("用户源码目录", self._with_button(self.user_dir_edit, self.user_dir_btn))
        form.addRow("入口函数", self.entry_edit)
        form.addRow("", self.sample_check)
        form.addRow("", self.hal_check)
        form.addRow("构建类型", self.build_type_combo)
        form.addRow("GCC", self._with_button(self.gcc_edit, self.gcc_btn))
        form.addRow("G++", self._with_button(self.gxx_edit, self.gxx_btn))
        form.addRow("CMake", self._with_button(self.cmake_edit, self.cmake_btn))
        form.addRow("Ninja", self._with_button(self.ninja_edit, self.ninja_btn))
        form.addRow("额外 defines", self.defines_edit)
        form.addRow("额外 include", self.includes_edit)
        form.addRow("构建目录", self.build_dir_edit)
        page.setLayout(form)
        return page

    def _preview_tab(self) -> QWidget:
        page = QWidget()
        form = self._form()
        self.auto_reload_check = QCheckBox("保存源码后自动重新编译并重启预览")
        self.device_frame_check = QCheckBox("显示设备边框")
        self.frame_shape_combo = QComboBox()
        for shape, label in FRAME_SHAPES.items():
            self.frame_shape_combo.addItem(label, shape)
        self.frame_shape_combo.setToolTip("圆形屏幕会同时裁切预览画面。")
        self.coords_check = QCheckBox("显示鼠标坐标")
        self.wheel_check = QCheckBox("鼠标滚轮模拟编码器（实验性）")
        form.addRow("", self.auto_reload_check)
        form.addRow("", self.device_frame_check)
        form.addRow("设备边框形状", self.frame_shape_combo)
        form.addRow("", self.coords_check)
        form.addRow("", self.wheel_check)
        page.setLayout(form)
        return page

    def _advanced_tab(self) -> QWidget:
        page = QWidget()
        form = self._form()
        self.lvgl_dir_edit = QLineEdit()
        self.lvgl_dir_edit.setPlaceholderText("留空使用 third_party/lvgl")
        self.lvgl_dir_btn = QPushButton("浏览…")
        self.lvgl_dir_btn.clicked.connect(lambda: self._browse_dir(self.lvgl_dir_edit))
        self.lvconf_dir_edit = QLineEdit()
        self.lvconf_dir_edit.setPlaceholderText("留空使用 Studio 生成配置")
        self.lvconf_dir_btn = QPushButton("浏览…")
        self.lvconf_dir_btn.clicked.connect(lambda: self._browse_dir(self.lvconf_dir_edit))
        info = QLabel(
            "自定义 lv_conf.h 后，Studio 的色深/内存/字体/widget 设置不会覆盖该文件；"
            "请确保其中启用了 LV_USE_SDL 且 LV_USE_OS 为 LV_OS_NONE。"
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: #795619;")
        form.addRow("LVGL 源码目录", self._with_button(self.lvgl_dir_edit, self.lvgl_dir_btn))
        form.addRow("自定义 lv_conf 目录", self._with_button(self.lvconf_dir_edit,
                                                             self.lvconf_dir_btn))
        form.addRow("", info)
        page.setLayout(form)
        return page

    def _with_button(self, edit: QLineEdit, button: QPushButton) -> QWidget:
        wrapper = QWidget()
        row = QHBoxLayout(wrapper)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(edit, 1)
        row.addWidget(button)
        return wrapper

    # ------------------------------------------------------------------ load
    def _load(self, s: StudioSettings) -> None:
        d = s.display
        self.width_spin.setValue(int(d.width))
        self.height_spin.setValue(int(d.height))
        index = self.depth_combo.findData(int(d.color_depth))
        self.depth_combo.setCurrentIndex(max(0, index))
        self.fps_spin.setValue(int(s.preview.fps))
        self.zoom_combo.setCurrentIndex(max(0, self.zoom_combo.findData(int(d.zoom))))
        self.fit_check.setChecked(bool(d.fit))
        self.show_fps_check.setChecked(bool(d.show_fps))
        self.background_edit.setText(d.background)

        self.mem_spin.setValue(int(s.lvgl.mem_kb))
        self.log_check.setChecked(bool(s.lvgl.log_enabled))
        self.log_level_combo.setCurrentText(s.lvgl.log_level)
        self.default_font_combo.setCurrentText(s.lvgl.default_font)
        for key, cb in self.font_checks.items():
            cb.setChecked(bool(s.lvgl.fonts.get(key, False)))
        for key, cb in self.widget_checks.items():
            cb.setChecked(bool(s.lvgl.widgets.get(key, False)))

        self.user_dir_edit.setText(s.build.user_dir)
        self.entry_edit.setText(s.build.entry)
        self.sample_check.setChecked(bool(s.build.sample))
        self.hal_check.setChecked(bool(s.build.hal_stubs))
        self.build_type_combo.setCurrentText(s.build.build_type)
        self.gcc_edit.setText(s.build.gcc)
        self.gxx_edit.setText(s.build.gxx)
        self.cmake_edit.setText(s.build.cmake)
        self.ninja_edit.setText(s.build.ninja)
        self.defines_edit.setPlainText("\n".join(s.build.extra_defines))
        self.includes_edit.setPlainText("\n".join(s.build.extra_include_dirs))
        self.build_dir_edit.setText(s.build.build_dir)

        self.auto_reload_check.setChecked(bool(s.preview.auto_reload))
        self.device_frame_check.setChecked(bool(s.preview.device_frame))
        self.frame_shape_combo.setCurrentIndex(
            max(0, self.frame_shape_combo.findData(s.preview.frame_shape)))
        self.coords_check.setChecked(bool(s.preview.show_coords))
        self.wheel_check.setChecked(bool(s.preview.mouse_wheel))

        self.lvgl_dir_edit.setText(s.advanced.lvgl_dir)
        self.lvconf_dir_edit.setText(s.advanced.lv_conf_dir)

    # --------------------------------------------------------------- actions
    def _browse_dir(self, edit: QLineEdit) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择目录", str(self._workspace))
        if path:
            edit.setText(path)

    def _browse_file(self, edit: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择可执行文件", str(self._workspace),
                                               "Executable (*.exe);;All files (*)")
        if path:
            edit.setText(path)

    def _restore_defaults(self) -> None:
        fresh = StudioSettings(workspace=str(self._workspace))
        fresh.build.user_dir = "user_app" if (self._workspace / "user_app").is_dir() else "."
        self._load(fresh)

    def _collect(self) -> StudioSettings:
        s = self._settings.clone()
        s.workspace = str(self._workspace)
        s.display.width = self.width_spin.value()
        s.display.height = self.height_spin.value()
        s.display.color_depth = int(self.depth_combo.currentData())
        s.display.fit = self.fit_check.isChecked()
        s.display.zoom = int(self.zoom_combo.currentData())
        s.display.show_fps = self.show_fps_check.isChecked()
        s.display.background = self.background_edit.text().strip() or "#101418"
        s.preview.fps = self.fps_spin.value()
        s.lvgl.mem_kb = self.mem_spin.value()
        s.lvgl.log_enabled = self.log_check.isChecked()
        s.lvgl.log_level = self.log_level_combo.currentText()
        s.lvgl.default_font = self.default_font_combo.currentText()
        s.lvgl.fonts = {k: cb.isChecked() for k, cb in self.font_checks.items()}
        s.lvgl.widgets = {k: cb.isChecked() for k, cb in self.widget_checks.items()}
        s.build.user_dir = self.user_dir_edit.text().strip() or "."
        s.build.entry = self.entry_edit.text().strip() or "app_ui_init"
        s.build.sample = self.sample_check.isChecked()
        s.build.hal_stubs = self.hal_check.isChecked()
        s.build.build_type = self.build_type_combo.currentText()
        s.build.gcc = self.gcc_edit.text().strip()
        s.build.gxx = self.gxx_edit.text().strip()
        s.build.cmake = self.cmake_edit.text().strip()
        s.build.ninja = self.ninja_edit.text().strip()
        s.build.extra_defines = [line.strip() for line in self.defines_edit.toPlainText().splitlines()
                                 if line.strip()]
        s.build.extra_include_dirs = [line.strip() for line in self.includes_edit.toPlainText().splitlines()
                                      if line.strip()]
        s.build.build_dir = self.build_dir_edit.text().strip()
        s.preview.auto_reload = self.auto_reload_check.isChecked()
        s.preview.device_frame = self.device_frame_check.isChecked()
        s.preview.frame_shape = str(self.frame_shape_combo.currentData())
        s.preview.show_coords = self.coords_check.isChecked()
        s.preview.mouse_wheel = self.wheel_check.isChecked()
        s.advanced.lvgl_dir = self.lvgl_dir_edit.text().strip()
        s.advanced.lv_conf_dir = self.lvconf_dir_edit.text().strip()
        return s

    def _apply(self) -> None:
        s = self._collect()
        errors = s.validate(self._workspace, self._engine_root)
        if errors:
            QMessageBox.warning(self, "设置无效", "\n".join(f"• {e}" for e in errors))
            return
        self._settings = s
        self.accept()

    @property
    def result_settings(self) -> StudioSettings:
        return self._settings
