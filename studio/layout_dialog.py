"""Modeless editor for reference images and LVGL image layers."""
from __future__ import annotations

from collections import deque
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from PIL import Image
from PySide6.QtCore import QItemSelectionModel, QSignalBlocker, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
    QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QSplitter, QToolButton,
    QTabWidget, QVBoxLayout, QWidget,
)

from .layout_assets import scan_c_images
from .layout_arrange import arrange_positions, can_group
from .layout_match import match_reference, reference_placements, ReviewNeeded
from .layout_match_dialog import PlacementDialog
from .page_gallery import PageGallery
from .layout_tools import AlignmentBar, ReferenceLabel, SnapMenu, asset_icon, tool_button
from .layout_canvas import ASSET_ROLE, ZOOM_LEVELS, AssetList, CanvasScrollArea, LayoutCanvas
from .layout_project import (
    ALIGNMENTS, POSITION_LIMIT, ROTATION_LIMIT, SCALE_LIMIT, Asset, Layer, LayoutProject, Page,
    alignment_offset, drawn_bounds, layers_without_assets, widget_code, read_raster, reference_trim,
)
from .layout_widget_dialog import ContainerDialog, TextInspector
from .layout_arc_inspector import ArcInspector
from .layout_chart_inspector import ChartInspector
from .layout_fonts import FontLibrary, measure_label
from .layout_font_shelf import FontShelf
from .runtime import resource_root
from .settings_model import StudioSettings

_RASTER_FILTER = "PNG/JPG 图片 (*.png *.jpg *.jpeg)"


class LayoutDialog(QDialog):
    references_changed = Signal()
    project_shortcuts = ""

    def __init__(self, project: LayoutProject, settings: StudioSettings, parent=None):
        super().__init__(parent)
        self.project = project
        self.settings = settings
        self.page: Page | None = None
        self.undo_history = {}
        self.redo_history = {}
        self.typing_timer = QTimer(self)
        self.typing_timer.setSingleShot(True)
        self.typing_timer.setInterval(750)
        self.reference = QImage()
        self.images: dict[Asset, QImage] = {}
        self.scale = self._spin(1, SCALE_LIMIT)
        self.layer_opacity = self._spin(0, 100)
        self.layer_opacity.setSuffix("%")
        self.layer_opacity.setToolTip("0% 完全透明，100% 保留素材原有透明度")
        self.rotation = QDoubleSpinBox()
        self.rotation.setDecimals(1)
        self.rotation.setRange(-ROTATION_LIMIT / 10, ROTATION_LIMIT / 10)
        self.rotation.setSuffix("°")
        self.rotation.setKeyboardTracking(False)
        self.rotation.setToolTip("绕图片支点旋转，正值为顺时针")
        self.x = self._spin(-POSITION_LIMIT, POSITION_LIMIT)
        self.y = self._spin(-POSITION_LIMIT, POSITION_LIMIT)
        self.setWindowTitle("布局对齐")
        self.setObjectName("LayoutEditor")
        self.setMinimumSize(940, 590)
        available = self.screen().availableGeometry()
        self.resize(min(1240, available.width() - 32), min(790, available.height() - 56))

        self.pages = QComboBox()
        self.pages.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.pages.setMinimumContentsLength(14)
        self.pages.currentIndexChanged.connect(self._select_page)
        self.rename = self._button("重命名", self._rename_page)
        self.reference_button = self._button("导入底片…", self._import_reference)
        self.library_reference = self._button("从素材库选底片…", self._choose_reference)
        self.remove_reference = self._button("移除底片", self._remove_reference)
        self.reference_visible = QCheckBox("显示底片")
        self.reference_visible.toggled.connect(self._reference_options)
        self.reference_on_top = QCheckBox("底片置顶")
        self.reference_on_top.toggled.connect(self._reference_options)
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setFixedWidth(96)
        self.opacity.setAccessibleName("底片透明度")
        self.opacity.valueChanged.connect(self._reference_options)
        self.opacity_label = QLabel()
        self.reference_label = ReferenceLabel()
        self.reference_label.setObjectName("LayoutCaption")
        self.opacity_title = QLabel("不透明度")

        self.page_bar = page_bar = QHBoxLayout()
        self.gallery = self._button("页面总览", self._show_gallery)
        self.gallery.setToolTip("按底片缩略图、页名或原文件名找页面（Ctrl+P）")
        QShortcut(QKeySequence("Ctrl+P"), self).activated.connect(self.gallery.click)
        for widget in (self.gallery, self.pages, self._button("新建页面…", self._new_page), self.rename):
            page_bar.addWidget(widget)
        self.page_actions = QToolButton()
        self.page_actions.setText("页面操作")
        self.page_actions.setPopupMode(QToolButton.InstantPopup)
        page_menu = QMenu(self.page_actions)
        page_menu.addAction("修改页面尺寸和屏形…").triggered.connect(self._edit_page)
        page_menu.addAction("复制页面").triggered.connect(self._duplicate_page)
        page_menu.addAction("删除页面…").triggered.connect(self._delete_page)
        self.page_actions.setMenu(page_menu)
        page_bar.addWidget(self.page_actions)
        page_bar.addStretch(1)
        self.undo = self._button("撤销", lambda: self._restore_layers(redo=False))
        self.redo = self._button("重做", lambda: self._restore_layers(redo=True))
        page_bar.addWidget(self.undo)
        page_bar.addWidget(self.redo)
        help_button = self._button("快捷键", self._show_shortcuts)
        help_button.setToolTip("查看画布和图层快捷键")
        page_bar.addWidget(help_button)
        self.reference_actions = reference_actions = QHBoxLayout()
        reference_actions.addWidget(self.reference_button)
        reference_actions.addWidget(self.library_reference)
        reference_actions.addStretch(1)
        self.reference_strip = QWidget()
        reference_bar = QHBoxLayout(self.reference_strip)
        reference_bar.setContentsMargins(0, 2, 0, 0)
        reference_bar.addWidget(self.reference_label, 1)
        for widget in (self.reference_visible, self.reference_on_top,
                       self.opacity_title, self.opacity, self.opacity_label):
            reference_bar.addWidget(widget)

        self.canvas = LayoutCanvas()
        self.canvas.selected.connect(self._canvas_select)
        self.canvas.toggle_selected.connect(self._toggle_layer_selection)
        self.canvas.moved.connect(self._canvas_move)
        self._drag_snapshot = None
        self.move_fields_timer = QTimer(self)
        self.move_fields_timer.setSingleShot(True)
        self.move_fields_timer.setInterval(32)
        self.move_fields_timer.timeout.connect(self._sync_move_fields)
        self.canvas.drag_finished.connect(self._finish_canvas_move)
        self.canvas.anchor_clicked.connect(self._toggle_anchor)
        self.canvas.pivot_moved.connect(self._apply_pivot)
        self.canvas.move_started.connect(self._begin_canvas_move)
        self.canvas.asset_dropped.connect(self._append_layer)
        self.canvas.files_dropped.connect(self._drop_image_files)
        self.snap = tool_button("snap", "吸附", "开关吸附（S） · 右侧箭头设置参照、间距和吸附距离\nShift 沿单轴移动，Alt 暂停吸附并可从选中图层的透明处拖动", toggle=True)
        self.snap.setChecked(self.canvas.snap_enabled)
        self.snap.toggled.connect(self._snap_toggled)
        self.snap_menu = SnapMenu(self.snap)
        self.snap_menu.changed.connect(self._snap_options_changed)
        self.guides = tool_button("guides", "辅助线", "画布中心线，4× 及以上显示像素网格（G）", toggle=True)
        self.guides.toggled.connect(self._guides_toggled)
        self.measure = tool_button("measure", "测距", "拖动测量两点之间的距离和坐标差（M）", toggle=True)
        self.color_pick = tool_button("color", "取色", "在底片原图上取色（I）\n点击复制 RGB，Shift 点击复制 #RRGGBB", toggle=True)
        self.measure.clicked.connect(lambda on: self._probe_mode("measure" if on else ""))
        self.color_pick.clicked.connect(lambda on: self._probe_mode("color" if on else ""))
        self.canvas.probe.mode_changed.connect(self._probe_changed)
        self.canvas.probe.feedback.connect(self._notify)
        self.match = tool_button("match", "贴合底片", "A 优先贴合附近的图案，失败时扩大到所属 page 或画布\nShift+A 查看候选位置。仅移动选中图片，保留缩放和旋转。")
        self.match.clicked.connect(self._match_reference)
        self.assist_tools = (self.snap, self.guides, self.measure, self.color_pick, self.match)
        reference_actions.insertSpacing(2, 8)
        for pos, button in enumerate(self.assist_tools, 3):
            reference_actions.insertWidget(pos, button)
        self.peek = QPushButton("按住看原图")
        self.peek.setAutoDefault(False)
        self.peek.setFocusPolicy(Qt.NoFocus)
        self.peek.setToolTip("按住查看完整底片，松开回到布局。画布中也可按住空格。")
        self.peek.pressed.connect(lambda: self.canvas.set_peek(True))
        self.peek.released.connect(lambda: self.canvas.set_peek(False))
        reference_bar.addWidget(self.peek)
        self.clean_view = QPushButton("按住看布局")
        self.clean_view.setAutoDefault(False)
        self.clean_view.setFocusPolicy(Qt.NoFocus)
        self.clean_view.setToolTip("临时隐藏底片、辅助线、选框和占位提示（按住 P）")
        self.clean_view.pressed.connect(lambda: self.canvas.set_clean_preview(True))
        self.clean_view.released.connect(lambda: self.canvas.set_clean_preview(False))
        reference_bar.addWidget(self.clean_view)
        self.difference_view = QPushButton("按住看差异")
        self.difference_view.setAutoDefault(False)
        self.difference_view.setFocusPolicy(Qt.NoFocus)
        self.difference_view.setToolTip("按住 D 逐像素比较布局和底片。相同处为黑色，方向键微调所选图层。")
        self.difference_view.pressed.connect(lambda: self.canvas.set_difference(True))
        self.difference_view.released.connect(lambda: self.canvas.set_difference(False))
        self.canvas.difference_changed.connect(self._update_canvas_hint)
        reference_bar.addWidget(self.difference_view)
        reference_bar.addWidget(self.remove_reference)
        self.cursor = QLabel()
        self.cursor.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.cursor.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.canvas.cursor_changed.connect(self.cursor.setText)
        self.scroll = CanvasScrollArea(self.canvas)
        self.zoom = QComboBox()
        self.zoom.setMinimumWidth(68)
        self.zoom.setAccessibleName("画布倍率")
        self.zoom.setToolTip("Ctrl + 滚轮以鼠标为中心缩放，中键拖动平移画布")
        for factor in ZOOM_LEVELS:
            self.zoom.addItem(f"{factor:g}×", factor)
        self.zoom.addItem("适应窗口", 0)
        self.zoom.setCurrentIndex(self.zoom.findData(1))
        self.zoom.currentIndexChanged.connect(lambda: self.scroll.set_canvas_zoom(self.zoom.currentData()))
        self.scroll.zoom_changed.connect(self._sync_zoom)
        self.size_label = QLabel()
        self.size_label.setMinimumWidth(70)
        canvas_bar = QHBoxLayout()
        canvas_bar.setSpacing(4)
        canvas_bar.addWidget(self.size_label)
        canvas_bar.addWidget(self.cursor, 1)
        zoom_out = self._button("−", lambda: self._step_zoom(-1))
        zoom_out.setToolTip("缩小画布（Ctrl+-）")
        zoom_in = self._button("+", lambda: self._step_zoom(1))
        zoom_in.setToolTip("放大画布（Ctrl++）")
        for button in (zoom_out, zoom_in):
            button.setFixedWidth(32)
        canvas_bar.addWidget(zoom_out)
        canvas_bar.addWidget(self.zoom)
        canvas_bar.addWidget(zoom_in)
        fit = self._button("适应", lambda: self.scroll.set_canvas_zoom(0))
        fit.setToolTip("适应窗口（Shift+1）")
        canvas_bar.addWidget(fit)

        center = QVBoxLayout()
        canvas_bar.insertWidget(0, self._heading("画布"))
        center.addLayout(canvas_bar)
        center.addWidget(self.scroll, 1)
        self.empty_panel = self._empty_canvas()
        if self.empty_panel is not None:
            center.addWidget(self.empty_panel, 1)
        self.canvas_hint = QLabel()
        self.canvas_hint.setObjectName("LayoutCaption")
        self.canvas_hint.setWordWrap(True)
        self.canvas_hint.setFixedHeight(self.canvas_hint.fontMetrics().lineSpacing() * 2 + 4)
        self.canvas.drag_info.connect(self.canvas_hint.setText)
        center.addWidget(self.canvas_hint)

        self.assets = AssetList()
        self.assets.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.assets.setTextElideMode(Qt.ElideMiddle)
        self.assets.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.assets.setIconSize(QSize(28, 28))
        self.assets.setDragEnabled(True)
        self.assets.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.assets.setAcceptDrops(True)
        self.assets.viewport().setAcceptDrops(True)
        self.assets.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.assets.files_dropped.connect(self._import_image_files)
        self.assets.itemDoubleClicked.connect(self._add_asset_item)
        self.assets.add_requested.connect(self._add_asset_item)
        self.assets.setContextMenuPolicy(Qt.CustomContextMenu)
        self.assets.customContextMenuRequested.connect(self._asset_context_menu)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索文件名或 C 符号")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("搜索素材")
        self.search.textChanged.connect(self._filter_assets)
        self.search.returnPressed.connect(self._add_current_asset)
        self.add_asset = self._button("放到画布中心", self._add_current_asset)
        self.delete_asset = self._button("删除素材…", self._delete_selected_assets)
        self.select_assets = self._button("全选", self.assets.select_visible)
        self.select_assets.setToolTip("选中当前搜索结果（Ctrl+A）；Ctrl 点击逐项选，Shift 点击连续选")
        self.assets.setToolTip("可拖入 PNG/JPG；Ctrl 点击多选，Shift 点击连续选；Ctrl+A 全选当前列表")
        delete_import = QShortcut(QKeySequence("Delete"), self.assets)
        delete_import.setContext(Qt.ShortcutContext.WidgetShortcut)
        delete_import.setAutoRepeat(False)
        delete_import.activated.connect(self.delete_asset.click)
        self.add_asset.setToolTip("也可双击或按 Enter 居中放置，拖入画布可指定位置")
        self.assets.itemSelectionChanged.connect(self._asset_selection_changed)
        self.asset_count = QLabel()
        self.asset_count.setObjectName("LayoutCaption")
        self.asset_empty = QLabel()
        self.asset_empty.setWordWrap(True)
        self.asset_errors: list[str] = []
        self.error_button = self._button("查看读取问题", self._show_asset_errors)
        library = QVBoxLayout()
        library_title = QHBoxLayout()
        library_title.addWidget(self._heading("素材库"))
        library_title.addStretch()
        refresh = self._button("刷新", self._refresh_library_tab)
        refresh.setToolTip("重新扫描当前分类")
        refresh.setProperty("quiet", True)
        library_title.addWidget(refresh)
        library.addLayout(library_title)
        self.library_tabs = QTabWidget()
        library.addWidget(self.library_tabs, 1)
        images_tab = QWidget()
        image_library = QVBoxLayout(images_tab)
        image_library.setContentsMargins(4, 5, 4, 4)
        search_row = QHBoxLayout()
        search_row.addWidget(self.search, 1)
        search_row.addWidget(self.asset_count)
        image_library.addLayout(search_row)
        image_library.addWidget(self.asset_empty)
        image_library.addWidget(self.assets, 1)
        select_actions = QHBoxLayout()
        select_actions.addWidget(self.add_asset, 1)
        select_actions.addWidget(self.select_assets)
        image_library.addLayout(select_actions)
        asset_actions = QHBoxLayout()
        asset_actions.addWidget(self._button("导入 PNG/JPG…", self._import_assets))
        asset_actions.addWidget(self.delete_asset)
        image_library.addLayout(asset_actions)
        image_library.addWidget(self.error_button)
        self.library_tabs.addTab(images_tab, "图片")
        self.font_shelf = FontShelf(project)
        self.font_shelf.apply_requested.connect(self._use_font)
        self.font_shelf.changed.connect(self._fonts_changed)
        self.font_shelf.feedback.connect(self._notify)
        self.library_tabs.addTab(self.font_shelf, "字体")
        create_row = QHBoxLayout()
        for title, kind in (("容器", "container"), ("文本", "text"), ("圆弧", "arc")):
            button = self._button("＋" + title, lambda checked=False, k=kind: self._new_widget(k))
            button.setToolTip("添加 page 容器" if kind == "container" else "添加" + title)
            create_row.addWidget(button)
        library.addLayout(create_row)
        library.addWidget(self._button("＋折线图", lambda: self._new_widget("chart")))

        self.layers = QListWidget()
        self.layers.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.layers.setToolTip("Ctrl 点击多选，Shift 点击连续选择。同级图层可一起移动、对齐和等距排列。")
        self.layers.itemSelectionChanged.connect(self._select_layer)
        self.layers.itemChanged.connect(self._layer_visibility)
        self.layers.itemDoubleClicked.connect(lambda *_: self._edit_widget())
        self.layers.setContextMenuPolicy(Qt.CustomContextMenu)
        self.layers.customContextMenuRequested.connect(self._layer_context_menu)
        self.up = self._button("上移", lambda: self._reorder(1))
        self.down = self._button("下移", lambda: self._reorder(-1))
        self.remove = self._button("移除", self._remove_layer)
        self.up.setToolTip("将图层移到同级图层上方")
        self.down.setToolTip("将图层移到同级图层下方")
        self.remove.setToolTip("移除选中的图层（Delete）")
        self.duplicate = self._button("创建副本", self._duplicate_layer)
        self.duplicate.setToolTip("原位复制选中图层，page 会连同子控件一起复制（Ctrl+D）")
        layer_buttons = QHBoxLayout()
        layer_buttons.setSpacing(2)
        layer_buttons.addWidget(self._heading("图层"))
        layer_buttons.addStretch()
        for button in (self.duplicate, self.up, self.down, self.remove):
            button.setProperty("quiet", True)
            layer_buttons.addWidget(button)

        self.align = QComboBox()
        for value, label in zip(ALIGNMENTS, (
                "左上", "上中", "右上", "左中", "中心", "右中", "左下", "下中", "右下")):
            self.align.addItem(f"{label} · {value}", value)
        for field in (self.x, self.y, self.scale, self.layer_opacity, self.rotation):
            field.valueChanged.connect(self._edit_layer)
        self.align.currentIndexChanged.connect(self._edit_layer)

        self.original = QLabel()
        self.bounds = QLabel()
        self.bounds.setWordWrap(True)
        self.offset_x, self.offset_y = self._spin(-POSITION_LIMIT, POSITION_LIMIT), self._spin(-POSITION_LIMIT, POSITION_LIMIT)
        self.relink = self._button("重新关联到素材库选中项", self._relink)
        self.copy_coords = self._button("复制坐标", self._copy_coordinates)
        self.copy_coords.setToolTip("复制选中图层的坐标（Ctrl+C）")
        self.copy_code = self._button("复制 LVGL 语句", self._copy_positioning_code)
        self.copy_code.setProperty("primary", True)
        self.copy_code.setToolTip("Ctrl+Shift+C 复制 LVGL 语句。选中 page 可复制整组，parent 为父对象，img 为现有根图片。")
        copy_buttons = QHBoxLayout()
        copy_buttons.addWidget(self.copy_coords)
        copy_buttons.addWidget(self.copy_code)

        inspector = QFormLayout()
        self.form = inspector
        self.parent_box = QComboBox()
        self.parent_box.currentIndexChanged.connect(self._reparent)
        inspector.addRow("所属 page", self.parent_box)
        self.widget_edit = self._button("编辑 page 名称与尺寸…", self._edit_widget)
        inspector.addRow(self.widget_edit)
        coordinates = QHBoxLayout()
        for axis, field in (("X", self.x), ("Y", self.y)):
            field.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            field.setAccessibleName(f"左上角 {axis}")
            coordinates.addWidget(QLabel(axis))
            coordinates.addWidget(field, 1)
        inspector.addRow("局部 X / Y", coordinates)
        self.align.setToolTip("更改 LVGL 定位基准时保持当前位置。如要移动控件，请使用上方对齐按钮。")
        inspector.addRow("定位基准", self.align)
        offsets = QHBoxLayout()
        for axis, field in (("X", self.offset_x), ("Y", self.offset_y)):
            field.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            field.setAccessibleName(f"LVGL 对齐偏移 {axis}")
            field.setToolTip("输入 lv_obj_align 的偏移量，按原始宽高计算，和复制出的代码一致")
            offsets.addWidget(QLabel(axis))
            offsets.addWidget(field, 1)
            field.valueChanged.connect(self._edit_offset)
        inspector.addRow("对齐偏移", offsets)
        inspector.addRow("缩放（256 = 1x）", self.scale)
        inspector.addRow("不透明度", self.layer_opacity)
        self.angle_row = QHBoxLayout()
        self.angle_row.addWidget(self.rotation, 1)
        angles = QToolButton()
        angles.setText("常用角度")
        angles.setPopupMode(QToolButton.InstantPopup)
        angle_menu = QMenu(angles)
        for angle in (0, 90, 180, 270):
            angle_menu.addAction(f"{angle}°").triggered.connect(
                lambda checked=False, degrees=angle: self.rotation.setValue(degrees))
        angles.setMenu(angle_menu)
        self.angle_row.addWidget(angles)
        inspector.addRow("旋转角度", self.angle_row)
        self.pivot_fields = QHBoxLayout()
        self.pivot_x = self._spin(-POSITION_LIMIT, POSITION_LIMIT)
        self.pivot_y = self._spin(-POSITION_LIMIT, POSITION_LIMIT)
        for axis, field in (("X", self.pivot_x), ("Y", self.pivot_y)):
            field.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            field.setAccessibleName(f"图片支点 {axis}")
            field.setToolTip(f"素材原图坐标 {axis}，允许在图片外")
            self.pivot_fields.addWidget(field)
            field.valueChanged.connect(self._edit_pivot)
        inspector.addRow("支点 X / Y", self.pivot_fields)
        self.pivot_actions = QHBoxLayout()
        self.pick_pivot = QPushButton("画布选点")
        self.pick_pivot.setAutoDefault(False)
        self.pick_pivot.setCheckable(True)
        self.pick_pivot.toggled.connect(self._toggle_pivot)
        self.center_pivot = self._button("恢复中心", self._center_pivot)
        self.pivot_actions.addWidget(self.pick_pivot)
        self.pivot_actions.addWidget(self.center_pivot)
        inspector.addRow("", self.pivot_actions)
        self.arc_fields = ArcInspector()
        self.chart_fields = ChartInspector()
        self.text_fields = TextInspector()
        self.text_fields.edited.connect(self._edit_text_property)
        self.text_fields.preview_color.connect(self.canvas.set_text_color_preview)
        self.arc_fields.edited.connect(self._edit_arc_property)
        self.chart_fields.edited.connect(self._edit_chart_property)
        self._arc_slider_recorded = False
        self.arc_fields.slider.sliderReleased.connect(self._end_arc_slide)
        inspector.addRow("原始宽高", self.original)
        inspector.addRow("画布外框", self.bounds)
        panel = QVBoxLayout()
        panel.addLayout(layer_buttons)
        panel.addWidget(self.layers, 1)
        self.target_bar = QWidget()
        target_row = QHBoxLayout(self.target_bar)
        target_row.setContentsMargins(0, 0, 0, 0)
        target_row.addWidget(QLabel("对齐参照"))
        self.align_target = QComboBox()
        self.align_target.setAccessibleName("对齐参照")
        self.align_target.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.align_target.setMinimumContentsLength(8)
        self.align_target.setToolTip("选择固定的图层，或将整个选区一起对齐到画布或所属 page。")
        self.align_target.currentIndexChanged.connect(self._target_changed)
        self._target_selection = None
        target_row.addWidget(self.align_target, 1)
        panel.addWidget(self.target_bar)
        self.alignment_bar = AlignmentBar()
        self.alignment_bar.label.clicked.connect(self.snap_menu.flags["visible"].trigger)
        self.alignment_bar.requested.connect(self._arrange)
        panel.addWidget(self.alignment_bar)
        self.line_bar = QWidget()
        line = QHBoxLayout(self.line_bar)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(QLabel("间距"))
        self.line_gap = self._spin(0, 4096)
        self.line_gap.setValue(8)
        self.line_gap.setSuffix(" px")
        self.line_gap.setAccessibleName("固定间距")
        line.addWidget(self.line_gap, 1)
        self.line_row = self._button("排成一行", lambda: self._arrange("row"))
        self.line_column = self._button("排成一列", lambda: self._arrange("column"))
        for button in (self.line_row, self.line_column):
            button.setToolTip("按当前位置排序，中心对齐并留出指定间距。选了参考图层时保持该图层不动。")
            line.addWidget(button)
        panel.addWidget(self.line_bar)
        self.spacing_bar = QWidget()
        spacing = QHBoxLayout(self.spacing_bar)
        spacing.setContentsMargins(0, 0, 0, 0)
        self.space_x = self._button("水平等间距", lambda: self._arrange("space_x"))
        self.space_y = self._button("垂直等间距", lambda: self._arrange("space_y"))
        for button in (self.space_x, self.space_y):
            button.setToolTip("选中至少三个同级图层，保持两端不动，均分外框之间的空隙。")
            spacing.addWidget(button)
        panel.addWidget(self.spacing_bar)
        self.layer_empty = QLabel("选中画布或图层中的控件，即可查看和编辑属性。")
        self.layer_empty.setObjectName("LayoutCaption")
        self.layer_empty.setWordWrap(True)
        panel.addWidget(self.layer_empty)
        panel.addWidget(self.relink)
        self.inspector = QWidget()
        self.inspector.setObjectName("LayerDetails")
        details = QVBoxLayout(self.inspector)
        details.setContentsMargins(0, 4, 0, 0)
        details.addWidget(self._heading("图层属性"))
        details.addWidget(self.arc_fields)
        details.addWidget(self.chart_fields)
        details.addWidget(self.text_fields)
        details.addLayout(inspector)
        details.addStretch()
        self.details_scroll = QScrollArea()
        self.details_scroll.setFrameShape(QFrame.NoFrame)
        self.details_scroll.setWidgetResizable(True)
        self.details_scroll.setWidget(self.inspector)
        panel.addWidget(self.details_scroll, 3)
        self.copy_bar = QWidget()
        copy_buttons.setContentsMargins(0, 0, 0, 0)
        self.copy_bar.setLayout(copy_buttons)
        panel.addWidget(self.copy_bar)
        for widget in (self.canvas, self.layers):
            review = QShortcut(QKeySequence("Shift+A"), widget)
            review.setContext(Qt.WidgetShortcut)
            review.setAutoRepeat(False)
            review.activated.connect(lambda: self._match_reference(review=True))
            for key, tool in zip(("S", "G", "M", "I", "A"), self.assist_tools):
                shortcut = QShortcut(QKeySequence(key), widget)
                shortcut.setContext(Qt.WidgetShortcut)
                shortcut.setAutoRepeat(False)
                shortcut.activated.connect(tool.click)
            for key, button in (("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo),
                                ("Ctrl+Shift+Z", self.redo), ("Delete", self.remove),
                                ("Ctrl+D", self.duplicate), ("Ctrl+C", self.copy_coords),
                                ("Ctrl+Shift+C", self.copy_code), ("Ctrl+]", self.up),
                                ("Ctrl+[", self.down)):
                shortcut = QShortcut(QKeySequence(key), widget)
                shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
                shortcut.activated.connect(button.click)
        for key, action in (("Ctrl+0", lambda: self.scroll.set_canvas_zoom(1)),
                            ("Shift+1", lambda: self.scroll.set_canvas_zoom(0)),
                            ("Ctrl++", lambda: self._step_zoom(1)),
                            ("Ctrl+=", lambda: self._step_zoom(1)),
                            ("Ctrl+-", lambda: self._step_zoom(-1))):
            shortcut = QShortcut(QKeySequence(key), self.canvas)
            shortcut.setContext(Qt.WidgetShortcut)
            shortcut.activated.connect(action)
        search_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        search_shortcut.setContext(Qt.WindowShortcut)
        search_shortcut.activated.connect(self._focus_library_search)
        self.save_action = QAction("保存项目", self)
        self.save_action.setShortcut(QKeySequence.Save)
        self.save_action.triggered.connect(self._save_now)
        self.addAction(self.save_action)
        self.undo.setToolTip("撤销当前页面的图层操作（画布或图层列表中按 Ctrl+Z）")
        self.redo.setToolTip("重做当前页面的图层操作（画布或图层列表中按 Ctrl+Y）")

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(8)
        for layout, minimum in ((library, 180), (center, 255), (panel, 290)):
            pane = QFrame()
            pane.setObjectName("LayoutPane")
            pane.setMinimumWidth(minimum)
            layout.setContentsMargins(12, 10, 12, 10)
            layout.setSpacing(7)
            pane.setLayout(layout)
            split.addWidget(pane)
        split.setStretchFactor(1, 1)
        split.setSizes([228, 676, 336])

        self.save_status = QLabel()
        self.save_status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.feedback = QLabel()
        self.feedback.setObjectName("LayoutFeedback")
        self.feedback_timer = QTimer(self)
        self.feedback_timer.setSingleShot(True)
        self.feedback_timer.timeout.connect(self.feedback.clear)
        self.save_status.setWordWrap(True)
        self.retry = self._button("重试保存", self.flush)
        self.retry.hide()
        status = QHBoxLayout()
        status.addWidget(self.feedback)
        status.addWidget(self.save_status, 1)
        status.addWidget(self.retry)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 8)
        outer.setSpacing(8)
        tools_panel = QFrame()
        tools_panel.setObjectName("LayoutTools")
        tools_layout = QVBoxLayout(tools_panel)
        tools_layout.setContentsMargins(12, 8, 12, 8)
        tools_layout.setSpacing(4)
        tools_layout.addLayout(page_bar)
        tools_layout.addLayout(reference_actions)
        tools_layout.addWidget(self.reference_strip)
        outer.addWidget(tools_panel)
        outer.addWidget(split, 1)
        outer.addLayout(status)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(350)
        self.save_timer.timeout.connect(lambda: self.flush(automatic=True))

        self.refresh_fonts()
        self._refresh_assets()
        self._refresh_pages(project.active_page)
        if project.pending_image_deletes:
            self.flush()

    @staticmethod
    def _heading(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("LayoutHeading")
        return label

    def _empty_canvas(self) -> QWidget | None:
        return None

    def _sync_zoom(self, factor):
        with QSignalBlocker(self.zoom):
            self.zoom.setCurrentIndex(self.zoom.findData(factor))

    def _step_zoom(self, direction):
        if not self.page:
            return
        current = self.canvas._transform()[1]
        options = ([value for value in ZOOM_LEVELS if value > current] if direction > 0 else
                   [value for value in reversed(ZOOM_LEVELS) if value < current])
        if options:
            self.scroll.set_canvas_zoom(options[0])

    def _snap_toggled(self, on):
        self.canvas.snap_enabled = on
        self.canvas.setFocus()
        self._notify("拖动时自动吸附，按住 Alt 暂停" if on else "已关闭拖动吸附")

    def _snap_options_changed(self, options):
        self.canvas.snap_options = options
        self._refresh_tools()
        self.canvas.update()

    def _guides_toggled(self, on):
        self.canvas.show_guides = on
        self.canvas.update()
        self.canvas.setFocus()
        if on:
            self._notify("已显示中心线，放大到 4× 可查看像素网格")

    def _probe_mode(self, mode):
        if self.canvas.editing_pivot:
            self.pick_pivot.setChecked(False)
        self.canvas.probe.set_mode(mode)
        self._probe_changed(self.canvas.probe.mode)

    def _probe_changed(self, mode):
        with QSignalBlocker(self.measure), QSignalBlocker(self.color_pick):
            self.measure.setChecked(mode == "measure")
            self.color_pick.setChecked(mode == "color")
        self._update_canvas_hint()

    def _update_canvas_hint(self):
        if self.canvas.probe.mode == "measure":
            text = "拖动测距，方向键微调终点。Ctrl+C 复制，Esc 退出。"
        elif self.canvas.probe.mode == "color":
            text = "点击复制 RGB，Shift 点击复制 #RRGGBB。Esc 退出。"
        elif self.canvas.difference:
            text = "相同像素为黑色，亮边表示差异。方向键微调已选图层。"
        elif self.canvas.editing_pivot:
            text = "按原图尺寸显示。点击或拖动十字设置支点，再点「完成选点」。"
        elif not self.page:
            text = ""
        elif not self.page.layers:
            text = "拖入图片，或双击素材放到画布中心。"
        elif self.canvas.page is self.page and len(self.canvas.selection) > 1:
            text = ("整体拖动 · 单击已选图层固定或取消对齐参照\nCtrl 点击增减选择 · Esc 清空选择"
                    if can_group(self.page, self.canvas.selection) else "分属不同父级，Ctrl 点击增减选择。")
        elif self.canvas.selection:
            text = "Shift 锁定方向 · Alt 暂停吸附 · 方向键微调 1 px"
        else:
            text = "点击选中，Ctrl 点击多选。Ctrl + 滚轮缩放，中键平移。"
        self.canvas_hint.setText(text)

    def _match_reference(self, checked=False, *, review=False):
        self.canvas.setFocus()
        self.canvas.probe.set_mode("")
        self._finish_pending_fields()
        index = self._index()
        if index < 0 or self.canvas.editing_pivot or not self.match.isEnabled():
            return
        layer = self.page.layers[index]
        QApplication.setOverrideCursor(Qt.BusyCursor)
        try:
            if review:
                choices = reference_placements(self.page, index, self.images, self.reference)
            else:
                pos = match_reference(self.page, index, self.images, self.reference)
                self._apply_match(index, *pos)
                return
        except ReviewNeeded as uncertain:
            choices = uncertain.choices
        except ValueError as exc:
            self._notify(str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        if not choices:
            self._notify("没有可靠的匹配位置，请核对图片状态、缩放和角度。")
            return
        dialog = PlacementDialog(self, layer, choices)
        dialog.setAttribute(Qt.WA_DeleteOnClose)

        def apply_choice():
            if self._index() == index and self.page.layers[index] is layer:
                point = dialog.preview.choice
                self._apply_match(index, point.x, point.y)

        dialog.accepted.connect(apply_choice)
        dialog.finished.connect(lambda: self.canvas.setFocus())
        dialog.open()

    def _apply_match(self, index, x, y):
        layer = self.page.layers[index]
        dx, dy = x - layer.x, y - layer.y
        if self._apply_positions({index: (x, y)}):
            self._notify(f"已贴合底片   ΔX {dx:+d}   ΔY {dy:+d}   ·   Ctrl+Z 撤销")
        else:
            self._notify("当前图片已与底片对齐")

    def _apply_positions(self, positions):
        if not any((self.page.layers[i].x, self.page.layers[i].y) != pos
                   for i, pos in positions.items()):
            return False
        self._remember_layers()
        for i, (x, y) in positions.items():
            layer = self.page.layers[i]
            layer.x, layer.y = x, y
        self.canvas.update()
        self._sync_move_fields()
        self._changed()
        return True

    def _arrange(self, command):
        self.canvas.setFocus()
        self.canvas.probe.set_mode("")
        self._finish_pending_fields()
        indices = self._selection()
        if not indices or self.canvas.editing_pivot:
            return
        try:
            positions = arrange_positions(self.page, indices, self.images, command,
                                          target=self.align_target.currentData() if len(indices) > 1 else "selection",
                                          visible=self.canvas.snap_options.visible,
                                          gap=self.line_gap.value())
        except ValueError as exc:
            self._notify(str(exc))
            return
        if self._apply_positions(positions):
            if command in ("row", "column"):
                self._notify(f"已按 {self.line_gap.value()} px 间距排列 · Ctrl+Z 撤销")
            else:
                self._notify("已等间距排列" if command.startswith("space_") else "已对齐 · Ctrl+Z 撤销")
        else:
            self._notify("已在目标位置")

    def _show_shortcuts(self):
        QMessageBox.information(self, "常用快捷键", self.project_shortcuts +
            "Ctrl + P　页面总览\n\n"
            "画布\n"
            "Ctrl + 滚轮　以鼠标为中心缩放\n"
            "Ctrl + + / −　放大 / 缩小\n"
            "Ctrl + 0　原始大小　　Shift + 1　适应窗口\n"
            "鼠标中键拖动　平移画布\n"
            "按住空格　查看底片　　按住 P　只看布局　　按住 D　看差异\n"
            "S　吸附开关　　G　中心线和像素网格\n"
            "Shift 拖动　沿单轴　　Alt 拖动　暂停吸附，可拖选中层的透明处\n"
            "A　贴合底片　　Shift+A　核对位置　　M　测距　　I　底片取色\n"
            "Esc　退出工具、取消拖动或清除选择\n\n"
            "图层\n"
            "Ctrl 点击　多选图层　　Shift 点击图层列表　连续选择\n"
              "多选后单击画布中的已选图层　固定或取消对齐参照\n"
            "方向键　移动 1 px　　Shift + 方向键　移动 10 px\n"
            "Ctrl + D　创建副本　　Delete　移除图层\n"
            "Ctrl + [ / ]　调整图层顺序\n"
            "Ctrl + Z / Y　撤销 / 重做\n"
            "Ctrl + C　复制坐标　　Ctrl + Shift + C　复制 LVGL 语句\n\n"
            "Ctrl + F　搜索当前素材库　　Ctrl + S　立即保存")

    def _focus_library_search(self):
        search = self.font_shelf.search if self.library_tabs.currentWidget() is self.font_shelf else self.search
        search.setFocus()
        search.selectAll()

    def _save_now(self):
        if self.flush():
            self._notify("布局已保存")

    def _layer_context_menu(self, position):
        item = self.layers.itemAt(position)
        if item is None:
            return
        self.layers.setCurrentItem(item)
        menu = QMenu(self.layers)
        for button in (self.duplicate, self.up, self.down):
            action = menu.addAction(button.text())
            action.setEnabled(button.isEnabled())
            action.triggered.connect(button.click)
        menu.addSeparator()
        visibility = menu.addAction("隐藏图层" if item.checkState() == Qt.Checked else "显示图层")
        visibility.triggered.connect(lambda: item.setCheckState(
            Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked))
        for button in (self.copy_coords, self.copy_code, self.remove):
            action = menu.addAction(button.text())
            action.setEnabled(button.isEnabled())
            action.triggered.connect(button.click)
        menu.exec(self.layers.viewport().mapToGlobal(position))
        menu.deleteLater()

    @staticmethod
    def _button(text, callback) -> QPushButton:
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(callback)
        return button

    @staticmethod
    def _spin(minimum: int, maximum: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setKeyboardTracking(False)
        return spin

    def _changed(self, references: bool = False) -> None:
        if not self.project.dirty and self.retry.isHidden():
            self.save_status.setText("正在保存…")
        self.project.dirty = True
        self.save_timer.start()
        if references:
            self.references_changed.emit()

    def _finish_pending_fields(self):
        self.text_fields.commit_pending()
        self.arc_fields.commit_pending()
        self.chart_fields.commit_pending()

    def commit_edits(self, automatic: bool = False) -> bool:
        """Finish field input and pause autosave before taking a project snapshot."""
        if self.canvas.dragging:
            if automatic:
                self.save_timer.start()
                return False
            self.canvas._end_drag()
        focus = QApplication.focusWidget()
        if focus is not None and focus is not self and not self.isAncestorOf(focus):
            focus = None
        fields = (self.text_fields.color, *self.arc_fields.colors.values(),
                  self.chart_fields.color, self.chart_fields.values)
        if automatic and any(field.hasFocus() and field.isModified() for field in fields):
            if self.retry.isHidden():
                self.save_status.setText("正在编辑，完成输入后自动保存…")
            self.save_timer.start(1000)
            return False
        while focus is not None and focus is not self:
            if isinstance(focus, QAbstractSpinBox):
                if automatic and focus.lineEdit().isModified():
                    if self.retry.isHidden():
                        self.save_status.setText("正在编辑，完成输入后自动保存…")
                    self.save_timer.start(1000)
                    return False
                focus.interpretText()
                break
            focus = focus.parentWidget()
        self.save_timer.stop()
        self._finish_pending_fields()
        self.save_timer.stop()
        return True

    def flush(self, automatic: bool = False) -> bool:
        if not self.commit_edits(automatic):
            return True
        if not self.project.dirty and not self.project.pending_image_deletes:
            return True
        try:
            if self.project.dirty:
                self.project.save()
        except OSError as exc:
            self.save_status.setText(f"布局保存失败。当前编辑仍在窗口中。\n{exc}")
            self.retry.setText("重试保存")
            self.retry.show()
            return False
        try:
            self.project.finish_image_deletes()
        except OSError as exc:
            # The layout and the retry record are already durable, so closing is safe.
            self.save_status.setText(f"布局已保存，素材文件清理待重试。\n{exc}")
            self.retry.setText("重试清理")
            self.retry.show()
            return True
        self.save_status.setText("布局已保存")
        self.retry.hide()
        return True

    def reject(self) -> None:
        if self.flush():
            super().reject()

    def _refresh_pages(self, page_id: str) -> None:
        self.gallery.setEnabled(bool(self.project.pages))
        with QSignalBlocker(self.pages):
            self.pages.clear()
            for page in self.project.pages:
                self.pages.addItem(page.name, page.id)
            index = self.pages.findData(page_id)
            self.pages.setCurrentIndex(index if index >= 0 else 0)
        self._select_page()

    def _show_gallery(self):
        self._finish_pending_fields()
        dialog = PageGallery(self.project, self)
        if dialog.exec() == QDialog.Accepted:
            index = self.pages.findData(dialog.page_id)
            if index >= 0:
                self.pages.setCurrentIndex(index)
                self.canvas.setFocus()
        dialog.deleteLater()

    def _select_page(self, *_args) -> None:
        self._finish_pending_fields()
        page_id = self.pages.currentData()
        self.page = next((page for page in self.project.pages if page.id == page_id), None)
        if self.page and self.project.active_page != self.page.id:
            self.project.active_page = self.page.id
            self._changed()
        self.reference = self.project.reference_image(self.page) if self.page else QImage()
        self._refresh_reference()
        self._refresh_layers()

    def _new_page(self) -> None:
        page = self._request_page()
        if page:
            self.project.pages.append(page)
            self._refresh_pages(page.id)
            self._changed(references=True)

    def _request_page(self) -> Page | None:
        name, accepted = QInputDialog.getText(
            self, "新建页面", "页面名称", text=f"页面 {len(self.project.pages) + 1}")
        if accepted and name.strip():
            settings = self.settings
            return Page(name.strip(), settings.display.width, settings.display.height,
                        settings.preview.frame_shape)
        return None

    def _rename_page(self) -> None:
        name, accepted = QInputDialog.getText(
            self, "重命名页面", "页面名称", text=self.page.name)
        if accepted and name.strip() and name.strip() != self.page.name:
            self.page.name = name.strip()
            self.pages.setItemText(self.pages.currentIndex(), self.page.name)
            self._changed(references=True)

    def _duplicate_page(self) -> None:
        if self.page is None:
            return
        original = self.page
        page = deepcopy(original)
        page.id = uuid4().hex
        names = {p.name for p in self.project.pages}
        page.name = f"{original.name} 副本"
        number = 2
        while page.name in names:
            page.name = f"{original.name} 副本 {number}"
            number += 1
        self.project.pages.insert(self.project.pages.index(original) + 1, page)
        self._refresh_pages(page.id)
        self._changed(references=True)
        self._notify("页面已复制")

    def _delete_page(self) -> None:
        page = self.page
        if page is None:
            return
        answer = QMessageBox.question(
            self, "删除页面", f"删除页面「{page.name}」及其 {len(page.layers)} 个图层？\n素材库中的图片和字体会保留。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        index = self.project.pages.index(page)
        self.project.set_reference(page, None)
        self.project.pages.pop(index)
        self.undo_history.pop(page.id, None)
        self.redo_history.pop(page.id, None)
        self.project.active_page = ""
        next_page = self.project.pages[min(index, len(self.project.pages) - 1)] if self.project.pages else None
        self._refresh_pages(next_page.id if next_page else "")
        self._changed(references=True)
        self._notify("页面已删除")

    def _edit_page(self) -> None:
        page = self.page
        if page is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("页面尺寸和屏形")
        form = QFormLayout(dialog)
        width, height = self._spin(1, 4096), self._spin(1, 4096)
        width.setValue(page.width)
        height.setValue(page.height)
        form.addRow("画布宽度 (px)", width)
        form.addRow("画布高度 (px)", height)
        shape = QComboBox()
        for label, value in (("矩形", "square"), ("圆角矩形", "rounded"), ("圆形", "circle")):
            shape.addItem(label, value)
        shape.setCurrentIndex(shape.findData(page.shape))
        form.addRow("屏形", shape)
        hint = QLabel("底片会适配新尺寸，图层位置保持不变。")
        hint.setWordWrap(True)
        form.addRow(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        accepted = dialog.exec() == QDialog.Accepted
        new_size = (width.value(), height.value())
        new_shape = shape.currentData()
        dialog.deleteLater()
        if not accepted or (new_size == (page.width, page.height) and new_shape == page.shape):
            return
        reference = page.reference
        if reference and new_size != (page.width, page.height):
            try:
                source = self.project.path_for(reference)
                reference = self.project.store_raster(source, new_size)
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                QMessageBox.warning(self, "无法调整底片", f"请先重新导入底片。\n{exc}")
                return
        if reference != page.reference:
            self.project.set_reference(page, reference)
        selected = self._index()
        page.width, page.height = new_size
        page.shape = new_shape
        self.reference = self.project.reference_image(page)
        self._refresh_reference()
        self._refresh_layers(selected)
        self._changed(references=True)

    def _import_reference(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入底片", "", _RASTER_FILTER)
        if path:
            self._use_reference(Path(path))

    def _choose_reference(self) -> None:
        if not self.images:
            self._notify("素材库暂无可用图片，请先导入 PNG/JPG 或刷新工程图片。")
            return
        picker = QDialog(self)
        picker.setWindowTitle("从素材库选择底片")
        picker.resize(440, 420)
        layout = QVBoxLayout(picker)
        choices = QListWidget()
        choices.setIconSize(QSize(48, 48))
        layout.addWidget(choices)
        current = self.assets.single_selected()
        for row in range(self.assets.count()):
            item = self.assets.item(row)
            asset = item.data(ASSET_ROLE)
            if asset not in self.images:
                continue
            image = self.images[asset]
            choice = QListWidgetItem(item.icon(), f"{asset.name}   {image.width()} × {image.height()}", choices)
            choice.setData(ASSET_ROLE, asset)
            choice.setToolTip(asset.path)
            if choices.count() == 1 or item is current:
                choices.setCurrentItem(choice)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("设为底片")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(picker.accept)
        buttons.rejected.connect(picker.reject)
        choices.itemDoubleClicked.connect(picker.accept)
        layout.addWidget(buttons)
        if picker.exec() == QDialog.Accepted:
            self._use_library_reference(choices.currentItem().data(ASSET_ROLE))
        picker.deleteLater()

    def _use_library_reference(self, asset: Asset) -> None:
        if not asset.symbol:
            try:
                source = self.project.path_for(asset)
            except ValueError as exc:
                QMessageBox.warning(self, "底片读取失败", str(exc))
                return
            self._use_reference(source)
            return
        image = self.images[asset].convertToFormat(QImage.Format_RGBA8888)
        raster = Image.frombytes("RGBA", (image.width(), image.height()), bytes(image.constBits()))
        self._use_reference(Path(asset.symbol + ".png"), raster)

    def _use_reference(self, source: Path, raster: Image.Image | None = None) -> None:
        page = self.page
        if page is None:
            return
        try:
            if raster is None:
                raster = read_raster(source)
            width, height = raster.size
            reference = self.project.store_raster(
                source, (page.width, page.height), image=raster)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            QMessageBox.warning(self, "底片读取失败", f"{source.name}\n{exc}")
            return
        self._set_reference(reference)
        if (width, height) != (page.width, page.height):
            method = "已裁去圆屏多余边缘，保留原像素" if reference_trim(raster, (page.width, page.height)) else "已等比居中适配"
            self._notify(f"底片 {width}×{height} {method} · {page.width}×{page.height}")

    def _remove_reference(self) -> None:
        if self.page and self.page.reference and QMessageBox.question(
                self, "移除底片", f"移除「{self.page.name}」的底片「{self.page.reference.name}」？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self._set_reference(None)

    def _set_reference(self, reference: Asset | None) -> None:
        self.project.set_reference(self.page, reference)
        self.reference = self.project.reference_image(self.page)
        self._refresh_reference()
        self._refresh_canvas()
        self._changed(references=True)

    def _refresh_reference(self) -> None:
        page = self.page
        self.canvas.probe.set_mode("")
        self.snap.setEnabled(page is not None)
        self.guides.setEnabled(page is not None)
        self.measure.setEnabled(page is not None)
        self.color_pick.setEnabled(not self.reference.isNull())
        if self.empty_panel is not None:
            self.scroll.setVisible(page is not None)
            self.empty_panel.setVisible(page is None)
        self.reference_strip.setVisible(bool(page and page.reference))
        for widget in (self.rename, self.page_actions, self.reference_button, self.library_reference):
            widget.setEnabled(page is not None)
        for widget in (self.reference_visible, self.reference_on_top, self.opacity_title,
                       self.opacity, self.opacity_label, self.peek, self.difference_view):
            widget.setVisible(not self.reference.isNull())
            widget.setEnabled(not self.reference.isNull())
        self.size_label.setText(f"{page.width} × {page.height}" if page else "")
        self.reference_label.show_name("")
        self.opacity_label.setText("")
        if page:
            with (QSignalBlocker(self.reference_visible), QSignalBlocker(self.reference_on_top),
                  QSignalBlocker(self.opacity)):
                self.reference_visible.setChecked(page.reference_visible)
                self.reference_on_top.setChecked(page.reference_on_top)
                self.opacity.setValue(page.opacity)
            self.opacity_label.setText(f"{page.opacity}%")
            if page.reference:
                state = "底片缺失或尺寸已变化" if self.reference.isNull() else "底片"
                self.reference_label.show_name(f"{state} · {page.reference.name}")
            else:
                self.reference_label.show_name("尚未导入底片")

    def _reference_options(self) -> None:
        if self.page:
            self.page.reference_visible = self.reference_visible.isChecked()
            self.page.reference_on_top = self.reference_on_top.isChecked()
            self.page.opacity = self.opacity.value()
            self.opacity_label.setText(f"{self.page.opacity}%")
            self.canvas.update()
            self._changed()

    def _refresh_assets(self) -> None:
        current = self.assets.currentItem()
        previous_current = current.data(ASSET_ROLE) if current else None
        selected = {it.data(ASSET_ROLE) for it in self.assets.selectedItems()}
        self.images, self.asset_errors = scan_c_images(self.project)
        for asset in self.project.assets:
            try:
                image = QImage(str(self.project.path_for(asset)))
                if image.isNull():
                    raise ValueError("文件缺失或无法读取")
                self.images[asset] = image
            except (OSError, ValueError) as exc:
                self.asset_errors.append(f"{asset.name} · {exc}")
        self.assets.clear()
        for asset, image in sorted(self.images.items(), key=lambda entry: entry[0].name.casefold()):
            item = self._add_image_item(asset, image)
            if asset == previous_current:
                self.assets.setCurrentItem(item, QItemSelectionModel.NoUpdate)
            item.setSelected(asset in selected)
        for asset in self.project.assets:
            if asset in self.images:
                continue
            item = QListWidgetItem(f"{asset.name}（无法读取）")
            item.setData(ASSET_ROLE, asset)
            item.setToolTip(asset.path)
            item.setFlags(item.flags() & ~Qt.ItemIsDragEnabled)
            self.assets.addItem(item)
            if asset == previous_current:
                self.assets.setCurrentItem(item, QItemSelectionModel.NoUpdate)
            item.setSelected(asset in selected)
        self._filter_assets()
        self.error_button.setVisible(bool(self.asset_errors))
        self.error_button.setText(f"查看 {len(self.asset_errors)} 项读取问题")
        self._refresh_layers(self._selection())

    def _add_image_item(self, asset, image):
        image = image.convertToFormat(QImage.Format_ARGB32_Premultiplied if image.hasAlphaChannel()
                                      else QImage.Format_RGB32)
        self.images[asset] = image
        item = QListWidgetItem(asset.name)
        item.setData(ASSET_ROLE, asset)
        item.setToolTip(f"{asset.path}\n{image.width()} × {image.height()}")
        item.setIcon(asset_icon(image))
        self.assets.addItem(item)
        return item

    def _filter_assets(self, *_args) -> None:
        query = self.search.text().strip().casefold()
        matches = []
        with QSignalBlocker(self.assets):
            for row in range(self.assets.count()):
                item = self.assets.item(row)
                asset = item.data(ASSET_ROLE)
                visible = query in asset.name.casefold() or query in Path(asset.path).name.casefold()
                if not visible and item.isSelected():
                    item.setSelected(False)
                item.setHidden(not visible)
                if visible:
                    matches.append(item)
            current = self.assets.currentItem()
            remaining = self.assets.selectedItems()
            if not remaining:
                self.assets.setCurrentRow(self.assets.row(matches[0]) if matches else -1,
                                          QItemSelectionModel.ClearAndSelect)
            elif current is None or current.isHidden():
                self.assets.setCurrentItem(remaining[0], QItemSelectionModel.NoUpdate)
        total = self.assets.count()
        self.asset_count.setText(f"{len(matches)} / {total}" if query else str(total))
        self.asset_empty.setText("没有匹配的素材，试试其他名称。" if total else "导入 PNG/JPG，或刷新工程图片。")
        self.asset_empty.setVisible(not matches)
        self.select_assets.setEnabled(bool(matches))
        self._asset_selection_changed()

    def _asset_selection_changed(self, *_args) -> None:
        selected = self._selected_assets()
        self.add_asset.setEnabled(len(selected) == 1 and selected.issubset(self.images))
        imported = {a for a in selected.intersection(self.project.assets) if not a.symbol}
        self.delete_asset.setEnabled(bool(imported))
        self.delete_asset.setText(f"删除 {len(imported)} 项…" if len(imported) > 1 else "删除素材…")
        self.delete_asset.setToolTip("删除选中的导入图片（Delete），工程 C 图片会保留")

    def _selected_assets(self):
        return {it.data(ASSET_ROLE) for it in self.assets.selectedItems() if not it.isHidden()}

    def _asset_context_menu(self, pos):
        item = self.assets.itemAt(pos)
        if item is None:
            return
        if not item.isSelected():
            self.assets.setCurrentItem(item, QItemSelectionModel.ClearAndSelect)
        menu = QMenu(self.assets)
        action = menu.addAction(self.delete_asset.text())
        action.setEnabled(self.delete_asset.isEnabled())
        use_reference = menu.addAction("设为当前页底片")
        asset = item.data(ASSET_ROLE)
        use_reference.setEnabled(self.page is not None and len(self._selected_assets()) == 1 and asset in self.images)
        chosen = menu.exec(self.assets.viewport().mapToGlobal(pos))
        if chosen is action:
            self._delete_selected_assets()
        elif chosen is use_reference:
            self._use_library_reference(asset)
        menu.deleteLater()

    @staticmethod
    def _remaining_index(layers, index, assets):
        if isinstance(index, tuple):
            mapped = (LayoutDialog._remaining_index(layers, i, assets) for i in index)
            return tuple(i for i in mapped if i >= 0)
        if index < 0 or index >= len(layers):
            return -1
        if layers[index].kind == "image" and layers[index].asset in assets:
            return -1
        return index - sum(layer.kind == "image" and layer.asset in assets for layer in layers[:index])

    def _delete_selected_assets(self):
        selection = self._selected_assets()
        assets = {a for a in self.project.assets if a in selection and not a.symbol}
        if not assets:
            return
        affected = []
        references_changed = False
        for page in self.project.pages:
            image_count = sum(l.kind == "image" and l.asset in assets for l in page.layers)
            arc_count = sum(l.kind == "arc" and l.asset in assets for l in page.layers)
            uses = []
            if image_count:
                uses.append(f"移除 {image_count} 个图片图层")
            if arc_count:
                uses.append(f"{arc_count} 个圆弧恢复纯色")
            if page.reference in assets:
                uses.append("移除底片")
                references_changed = True
            if uses:
                affected.append(f"「{page.name}」：{'，'.join(uses)}")
        question = QMessageBox(self)
        question.setIcon(QMessageBox.Warning)
        question.setWindowTitle("删除导入素材")
        question.setTextFormat(Qt.PlainText)
        count = len(assets)
        question.setText(f"删除素材「{next(iter(assets)).name}」？" if count == 1 else f"删除选中的 {count} 张导入图片？")
        impact = "\n".join(affected[:5]) or "当前所有页面均未使用所选图片。"
        if len(selection) > count:
            impact += f"\n另有 {len(selection) - count} 项工程素材将保留。"
        if len(affected) > 5:
            impact += f"\n共涉及 {len(affected)} 个页面，完整清单见详细信息。"
        question.setInformativeText(impact + "\n\n将从素材库移除并清理工作区导入副本，保留导入来源的原图。")
        question.setDetailedText("\n".join(sorted(a.path for a in assets)) + ("\n\n" + "\n".join(affected) if affected else ""))
        confirm = question.addButton("删除素材", QMessageBox.DestructiveRole)
        cancel = question.addButton("取消", QMessageBox.RejectRole)
        question.setDefaultButton(cancel)
        question.setEscapeButton(cancel)
        question.exec()
        if question.clickedButton() is not confirm:
            return
        selected = self._remaining_index(self.page.layers, self._selection(), assets) if self.page else -1
        try:
            self.project.delete_imports(assets)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "未能删除素材", f"素材与图层仍然保留。\n{exc}")
            return

        for history in (self.undo_history, self.redo_history):
            for stack in history.values():
                for i, (layers, index) in enumerate(stack):
                    if any(layer.asset in assets for layer in layers):
                        stack[i] = (layers_without_assets(layers, assets), self._remaining_index(layers, index, assets))
        if assets.issubset(self.images):
            with QSignalBlocker(self.assets):
                for row in reversed(range(self.assets.count())):
                    asset = self.assets.item(row).data(ASSET_ROLE)
                    if asset in assets:
                        del self.images[asset]
                        self.assets.takeItem(row)
            self._filter_assets()
        else:
            # Also remove this missing/corrupt import from the diagnostics list.
            self._refresh_assets()
        if references_changed:
            self.reference = self.project.reference_image(self.page) if self.page else QImage()
            self._refresh_reference()
            self.references_changed.emit()
        self._refresh_layers(selected)
        if self.flush() and not self.project.pending_image_deletes:
            self.save_status.setText("布局已保存")
            self.retry.hide()
            self._notify(f"已删除 {count} 张导入图片")

    def _add_current_asset(self) -> None:
        item = self.assets.single_selected()
        if item is not None and not item.isHidden():
            self._add_asset_item(item)

    def _show_asset_errors(self) -> None:
        message = QMessageBox(self)
        message.setWindowTitle("素材读取问题")
        message.setText(f"{len(self.asset_errors)} 项素材无法读取。")
        message.setDetailedText("\n".join(self.asset_errors))
        message.exec()

    def _import_assets(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "导入素材", "", _RASTER_FILTER)
        self._import_image_files(paths)

    def _import_image_files(self, paths):
        imported, errors = [], []
        for path in map(Path, paths):
            try:
                imported.append(self.project.store_raster(path))
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                errors.append(f"{path.name} · {exc}")
        if imported:
            self.project.assets.extend(imported)
            self.search.clear()
            if self.asset_errors:
                self._refresh_assets()
            else:
                for asset in imported:
                    image = QImage(str(self.project.path_for(asset)))
                    if image.isNull():
                        self._refresh_assets()
                        break
                    self._add_image_item(asset, image)
                else:
                    self.assets.sortItems()
                    self._filter_assets()
            for row in range(self.assets.count()):
                item = self.assets.item(row)
                if item.data(ASSET_ROLE) == imported[0]:
                    self.assets.setCurrentItem(item, QItemSelectionModel.ClearAndSelect)
                    self.assets.scrollToItem(item)
                    break
            self._changed()
        if errors:
            QMessageBox.warning(self, "素材导入失败", "\n".join(errors))
        return imported

    def _drop_image_files(self, paths, x, y):
        for index, asset in enumerate(self._import_image_files(paths)):
            if asset in self.images:
                self._add_layer(asset, x + index * 8, y + index * 8)

    def _add_asset_item(self, item: QListWidgetItem) -> None:
        if item.data(ASSET_ROLE) not in self.images:
            return
        if self.page is None:
            self._new_page()
        if self.page:
            asset = item.data(ASSET_ROLE)
            image = self.images[asset]
            parent = self._insertion_parent()
            area = parent or self.page
            self._append_layer(Layer(asset, area.width // 2 - image.width() // 2,
                                     area.height // 2 - image.height() // 2,
                                     align="CENTER", parent=parent.key if parent else ""))

    def _insertion_parent(self):
        indices = self._selection()
        if len(indices) == 1:
            selected = self.page.layers[indices[0]]
            return selected if selected.kind == "container" else self.page.container(selected.parent)
        if can_group(self.page, indices):
            return self.page.container(self.page.layers[indices[0]].parent)
        return None

    def _add_layer(self, asset: Asset, x: int, y: int) -> None:
        self._append_layer(self.page.image_at(asset, x, y))

    def _append_layer(self, layer):
        self._finish_pending_fields()
        self._remember_layers()
        self.page.layers.append(layer)
        self._refresh_layers(len(self.page.layers) - 1)
        self.canvas.setFocus()
        self._changed()

    def _next_container_number(self):
        n = 1
        while self.page.container(f"page_{n}"):
            n += 1
        return n

    def _duplicate_layer(self):
        index = self._index()
        if index < 0:
            return
        layer = self.page.layers[index]
        if layer.kind == "container":
            key = f"page_{self._next_container_number()}"
            clones = [replace(layer, key=key, name=f"{layer.title} 副本")]
            clones.extend(replace(self.page.layers[i], parent=key) for i in self.page.siblings(layer.key))
        else:
            clones = [replace(layer)]
        self._remember_layers()
        self.page.layers[index + 1:index + 1] = clones
        self._refresh_layers(index + 1)
        self.canvas.setFocus()
        self._changed()
        self._notify("副本已在原位选中，可按方向键或拖动定位。")

    def _new_widget(self, kind, font_symbol=""):
        if not self.page:
            self._new_page()
        if not self.page:
            return
        parent = self._insertion_parent() if kind != "container" else None
        area = parent or self.page
        if kind == "container":
            n = self._next_container_number()
            layer = Layer(kind=kind, key=f"page_{n}", name=f"page {n}",
                          width=area.width, height=area.height)
        elif kind == "arc":
            side = min(area.width, area.height)
            layer = Layer(kind=kind, width=side, height=side, parent=parent.key if parent else "")
        elif kind == "chart":
            layer = Layer(kind=kind, width=min(area.width, 165), height=min(area.height, 120),
                          parent=parent.key if parent else "")
        else:
            font = self.canvas.fonts.resolve(font_symbol)[0] if font_symbol else None
            layer = Layer(kind=kind, text=(font.sample() or "文本") if font else "文本",
                          font_symbol=font_symbol, auto_size=True, text_align="AUTO",
                          parent=parent.key if parent else "",
                          width=min(area.width, 120), height=min(area.height, max(24, font.height if font else 0)))
        if kind == "container":
            dialog = ContainerDialog(layer, self)
            if not dialog.exec():
                return
            layer = dialog.layer
        layer.x = area.width // 2 - layer.width // 2
        layer.y = area.height // 2 - layer.height // 2
        layer.align = "CENTER"
        if kind == "text":
            self._resize_auto_text(self.page, layer)
        self._append_layer(layer)
        if kind == "text":
            self.text_fields.content.setFocus()
            self.text_fields.content.selectAll()

    def _edit_widget(self):
        index = self._index()
        if index < 0:
            return
        layer = self.page.layers[index]
        if layer.kind == "text":
            self.text_fields.content.setFocus()
            return
        if layer.kind != "container":
            return
        dialog = ContainerDialog(layer, self)
        if dialog.exec() and dialog.layer != self.page.layers[index]:
            self._remember_layers()
            self.page.layers[index] = dialog.layer
            self._refresh_layers(index)
            self._changed()

    def refresh_fonts(self):
        settings = self.settings
        self.canvas.fonts = FontLibrary(self.project.workspace, settings.lvgl_source_dir(resource_root()),
                                        "lv_font_" + settings.lvgl.default_font)
        self.font_shelf.reload(self.canvas.fonts)
        self._remeasure_texts()
        self.canvas.update()

    def _refresh_library_tab(self):
        if self.library_tabs.currentWidget() is self.font_shelf:
            self.refresh_fonts()
            self._refresh_inspector()
        else:
            self._refresh_assets()

    def _fonts_changed(self):
        if not self.project.file.is_file():
            self._changed()
        self._remeasure_texts()
        self.canvas.update()
        self._refresh_inspector()

    def _resize_auto_text(self, page, layer):
        try:
            chain = self.canvas.fonts.resolve(layer.font_symbol)
            width, height = measure_label(layer, chain)
        except ValueError:
            return False
        if width > POSITION_LIMIT or height > POSITION_LIMIT:
            return False
        if (width, height) == (layer.width, layer.height):
            return True
        offset = alignment_offset(page, layer, layer.width, layer.height)
        old_width, old_height = layer.width, layer.height
        layer.width, layer.height = width, height
        updated = alignment_offset(page, layer, width, height)
        x = layer.x + offset[0] - updated[0]
        y = layer.y + offset[1] - updated[1]
        if abs(x) > POSITION_LIMIT or abs(y) > POSITION_LIMIT:
            layer.width, layer.height = old_width, old_height
            return False
        layer.x, layer.y = x, y
        return True

    def _remeasure_texts(self):
        changed = False
        for page in self.project.pages:
            for layer in page.layers:
                if layer.kind == "text" and layer.auto_size:
                    previous = (layer.x, layer.y, layer.width, layer.height)
                    self._resize_auto_text(page, layer)
                    changed |= previous != (layer.x, layer.y, layer.width, layer.height)
        if changed:
            self._changed()

    def _auto_text_ready(self, layer):
        if layer.kind != "text" or not layer.auto_size:
            return True
        try:
            size = measure_label(layer, self.canvas.fonts.resolve(layer.font_symbol))
        except ValueError:
            return False
        return size == (layer.width, layer.height)

    def _refresh_text_readiness(self, layer):
        ready = self._auto_text_ready(layer)
        self.copy_coords.setEnabled(ready)
        self.copy_code.setEnabled(ready)
        self.offset_x.setEnabled(ready)
        self.offset_y.setEnabled(ready)
        message = self.canvas.fonts.describe(layer.font_symbol, layer.text)
        if not ready:
            message += " · 自动宽高不可计算，请检查字体和内容长度"
        self.text_fields.metrics.setText(message)

    def _use_font(self, symbol):
        index = self._index()
        if index >= 0 and self.page.layers[index].kind == "text":
            self._edit_text_property("font_symbol", symbol)
            self._refresh_inspector()
        else:
            self._new_widget("text", symbol)

    def update_settings(self, settings):
        self.settings = settings
        lvgl = settings.lvgl_source_dir(resource_root())
        if (self.canvas.fonts.lvgl != lvgl
                or self.canvas.fonts.default != "lv_font_" + settings.lvgl.default_font):
            self.refresh_fonts()
        self._refresh_inspector()

    def _reparent(self, *_args):
        index = self._index()
        if index < 0:
            return
        layer = self.page.layers[index]
        key = self.parent_box.currentData()
        if key is None or layer.kind == "container" or key == layer.parent:
            return
        old, new = self.page.container(layer.parent), self.page.container(key)
        x = layer.x + (old.x if old else 0) - (new.x if new else 0)
        y = layer.y + (old.y if old else 0) - (new.y if new else 0)
        if max(abs(x), abs(y)) > POSITION_LIMIT:
            self._notify("转换后的局部坐标超出范围，请先移动控件。")
            self._refresh_inspector()
            return
        self._remember_layers()
        layer.x, layer.y, layer.parent = x, y, key
        self._refresh_layers(index)
        self._changed()

    def _index(self) -> int:
        indices = self._selection()
        return indices[0] if len(indices) == 1 else -1

    def _selection(self):
        if not self.page:
            return ()
        return tuple(sorted(item.data(ASSET_ROLE) for item in self.layers.selectedItems()))

    def _snapshot(self):
        return [replace(layer) for layer in self.page.layers], self._selection()

    def _remember_layers(self) -> None:
        self._push_history(self.page.id, self._snapshot())

    def _push_history(self, page_id, snapshot):
        self.typing_timer.stop()
        self.undo_history.setdefault(page_id, deque(maxlen=60)).append(snapshot)
        self.redo_history.pop(page_id, None)
        self._update_history_buttons()

    def _update_history_buttons(self) -> None:
        page_id = self.page.id if self.page else ""
        self.undo.setEnabled(bool(self.undo_history.get(page_id)))
        self.redo.setEnabled(bool(self.redo_history.get(page_id)))

    def _restore_layers(self, redo: bool) -> None:
        source, target = self.undo_history, self.redo_history
        if redo:
            source, target = target, source
        if not self.page or not source.get(self.page.id):
            return
        target.setdefault(self.page.id, deque(maxlen=60)).append(self._snapshot())
        self.page.layers, selected = source[self.page.id].pop()
        for layer in self.page.layers:
            if layer.kind == "text" and layer.auto_size:
                self._resize_auto_text(self.page, layer)
        self._refresh_layers(selected)
        self._changed()
        self.canvas.setFocus()

    def _refresh_layers(self, selected: int | tuple[int, ...] = -1) -> None:
        selected = (selected,) if isinstance(selected, int) else selected
        with QSignalBlocker(self.layers):
            self.layers.clear()
            if self.page:
                indices = []
                for i in reversed(self.page.siblings("")):
                    indices.append(i)
                    if self.page.layers[i].kind == "container":
                        indices.extend(reversed(self.page.siblings(self.page.layers[i].key)))
                for i in indices:
                    layer = self.page.layers[i]
                    prefix = "    ↳ " if layer.parent else ""
                    suffix = "（素材缺失）" if layer.asset and layer.asset not in self.images else ""
                    category = {"image": "", "text": "文本 · ", "container": "Page · ",
                                "arc": "", "chart": ""}[layer.kind]
                    item = QListWidgetItem(prefix + category + layer.title + suffix)
                    item.setData(ASSET_ROLE, i)
                    item.setToolTip(layer.asset.path if layer.asset else layer.title)
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked if layer.visible else Qt.CheckState.Unchecked)
                    self.layers.addItem(item)
                for i in selected:
                    if i in indices:
                        self.layers.setCurrentRow(indices.index(i), QItemSelectionModel.Select)
        self._select_layer()

    def _refresh_canvas(self) -> None:
        selected = self._selection()
        self.canvas.configure(self.page, self.images, self.reference,
                              selected[0] if selected else -1, selection=selected)
        self._refresh_tools()

    def _toggle_anchor(self, index):
        target = "selection" if self.canvas.anchor_layer == index else index
        row = self.align_target.findData(target)
        if row >= 0:
            self.align_target.setCurrentIndex(row)

    def _target_changed(self, *_):
        self._refresh_tools()
        self.canvas.update()

    def _refresh_tools(self):
        selected = self.canvas.selection
        multiple = len(selected) > 1
        layer = self.page.layers[selected[0]] if selected else None
        editing = self.canvas.editing_pivot
        same_parent = can_group(self.page, selected)
        signature = (self.page.id, selected, tuple(self.page.layers[i].title for i in selected)) if multiple else None
        if signature != self._target_selection:
            retain = (multiple and self._target_selection and self._target_selection[0] == self.page.id
                      and self.canvas.anchor_layer in selected)
            self._target_selection = signature
            with QSignalBlocker(self.align_target):
                self.align_target.clear()
                if multiple:
                    self.align_target.addItem("选区外框", "selection")
                    self.align_target.addItem("整组对齐到所属 page" if layer.parent else "整组对齐到画布", "parent")
                    for i in selected:
                        name = f"固定 {i + 1} · {self.page.layers[i].title}"
                        self.align_target.addItem(self.align_target.fontMetrics().elidedText(name, Qt.ElideMiddle, 200), i)
                        self.align_target.setItemData(self.align_target.count() - 1, name, Qt.ToolTipRole)
                    if retain:
                        self.align_target.setCurrentIndex(self.align_target.findData(self.canvas.anchor_layer))
        target = self.align_target.currentData() if multiple and same_parent else "selection"
        pinned = isinstance(target, int)
        self.canvas.anchor_layer = target if pinned else None
        for bar in self.target_bar, self.line_bar:
            bar.setVisible(multiple)
            bar.setEnabled(same_parent and not editing)
        self.alignment_bar.setVisible(bool(selected))
        self.alignment_bar.setEnabled(same_parent and not editing)
        self.alignment_bar.set_target(multiple, bool(layer and layer.parent), target, self.canvas.snap_options.visible)
        self.spacing_bar.setVisible(multiple)
        self.spacing_bar.setEnabled(same_parent and len(selected) >= 3)
        self.match.setEnabled(bool(layer and not multiple and layer.kind == "image" and
                                   layer.asset in self.images and not editing and not self.reference.isNull()))
        if multiple:
            for button in self.space_x, self.space_y:
                button.setToolTip("至少三个图层，均分间距并保持黄色参考层不动。" if pinned else
                                  "至少三个图层，保持两端不动，均分图层间的空隙。")
            if not same_parent:
                hint = "所选图层分属不同父级。请选择同一画布或同一 page 中的图层。"
            elif pinned:
                hint = "对齐或排列时，黄色参考层保持原位。"
            else:
                hint = "按指定间距排成行列，或选中三层以上均分现有间距。"
            self.layer_empty.setText(f"已选 {len(selected)} 个图层\n{hint}")
        else:
            self.layer_empty.setText("选中图层查看属性。Ctrl 点击多选，可一起移动和对齐。")

    def _select_layer(self, *_args) -> None:
        selected = self.layers.selectedItems()
        if len(selected) == 1 and self.layers.currentItem() is not selected[0]:
            self.layers.setCurrentItem(selected[0], QItemSelectionModel.NoUpdate)
        self.move_fields_timer.stop()
        self.typing_timer.stop()
        self._end_arc_slide()
        self._refresh_canvas()
        self._refresh_inspector()
        self.details_scroll.verticalScrollBar().setValue(0)

    def _canvas_select(self, index: int) -> None:
        self._finish_pending_fields()
        row = next((r for r in range(self.layers.count())
                    if self.layers.item(r).data(ASSET_ROLE) == index), -1)
        self.layers.setCurrentRow(row, QItemSelectionModel.ClearAndSelect)

    def _toggle_layer_selection(self, index):
        self._finish_pending_fields()
        for row in range(self.layers.count()):
            if self.layers.item(row).data(ASSET_ROLE) == index:
                self.layers.setCurrentRow(row, QItemSelectionModel.Toggle)
                break

    def _begin_canvas_move(self):
        self.feedback.clear()
        if self.canvas.dragging:
            self.save_timer.stop()
            self._drag_snapshot = self.page, self._snapshot()
        else:
            self._remember_layers()

    def _finish_canvas_move(self):
        # A cancelled gesture or a return to the starting position should not
        # consume an undo step or clear a previously available redo.
        if self._drag_snapshot is not None:
            page, snapshot = self._drag_snapshot
            self._drag_snapshot = None
            if page.layers != snapshot[0]:
                self._push_history(page.id, snapshot)
                self._changed()
            elif self.project.dirty:
                self.save_timer.start()
        self._sync_move_fields()
        self._update_canvas_hint()

    def _canvas_move(self, index: int, x: int, y: int) -> None:
        layer = self.page.layers[index]
        dx, dy = x - layer.x, y - layer.y
        for i in self.canvas.selection:
            self.canvas.move_damage(i, dx, dy)
            self.page.layers[i].x += dx
            self.page.layers[i].y += dy
        if self.canvas.dragging:
            if not self.move_fields_timer.isActive():
                self.move_fields_timer.start()
        else:
            self._sync_move_fields()
            self._changed()

    def _sync_move_fields(self):
        self.move_fields_timer.stop()
        index = self._index()
        if index < 0:
            return
        layer = self.page.layers[index]
        with QSignalBlocker(self.x), QSignalBlocker(self.y):
            self.x.setValue(layer.x)
            self.y.setValue(layer.y)
        if layer.asset is None or layer.asset in self.images:
            self._show_geometry(layer)

    def _layer_visibility(self, item: QListWidgetItem) -> None:
        index = item.data(ASSET_ROLE)
        self._remember_layers()
        self.page.layers[index].visible = item.checkState() == Qt.CheckState.Checked
        self.canvas.update()
        self._refresh_inspector()
        self._changed()

    def _toggle_pivot(self, enabled):
        self.canvas.set_pivot_edit(enabled)
        self._refresh_inspector()
        self.canvas.setFocus()

    def _apply_pivot(self, index, x, y):
        layer = self.page.layers[index]
        layer.pivot_x, layer.pivot_y = x, y
        self.canvas.update()
        self._refresh_inspector()
        self._changed()

    def _edit_pivot(self):
        self._remember_layers()
        self._apply_pivot(self._index(), self.pivot_x.value(), self.pivot_y.value())

    def _center_pivot(self):
        self._remember_layers()
        self._apply_pivot(self._index(), None, None)

    def _end_arc_slide(self):
        self._arc_slider_recorded = False

    def _edit_text_property(self, key, value):
        index = self._index()
        if index < 0:
            return
        layer = self.page.layers[index]
        if layer.kind != "text" or getattr(layer, key) == value:
            return
        if key != "text" or not self.typing_timer.isActive():
            self._remember_layers()
        setattr(layer, key, value)
        if key == "auto_size" and not value:
            layer.width = max(1, min(layer.width, 4096))
            layer.height = max(1, min(layer.height, 4096))
        if layer.auto_size and key in ("auto_size", "text", "font_symbol", "letter_space", "line_space"):
            self._resize_auto_text(self.page, layer)
        if key in ("auto_size", "text", "font_symbol", "letter_space", "line_space"):
            for name in ("width", "height"):
                field = self.text_fields.numbers[name]
                with QSignalBlocker(field):
                    field.setRange(0 if name == "width" and layer.auto_size else 1,
                                   POSITION_LIMIT if layer.auto_size else 4096)
                    field.setEnabled(not layer.auto_size)
                    field.setValue(getattr(layer, name))
            with QSignalBlocker(self.x), QSignalBlocker(self.y):
                self.x.setValue(layer.x)
                self.y.setValue(layer.y)
            self._show_geometry(layer)
        if key == "text":
            self.typing_timer.start()
            with QSignalBlocker(self.layers):
                item = self.layers.currentItem()
                item.setText(("    ↳ " if layer.parent else "") + "文本 · " + layer.title)
                item.setToolTip(layer.title)
        if key in ("text", "font_symbol"):
            self.text_fields.metrics.setText(self.canvas.fonts.describe(layer.font_symbol, layer.text))
            self.text_fields.font_symbol.setToolTip(layer.font_symbol or "继承父字体")
        elif key == "color":
            self.text_fields.show_color(value)
        elif key in ("width", "height"):
            self._show_geometry(layer)
        self._refresh_text_readiness(layer)
        self.canvas.update()
        self._changed()

    def _edit_arc_property(self, key, value):
        index = self._index()
        if index < 0:
            return
        layer = self.page.layers[index]
        if layer.kind != "arc":
            return
        is_common = key in ("name", "width", "height", "asset")
        if getattr(layer if is_common else layer.arc, key) == value:
            return
        sliding = key == "value" and self.arc_fields.slider.isSliderDown()
        if not (sliding and self._arc_slider_recorded):
            self._remember_layers()
        self._arc_slider_recorded = sliding
        if is_common:
            setattr(layer, key, value)
        else:
            changes = {key: value}
            if key == "minimum":
                changes["value"] = max(layer.arc.value, value)
            elif key == "maximum":
                changes["value"] = min(layer.arc.value, value)
            layer.arc = replace(layer.arc, **changes)
        if key in ("minimum", "maximum", "value"):
            self.arc_fields.update_range(layer.arc)
        elif key in self.arc_fields.colors:
            self.arc_fields.update_color(key, value)
        elif key in ("name", "asset"):
            missing = layer.asset and layer.asset not in self.images
            with QSignalBlocker(self.layers):
                item = self.layers.currentItem()
                item.setText(("    ↳ " if layer.parent else "") + layer.title + ("（素材缺失）" if missing else ""))
                item.setToolTip(layer.asset.path if layer.asset else layer.title)
            if key == "asset":
                self._refresh_inspector()
        elif key in ("width", "height"):
            self._show_geometry(layer)
        self.canvas.update()
        self._changed()

    def _edit_chart_property(self, key, value):
        index = self._index()
        if index < 0:
            return
        layer = self.page.layers[index]
        if layer.kind != "chart":
            return
        target = layer if key in ("width", "height") else layer.chart
        if getattr(target, key) == value:
            return
        self._remember_layers()
        if key in ("width", "height"):
            setattr(layer, key, value)
            self._show_geometry(layer)
        else:
            layer.chart = replace(layer.chart, **{key: value})
        self.chart_fields.load(layer)
        self.canvas.update()
        self._changed()

    def _refresh_inspector(self) -> None:
        index = self._index()
        layer = self.page.layers[index] if index >= 0 else None
        image = self.images.get(layer.asset) if layer else None
        is_image = layer is not None and layer.kind == "image"
        valid = layer is not None and (layer.asset is None or image is not None)
        is_arc = layer is not None and layer.kind == "arc"
        is_chart = layer is not None and layer.kind == "chart"
        is_text = layer is not None and layer.kind == "text"
        self.font_shelf.apply.setText("应用到选中文本" if is_text else "用此字体添加文本")
        parent = self.page.container(layer.parent) if layer else None
        can_pick = is_image and valid and layer.visible and (not parent or parent.visible)
        if not can_pick and self.canvas.editing_pivot:
            self.canvas.set_pivot_edit(False)
        self._refresh_tools()
        self._update_history_buttons()
        self.details_scroll.setVisible(layer is not None)
        self.layer_empty.setVisible(layer is None)
        self.copy_bar.setVisible(layer is not None)
        if is_arc or is_text or is_chart:
            rows = min(self.layers.count(), 5)
            self.layers.setMaximumHeight(max(52, rows * self.layers.sizeHintForRow(0) + 6))
        else:
            self.layers.setMaximumHeight(16777215)
        self._update_canvas_hint()
        for widget in (self.x, self.y, self.scale, self.layer_opacity,
                       self.rotation, self.align, self.remove, self.duplicate):
            widget.setEnabled(layer is not None)
        siblings = self.page.siblings(layer.parent) if layer else []
        self.up.setEnabled(bool(siblings) and index != siblings[-1])
        self.down.setEnabled(bool(siblings) and index != siblings[0])
        self.relink.setVisible(is_image and not valid)
        self.form.setRowVisible(self.scale, is_image)
        self.form.setRowVisible(self.angle_row, is_image)
        self.form.setRowVisible(self.pivot_fields, is_image and valid)
        self.form.setRowVisible(self.pivot_actions, is_image and valid)
        self.arc_fields.setVisible(is_arc)
        self.chart_fields.setVisible(is_chart)
        self.text_fields.setVisible(is_text)
        self.pick_pivot.setEnabled(can_pick)
        with QSignalBlocker(self.pick_pivot):
            self.pick_pivot.setChecked(self.canvas.editing_pivot)
            self.pick_pivot.setText("完成选点" if self.canvas.editing_pivot else "画布选点")
        if is_image and valid:
            px, py = layer.pivot(*layer.size(self.images))
            with QSignalBlocker(self.pivot_x), QSignalBlocker(self.pivot_y):
                self.pivot_x.setValue(px)
                self.pivot_y.setValue(py)
            self.center_pivot.setEnabled(layer.pivot_x is not None)
        if is_arc:
            self.arc_fields.load(layer, self.images)
        if is_chart:
            self.chart_fields.load(layer)
        self.form.setRowVisible(self.widget_edit, bool(layer and layer.kind == "container"))
        if is_text:
            self.text_fields.load(layer, self.canvas.fonts)
        groups = [g for g in self.page.layers if g.kind == "container"] if self.page else []
        self.form.setRowVisible(self.parent_box, bool(layer and layer.kind != "container" and groups))
        with QSignalBlocker(self.parent_box):
            self.parent_box.clear()
            self.parent_box.addItem("画布根节点", "")
            for group in groups:
                self.parent_box.addItem(f"{group.name} · {group.key}", group.key)
            if layer:
                self.parent_box.setCurrentIndex(self.parent_box.findData(layer.parent))
        ready = bool(layer and self._auto_text_ready(layer))
        self.copy_coords.setEnabled(valid and ready)
        self.copy_code.setEnabled(valid and ready)
        if is_text and not ready:
            self.text_fields.metrics.setText(
                self.text_fields.metrics.text() + " · 自动宽高不可计算，请检查字体和内容长度")
        if layer:
            with (QSignalBlocker(self.x), QSignalBlocker(self.y), QSignalBlocker(self.scale),
                  QSignalBlocker(self.layer_opacity), QSignalBlocker(self.rotation),
                  QSignalBlocker(self.align)):
                self.x.setValue(layer.x)
                self.y.setValue(layer.y)
                self.scale.setValue(layer.scale)
                self.layer_opacity.setValue(layer.opacity)
                self.rotation.setValue(layer.rotation / 10)
                self.align.setCurrentIndex(self.align.findData(layer.align))
        self.original.clear()
        self.bounds.clear()
        for field in (self.offset_x, self.offset_y):
            field.setEnabled(valid and ready)
            if not valid:
                field.clear()
        if valid:
            self._show_geometry(layer)

    def _show_geometry(self, layer):
        width, height = layer.size(self.images)
        self.original.setText(f"{width} × {height}")
        x, y, w, h = drawn_bounds(layer, width, height)
        parent = self.page.container(layer.parent)
        self.bounds.setText(f"({x + (parent.x if parent else 0)}, {y + (parent.y if parent else 0)}) · {w} × {h}")
        dx, dy = alignment_offset(self.page, layer, width, height)
        for field, offset, pos in ((self.offset_x, dx, layer.x), (self.offset_y, dy, layer.y)):
            with QSignalBlocker(field):
                field.setRange(offset - pos - POSITION_LIMIT, offset - pos + POSITION_LIMIT)
                field.setValue(offset)

    def _edit_offset(self, *_args):
        index = self._index()
        if index < 0:
            return
        layer = self.page.layers[index]
        dx, dy = alignment_offset(self.page, layer, *layer.size(self.images))
        self._apply_positions({index: (layer.x + self.offset_x.value() - dx,
                                       layer.y + self.offset_y.value() - dy)})

    def _edit_layer(self, *_args) -> None:
        index = self._index()
        if index >= 0:
            layer = self.page.layers[index]
            self._remember_layers()
            layer.x, layer.y = self.x.value(), self.y.value()
            layer.scale = self.scale.value()
            layer.opacity = self.layer_opacity.value()
            layer.rotation = round(self.rotation.value() * 10)
            layer.align = self.align.currentData()
            self.canvas.update()
            self._refresh_inspector()
            self._changed()

    def _reorder(self, step: int) -> None:
        index = self._index()
        if index < 0:
            return
        layers = self.page.layers
        siblings = self.page.siblings(layers[index].parent)
        target = siblings[siblings.index(index) + step]
        self._remember_layers()
        layers[index], layers[target] = layers[target], layers[index]
        self._refresh_layers(target)
        self._changed()

    def _remove_layer(self) -> None:
        index = self._index()
        if index < 0:
            return
        self._remember_layers()
        removed = self.page.layers.pop(index)
        if removed.kind == "container":
            self.page.layers[:] = [layer for layer in self.page.layers if layer.parent != removed.key]
        self._refresh_layers(min(index, len(self.page.layers) - 1))
        self._changed()

    def _relink(self) -> None:
        item = self.assets.single_selected()
        if item is None or item.isHidden() or item.data(ASSET_ROLE) not in self.images:
            self._notify("请先在素材库选中替代图片。")
            return
        index = self._index()
        self._remember_layers()
        self.page.layers[index].asset = item.data(ASSET_ROLE)
        self._refresh_layers(index)
        self._changed()

    def _notify(self, message: str) -> None:
        self.feedback.setText(message)
        self.feedback_timer.start(3000)

    def _copy_coordinates(self) -> None:
        layer = self.page.layers[self._index()]
        w, h = layer.size(self.images)
        x, y, dw, dh = drawn_bounds(layer, w, h)
        dx, dy = alignment_offset(self.page, layer, w, h)
        parent = self.page.container(layer.parent)
        coordinates = (
            f"{layer.title}\nParent={layer.parent or 'parent'}\nX={layer.x}, Y={layer.y}, W={w}, H={h}\n"
            f"LV_ALIGN_{layer.align}, X={dx}, Y={dy}, Scale={layer.scale}\n"
            f"Opacity={layer.opacity}%, Rotation={layer.rotation / 10:g}°\n"
            f"Draw X={x + (parent.x if parent else 0)}, Y={y + (parent.y if parent else 0)}, W={dw}, H={dh}")
        if layer.kind == "image":
            px, py = layer.pivot(w, h)
            coordinates += f"\nPivot X={px}, Y={py}"
        elif layer.kind == "arc":
            a = layer.arc
            coordinates += f"\nArc={a.start}° → {a.end}°, Value={a.value} [{a.minimum}, {a.maximum}]"
        QApplication.clipboard().setText(coordinates)
        self._notify("坐标已复制")

    def _copy_positioning_code(self) -> None:
        layer = self.page.layers[self._index()]
        if layer.kind == "container" and any(
            child.parent == layer.key and child.asset and child.asset not in self.images
            for child in self.page.layers
        ):
            self._notify("page 中有缺失图片，请先重新关联素材。")
            return
        if layer.kind == "container" and any(
                child.parent == layer.key and not self._auto_text_ready(child)
                for child in self.page.layers):
            self._notify("page 中的文本无法计算自动宽高，请检查字体和内容长度。")
            return
        QApplication.clipboard().setText(
            widget_code(self.page, self._index(), self.images))
        self._notify("LVGL 定位语句已复制")
