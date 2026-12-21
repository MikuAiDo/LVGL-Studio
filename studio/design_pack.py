"""Import a product's design references and original-size slices into a new project."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from PIL import Image

from .layout_project import LayoutProject, Page, read_raster
from .project_copy import _stage_project


@dataclass(frozen=True)
class DesignPack:
    root: Path
    references: tuple[Path, ...]
    assets: tuple[Path, ...]
    errors: tuple[str, ...]
    duplicates: tuple[str, ...]


def _natural_key(path: Path):
    # Compare stems first so "menu.png" precedes "menu2.png".
    parts = re.split(r"([0-9]+)", path.with_suffix("").as_posix().casefold())
    return tuple(int(s) if i % 2 else s for i, s in enumerate(parts)), path.as_posix()


def _check_location(path: Path, folder: Path):
    # A link or Windows junction may have changed since the preview was shown.
    if not path.is_relative_to(folder) or path.resolve(strict=True) != path:
        raise ValueError("路径超出来源目录或指向链接，已跳过")


def _product_root(folder: Path) -> Path:
    selected = folder.expanduser().absolute()
    if not selected.is_dir():
        raise ValueError(f"找不到切片文件夹。\n{selected}")
    if selected.name in ("底片", "切片") and (selected.parent / "底片").is_dir():
        root = selected.parent
    elif selected.name == "不带外圈" and selected.parent.name == "底片":
        root = selected.parent.parent
    else:
        root = selected
    if not (root / "底片").is_dir():
        raise ValueError("请选择单个产品的文件夹，里面应包含「底片」和可选的「切片」子目录。")
    product = root.resolve()
    _check_location(product / selected.relative_to(root), product)
    return product


def scan_design_pack(root: Path) -> DesignPack:
    root = _product_root(Path(root))
    errors, duplicates = [], []

    def files(folder):
        try:
            _check_location(folder, root)
            entries = sorted(folder.iterdir(), key=_natural_key)
        except (OSError, ValueError, RuntimeError) as exc:
            errors.append(f"{folder.relative_to(root)} · {exc}")
            return
        for entry in entries:
            if entry.name.casefold() == ".lvgl-studio":
                continue
            if entry.is_dir():
                yield from files(entry)
            elif entry.suffix.lower() in (".png", ".jpg", ".jpeg"):
                yield entry

    def unique(paths, *, references):
        seen = {}
        # For identical screens prefer the short human-readable name over
        # the numbered export, regardless of directory enumeration order.
        if references:
            paths = sorted(paths, key=lambda p: (len(p.stem), _natural_key(p)))
        for path in paths:
            try:
                _check_location(path, root)
                image = read_raster(path)
                # Different slice names can represent separate animation frames.
                name = "" if references else path.name.casefold()
                key = name, image.size, sha256(image.tobytes()).digest()
            except (OSError, ValueError, RuntimeError, SyntaxError, Image.DecompressionBombError) as exc:
                errors.append(f"{path.relative_to(root)} · {exc}")
                continue
            if key in seen:
                duplicates.append(f"{path.relative_to(root)} · 与 {seen[key].relative_to(root)} 相同")
            else:
                seen[key] = path
        return tuple(sorted(seen.values(), key=_natural_key))

    designs = list(files(root / "底片"))
    preferred = [p for p in designs if "不带外圈" in p.relative_to(root / "底片").parts[:-1]]
    references = unique(preferred, references=True)
    if not references:
        rest = set(designs).difference(preferred)
        references = unique(rest, references=True)
    library = root / "切片"
    assets = unique(files(library), references=False) if library.is_dir() else ()
    return DesignPack(root, references, assets, tuple(errors), tuple(duplicates))


def page_titles(references) -> list[str]:
    """Shorten long numbered exports while keeping names stable for a subset."""
    stems = [p.stem for p in references]
    names = []
    for stem in stems:
        match = re.fullmatch(r".{16,}[-_ ](\d+)", stem)
        names.append(f"画面 {match[1]}" if match else stem)
    counts = Counter(names)
    used = set()
    result = []
    for stem, name in zip(stems, names):
        version = re.search(r"[vV]\d+(?:\.\d+)*", stem)
        if counts[name] > 1 and version:
            name += f" · {version[0]}"
        title = name
        n = 2
        while title.casefold() in used:
            title = f"{name} ({n})"
            n += 1
        used.add(title.casefold())
        result.append(title)
    return result


def create_design_project(pack: DesignPack, destination: Path, first_page: Page,
                          *, references: tuple[Path, ...] | None = None) -> LayoutProject:
    """Create independent pages and one shared library, publishing only a complete project."""
    selected = pack.references if references is None else tuple(references)
    titles = dict(zip(pack.references, page_titles(pack.references)))
    if not selected:
        raise ValueError("请至少选择一张有效底片。")
    if len(set(selected)) != len(selected) or not set(selected).issubset(titles):
        raise ValueError("请重新选择本产品的底片，不能重复选择。")
    destination = Path(destination)
    if destination.resolve().is_relative_to(pack.root):
        raise ValueError("请在来源文件夹之外创建项目，保留原始设计文件。")
    size = first_page.width, first_page.height
    if not all(1 <= n <= 4096 for n in size):
        raise ValueError("画布宽高应在 1 至 4096 像素之间。")

    with _stage_project(destination) as staged:
        for path in selected:
            _check_location(path, pack.root / "底片")
            page = Page(titles[path], *size, first_page.shape, opacity=100, reference_on_top=False)
            page.reference = staged.store_raster(path, size)
            staged.pages.append(page)
        staged.active_page = staged.pages[0].id
        for path in pack.assets:
            _check_location(path, pack.root / "切片")
            staged.assets.append(staged.store_raster(path))
    return LayoutProject(destination)
