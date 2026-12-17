"""Create standalone layout projects without changing the open workspace."""
from __future__ import annotations

import json
import shutil
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from .layout_assets import has_c_image, project_image_files
from .layout_fonts import FontLibrary, project_font_files
from .layout_project import LayoutProject, Page
from .settings_model import load_settings, settings_path


class MissingResourcesError(FileNotFoundError):
    """Files that have already gone missing from the original project."""


@contextmanager
def _stage_project(destination: Path):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"目标已存在，请更换项目名称或保存位置。\n{destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Use the same volume so the finished folder can be published with one rename.
    with TemporaryDirectory(prefix=".lvgl-", dir=destination.parent) as temp:
        staged = LayoutProject(Path(temp) / "project")
        yield staged
        staged.save()
        checked = LayoutProject(staged.workspace)
        if checked.load_error:
            raise ValueError(checked.load_error)
        staged.workspace.rename(destination)


def create_layout_project(destination: Path, first_page: Page) -> LayoutProject:
    with _stage_project(destination) as staged:
        staged.pages = [first_page]
        staged.active_page = first_page.id
    return LayoutProject(destination)


def _checked_file(path: Path) -> Path:
    if path.resolve() != path:
        raise ValueError(f"项目资源路径指向了其他位置：{path}")
    if not path.is_file():
        raise FileNotFoundError(f"找不到项目资源，请重新关联或移除后重试。\n{path}")
    return path


def _resource_files(project: LayoutProject, allow_missing: bool) -> set[Path]:
    files = set()
    missing = []
    assets = set(project.assets)
    for page in project.pages:
        if page.reference:
            assets.add(page.reference)
        assets.update(layer.asset for layer in page.layers if layer.asset)
    for asset in assets:
        relative = Path(asset.path)
        if relative.anchor or ".." in relative.parts or ":" in asset.path:
            raise ValueError(f"项目素材必须使用项目内的相对路径：{asset.path}")
        try:
            path = _checked_file(project.workspace / relative)
        except FileNotFoundError:
            missing.append(asset.path)
            continue
        if path.suffix.lower() not in {".png", ".jpg", ".jpeg"} and not (
                path.suffix.lower() == ".c" and has_c_image(path)):
            raise ValueError(f"无法识别项目素材：{asset.path}")
        files.add(path)
    if missing and not allow_missing:
        names = "、".join(sorted({Path(p).name for p in missing})[:5])
        raise MissingResourcesError(f"当前项目有 {len(missing)} 项图片或底片缺失。\n{names}")

    # Preserve unplaced images, fallback fonts and duplicate symbol declarations.
    # Leave unrelated firmware, caches and pending private-image deletions behind.
    files.update(path for path in project_image_files(project.workspace)
                 if path not in files and has_c_image(_checked_file(path)))
    files.update(path for path in project_font_files(project.workspace)
                 if FontLibrary.symbols(_checked_file(path)))
    files.update(_checked_file(path) for path in (project.directory / "fonts").glob("*.c"))
    return files


def _copy_layout_settings(source: Path, target: Path) -> None:
    if not settings_path(source).is_file():
        return
    _checked_file(settings_path(source))
    settings = load_settings(source)
    # Keep only the layout defaults, omitting local tool paths and build flags.
    data = {
        "display": {"width": settings.display.width, "height": settings.display.height},
        "preview": {"frame_shape": settings.preview.frame_shape},
        "lvgl": {"default_font": settings.lvgl.default_font},
    }
    path = settings_path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def copy_layout_project(project: LayoutProject, destination: Path, *, allow_missing=False) -> LayoutProject:
    """Snapshot current edits even when the source cannot be saved in place."""
    if project.load_error:
        raise ValueError(project.load_error)
    if destination.resolve().is_relative_to(project.workspace):
        raise ValueError("请将副本保存到当前项目文件夹之外。")
    with _stage_project(destination) as staged:
        staged.pages = project.pages
        staged.active_page = project.active_page
        staged.assets = project.assets
        for source in _resource_files(project, allow_missing):
            target = staged.workspace / source.relative_to(project.workspace)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        _copy_layout_settings(project.workspace, staged.workspace)
    return LayoutProject(destination)
