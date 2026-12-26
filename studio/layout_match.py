"""Locate one placed image locally, then within its visible LVGL parent."""
from __future__ import annotations

from dataclasses import dataclass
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

@dataclass(frozen=True)
class Placement:
    x: int
    y: int
    bounds: tuple[int, int, int, int]
    cost: float
    reliable: bool


def _seeds(sprite, area, origin, limit, step, current):
    """Score translations in parallel. Sample the sprite, never the asset shelf."""
    x0, y0 = origin
    x1, y1 = limit
    width, height = x1 - x0 + 1, y1 - y0 + 1
    samples = sorted(_samples(sprite, sprite.getchannel("A")))
    if len(samples) > 50:
        samples = Random(17).sample(samples, 50)
    # Quantise the per-pixel loss, keeping the sum below 256. Pillow performs
    # all candidate translations for a sample in a single channel operation.
    scores = Image.new("L", (width, height))
    # Add independent proposals for dark backgrounds. The unrestricted
    # alpha pass still covers bright and multicolour backgrounds.
    translucent = sprite.getchannel("A").getextrema()[1] < 245
    tone = Image.new("L", scores.size) if translucent else None
    # A flat design background gives a much sharper minimum for soft fades
    # than an alpha interval, which may have many equally plausible shifts.
    exact = None
    if translucent:
        colors = area.resize((32, 32), 0).getcolors(1024)
        frequency, backing = max(((n, c) for n, c in colors if c[3] == 255), default=(0, None))
        if frequency >= 128:
            exact = Image.new("L", scores.size)
    channels = area.split()
    for x, y in samples:
        rgb = sprite.getpixel((x, y))
        slack = 255 - rgb[3]
        rect = x + x0, y + y0, x + x0 + width, y + y0 + height
        error = channels[3].crop(rect).point([3 if i < 8 else 0 for i in range(256)])
        observed = error
        precise = error
        for k, (channel, lo) in enumerate(zip(channels[:3], rgb)):
            lut = [min(5, (max(0, lo - v, v - lo - slack) + 5) // 10) for v in range(256)]
            strip = channel.crop(rect)
            error = ImageChops.lighter(error, strip.point(lut))
            if translucent:
                neutral = lo + slack * .06
                observed = ImageChops.lighter(observed, strip.point(
                    [min(5, int(abs(v - neutral) / 14)) for v in range(256)]))
                if exact is not None:
                    predicted = lo + round(slack * backing[k] / 255)
                    precise = ImageChops.lighter(precise, strip.point(
                        [min(5, abs(v - predicted)) for v in range(256)]))
        if exact is not None:
            exact = ImageChops.add(exact, precise)
        if translucent:
            tone = ImageChops.add(tone, observed)
        scores = ImageChops.add(scores, error)
    # A single peak can occupy dozens of adjacent pixels. Keep distinct
    # neighbourhoods before refining them at the native resolution.
    rx, ry = max(2, sprite.width // 5), max(2, sprite.height // 5)
    for field in (exact, tone, scores):
        if field is None:
            continue
        for _ in range(8):
            minimum = field.getextrema()[0]
            if minimum > len(samples) * 3.8:
                break
            pos = field.tobytes().index(minimum)
            x, y = pos % width, pos // width
            yield (x + x0) * step, (y + y0) * step
            field.paste(255, (x - rx, y - ry, x + rx + 1, y + ry + 1))
    yield current


def _score_patch(sprite, upper, area, mask, count, x, y):
    patch = area.crop((x, y, x + sprite.width, y + sprite.height))
    visible = ImageChops.darker(mask, patch.getchannel("A").point(_VALID))
    n = visible.histogram()[255]
    capacity = min(1, area.width / sprite.width) * min(1, area.height / sprite.height)
    if n < max(6, count * max(.18, capacity * .55)):
        return None
    error = _error(patch, sprite, upper)
    hist = error.histogram(visible)
    # Cap outliers to tolerate digits, icons or text over a panel. The
    # coverage term discourages a partial match at the very edge of a screen.
    cost = sum(min(i, 55) * v for i, v in enumerate(hist)) / n + 18 * max(0, capacity - n / count)
    return cost, n, hist, visible, error


_VALID = [255 if a >= 8 else 0 for a in range(256)]


def _shape_agreement(sprite, mask, patch):
    """Compare structure after compositing on the local rim colour.

    Var(A-B) = Var(A) + Var(B) - 2 Cov(A,B). This version of normalized
    correlation penalizes missing contrast as well as misaligned contours.
    """
    valid = patch.getchannel("A").point(_VALID)
    rim = ImageChops.darker(ImageOps.expand(ImageOps.invert(mask), 1, 255), valid)
    if not rim.getbbox():
        return None
    color = tuple(ImageStat.Stat(patch, rim).median[:3])
    expected = Image.new("RGB", patch.size, color)
    expected.paste((0, 0, 0), (1, 1, patch.width - 1, patch.height - 1), sprite.getchannel("A"))
    expected = ImageChops.add(expected, ImageOps.expand(sprite.convert("RGB"), 1))
    design = patch.convert("RGB")
    diff = ImageChops.subtract(expected, design, 2, 128)
    variance = sum(ImageStat.Stat(expected, valid).var) + sum(ImageStat.Stat(design, valid).var)
    if variance < 60:
        return 0
    return max(0, 1 - 4 * sum(ImageStat.Stat(diff, valid).var) / variance)


def reference_placements(page, index, images, reference):
    """Rank placements of the selected, transformed layer in its parent."""
    layer, parent, sprite, left, top = _prepare(page, index, images, reference)
    alpha = sprite.getchannel("A")
    peak = alpha.getextrema()[1]
    if peak < 12:
        raise ValueError("图层几乎透明，请提高不透明度。")
    mask = alpha.point(lambda a: 255 if a >= min(48, peak * .2) else 0)
    count = mask.histogram()[255]
    if count < 6:
        raise ValueError("可见像素太少，无法可靠贴合。")
    box = mask.getbbox()
    sprite, mask = sprite.crop(box), mask.crop(box)
    left, top = left + box[0], top + box[1]
    region = reference.rect()
    if parent:
        region = region.intersected(QRect(parent.x, parent.y, parent.width, parent.height))
    if region.isEmpty():
        raise ValueError("所属 page 在画布之外。")
    area = _search_area(page, parent, reference, region)
    # A flat surface has no information about the desired position.
    if all(hi - lo < 8 for lo, hi in area.getextrema()):
        return []
    w, h = sprite.size
    current = left - region.x(), top - region.y()
    # Preserve at least three samples across small icons whenever possible.
    # Limit the overview to 1024 pixels per axis even on 4K references.
    extent = max(area.size)
    step = max((extent + 1023) // 1024, min((extent + 319) // 320, min(w, h) // 3))

    def reduce(image):
        return Image.merge("RGBA", [c.reduce(step) for c in image.split()]) if step > 1 else image

    small, target = reduce(sprite), reduce(area)
    # Allow partial visibility along straight and circular screen boundaries.
    mx = small.width - (min(small.width, target.width) * 3 + 4) // 5
    my = small.height - (min(small.height, target.height) * 3 + 4) // 5
    limit = target.width - small.width + mx, target.height - small.height + my
    if limit[0] < -mx or limit[1] < -my:
        return []
    slack = Image.merge("RGBA", (ImageOps.invert(sprite.getchannel("A")),) * 4)
    upper = ImageChops.add(sprite, slack)
    # A long horizontal or vertical strip can be wider than its viewport.
    # Where either end is clipped include the centred position as a proposal.
    centre = ((area.width - w) // 2, (area.height - h) // 2)
    wide, tall = w >= area.width * .9, h >= area.height * .9

    def proposals():
        if wide or tall:
            yield centre
        for x, y in _seeds(small, target, (-mx, -my), limit, step, current):
            if wide:
                yield centre[0], y
            if tall:
                yield x, centre[1]
            yield x, y

    candidates = []
    visited = set()
    for sx, sy in proposals():
        if not -w < sx < area.width or not -h < sy < area.height:
            continue
        best = None
        stride = step
        while stride:
            for x, y in ((sx + i * stride, sy + j * stride) for i in (0, -1, 1) for j in (0, -1, 1)):
                if (x, y) in visited:
                    continue
                visited.add((x, y))
                result = _score_patch(sprite, upper, area, mask, count, x, y)
                if result and (best is None or result[0] < best[0]):
                    best = result[0], x, y, result
            if best:
                sx, sy = best[1:3]
            stride //= 2
        if not best or best[0] > 29:
            continue
        cost, x, y, (_, n, hist, visible, error) = best
        patch = area.crop((x - 1, y - 1, x + w + 1, y + h + 1))
        contrast = ImageStat.Stat(patch, patch.getchannel("A").point(_VALID)).extrema
        flat = all(b - a < 10 for a, b in contrast[:3])
        if flat and not (wide and tall):
            continue
        appearance = _appearance_error(area, x, y, sprite, visible, slack)
        if appearance is not None:
            cost += min(15, appearance * .16)
        shape = _shape_agreement(sprite, mask, patch)
        if shape is not None:
            # Bright patches often satisfy every inequality of a translucent
            # white symbol without containing any of its strokes.
            if not (wide or tall) and shape < .50 and (n < 4096 or shape < .25):
                continue
            weight = 28 if peak < 245 else 8
            cost += weight * (1 - shape)
        # Require distinctive pixels, not just the common panel background.
        details = n < 1024 or _panel_agrees(sprite, visible, error, require_texture=False)
        exact = (cost < 7 and sum(hist[40:]) < .08 * n and (appearance is None or appearance < 24)
                 and (peak >= 245 or appearance is not None and appearance < 2))
        # A fractional design export can produce large differences at many
        # edges, yet retain almost all the contrast of the original. Require
        # strong structure and reject large interior differences.
        resampled = (shape is not None and shape >= .968 and peak >= 245 and cost < 18
                     and sum(hist[100:]) < .035 * n and n >= 80)
        confident = (not flat and details and n >= 15 and n >= count * .85 and peak >= 48
                     and (shape is None or shape >= .76)
                     and (exact or resampled))
        if cost > 31 or not details and cost > 20:
            continue
        gx, gy = region.x() + x, region.y() + y
        lx, ly = layer.x + gx - left, layer.y + gy - top
        if max(abs(lx), abs(ly)) <= POSITION_LIMIT:
            candidates.append(Placement(lx, ly, (gx, gy, w, h), cost, confident))
    def rank(p):
        gx, gy = p.bounds[:2]
        # Do not favour a partially clipped strip just because fewer edge
        # pixels remain. Resolve near-ties toward the centre of the parent.
        off = ((abs(gx - region.x() - centre[0]) if wide else 0)
               + (abs(gy - region.y() - centre[1]) if tall else 0))
        return p.cost + min(1.5, off * .15), abs(p.x - layer.x) + abs(p.y - layer.y)

    candidates.sort(key=rank)
    distinct = []
    for p in candidates:
        if not any(abs(q.x - p.x) <= 2 and abs(q.y - p.y) <= 2 for q in distinct):
            distinct.append(p)
    return distinct[:5]


def can_place(choices):
    """Only an unambiguous, visually supported peak may move the layer."""
    return bool(choices and choices[0].reliable and
                all(p.cost - choices[0].cost > 4 for p in choices[1:]))


def _prepare(page, index, images, reference):
    if page is None or not 0 <= index < len(page.layers) or page.layers[index].kind != "image":
        raise ValueError("请先选中一个图片图层。")
    layer = page.layers[index]
    image = images.get(layer.asset)
    if image is None or image.isNull():
        raise ValueError("图片缺失，请先重新关联素材。")
    if reference is None or reference.isNull() or (reference.width(), reference.height()) != (page.width, page.height):
        raise ValueError("请先导入与画布尺寸一致的底片。")
    parent = page.container(layer.parent)
    if not layer.visible or (layer.parent and (not parent or not parent.visible)):
        raise ValueError("请先显示图片和所属容器。")
    opacity = layer.opacity / 100 * (parent.opacity / 100 if parent else 1)
    rendered, left, top = render_sprite(layer, image, opacity)
    sprite = _pixels(rendered)
    if parent:
        left += parent.x
        top += parent.y
    return layer, parent, sprite, left, top


def _nearby(page, index, images, reference, radius):
    if type(radius) is not int or not 1 <= radius <= 64:
        raise ValueError("搜索半径应在 1 至 64 像素之间。")
    layer, parent, sprite, left, top = _prepare(page, index, images, reference)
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


class ReviewNeeded(ValueError):
    def __init__(self, choices):
        super().__init__("存在相似位置或局部差异，请核对底片。")
        self.choices = choices


def match_reference(page: Page, index: int, images, reference: QImage,
                    radius: int | None = None) -> tuple[int, int]:
    """An explicit radius always restricts the search to that neighbourhood."""
    if radius is not None:
        return _nearby(page, index, images, reference, radius)
    try:
        return _nearby(page, index, images, reference, 24)
    except ValueError:
        choices = reference_placements(page, index, images, reference)
        if not choices:
            raise ValueError("没有可靠的匹配位置，请核对图片状态、缩放和角度。") from None
        if not can_place(choices):
            raise ReviewNeeded(choices) from None
        return choices[0].x, choices[0].y
