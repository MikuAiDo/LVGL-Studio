"""LVGL Studio settings model and persistence."""
from __future__ import annotations

import copy
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

WIDGET_KEYS = [
    "chart", "arc", "slider", "switch", "textarea", "keyboard",
    "table", "dropdown", "roller", "tabview", "calendar", "canvas", "image",
]
FONT_KEYS = ["14", "16", "20", "28"]
LOG_LEVELS = ["TRACE", "INFO", "WARN", "ERROR", "USER", "NONE"]
DEFAULT_FONTS = ["montserrat_14", "montserrat_16", "montserrat_20", "montserrat_28"]
COLOR_DEPTHS = {
    1: "1-bit (I1, monochrome)",
    8: "8-bit (L8, grayscale)",
    16: "16-bit (RGB565)",
    24: "24-bit (RGB888)",
    32: "32-bit (XRGB8888/ARGB8888)",
}
FRAME_SHAPES = {
    "rounded": "圆角矩形",
    "square": "方形",
    "circle": "圆形屏幕",
}


@dataclass
class DisplaySettings:
    width: int = 800
    height: int = 480
    color_depth: int = 16
    fit: bool = False
    zoom: int = 1
    background: str = "#101418"
    show_fps: bool = True


@dataclass
class LVGLSettings:
    mem_kb: int = 16384
    log_enabled: bool = True
    log_level: str = "WARN"
    default_font: str = "montserrat_14"
    fonts: dict[str, bool] = field(default_factory=lambda: {k: True for k in FONT_KEYS})
    widgets: dict[str, bool] = field(default_factory=lambda: {k: True for k in WIDGET_KEYS})


@dataclass
class BuildSettings:
    user_dir: str = "user_app"
    entry: str = "app_ui_init"
    sample: bool = True
    hal_stubs: bool = True
    build_type: str = "Release"
    gcc: str = ""
    gxx: str = ""
    cmake: str = ""
    ninja: str = ""
    build_dir: str = ""
    extra_defines: list[str] = field(default_factory=list)
    extra_include_dirs: list[str] = field(default_factory=list)


@dataclass
class PreviewSettings:
    fps: int = 20
    auto_reload: bool = False
    mouse_wheel: bool = False
    device_frame: bool = True
    frame_shape: str = "circle"
    show_coords: bool = True


@dataclass
class AdvancedSettings:
    lvgl_dir: str = ""
    lv_conf_dir: str = ""


@dataclass
class StudioSettings:
    display: DisplaySettings = field(default_factory=DisplaySettings)
    lvgl: LVGLSettings = field(default_factory=LVGLSettings)
    build: BuildSettings = field(default_factory=BuildSettings)
    preview: PreviewSettings = field(default_factory=PreviewSettings)
    advanced: AdvancedSettings = field(default_factory=AdvancedSettings)
    workspace: str = ""
    version: int = 1

    # ------------------------------------------------------------------ paths
    def user_source_dir(self, workspace: Path) -> Path:
        p = Path(self.build.user_dir)
        return p if p.is_absolute() else (workspace / p)

    def asset_directory(self, workspace: Path) -> Path:
        return workspace / "assets"

    def build_directory(self, workspace: Path) -> Path:
        if self.build.build_dir:
            p = Path(self.build.build_dir)
            return p if p.is_absolute() else (workspace / p)
        return workspace / ".lvgl-studio" / "build"

    def lvgl_source_dir(self, engine_root: Path) -> Path:
        if self.advanced.lvgl_dir:
            p = Path(self.advanced.lvgl_dir)
            return p if p.is_absolute() else (workspace_of(self) / p)
        return engine_root / "third_party" / "lvgl"

    # ------------------------------------------------------------------ json
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "StudioSettings":
        settings = cls()
        if not isinstance(data, dict):
            return settings
        settings.workspace = str(data.get("workspace", settings.workspace))
        settings.version = int(data.get("version", 1) or 1)

        def merge(section: Any, target: Any) -> None:
            if not isinstance(section, dict):
                return
            for key, value in section.items():
                if hasattr(target, key):
                    current = getattr(target, key)
                    if isinstance(current, dict) and isinstance(value, dict):
                        merged = dict(current)
                        for dk, dv in value.items():
                            if dk in merged:
                                merged[dk] = bool(dv)
                        setattr(target, key, merged)
                    elif isinstance(current, list) and isinstance(value, list):
                        setattr(target, key, [str(v) for v in value])
                    else:
                        setattr(target, key, value)

        merge(data.get("display"), settings.display)
        merge(data.get("lvgl"), settings.lvgl)
        merge(data.get("build"), settings.build)
        merge(data.get("preview"), settings.preview)
        merge(data.get("advanced"), settings.advanced)
        return settings

    def clone(self) -> "StudioSettings":
        return StudioSettings.from_dict(self.to_dict())

    # -------------------------------------------------------------- validation
    def validate(self, workspace: Path, engine_root: Path) -> list[str]:
        errors: list[str] = []
        d = self.display
        if not (64 <= int(d.width) <= 4096):
            errors.append("显示宽度必须在 64–4096 之间")
        if not (64 <= int(d.height) <= 4096):
            errors.append("显示高度必须在 64–4096 之间")
        if int(d.color_depth) not in COLOR_DEPTHS:
            errors.append("色深必须是 LVGL 支持的 1/8/16/24/32")
        if int(d.zoom) not in (1, 2, 3, 4):
            errors.append("预览缩放必须是 1x/2x/3x/4x")
        if not (1 <= int(self.preview.fps) <= 60):
            errors.append("预览 FPS 必须在 1–60 之间")
        if self.preview.frame_shape not in FRAME_SHAPES:
            errors.append("设备边框形状无效")
        if not (256 <= int(self.lvgl.mem_kb) <= 262144):
            errors.append("LVGL 内存必须在 256–262144 KB 之间")
        if self.lvgl.log_level not in LOG_LEVELS:
            errors.append("日志级别无效")
        if self.lvgl.default_font not in DEFAULT_FONTS:
            errors.append("默认字体无效")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", self.display.background or ""):
            errors.append("预览背景必须是 #RRGGBB 格式")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", self.build.entry or ""):
            errors.append("入口函数必须是合法 C 标识符")
        if self.build.build_type not in ("Release", "Debug", "RelWithDebInfo"):
            errors.append("构建类型无效")
        for key in FONT_KEYS:
            if self.lvgl.fonts.get(key, False) and self.lvgl.default_font == f"montserrat_{key}":
                pass
        if not any(self.lvgl.fonts.get(k, False) for k in FONT_KEYS):
            errors.append("至少启用一个 Montserrat 字体")
        for key in FONT_KEYS:
            if self.lvgl.default_font == f"montserrat_{key}" and not self.lvgl.fonts.get(key, False):
                errors.append(f"默认字体 montserrat_{key} 未启用")
        if self.build.sample:
            required_fonts = ("14", "20", "28")
            for key in required_fonts:
                if not self.lvgl.fonts.get(key, False):
                    errors.append(f"内置示例 UI 需要 Montserrat {key}；请启用或关闭示例")
            required_widgets = ("chart", "arc", "slider", "switch", "textarea", "keyboard")
            for key in required_widgets:
                if not self.lvgl.widgets.get(key, False):
                    errors.append(f"内置示例 UI 需要 {key} widget；请启用或关闭示例")
        if not workspace.is_dir():
            errors.append(f"工作区不存在：{workspace}")
        user_dir = self.user_source_dir(workspace)
        if not user_dir.is_dir():
            errors.append(f"用户源码目录不存在：{user_dir}")
        if self.advanced.lv_conf_dir:
            conf = Path(self.advanced.lv_conf_dir)
            if not conf.is_absolute():
                conf = workspace / conf
            if not (conf / "lv_conf.h").is_file():
                errors.append(f"自定义 lv_conf.h 不存在：{conf / 'lv_conf.h'}")
        if self.advanced.lvgl_dir:
            lv = Path(self.advanced.lvgl_dir)
            if not lv.is_absolute():
                lv = workspace / lv
            if not (lv / "lvgl.h").is_file():
                errors.append(f"LVGL 源码目录无效：{lv}")
        return errors

    # --------------------------------------------------------------- rebuilds
    def build_fingerprint(self) -> tuple[Any, ...]:
        """Values that require a C rebuild when changed."""
        return (
            self.display.color_depth,
            self.lvgl.mem_kb,
            self.lvgl.log_enabled,
            self.lvgl.log_level,
            self.lvgl.default_font,
            tuple(sorted(self.lvgl.fonts.items())),
            tuple(sorted(self.lvgl.widgets.items())),
            self.build.user_dir,
            self.build.entry,
            self.build.sample,
            self.build.hal_stubs,
            self.build.build_type,
            self.build.gcc,
            self.build.gxx,
            self.build.cmake,
            self.build.ninja,
            self.build.build_dir,
            tuple(self.build.extra_defines),
            tuple(self.build.extra_include_dirs),
            self.advanced.lvgl_dir,
            self.advanced.lv_conf_dir,
        )

    def runtime_fingerprint(self) -> tuple[Any, ...]:
        return (
            self.display.width,
            self.display.height,
            self.display.fit,
            self.display.background,
            self.preview.fps,
            self.preview.mouse_wheel,
            self.preview.device_frame,
            self.preview.show_coords,
        )


def workspace_of(settings: StudioSettings) -> Path:
    return Path(settings.workspace) if settings.workspace else Path.cwd()


def settings_path(workspace: Path) -> Path:
    return workspace / ".lvgl-studio" / "settings.json"


def load_settings(workspace: Path) -> StudioSettings:
    path = settings_path(workspace)
    if not path.is_file():
        settings = StudioSettings(workspace=str(workspace))
        if (workspace / "user_app").is_dir():
            settings.build.user_dir = "user_app"
        else:
            settings.build.user_dir = "."
        return settings
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        settings = StudioSettings(workspace=str(workspace))
        settings.build.user_dir = "user_app" if (workspace / "user_app").is_dir() else "."
        return settings
    settings = StudioSettings.from_dict(data)
    settings.workspace = str(workspace)
    return settings


def save_settings(settings: StudioSettings) -> Path:
    workspace = Path(settings.workspace) if settings.workspace else Path.cwd()
    path = settings_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(settings.to_dict(), indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    temp.replace(path)
    return path
