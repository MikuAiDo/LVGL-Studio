"""Create a standalone knob workspace from the bundled template."""
from __future__ import annotations

import shutil
from pathlib import Path

from .settings_model import StudioSettings, save_settings


def create_knob_project(template_dir: Path, target: Path,
                        fps: int = 30) -> StudioSettings:
    """Copy the template and write the standard 240x240 knob settings."""
    target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(template_dir, target, dirs_exist_ok=True)

    settings = StudioSettings(workspace=str(target))
    settings.display.width = 240
    settings.display.height = 240
    settings.display.color_depth = 16
    settings.display.background = "#000000"
    settings.display.fit = False
    settings.display.zoom = 1
    settings.display.show_fps = True
    settings.preview.fps = fps
    settings.preview.auto_reload = True
    settings.preview.device_frame = True
    settings.preview.frame_shape = "circle"
    settings.preview.show_coords = False
    settings.build.user_dir = "."
    settings.build.entry = "app_ui_init"
    settings.build.sample = False
    settings.build.hal_stubs = True
    settings.build.build_type = "Release"
    save_settings(settings)
    return settings
