"""Match an already placed image against a small area of the design reference."""
from __future__ import annotations

from heapq import nsmallest
from random import Random

from PIL import Image, ImageChops, ImageOps, ImageStat
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter

from .layout_bounds import render_sprite
from .layout_guides import screen_path
from .layout_project import POSITION_LIMIT, Page


def _pixels(image: QImage) -> Image.Image:
    # Both foreground and design use premultiplied channels. Only use Pillow's
    # raw channel operations below, never a second alpha conversion.
    rgba = image.convertToFormat(QImage.Format_RGBA8888_Premultiplied)
    return Image.frombytes("RGBA", (rgba.width(), rgba.height()), bytes(rgba.constBits()))


def _search_area(page, parent, reference, region):
    """Leave pixels outside the screen and the parent transparent."""
    target = QImage(region.size(), QImage.Format_ARGB32_Premultiplied)
    target.fill(Qt.transparent)
    with QPainter(target) as painter:
        painter.translate(-region.x(), -region.y())
        painter.setClipPath(screen_path(page))
        if parent is not None:
            painter.setClipRect(QRect(parent.x, parent.y, parent.width, parent.height), Qt.IntersectClip)
        painter.drawImage(reference.rect(), reference)
    return _pixels(target)


def _maximum(image):
    r, g, b, a = image.split()
    return ImageChops.lighter(ImageChops.lighter(r, g), ImageChops.lighter(b, a))


def _samples(sprite, alpha):
    """Cover both the interior and thin edges of otherwise solid icons."""
    peak = alpha.getextrema()[1]
    core = alpha.point(lambda a: 255 if a >= peak * 0.8 else 0)
    padded = ImageOps.expand(sprite, 1)
    edges = Image.new("L", sprite.size)
    for x, y in ((0, 1), (2, 1), (1, 0), (1, 2)):
        neighbour = padded.crop((x, y, x + sprite.width, y + sprite.height))
        edges = ImageChops.lighter(edges, _maximum(ImageChops.difference(sprite, neighbour)))
    edges = ImageChops.darker(edges.point(lambda d: 255 if d >= 18 else 0),
                              alpha.point(lambda a: 255 if a >= peak * 0.45 else 0))
    # Fixed-seed sampling avoids aliasing on repeating pixel grids and ensures
    # that repeated clicks with the same inputs give exactly the same result.
    rng = Random(0)
    selected = set()
    for mask in (core, edges):
        indices = [i for i, v in enumerate(mask.tobytes()) if v]
        selected.update(rng.sample(indices, 48) if len(indices) > 48 else indices)
    if len(selected) < 6:
        raise ValueError("可见像素太少，无法可靠贴合。")
    return [(i % sprite.width, i // sprite.width) for i in selected]


def _error(design, foreground, upper):
    # A composited pixel is F + (1 - alpha) * background. The underlying design
    # colour is unknown, so penalize only values outside that possible interval.
    below = ImageChops.subtract(foreground, design)
    above = ImageChops.subtract(design, upper)
    return _maximum(ImageChops.lighter(below, above))


_CAP = bytes(min(i, 64) for i in range(256))


def _candidates(sprite, area, side, alpha, upper):
    # Transpose the search. For one template pixel, a small crop contains its
    # corresponding reference value at every possible translation. Pillow can
    # evaluate them all together, independent of the size of the source image.
    errors = []
    for x, y in _samples(sprite, alpha):
        design = area.crop((x, y, x + side, y + side))
        lo = Image.new("RGBA", design.size, sprite.getpixel((x, y)))
        hi = Image.new("RGBA", design.size, upper.getpixel((x, y)))
        # A digit painted over an otherwise matching panel must not dominate
        # the shortlist. Strong disagreements all have bounded influence.
        errors.append(_error(design, lo, hi).tobytes().translate(_CAP))
    costs = list(map(sum, zip(*errors)))
    order = nsmallest(6, range(len(costs)), key=costs.__getitem__)
    if costs[order[0]] > 24 * len(errors):
        raise ValueError("附近没有匹配的图案，请移近目标或检查图片缩放。")
    for i in order:
        yield i % side, i // side


def _appearance_error(area, x, y, sprite, mask, slack):
    # The interval alone can accept an unlit Wi-Fi bar over a hypothetical
    # white background. On a uniform opaque surround we can verify its colour.
    w, h = sprite.size
    patch = area.crop((x - 1, y - 1, x + w + 1, y + h + 1))
    rim = ImageOps.expand(Image.new("L", (w, h)), 1, 255)
    stats = ImageStat.Stat(patch, rim)
    if stats.median[3] < 250 or max(stats.stddev) > 8:
        return None
    backing = Image.new("RGBA", sprite.size, tuple(stats.median))
    expected = ImageChops.add(sprite, ImageChops.multiply(backing, slack))
    design = area.crop((x, y, x + w, y + h))
    error = _maximum(ImageChops.difference(design, expected))
    # Masked squared difference on the strongest channel, normalized to
    # intensity units (OpenCV matchTemplate, TM_SQDIFF with a binary mask).
    return ImageStat.Stat(error, mask).rms[0]


def _panel_agrees(sprite, mask, error, *, require_texture):
    # A solid background shared by unrelated screens is not alignment
    # evidence. Require agreement on the distinctive artwork as well.
    stats = ImageStat.Stat(sprite, mask)
    if require_texture and max(stats.stddev[:3]) < 20:
        return False
    median = Image.new("RGBA", sprite.size, tuple(stats.median[:3]) + (255,))
    difference = ImageChops.difference(sprite, median)
    difference.putalpha(0)
    details = _maximum(difference).point(lambda i: 255 if i >= 30 else 0)
    hist = error.histogram(ImageChops.darker(details, mask))
    details_count = sum(hist)
    if details_count < 64:
        return not require_texture
    return sum(hist[:46]) >= .70 * details_count


def _best_offset(sprite, area, side):
    alpha = sprite.getchannel("A")
    if alpha.getextrema()[1] < 48:
        raise ValueError("图片几乎透明，无法可靠贴合。")
    slack = Image.merge("RGBA", (ImageOps.invert(alpha),) * 4)
    upper = ImageChops.add(sprite, slack)
    mask = alpha.point(lambda a: 255 if a >= 48 else 0)
    coverage = mask.histogram()[255]
    if coverage < 6:
        raise ValueError("可见像素太少，无法可靠贴合。")
    # Re-rank on all visible pixels. The sparse minimum can land one pixel
    # away, notably for a glyph with a nearly symmetric outline.
    ranked = []
    for x, y in _candidates(sprite, area, side, alpha, upper):
        design = area.crop((x, y, x + sprite.width, y + sprite.height))
        hist = _error(design, sprite, upper).histogram(mask)
        mean = sum(i * n for i, n in enumerate(hist)) / coverage
        clipped = sum(min(i, 45) * n for i, n in enumerate(hist)) / coverage
        ranked.append((mean, clipped, x, y))
    ranked.sort()
    panel = coverage >= 4096
    # Use a robust score only for large panels with likely overlaid labels.
    # A small icon must agree throughout to distinguish similar UI states.
    occluded = panel and ranked[0][0] > 10
    if occluded:
        ranked.sort(key=lambda item: item[1])
    best, second = ranked[:2]
    mean, clipped, x, y = best
    if (clipped if occluded else mean) > 10:
        raise ValueError("附近没有匹配的图案，请移近目标或检查图片缩放。")
    if occluded and second[1] - clipped < max(.15, .03 * clipped):
        raise ValueError("有多个相似位置或底片缺少细节，请手动微调。")
    if not occluded:
        appearance = _appearance_error(area, x, y, sprite, mask, slack)
        if appearance is not None and appearance > 32:
            raise ValueError("图案的颜色或透明度与底片不符，请检查素材状态。")
        for other, _, ox, oy in ranked[1:]:
            tied = other - mean < max(.4, .1 * mean)
            # An anti-aliased edge can produce two neighbouring minima. Only
            # break that tie when both backgrounds are known and agree on it.
            if (appearance is not None and abs(x - ox) + abs(y - oy) == 1
                    and (tied or other < 1.4 * mean)):
                rival = _appearance_error(area, ox, oy, sprite, mask, slack)
                if rival is not None:
                    tied = rival <= appearance * 1.05 + .5
            if tied:
                raise ValueError("有多个相似位置或底片缺少细节，请手动微调。")
    design = area.crop((x, y, x + sprite.width, y + sprite.height))
    if design.getchannel("A").histogram(mask)[0]:
        raise ValueError("图案被画布、容器或底片边缘裁切，请手动微调。")
    error = _error(design, sprite, upper)
    hist = error.histogram(mask)
    if panel and (occluded or sum(hist[46:]) >= 64):
        if sum(hist[16:]) > .24 * coverage or not _panel_agrees(sprite, mask, error, require_texture=occluded):
            raise ValueError("底片遮挡较多或细节不符，请手动微调。")
    if not occluded and (sum(hist[32:]) > coverage * .18 or sum(hist[55:]) > coverage * .10):
        raise ValueError("图片与底片差异较大，请检查素材、尺寸或角度。")
    return x, y


def match_reference(page: Page, index: int, images, reference: QImage, radius: int = 24) -> tuple[int, int]:
    """Suggest local LVGL coordinates for a unique nearby match, without editing."""
    if page is None or not 0 <= index < len(page.layers) or page.layers[index].kind != "image":
        raise ValueError("请先选中一个图片图层。")
    layer = page.layers[index]
    image = images.get(layer.asset)
    if image is None or image.isNull():
        raise ValueError("图片缺失，请先重新关联素材。")
    if reference is None or reference.isNull() or (reference.width(), reference.height()) != (page.width, page.height):
        raise ValueError("请先导入与画布尺寸一致的底片。")
    if type(radius) is not int or not 1 <= radius <= 64:
        raise ValueError("搜索半径应在 1 至 64 像素之间。")
    parent = page.container(layer.parent)
    if not layer.visible or (layer.parent and (not parent or not parent.visible)):
        raise ValueError("请先显示图片和所属容器。")
    opacity = layer.opacity / 100 * (parent.opacity / 100 if parent else 1)
    rendered, left, top = render_sprite(layer, image, opacity)
    sprite = _pixels(rendered)
    if parent:
        left += parent.x
        top += parent.y
    # Inspect one extra pixel around the allowed range. A pattern just outside
    # the search must not make us accept a clipped optimum on its boundary.
    pad = radius + 1
    region = QRect(left - pad, top - pad, sprite.width + pad * 2, sprite.height + pad * 2)
    area = _search_area(page, parent, reference, region)
    dx, dy = _best_offset(sprite, area, pad * 2 + 1)
    if max(abs(dx - pad), abs(dy - pad)) > radius:
        raise ValueError("图案在搜索范围以外，请先将图片移近目标。")
    # The screen or container edge alone is not evidence of an alignment.
    vicinity = QRect(region.x() + dx - 1, region.y() + dy - 1, sprite.width + 2, sprite.height + 2)
    vicinity = vicinity.intersected(reference.rect())
    if parent:
        vicinity = vicinity.intersected(QRect(parent.x, parent.y, parent.width, parent.height))
    if vicinity.isEmpty() or all(hi - lo < 12 for lo, hi in _pixels(reference.copy(vicinity)).getextrema()):
        raise ValueError("底片局部缺少可辨认的细节，请手动微调。")
    x, y = layer.x + dx - pad, layer.y + dy - pad
    if max(abs(x), abs(y)) > POSITION_LIMIT:
        raise ValueError("贴合位置超出坐标范围。")
    return x, y
