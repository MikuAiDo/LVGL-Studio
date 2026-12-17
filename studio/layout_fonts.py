"""Read static lv_font_conv descriptors and paint LVGL 9.2 CLIP labels in device pixels."""
from __future__ import annotations

import re
import os
import mmap
import shutil
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QLockFile, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter


def _body(source: str, name: str) -> str:
    # lv_font_conv emits two declarations under #if/#else with one shared body.
    if not re.fullmatch(r"[A-Za-z_]\w*", name, re.ASCII):
        raise ValueError("不支持的字体数据引用")
    starts = list(re.finditer(rf"\b{name}\s*(?:\[\s*\d*\s*\])?\s*=\s*\{{", source))
    if not starts:
        raise ValueError(f"找不到字体数据 {name}")
    start = starts[-1].end()
    end = re.compile(r"\}\s*;").search(source, start)
    if end is None:
        raise ValueError(f"{name} 数据不完整")
    return source[start:end.start()]


def _fields(body):
    return {k: v.strip() for k, v in re.findall(r"\.(\w+)\s*=\s*([^,\n}]+)", body)}


def _values(source, name):
    return [int(item.strip(), 0) for item in _body(source, name).strip().rstrip(",").split(",")
            if item.strip()]


@dataclass(frozen=True)
class Glyph:
    bitmap_index: int
    adv_w: int
    box_w: int
    box_h: int
    ofs_x: int
    ofs_y: int


class BitmapFont:
    def __init__(self, path: Path, symbol: str):
        source = re.sub(r"/\*.*?\*/|//[^\n]*", "", path.read_text(encoding="utf-8-sig", errors="replace"), flags=re.S)
        font = _fields(_body(source, symbol))
        if (font.get("get_glyph_dsc") != "lv_font_get_glyph_dsc_fmt_txt"
                or font.get("get_glyph_bitmap") != "lv_font_get_bitmap_fmt_txt"):
            raise ValueError("不支持自定义字形回调")
        self.height = int(font["line_height"])
        self.baseline = int(font["base_line"])
        self.fallback = font.get("fallback", "NULL").lstrip("&")
        self.use_kern = font.get("kerning", "0") not in ("1", "LV_FONT_KERNING_NONE")
        desc = _fields(_body(source, font["dsc"].lstrip("&")))
        self.bpp = int(desc["bpp"])
        if desc["bitmap_format"] not in ("0", "LV_FONT_FMT_TXT_PLAIN") or self.bpp not in (1, 2, 4):
            raise ValueError("当前支持未压缩的 1、2、4 bpp 点阵字体")
        self.bitmap = bytes(_values(source, desc["glyph_bitmap"]))
        self.glyphs = []
        for entry in re.findall(r"\{([^{}]*)\}", _body(source, desc["glyph_dsc"])):
            glyph = Glyph(**{k: int(v, 0) for k, v in _fields(entry).items()})
            count = glyph.box_w * glyph.box_h
            if (min(glyph.box_w, glyph.box_h, glyph.bitmap_index, glyph.adv_w) < 0
                    or max(glyph.box_w, glyph.box_h) > 4096
                    or glyph.bitmap_index + (count * self.bpp + 7) // 8 > len(self.bitmap)):
                raise ValueError("字形位图范围无效")
            self.glyphs.append(glyph)
        self.cmap = {}
        for entry in re.findall(r"\{([^{}]*)\}", _body(source, desc["cmaps"])):
            cmap = _fields(entry)
            kind = cmap["type"].removeprefix("LV_FONT_FMT_TXT_CMAP_")
            if kind not in ("FORMAT0_TINY", "FORMAT0_FULL", "SPARSE_TINY", "SPARSE_FULL"):
                raise ValueError("不支持的字符映射")
            length = int(cmap["range_length"], 0)
            if not 0 < length <= 65535:
                raise ValueError("字符映射范围无效")
            codes = (_values(source, cmap["unicode_list"]) if kind.startswith("SPARSE") else range(length))
            offsets = _values(source, cmap["glyph_id_ofs_list"]) if kind.endswith("FULL") else range(len(codes))
            first, gid = int(cmap["range_start"], 0), int(cmap["glyph_id_start"], 0)
            for cp, offset in zip(codes, offsets, strict=True):
                if not 0 <= cp < length or not 0 <= gid + offset < len(self.glyphs):
                    raise ValueError("字符映射索引无效")
                self.cmap[first + cp] = gid + offset
        self.kern_scale = int(desc.get("kern_scale", 0))
        self.pairs = {}
        self.classes = None
        kern = desc.get("kern_dsc", "NULL")
        if kern not in ("NULL", "0") and self.use_kern:
            data = _fields(_body(source, kern.lstrip("&")))
            if int(desc.get("kern_classes", 0)):
                left = _values(source, data["left_class_mapping"])
                right = _values(source, data["right_class_mapping"])
                values = _values(source, data["class_pair_values"])
                cols, rows = int(data["right_class_cnt"]), int(data["left_class_cnt"])
                if (min(len(left), len(right)) < len(self.glyphs) or len(values) != cols * rows
                        or min(left + right) < 0 or max(left) > rows or max(right) > cols):
                    raise ValueError("字距类别表无效")
                self.classes = left, right, values, cols
            else:
                ids = _values(source, data["glyph_ids"])
                values = _values(source, data["values"])
                self.pairs = dict(zip(zip(ids[::2], ids[1::2], strict=True), values, strict=True))
        if self.height <= 0:
            raise ValueError("字体行高无效")

    def advance(self, gid, following):
        next_id = self.cmap.get(following, 0)
        kern = self.pairs.get((gid, next_id), 0)
        if self.classes and next_id:
            left, right, values, cols = self.classes
            a, b = left[gid], right[next_id]
            if a and b:
                kern = values[(a - 1) * cols + b - 1]
        return (self.glyphs[gid].adv_w + ((kern * self.kern_scale) >> 4) + 8) >> 4

    def sample(self):
        sample = "".join(c for c in "文本 Aa 0123" if self.cmap.get(ord(c))).strip()
        if sample:
            return sample
        return "".join(chr(cp) for cp, gid in self.cmap.items()
                       if gid and 32 < cp <= 0x10ffff and chr(cp).isprintable())[:8]

    def mask(self, gid):
        glyph = self.glyphs[gid]
        levels = (1 << self.bpp) - 1
        start = glyph.bitmap_index
        pixels = bytearray(glyph.box_w * glyph.box_h)
        for i in range(len(pixels)):
            bit = i * self.bpp
            value = self.bitmap[start + bit // 8] >> (8 - self.bpp - bit % 8)
            pixels[i] = (value & levels) * 255 // levels
        return pixels


@lru_cache(maxsize=512)
def _glyph_image(font, gid, color):
    glyph = font.glyphs[gid]
    pixels = font.mask(gid)
    image = QImage(pixels, glyph.box_w, glyph.box_h, glyph.box_w, QImage.Format_Indexed8).copy()
    rgb = QColor(color).rgb() & 0xffffff
    image.setColorTable([(a << 24) | rgb for a in range(256)])
    return image


def project_font_files(workspace: Path):
    for current, dirs, _ in os.walk(workspace):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in {
            "docs", "build", "dist", "third_party", "toolchain", "node_modules", "managed_components",
        } and not d.startswith("build-")]
        folder = Path(current)
        if folder.name.lower() in ("font", "fonts"):
            dirs.clear()
            yield from sorted(folder.rglob("*.c"))


class FontLibrary:
    def __init__(self, workspace: Path, lvgl: Path, default: str):
        self.workspace, self.lvgl, self.default = workspace, lvgl, default
        self.directory = workspace / ".lvgl-studio" / "layout" / "fonts"
        self.refresh()

    @staticmethod
    def symbols(path):
        with path.open("rb") as stream:
            if not os.fstat(stream.fileno()).st_size:
                return []
            with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                return sorted({m[1].decode("ascii") for m in re.finditer(
                    rb"lv_font_t\s+([A-Za-z_]\w*)\s*=\s*\{", data)})

    def refresh(self):
        self.project_files = {}
        self.project_conflicts = set()
        for path in project_font_files(self.workspace):
            try:
                for name in self.symbols(path):
                    if name in self.project_files:
                        self.project_conflicts.add(name)
                    self.project_files[name] = path
            except OSError:
                continue
        self.refresh_imports()

    def refresh_imports(self):
        self.files = self.project_files.copy()
        self.ambiguous = self.project_conflicts.copy()
        self.imports = {}
        self.cache = {}
        _glyph_image.cache_clear()
        for path in sorted(self.directory.glob("*.c")):
            try:
                names = self.symbols(path) or [path.stem]
            except OSError:
                names = [path.stem]
            for name in names:
                if name in self.files:
                    self.ambiguous.add(name)
                self.files[name] = self.imports[name] = path

    def import_file(self, source: Path) -> list[str]:
        if source.suffix.lower() != ".c":
            raise ValueError("请选择 LVGL 字体 .c 文件")
        if self.directory.resolve() != self.workspace.resolve() / ".lvgl-studio" / "layout" / "fonts":
            raise ValueError("字体目录指向了其他位置")
        self.directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.directory) as temp:
            staged = Path(temp) / "font.c"
            shutil.copyfile(source, staged)
            names = self.symbols(staged)
            if not names:
                raise ValueError("未找到 LVGL 字体定义")
            for name in names:
                try:
                    BitmapFont(staged, name)
                except (ValueError, TypeError, KeyError) as exc:
                    raise ValueError(f"{name} · {exc}") from exc
            lock = QLockFile(str(self.directory / ".lock"))
            if not lock.tryLock(0):
                raise OSError("另一窗口正在修改字体，请重试")
            try:
                # Check on-disk imports again before publishing the complete file.
                for path in self.directory.glob("*.c"):
                    conflicts = set(names).intersection(self.symbols(path))
                    if conflicts:
                        raise ValueError("已导入同名字体：" + "、".join(sorted(conflicts)))
                conflicts = self.project_files.keys() & set(names)
                if conflicts:
                    raise ValueError("工程中已有同名字体：" + "、".join(sorted(conflicts)))
                target = self.directory / source.name
                if target.exists():
                    target = self.directory / (names[0] + ".c")
                if target.exists():
                    raise ValueError(f"字体库已存在文件 {target.name}")
                staged.rename(target)
            finally:
                lock.unlock()
        return names

    def remove_import(self, path: Path):
        owned = self.workspace.resolve() / ".lvgl-studio" / "layout" / "fonts"
        if path not in self.imports.values() or path.resolve().parent != owned or path.is_symlink():
            raise ValueError("只能移除素材库导入的字体副本")
        path.unlink(missing_ok=True)

    def resolve(self, symbol):
        symbol = symbol or self.default
        chain = []
        while symbol not in ("NULL", "0"):
            if symbol not in self.cache:
                path = self.files.get(symbol)
                try:
                    if symbol in self.ambiguous:
                        raise ValueError("工程内多个字体文件声明了同一符号")
                    if path is None:
                        raise ValueError("请导入字体 .c 文件或刷新工程字体")
                    self.cache[symbol] = BitmapFont(path, symbol)
                except (ValueError, OSError, KeyError, TypeError) as exc:
                    self.cache[symbol] = f"{symbol}：{exc}"
            font = self.cache[symbol]
            if isinstance(font, str):
                raise ValueError(font)
            if font in chain:
                raise ValueError(f"{symbol} 的备用字体循环引用")
            chain.append(font)
            symbol = font.fallback
        if not chain:
            raise ValueError("未指定默认字体")
        return chain

    def describe(self, symbol, text):
        try:
            chain = self.resolve(symbol)
        except ValueError as exc:
            return f"无法预览字体 · {exc}"
        msg = f"{symbol or self.default} · 行高 {chain[0].height} px"
        if not symbol:
            msg = "按工程默认字体预览：" + msg
        missing = sorted({ord(c) for c in text if not _marker(ord(c))
                          and not any(f.cmap.get(ord(c)) for f in chain)})
        if missing:
            codes = "、".join(f"U+{cp:04X}" for cp in missing[:5])
            msg += f" · 缺少 {len(missing)} 个字符（{codes}），显示占位框"
        return msg


def _marker(cp):
    return (cp < 32 or cp in (0x061c, 0x115f, 0x1160, 0xfeff, 0xf8ff)
            or 0x180b <= cp <= 0x180e or 0x200b <= cp <= 0x200f
            or 0x2028 <= cp <= 0x202f or 0x205f <= cp <= 0x206f)


def measure_label(layer, chain):
    """Measure unconstrained text using LVGL's glyph advances and line heights."""
    primary = chain[0]
    text = layer.text.partition("\0")[0]
    lines = re.split(r"\r\n|[\r\n]", text)
    widths = []
    for line in lines:
        width = 0
        for index, char in enumerate(line):
            cp = ord(char)
            if _marker(cp):
                continue
            font = next((item for item in chain if item.cmap.get(cp)), None)
            following = ord(line[index + 1]) if index + 1 < len(line) else 0
            advance = font.advance(font.cmap[cp], following) if font else primary.height // 2 + 2
            if advance > 0:
                width += advance + layer.letter_space
        if width > 0:
            width -= layer.letter_space
        widths.append(max(0, width))
    height = primary.height * len(lines) + layer.line_space * (len(lines) - 1)
    return max(widths), max(1, height)


def paint_label(painter: QPainter, rect: QRectF, layer, chain) -> None:
    """Positions follow lv_draw_label_iterate_characters and lv_font_fmt_txt's 12.4 advance."""
    primary = chain[0]
    painter.save()
    # LV_LABEL_LONG_CLIP keeps the alignment box but lv_label_event reserves
    # extra draw space for protruding glyphs, still clipped by the parent.
    bleed = primary.height // 4
    painter.setClipRect(rect.adjusted(-bleed, -bleed, bleed, bleed), Qt.IntersectClip)
    painter.translate(rect.topLeft())
    painter.setRenderHint(QPainter.Antialiasing, False)
    line_height = primary.height + layer.line_space
    for row, line in enumerate(re.split(r"\r\n|[\r\n]", layer.text.partition("\0")[0])):
        y = row * line_height
        if y >= rect.height() + bleed:
            break
        run = []
        width = 0
        for i, char in enumerate(line):
            cp = ord(char)
            if _marker(cp):
                continue
            font = next((f for f in chain if f.cmap.get(cp)), None)
            if font:
                gid = font.cmap[cp]
                following = ord(line[i + 1]) if i + 1 < len(line) else 0
                advance = font.advance(gid, following)
            else:
                gid, advance = 0, primary.height // 2 + 2
            run.append((width, font, gid, advance))
            if advance > 0:
                width += advance + layer.letter_space
        if width > 0:
            width -= layer.letter_space
        spare = int(rect.width()) - width
        origin = {"AUTO": 0, "LEFT": 0, "CENTER": int(spare / 2), "RIGHT": spare}[layer.text_align]
        for offset, font, gid, advance in run:
            x = origin + offset
            if font:
                g = font.glyphs[gid]
                if g.box_w and g.box_h:
                    top = y + primary.height - primary.baseline - g.box_h - g.ofs_y
                    painter.drawImage(QPointF(x + g.ofs_x, top), _glyph_image(font, gid, layer.color))
            else:
                # Default LV_USE_FONT_PLACEHOLDER draws a one-pixel border in the advance cell.
                color = QColor(layer.color)
                painter.fillRect(x, y, advance, 1, color)
                painter.fillRect(x, y + line_height - 1, advance, 1, color)
                painter.fillRect(x, y + 1, 1, line_height - 2, color)
                painter.fillRect(x + advance - 1, y + 1, 1, line_height - 2, color)
    painter.restore()
