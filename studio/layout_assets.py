"""Read uncompressed LVGL 9 converter arrays without compiling C."""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image
from PySide6.QtGui import QImage

from .layout_project import Asset, LayoutProject

_DESCRIPTOR = re.compile(
    r"\bconst\s+lv_(?:image|img)_dsc_t\s+(?:LV_ATTRIBUTE_\w+\s+)*(\w+)\s*=\s*"
    r"\{((?:[^{}]|\{[^{}]*\})*)\}\s*;", re.S,
)
_ARRAY = re.compile(
    r"\buint8_t\s+(?:LV_ATTRIBUTE_\w+\s+)*(\w+)\s*\[\s*\d*\s*\]\s*=\s*\{([^{}]*)\}",
)
_FIELD = re.compile(r"\.(?:header\.)?(\w+)\s*=\s*([^,{}]+)")
_COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
_BYTE = re.compile(r"0[xX][\da-fA-F]{1,2}|[0-9]{1,3}")


def _pixels(body: str) -> bytes:
    entries = body.rstrip().rstrip(",").split(",")
    result = bytearray()
    for entry in entries:
        literal = entry.strip()
        if not _BYTE.fullmatch(literal):
            raise ValueError("像素数组包含非字节常量")
        result.append(int(literal, 16 if literal.lower().startswith("0x") else 10))
    return bytes(result)


def _decode(fields: dict[str, str], data: bytes) -> tuple[Image.Image, bool]:
    color_format = fields["cf"]
    flags = fields.get("flags", "0")
    if flags == "LV_IMAGE_FLAGS_PREMULTIPLIED":
        flags = "1"
    if flags == "LV_IMAGE_FLAGS_COMPRESSED":
        raise ValueError("不支持压缩图片")
    try:
        flag_value = int(flags, 0)
    except ValueError:
        raise ValueError(f"不支持的图片标记：{flags}") from None
    if flag_value & ~1:
        raise ValueError(f"不支持的图片标记：{flags}")
    premultiplied = bool(flag_value & 1)
    width, height = int(fields["w"], 0), int(fields["h"], 0)
    if not (1 <= width <= 4096 and 1 <= height <= 4096):
        raise ValueError("图片尺寸超出支持范围")
    if color_format == "LV_COLOR_FORMAT_ARGB8888":
        stride = int(fields.get("stride", "0"), 0) or width * 4
        if stride < width * 4 or len(data) != stride * height:
            raise ValueError("ARGB8888 数据长度或行跨度不匹配")
        return Image.frombytes("RGBA", (width, height), data, "raw", "BGRA", stride), premultiplied
    if color_format not in ("LV_COLOR_FORMAT_RGB565A8", "LV_COLOR_FORMAT_RGB565"):
        raise ValueError(f"不支持的图片格式：{color_format}")
    stride = int(fields.get("stride", "0"), 0) or width * 2
    has_alpha = color_format == "LV_COLOR_FORMAT_RGB565A8"
    row_bytes = stride + stride // 2 if has_alpha else stride
    if stride < width * 2 or stride % 2 or len(data) != row_bytes * height:
        raise ValueError(f"{color_format} 数据长度或行跨度不匹配")
    rgb_length = stride * height
    color = Image.frombytes("RGB", (width, height), data[:rgb_length], "raw", "BGR;16", stride)
    if not has_alpha:
        return color.convert("RGBA"), False
    alpha = Image.frombytes("L", (width, height), data[rgb_length:], "raw", "L", stride // 2)
    color.putalpha(alpha)
    return color, premultiplied


def _image_source(path: Path) -> str:
    return _COMMENT.sub("", path.read_text(encoding="utf-8-sig", errors="replace"))


def has_c_image(path: Path) -> bool:
    """Recognize a library file when copying a project without decoding the pixel data."""
    return bool(_DESCRIPTOR.search(_image_source(path)))


def read_c_images(path: Path) -> tuple[dict[str, QImage], list[str]]:
    source = _image_source(path)
    arrays = dict(_ARRAY.findall(source))
    images, errors = {}, []
    for name, body in _DESCRIPTOR.findall(source):
        fields = {field: value.strip() for field, value in _FIELD.findall(body)}
        try:
            image, premultiplied = _decode(fields, _pixels(arrays[fields["data"]]))
            pixel_format = (QImage.Format.Format_RGBA8888_Premultiplied if premultiplied
                            else QImage.Format.Format_RGBA8888)
            images[name] = QImage(image.tobytes(), image.width, image.height, pixel_format).copy()
        except KeyError as exc:
            errors.append(f"{name}：缺少字段或像素数组 {exc.args[0]}")
        except (OSError, ValueError) as exc:
            errors.append(f"{name}：{exc}")
    if not images and not errors:
        errors.append("未找到静态 LVGL 图片描述符")
    return images, errors


def project_image_files(workspace: Path) -> list[Path]:
    return sorted(path for folder in ("assets/images", "ui/img")
                  for path in (workspace / folder).rglob("*.c"))


def scan_c_images(project: LayoutProject) -> tuple[dict[Asset, QImage], list[str]]:
    images, errors = {}, []
    for path in project_image_files(project.workspace):
        relative = path.relative_to(project.workspace).as_posix()
        try:
            decoded, problems = read_c_images(project.path_for(Asset(relative)))
            images.update((Asset(relative, symbol), image) for symbol, image in decoded.items())
            errors.extend(f"{relative} · {problem}" for problem in problems)
        except (OSError, ValueError) as exc:
            errors.append(f"{relative} · {exc}")
    return images, errors
