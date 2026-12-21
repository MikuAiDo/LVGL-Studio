"""Workspace data and LVGL geometry for the layout alignment tool."""
from __future__ import annotations

import json
import re
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps
from PySide6.QtCore import QIODevice, QLockFile, QRect, QRectF, QSaveFile
from PySide6.QtGui import QImage, QTransform

from .layout_arc import ArcStyle, arc_code
from .layout_chart import ChartStyle, chart_code


ALIGNMENTS = (
    "TOP_LEFT", "TOP_MID", "TOP_RIGHT", "LEFT_MID", "CENTER", "RIGHT_MID",
    "BOTTOM_LEFT", "BOTTOM_MID", "BOTTOM_RIGHT",
)
POSITION_LIMIT = 32767
SCALE_LIMIT = 65535
ROTATION_LIMIT = 3599  # LVGL uses tenths of a degree.


@dataclass(frozen=True)
class Asset:
    path: str
    symbol: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.path, str) or not self.path or not isinstance(self.symbol, str):
            raise ValueError("素材路径或符号无效")

    @property
    def name(self) -> str:
        return self.symbol or Path(self.path).name


@dataclass
class Layer:
    asset: Asset | None = None
    x: int = 0
    y: int = 0
    scale: int = 256
    align: str = "TOP_LEFT"
    visible: bool = True
    opacity: int = 100
    rotation: int = 0
    kind: str = "image"
    parent: str = ""
    key: str = ""
    name: str = ""
    width: int = 120
    height: int = 32
    text: str = ""
    font_size: int = 16
    font_symbol: str = ""
    letter_space: int = 0
    line_space: int = 0
    color: str = "#ffffff"
    text_align: str = "LEFT"
    auto_size: bool = False
    pivot_x: int | None = None
    pivot_y: int | None = None
    arc: ArcStyle | None = None
    chart: ChartStyle | None = None

    def __post_init__(self):
        if self.kind == "arc" and self.arc is None:
            self.arc = ArcStyle()
        if self.kind == "chart" and self.chart is None:
            self.chart = ChartStyle()

    def pivot(self, width: int, height: int) -> tuple[int, int]:
        if self.pivot_x is None:
            return width // 2, height // 2
        return self.pivot_x, self.pivot_y

    @property
    def title(self) -> str:
        if self.kind == "container":
            return self.name or self.key
        if self.kind == "text":
            return self.text.splitlines()[0][:36] if self.text else "空文本"
        if self.kind == "arc":
            return self.name or "圆弧"
        if self.kind == "chart":
            return self.name or "折线图"
        return self.asset.name

    def size(self, images) -> tuple[int, int]:
        if self.kind != "image":
            return self.width, self.height
        image = images.get(self.asset)
        return (image.width(), image.height()) if image is not None else (16, 16)


@dataclass
class Page:
    name: str
    width: int
    height: int
    shape: str
    id: str = field(default_factory=lambda: uuid4().hex)
    reference: Asset | None = None
    opacity: int = 50
    reference_visible: bool = True
    reference_on_top: bool = True
    layers: list[Layer] = field(default_factory=list)

    def container(self, key: str) -> Layer | None:
        if key:
            return next((l for l in self.layers if l.kind == "container" and l.key == key), None)
        return None

    def siblings(self, parent: str) -> list[int]:
        return [i for i, layer in enumerate(self.layers) if layer.parent == parent]

    def image_at(self, asset: Asset, x: int, y: int) -> Layer:
        """Use the pointer to pick the parent, before any snap adjustment."""
        parent = next((layer for layer in reversed(self.layers)
                       if layer.kind == "container" and layer.visible and layer.opacity
                       and layer.x <= x < layer.x + layer.width and layer.y <= y < layer.y + layer.height), None)
        return Layer(asset, x - parent.x if parent else x, y - parent.y if parent else y,
                     align="CENTER", parent=parent.key if parent else "")

    def draw_order(self) -> list[int]:
        order = []
        for index in self.siblings(""):
            order.append(index)
            if self.layers[index].kind == "container":
                order.extend(self.siblings(self.layers[index].key))
        return order


def alignment_offset(page: Page, layer: Layer, width: int, height: int) -> tuple[int, int]:
    column = ALIGNMENTS.index(layer.align) % 3
    row = ALIGNMENTS.index(layer.align) // 3
    parent = page.container(layer.parent) or page
    xs = (0, parent.width // 2 - width // 2, parent.width - width)
    ys = (0, parent.height // 2 - height // 2, parent.height - height)
    return layer.x - xs[column], layer.y - ys[row]


def image_geometry(layer: Layer, width: int, height: int, *, sampling=False) -> tuple[QRectF, QTransform]:
    """Return the scaled image rectangle and its rotation about the LVGL pivot."""
    pivot_x, pivot_y = layer.pivot(width, height)
    if sampling:
        # LVGL's SW sampler rotates pixel indices. Qt samples at half-pixel centers.
        pivot_x += 0.5
        pivot_y += 0.5
        factor = layer.scale / 256
        rect = QRectF(layer.x + pivot_x * (1 - factor), layer.y + pivot_y * (1 - factor),
                      width * factor, height * factor)
    else:
        left = ((-pivot_x * layer.scale) >> 8) + pivot_x
        top = ((-pivot_y * layer.scale) >> 8) + pivot_y
        right = (((width - pivot_x) * layer.scale) >> 8) + pivot_x
        bottom = (((height - pivot_y) * layer.scale) >> 8) + pivot_y
        rect = QRectF(layer.x + left, layer.y + top, right - left, bottom - top)
    rotation = QTransform()
    if layer.rotation:
        x, y = layer.x + pivot_x, layer.y + pivot_y
        rotation.translate(x, y)
        rotation.rotate(layer.rotation / 10)
        rotation.translate(-x, -y)
    return rect, rotation


def pixel_bounds(rect: QRectF, rotation: QTransform) -> QRect:
    """Enclose the rotated box without spurious pixels at integral edges."""
    if rotation.isIdentity():
        return rect.toAlignedRect()
    bounds = rotation.mapRect(rect)
    # Rotating about a translated pivot can turn e.g. 108 into 107.99999999999999.
    # Discard only that round-off, otherwise a 1 px move may also resize the box.
    epsilon = 1e-8
    left, top = floor(bounds.left() + epsilon), floor(bounds.top() + epsilon)
    right, bottom = ceil(bounds.right() - epsilon), ceil(bounds.bottom() - epsilon)
    return QRect(left, top, right - left, bottom - top)


def drawn_bounds(layer: Layer, width: int, height: int) -> tuple[int, int, int, int]:
    return pixel_bounds(*image_geometry(layer, width, height)).getRect()


def positioning_code(page: Page, layer: Layer, width: int, height: int, obj: str = "img") -> str:
    x, y = alignment_offset(page, layer, width, height)
    opacity = (layer.opacity * 255 + 50) // 100
    pivot = (f"lv_image_set_pivot({obj}, {layer.pivot_x}, {layer.pivot_y});\n"
             if layer.pivot_x is not None else "")
    return (
        f"lv_obj_align({obj}, LV_ALIGN_{layer.align}, {x}, {y});\n"
        f"{pivot}"
        f"lv_image_set_scale({obj}, {layer.scale});\n"
        f"lv_image_set_rotation({obj}, {layer.rotation});\n"
        f"lv_obj_set_style_image_opa({obj}, {opacity}, LV_PART_MAIN);"
    )


def widget_code(page: Page, index: int, images) -> str:
    layer = page.layers[index]
    parent = layer.parent or "parent"
    width, height = layer.size(images)
    x, y = alignment_offset(page, layer, width, height)
    obj = f"label_{index + 1}"
    if layer.kind == "container":
        obj = layer.key
        lines = [f"lv_obj_t *{obj} = lv_obj_create(parent);",
                 f"lv_obj_remove_style_all({obj});",
                 f"lv_obj_remove_flag({obj}, LV_OBJ_FLAG_SCROLLABLE);"]
    elif layer.kind == "arc":
        obj = f"arc_{index + 1}"
        lines = arc_code(obj, parent, layer.arc, layer.asset)
    elif layer.kind == "chart":
        obj = f"chart_{index + 1}"
        lines = chart_code(obj, parent, layer.chart)
    elif layer.kind == "text":
        lines = [f"lv_obj_t *{obj} = lv_label_create({parent});",
                 f"lv_obj_remove_style_all({obj});"]
        if not layer.auto_size:
            lines.append(f"lv_label_set_long_mode({obj}, LV_LABEL_LONG_CLIP);")
        # Octal escapes cannot consume subsequent digits in a C string.
        literal = "".join(f"\\{ord(c):03o}" if ord(c) < 32 else
                          '\\\\' if c == '\\' else '\\"' if c == '"' else c for c in layer.text)
        lines.append(f'lv_label_set_text({obj}, "{literal}");')
        if layer.font_symbol:
            lines.extend([f"LV_FONT_DECLARE({layer.font_symbol});",
                          f"lv_obj_set_style_text_font({obj}, &{layer.font_symbol}, 0);"])
        lines.extend([f"lv_obj_set_style_text_color({obj}, lv_color_hex(0x{layer.color[1:]}), 0);",
                      f"lv_obj_set_style_text_letter_space({obj}, {layer.letter_space}, 0);",
                      f"lv_obj_set_style_text_line_space({obj}, {layer.line_space}, 0);"])
        if layer.text_align != "AUTO":
            lines.append(f"lv_obj_set_style_text_align({obj}, LV_TEXT_ALIGN_{layer.text_align}, 0);")
    else:
        # Individual images retain the existing paste-onto-an-object workflow.
        obj = "img"
        lines = [f"lv_obj_set_parent(img, {parent});"] if layer.parent else []
        lines.append(positioning_code(page, layer, width, height))
    if layer.kind != "image":
        size_code = ("LV_SIZE_CONTENT, LV_SIZE_CONTENT" if layer.kind == "text" and layer.auto_size
                     else f"{width}, {height}")
        lines.extend([f"lv_obj_set_size({obj}, {size_code});",
                      f"lv_obj_align({obj}, LV_ALIGN_{layer.align}, {x}, {y});",
                      f"lv_obj_set_style_opa({obj}, {(layer.opacity * 255 + 50) // 100}, 0);"])
    if not layer.visible:
        lines.append(f"lv_obj_add_flag({obj}, LV_OBJ_FLAG_HIDDEN);")
    if layer.kind == "container":
        for i in page.siblings(layer.key):
            child = page.layers[i]
            if child.kind == "image":
                image_var = f"img_{i + 1}"
                lines.append(f"\nlv_obj_t *{image_var} = lv_image_create({obj});")
                if child.asset.symbol:
                    lines.extend([f"LV_IMAGE_DECLARE({child.asset.symbol});",
                                  f"lv_image_set_src({image_var}, &{child.asset.symbol});"])
                else:
                    lines.append(f"/* Set the converted image source for {image_var} here. */")
                lines.append(positioning_code(page, child, *child.size(images), image_var))
                if not child.visible:
                    lines.append(f"lv_obj_add_flag({image_var}, LV_OBJ_FLAG_HIDDEN);")
            else:
                lines.append("\n" + widget_code(page, i, images))
    return "\n".join(lines)


class LayoutProject:
    def __init__(self, workspace: Path):
        self.workspace = workspace.resolve()
        self.directory = self.workspace / ".lvgl-studio" / "layout"
        self.file = self.directory / "pages.json"
        self.pages: list[Page] = []
        self.assets: list[Asset] = []
        self.pending_image_deletes: list[str] = []
        self.active_page = ""
        self.load_error = ""
        self.dirty = False
        self._revision: bytes | None = None
        self._load()

    def _load(self) -> None:
        if not self.file.is_file():
            return
        try:
            raw = self.file.read_bytes()
            self._revision = sha256(raw).digest()
            data = json.loads(raw.decode("utf-8"))
            if data["version"] not in (1, 2, 3, 4, 5):
                raise ValueError("不支持的布局文件版本")
            assets = [Asset(**asset) for asset in data["assets"]]
            pages = []
            for record in data["pages"]:
                reference = record.pop("reference")
                layers = []
                for layer_data in record.pop("layers"):
                    if layer_data.get("asset"):
                        layer_data["asset"] = Asset(**layer_data["asset"])
                    if "arc" in layer_data:
                        layer_data["arc"] = ArcStyle(**layer_data["arc"])
                    if "chart" in layer_data:
                        layer_data["chart"] = ChartStyle(**layer_data["chart"])
                    layers.append(Layer(**layer_data))
                page = Page(**record, reference=Asset(**reference) if reference else None,
                            layers=layers)
                if (not isinstance(page.width, int) or not isinstance(page.height, int)
                        or not (1 <= page.width <= 4096 and 1 <= page.height <= 4096)
                        or not isinstance(page.name, str) or not isinstance(page.id, str)
                        or not isinstance(page.opacity, int) or not 0 <= page.opacity <= 100
                        or page.shape not in {"circle", "square", "rounded"}):
                    raise ValueError("页面配置无效")
                keys = set()
                for layer in layers:
                    if layer.kind != "text" and layer.auto_size:
                        raise ValueError("自动宽高仅适用于文本")
                    if (layer.pivot_x, layer.pivot_y) != (None, None) and (
                        layer.kind != "image" or any(type(n) is not int or abs(n) > POSITION_LIMIT
                                                     for n in (layer.pivot_x, layer.pivot_y))
                    ):
                        raise ValueError("图片旋转支点无效")
                    if layer.kind == "container":
                        if (layer.parent or not re.fullmatch(r"page_[1-9][0-9]*", layer.key)
                                or layer.key in keys or not isinstance(layer.name, str)):
                            raise ValueError("page 标识无效")
                        keys.add(layer.key)
                    elif layer.kind == "text":
                        if (not isinstance(layer.text, str) or not isinstance(layer.font_size, int)
                                or any(not isinstance(n, int) or abs(n) > 256 for n in
                                       (layer.letter_space, layer.line_space))
                                or not 1 <= layer.font_size <= 256
                                or not re.fullmatch(r"#[0-9a-fA-F]{6}", layer.color)
                                or type(layer.auto_size) is not bool
                                or layer.text_align not in ("AUTO", "LEFT", "CENTER", "RIGHT")
                                or layer.font_symbol and not re.fullmatch(r"[A-Za-z_]\w*", layer.font_symbol, re.ASCII)):
                            raise ValueError("文本属性无效")
                    elif layer.kind == "arc":
                        if layer.asset and not re.fullmatch(r"[A-Za-z_]\w*", layer.asset.symbol, re.ASCII):
                            raise ValueError("圆弧纹理需要 LVGL 图片符号")
                    elif layer.kind == "chart":
                        if layer.chart is None or layer.asset is not None:
                            raise ValueError("图表属性无效")
                    elif layer.kind != "image" or layer.asset is None:
                        raise ValueError("图层类型或素材无效")
                    min_width = 0 if layer.kind == "text" and layer.auto_size else 1
                    max_size = POSITION_LIMIT if layer.kind == "text" and layer.auto_size else 4096
                    if layer.kind != "image" and (type(layer.width) is not int or type(layer.height) is not int
                                                  or not min_width <= layer.width <= max_size
                                                  or not 1 <= layer.height <= max_size):
                        raise ValueError("控件尺寸无效")
                    if (layer.align not in ALIGNMENTS
                            or any(not isinstance(pos, int) or abs(pos) > POSITION_LIMIT
                                   for pos in (layer.x, layer.y))
                            or not isinstance(layer.scale, int)
                            or not 1 <= layer.scale <= SCALE_LIMIT
                            or not isinstance(layer.opacity, int) or not 0 <= layer.opacity <= 100
                            or not isinstance(layer.rotation, int)
                            or abs(layer.rotation) > ROTATION_LIMIT):
                        raise ValueError("图层位置、缩放、对齐基准、透明度或旋转角度无效")
                if any(layer.parent and layer.parent not in keys for layer in layers):
                    raise ValueError("控件引用的 page 不存在")
                pages.append(page)
            self.pages, self.assets = pages, assets
            pending = data.get("pending_image_deletes", [])
            if not isinstance(pending, list) or not all(isinstance(p, str) for p in pending):
                raise ValueError("素材清理记录无效")
            self.pending_image_deletes = pending
            self.active_page = data.get("active_page", "")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            self.load_error = f"无法读取 {self.file}\n{exc}"

    @contextmanager
    def _write_access(self):
        """Serialize commits and reject stale editors, including first-save races."""
        if self.load_error:
            raise OSError(self.load_error)
        if self._revision is None:
            self.directory.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(self.file) + ".lock")
        if not lock.tryLock(100):
            raise OSError("无法锁定项目文件，请检查保存位置、写入权限或稍后重试。")
        try:
            try:
                revision = sha256(self.file.read_bytes()).digest()
            except FileNotFoundError:
                revision = None
            if revision != self._revision:
                raise OSError("项目文件已被其他窗口修改或移动。请使用「项目另存为」保留当前编辑。")
            yield
        finally:
            lock.unlock()

    def save(self) -> None:
        with self._write_access():
            self._write_layout()

    def _write_layout(self) -> None:
        pages = [asdict(page) for page in self.pages]
        version = 1
        for record in pages:
            for layer in record["layers"]:
                if layer["arc"] is None:
                    del layer["arc"]
                if layer["chart"] is None:
                    del layer["chart"]
                if not layer["auto_size"]:
                    del layer["auto_size"]
                else:
                    version = 5
                if layer["kind"] == "text" and layer["text_align"] == "AUTO":
                    version = 5
                if layer["pivot_x"] is None:
                    del layer["pivot_x"], layer["pivot_y"]
                if layer["kind"] == "arc" or "pivot_x" in layer:
                    version = max(version, 3)
                if layer["kind"] == "chart":
                    version = max(version, 4)
                if layer["kind"] != "image":
                    version = max(version, 2)
                    continue
                # Keep root image records readable by the original layout editor.
                for key in ("kind", "key", "name", "width", "height", "text", "font_size",
                            "font_symbol", "color", "text_align", "letter_space", "line_space"):
                    del layer[key]
                if not layer["parent"]:
                    del layer["parent"]
        payload = json.dumps({
            "version": version,
            "active_page": self.active_page,
            "pages": pages,
            "assets": [asdict(asset) for asset in self.assets],
            **({"pending_image_deletes": self.pending_image_deletes} if self.pending_image_deletes else {}),
        }, indent=2, ensure_ascii=False).encode("utf-8")
        output = QSaveFile(str(self.file))
        if not output.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(output.errorString())
        if output.write(payload) != len(payload):
            output.cancelWriting()
            raise OSError(output.errorString())
        if not output.commit():
            raise OSError(output.errorString())
        self._revision = sha256(payload).digest()
        self.dirty = False

    def _owned_image_path(self, relative: str) -> Path | None:
        # Only store_raster's private PNG copies belong to the editor.
        parts = Path(relative).parts
        if (len(parts) != 5 or parts[:2] != (".lvgl-studio", "layout")
                or parts[2] not in {"images", "references"}
                or not re.fullmatch(r"[0-9a-f]{32}", parts[3])
                or Path(parts[4]).suffix.lower() != ".png" or ":" in parts[4]):
            return None
        path = self.workspace.joinpath(*parts)
        return path if path.resolve() == path else None

    def set_reference(self, page: Page, reference: Asset | None) -> None:
        previous = page.reference
        if previous == reference:
            return
        if previous and self._owned_image_path(previous.path) and previous.path not in self.pending_image_deletes:
            self.pending_image_deletes.append(previous.path)
        page.reference = reference
        page.reference_visible = True
        self.dirty = True

    def delete_import(self, asset: Asset) -> None:
        self.delete_imports({asset})

    def delete_imports(self, assets: set[Asset]) -> None:
        if not assets:
            return
        if not assets.issubset(self.assets) or any(a.symbol for a in assets):
            raise ValueError("只能删除手动导入的图片")
        original_assets = self.assets
        old_pending = self.pending_image_deletes.copy()
        dirty = self.dirty
        old_pages = [(p, p.layers, p.reference) for p in self.pages]
        try:
            self.assets = [a for a in self.assets if a not in assets]
            for page in self.pages:
                page.layers = layers_without_assets(page.layers, assets)
                if page.reference in assets:
                    page.reference = None
            pending = set(self.pending_image_deletes)
            for asset in original_assets:
                if asset in assets and asset.path not in pending and self._owned_image_path(asset.path):
                    self.pending_image_deletes.append(asset.path)
                    pending.add(asset.path)
            # Commit references and cleanup intent together before touching a file.
            self.save()
        except (OSError, ValueError):
            self.assets, self.pending_image_deletes, self.dirty = original_assets, old_pending, dirty
            for page, layers, reference in old_pages:
                page.layers, page.reference = layers, reference
            raise

    def finish_image_deletes(self) -> None:
        if not self.pending_image_deletes:
            return
        with self._write_access():
            self._clean_images()

    def _clean_images(self) -> None:
        referenced = set(self.assets)
        for page in self.pages:
            if page.reference:
                referenced.add(page.reference)
            referenced.update(layer.asset for layer in page.layers if layer.asset)
        paths = {(self.workspace / a.path).resolve() for a in referenced}
        remaining = []
        first_error = None
        for relative in self.pending_image_deletes:
            try:
                path = self._owned_image_path(relative)
                if path is None or path in paths:
                    continue
                path.unlink(missing_ok=True)
                if path.parent.is_dir() and not any(path.parent.iterdir()):
                    path.parent.rmdir()
            except OSError as exc:
                remaining.append(relative)
                if first_error is None:
                    first_error = exc
        pending, self.pending_image_deletes = self.pending_image_deletes, remaining
        try:
            self._write_layout()
        except OSError:
            self.pending_image_deletes = pending
            raise
        if first_error:
            raise first_error

    def path_for(self, asset: Asset) -> Path:
        path = (self.workspace / asset.path).resolve()
        if not path.is_relative_to(self.workspace):
            raise ValueError(f"素材在工作区之外：{asset.path}")
        return path

    def store_raster(self, source: Path, target_size: tuple[int, int] | None = None,
                     *, image: Image.Image | None = None) -> Asset:
        if image is None:
            image = read_raster(source)
        directory = self.directory / ("references" if target_size else "images")
        directory.mkdir(parents=True, exist_ok=True)
        if target_size:
            image = fit_reference(image, target_size)
        # Keep the original filename for the library, while allowing duplicates.
        destination = directory / uuid4().hex / source.with_suffix(".png").name
        destination.parent.mkdir()
        image.save(destination, "PNG")
        return Asset(destination.relative_to(self.workspace).as_posix())

    def reference_image(self, page: Page) -> QImage:
        if page.reference is None:
            return QImage()
        try:
            image = QImage(str(self.path_for(page.reference)))
        except (OSError, ValueError):
            return QImage()
        return image if (image.width(), image.height()) == (page.width, page.height) else QImage()


def reference_trim(image: Image.Image, target_size: tuple[int, int]):
    """Detect the extra edge pixel from exporting a circle on fractional bounds."""
    w, h = image.size
    tw, th = target_size
    if (tw != th or tw < 32 or (w, h) == target_size or w - tw not in (0, 1)
            or h - th not in (0, 1) or "A" not in image.getbands()):
        return None
    a = image.getchannel("A")
    if a.getpixel((w // 2, h // 2)) < 245 or any(
            a.getpixel((x, y)) for x in (0, w - 1) for y in (0, h - 1)):
        return None
    # A circular mask reaches every side near its midpoint. Avoid clipping
    # arbitrary rounded rectangles or inset artwork with transparent margins.
    sides = [sum(a.crop(box).tobytes()) for box in
             ((0, 0, 1, h), (w - 1, 0, w, h), (0, 0, w, 1), (0, h - 1, w, h))]
    if max(sides) > tw * 255 // 3 or not max(sides[:2]) or not max(sides[2:]):
        return None
    x = int(w > tw and sides[0] < sides[1])
    y = int(h > th and sides[2] < sides[3])
    return x, y, x + tw, y + th


def fit_reference(image: Image.Image, target_size: tuple[int, int]) -> Image.Image:
    if image.size == target_size:
        return image
    trim = reference_trim(image, target_size)
    if trim:
        return image.crop(trim)
    width, height = image.size
    tw, th = target_size
    if width * th >= height * tw:
        size = (tw, max(1, round(height * tw / width)))
    else:
        size = (max(1, round(width * th / height)), th)
    scaled = image.resize(size, getattr(Image, "Resampling", Image).LANCZOS)
    result = Image.new("RGBA", target_size, (0, 0, 0, 0))
    result.paste(scaled, ((tw - size[0]) // 2, (th - size[1]) // 2))
    return result


def read_raster(path: Path) -> Image.Image:
    with Image.open(path) as source:
        if source.format not in {"PNG", "JPEG"}:
            raise ValueError("仅支持 PNG 和 JPG 图片")
        return ImageOps.exif_transpose(source).convert("RGBA")


def layers_without_assets(layers: list[Layer], assets: set[Asset]) -> list[Layer]:
    """Keep container geometry and fall back to a solid indicator for a removed texture."""
    return [replace(layer, asset=None) if layer.kind == "arc" and layer.asset in assets else layer
            for layer in layers if layer.kind != "image" or layer.asset not in assets]
